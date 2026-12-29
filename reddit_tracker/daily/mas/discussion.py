"""MAS_DISCUSSION（2026-11-29，預設關閉）：編輯會議、分版主編審稿、總編仲裁。

三個回合都只跑 1 輪、程式套護欄；開始前檢查額度、訊息上限與截止時間（`can_run`），不夠就整回合跳過，
記進 `MasResult.discussion_log`。模型回應無效時一律取最保守的結果：會議維持原提案、審稿不退稿、
仲裁站在提出異議的一方（查核員／分版主編）。

- D1 `editorial_meeting`：總編質詢提案（QUESTION）→ 分版主編答辯（ANSWER：KEEP／REANGLE／SWAP／WITHDRAW）
  → 總編裁定（DECISION action=MEETING）。換稿只能換同版候選池裡沒入選的稿，全期篇數不增加。
- D2 `desk_review`：每版主編讀本版 checked 稿，最多退 1 篇（section_editor REQUEST_REVISION）；
  記者修稿後照原流程重驗，反駁則交總編仲裁。
- D3 `arbitrate`：記者反駁、對方仍堅持時由總編裁決（DECISION action=ARBITRATE）。程式工具查到的問題
  （數字找不到出處、仍引用已刪除的來源、無關來源）總編不能判記者贏。

共用的 `_ask`、`_quota_left`、`_evidence_block`、`section_pool`、`rich_fields`、`_check_and_maybe_revise`
在 orchestrator／review，這裡用 `orch.X` 在呼叫時查找（同 desk_v3.py 的做法）。
"""

from __future__ import annotations

import json
from dataclasses import replace
from typing import TYPE_CHECKING

from sqlalchemy import select

from ...config import get_settings
from ...llm.records import last_record_id
from ...models import AgentMessage, Story
from ..citations import out_of_range
from ..store import MAS, latest_version, write_story_version
from ..writer import unsupported_numbers
from .checks import Pitch, _Draft, _evidence_text, _parse, evidence_has_injection, version_evidence
from .prompts import (
    DESK_PROBLEMS,
    DESK_REVIEW_SCHEMA,
    DESK_REVIEW_SYSTEM,
    DRAFT_SCHEMA,
    EIC_SYSTEM,
    MEETING_ANSWER_SCHEMA,
    MEETING_ANSWER_SYSTEM,
    MEETING_ISSUES,
    MEETING_MAX_QUESTIONS,
    MEETING_QUESTION_SCHEMA,
    MEETING_QUESTION_SUFFIX,
    MEETING_RESPONSES,
    MEETING_RULING_SCHEMA,
    MEETING_RULING_SUFFIX,
    MEETING_TEXT_CHARS,
    REPORTER_SYSTEM,
    arbitrate_schema,
    arbitrate_system,
)
from .protocol import correlation_id, message_count, message_limit, post_message

if TYPE_CHECKING:
    from .orchestrator import MasResult

# 停止條件
MESSAGE_RESERVE = 10  # 每回合開始前，訊息上限至少要留這麼多給後面的版面、文稿、雜訊 HOLD
LATE_QUOTA_RESERVE = 8  # 審稿與仲裁要剩這麼多格額度才開（留給文稿編輯、主稿縮短）
MEETING_MESSAGES = 2 * MEETING_MAX_QUESTIONS + 1 + MEETING_MAX_QUESTIONS  # QUESTION＋ANSWER＋DECISION＋換入 PITCH
DESK_MESSAGES = 8  # REQUEST_REVISION、REVISION_DONE／REBUT、仲裁 DECISION、重驗的 CHALLENGE／RELEASE…
ARBITRATE_MAX = 3  # 每期最多仲裁幾次
BENCH_PER_SECTION = 4  # 會議上給總編看的每版候選（沒入選）篇數
ANGLE_CHARS = 80  # 會議改角度／換稿的新角度上限（11/30 第一期 42、52 字被原本的 40 字截斷）
SECTIONS = ("taiwan", "world", "tech")


def enabled() -> bool:
    return get_settings().mas_discussion


def can_run(session, client, edition_date, *, calls: int, messages: int, log: list[str] | None, name: str) -> bool:
    """額度（`_quota_left` 已含截止時間）與訊息上限都夠才開這個回合；不夠就記一行原因。"""
    left = orch._quota_left(client)
    if left is not None and left < calls:
        if log is not None:
            log.append(f"{name}：額度剩 {left} 格，少於 {calls}，跳過")
        return False
    room = message_limit() - message_count(session, edition_date, MAS)
    if room < messages + MESSAGE_RESERVE:
        if log is not None:
            log.append(f"{name}：訊息只剩 {room} 則額度，跳過")
        return False
    return True


def _json(text: str | None):
    try:
        return json.loads(text) if text else None
    except (ValueError, TypeError):
        return None


def _is_id(value) -> bool:
    return isinstance(value, int) and not isinstance(value, bool)


def _settle(session, message) -> None:
    """會議裁定、仲裁發出即結案（同 desk-v3 C2 的 DECISION）；被上限標成 expired 的不動。"""
    if message.status == "pending":
        message.status = "handled"
        session.flush()


def _short(value, limit: int = MEETING_TEXT_CHARS) -> str:
    return str(value or "").strip()[:limit]


# ── D1 編輯會議 ───────────────────────────────────────────────────────────────────


def guard_questions(proposed, pitch_section: dict[int, str], bench: dict[str, list[int]],
                    limit: int = MEETING_MAX_QUESTIONS) -> list[dict]:
    """總編提問套護欄：只問本期提案、每篇／每版最多 1 題、issue 合法、question 非空，最多 limit 題。
    suggest_story_id 不在同版 bench 就改成 None。"""
    out: list[dict] = []
    if not isinstance(proposed, list):
        return out
    seen_sections: set[str] = set()
    for entry in proposed:
        if not isinstance(entry, dict):
            continue
        sid = entry.get("story_id")
        if not _is_id(sid) or sid not in pitch_section or any(q["story_id"] == sid for q in out):
            continue
        section = pitch_section[sid]
        question = _short(entry.get("question"))
        if section in seen_sections or entry.get("issue") not in MEETING_ISSUES or not question:
            continue
        suggest = entry.get("suggest_story_id")
        out.append({"story_id": sid, "section": section, "issue": entry["issue"], "question": question,
                    "suggest_story_id": suggest if _is_id(suggest) and suggest in bench.get(section, []) else None})
        seen_sections.add(section)
        if len(out) >= limit:
            break
    return out


def guard_answer(answer, *, bench_ids: list[int], section_count: int, section_min: int) -> tuple[dict, str | None]:
    """分版主編答辯套護欄，回傳 (答辯, 不採用的原因)。不合規則一律當 KEEP。"""
    keep = {"response": "KEEP", "new_angle": "", "swap_in": None, "why": ""}
    if not isinstance(answer, dict) or answer.get("response") not in MEETING_RESPONSES:
        return keep, "分版主編沒有可用的答辯，維持原提案"
    response = answer["response"]
    out = {"response": response, "new_angle": "", "swap_in": None, "why": _short(answer.get("why"))}
    if response == "REANGLE":
        out["new_angle"] = _short(answer.get("new_angle"), ANGLE_CHARS)
        if not out["new_angle"]:
            return {**keep, "why": out["why"]}, "改角度但沒有寫新角度，維持原提案"
    elif response == "SWAP":
        swap = answer.get("swap_in")
        if not _is_id(swap) or swap not in bench_ids:
            return {**keep, "why": out["why"]}, f"換稿 {swap!r} 不在本版候選池，維持原提案"
        out["swap_in"] = swap
        out["new_angle"] = _short(answer.get("new_angle"), ANGLE_CHARS)
    elif response == "WITHDRAW" and section_count - 1 < max(1, section_min):
        return {**keep, "why": out["why"]}, f"撤稿會讓本版少於 {max(1, section_min)} 篇，維持原提案"
    return out, None


def guard_rulings(proposed, story_ids: list[int]) -> dict[int, tuple[str, str]]:
    """總編裁定：每則 ACCEPT／OVERRULE＋理由；沒裁到的一律 OVERRULE（維持原提案）。"""
    out = {sid: ("OVERRULE", "") for sid in story_ids}
    given: set[int] = set()
    for entry in proposed if isinstance(proposed, list) else []:
        if not isinstance(entry, dict):
            continue
        sid = entry.get("story_id")
        if _is_id(sid) and sid in out and sid not in given and entry.get("verdict") in ("ACCEPT", "OVERRULE"):
            out[sid] = (entry["verdict"], _short(entry.get("why")))
            given.add(sid)
    return out


def _card(pitch: Pitch, story: Story | None, evidence, reason: str = "") -> dict:
    return {"story_id": pitch.story_id, "section": pitch.section, "score": story.score if story else None,
            "title": evidence[0].title if evidence else "", "angle": pitch.angle, "priority": pitch.priority,
            **({"reason": reason} if reason else {}), **orch.rich_fields(evidence)}


def editorial_meeting(session, *, edition_date, pitches: list[Pitch], evidence_of: dict, reasons: dict, client,
                      clock, result: MasResult) -> list[Pitch]:
    """D1：PITCH 都發出（含 desk-v3 刪稿）之後、記者撰稿之前開一次編輯會議。回傳會議後的 pitches。"""
    log = result.discussion_log
    if not pitches:
        return pitches
    need = 2 + len(SECTIONS) + 2 * len(pitches) + 10
    if not can_run(session, client, edition_date, calls=need, messages=MEETING_MESSAGES, log=log, name="編輯會議"):
        return pitches
    # 已發過 PITCH 的稿（含 desk-v3 刪稿刪掉的）不能再從候選池換回來
    pitched = {p.story_id for p in pitches} | set(session.scalars(select(AgentMessage.story_id).where(
        AgentMessage.edition_date == edition_date, AgentMessage.run_variant == MAS, AgentMessage.type == "PITCH",
    )))
    stories = list(session.scalars(select(Story).where(Story.edition_date == edition_date, Story.run_variant == MAS)))
    by_id = {s.id: s for s in stories}
    bench: dict[str, list[Story]] = {}
    for section in SECTIONS:
        pool = [s for s in orch.section_pool(stories, evidence_of, section) if s.id not in pitched]
        bench[section] = pool[:BENCH_PER_SECTION]
    bench_ids = {section: [s.id for s in pool] for section, pool in bench.items()}

    def bench_card(story: Story) -> dict:
        evidence = evidence_of.get(story.id) or []
        return {"story_id": story.id, "score": story.score, "title": evidence[0].title if evidence else "",
                "kind": story.kind}

    cards = {p.story_id: _card(p, by_id.get(p.story_id), evidence_of.get(p.story_id) or [], reasons.get(p.story_id, ""))
             for p in pitches}
    text = orch._ask(session, client, role="eic", story_id=None, edition_date=edition_date,
                     system=EIC_SYSTEM + MEETING_QUESTION_SUFFIX, user=json.dumps({
                         "max_questions": MEETING_MAX_QUESTIONS, "pitches": list(cards.values()),
                         "bench": {s: [bench_card(b) for b in pool] for s, pool in bench.items()}},
                         ensure_ascii=False),
                     schema=MEETING_QUESTION_SCHEMA, temperature=0)
    question_call = last_record_id()
    data = _json(text)
    section_of = {p.story_id: p.section for p in pitches}
    questions = guard_questions(data.get("questions") if isinstance(data, dict) else None, section_of, bench_ids)
    if not questions:
        if isinstance(data, dict):
            _settle(session, post_message(
                session, run_variant=MAS, edition_date=edition_date, sender="eic", recipient="section_editor",
                type="DECISION", now=clock.tick(), llm_call_id=question_call,
                payload={"action": "MEETING", "by": "eic", "questions": 0, "rulings": [], "changes": [],
                         "why": "提案全數通過"}))
        log.append("編輯會議：總編沒有提問" if isinstance(data, dict) else "編輯會議：總編沒有可用的回應，維持原提案")
        return pitches
    counts: dict[str, int] = {}
    for pitch in pitches:
        counts[pitch.section] = counts.get(pitch.section, 0) + 1
    section_min = get_settings().mas_section_min
    exchanges: list[dict] = []
    for q in questions:
        sid, section = q["story_id"], q["section"]
        corr = correlation_id("MT", edition_date, sid)
        post_message(session, run_variant=MAS, edition_date=edition_date, sender="eic", recipient="section_editor",
                     type="QUESTION", now=clock.tick(), story_id=sid, correlation_id=corr, llm_call_id=question_call,
                     payload={k: q[k] for k in ("section", "issue", "question", "suggest_story_id")})
        text = orch._ask(session, client, role="section_editor", story_id=sid, edition_date=edition_date,
                         system=MEETING_ANSWER_SYSTEM, user=json.dumps({
                             "section": section,
                             "question": {k: q[k] for k in ("issue", "question", "suggest_story_id")},
                             "pitch": cards[sid],
                             "bench": [{**bench_card(b), **orch.rich_fields(evidence_of.get(b.id))}
                                       for b in bench[section]]}, ensure_ascii=False),
                         schema=MEETING_ANSWER_SCHEMA, temperature=0)
        answer_call = last_record_id()
        answer, problem = guard_answer(_json(text), bench_ids=bench_ids[section], section_count=counts[section],
                                       section_min=section_min)
        payload = {**answer, **({"program_reason": problem} if problem else {})}
        post_message(session, run_variant=MAS, edition_date=edition_date, sender="section_editor", recipient="eic",
                     type="ANSWER", now=clock.tick(), story_id=sid, correlation_id=corr, llm_call_id=answer_call,
                     payload=payload)
        exchanges.append({"story_id": sid, "section": section, "issue": q["issue"], "question": q["question"],
                          **answer})
    contested = [x for x in exchanges if x["response"] != "KEEP"]
    rulings: dict[int, tuple[str, str]] = {}
    ruling_call = None
    by = "program"
    if contested:
        titles = {b.id: bench_card(b)["title"] for pool in bench.values() for b in pool}
        text = orch._ask(session, client, role="eic", story_id=None, edition_date=edition_date,
                         system=EIC_SYSTEM + MEETING_RULING_SUFFIX, user=json.dumps({"exchanges": [
                             {**x, "title": cards[x["story_id"]]["title"],
                              **({"swap_in_title": titles.get(x["swap_in"], "")} if x["swap_in"] else {})}
                             for x in contested]}, ensure_ascii=False),
                         schema=MEETING_RULING_SCHEMA, temperature=0)
        ruling_call = last_record_id()
        data = _json(text)
        rulings = guard_rulings(data.get("rulings") if isinstance(data, dict) else None,
                                [x["story_id"] for x in contested])
        by = "eic" if isinstance(data, dict) else "program"
    kind_of = {s.id: s.kind for s in stories}
    bench_title = {b.id: bench_card(b)["title"] for pool in bench.values() for b in pool}
    out = list(pitches)
    changes: list[str] = []
    record: list[dict] = []
    for x in exchanges:
        sid = x["story_id"]
        verdict, why = rulings.get(sid, ("KEEP", "")) if x["response"] != "KEEP" else ("KEEP", "")
        record.append({"story_id": sid, "response": x["response"], "verdict": verdict, "why": why,
                       **({"new_angle": x["new_angle"]} if x["new_angle"] else {}),
                       **({"swap_in": x["swap_in"]} if x["swap_in"] else {})})
        if verdict != "ACCEPT":
            continue
        index = next(i for i, p in enumerate(out) if p.story_id == sid)
        pitch = out[index]
        if x["response"] == "REANGLE":
            out[index] = replace(pitch, angle=x["new_angle"])
            changes.append(f"{sid} 改角度：{x['new_angle']}")
        elif x["response"] == "WITHDRAW":
            out.pop(index)
            changes.append(f"撤下 {sid}")
        elif x["response"] == "SWAP":
            new_id = x["swap_in"]
            front_ok = kind_of.get(new_id) == "report" and not evidence_has_injection(evidence_of.get(new_id) or [])
            # 換入稿的角度：主編答辯給的 new_angle，沒給就用換入稿的標題（不能沿用被換下那篇的角度）
            angle = x["new_angle"] or _short(bench_title.get(new_id), ANGLE_CHARS) or pitch.section
            new = Pitch(section=pitch.section, story_id=new_id, angle=angle,
                        priority=pitch.priority if front_ok else "section")
            out[index] = new
            reasons[new_id] = f"編輯會議換入（換下 {sid}）"
            post_message(session, run_variant=MAS, edition_date=edition_date, sender="section_editor",
                         recipient="eic", type="PITCH", now=clock.tick(), story_id=new_id,
                         payload={"section": new.section, "angle": new.angle, "priority": new.priority,
                                  "reason": reasons[new_id], "meeting": True, "replaces": sid})
            changes.append(f"{sid} 換成 {new_id}")
    accepted = sum(1 for r in record if r["verdict"] == "ACCEPT")
    decision = post_message(session, run_variant=MAS, edition_date=edition_date, sender="eic", recipient="section_editor",
                 type="DECISION", now=clock.tick(), llm_call_id=ruling_call,
                 payload={"action": "MEETING", "by": by if contested else "eic", "questions": len(exchanges),
                          "rulings": record, "changes": changes,
                          "why": f"提問 {len(exchanges)} 題，採納 {accepted} 項"})
    _settle(session, decision)
    log.append(f"編輯會議：提問 {len(exchanges)} 題，答辯 {[x['response'] for x in exchanges]}，"
               f"變動 {changes or '無'}")
    return out


# ── D3 總編仲裁 ───────────────────────────────────────────────────────────────────


def program_problems(version, evidence) -> list[str]:
    """程式工具對現稿查到、總編仲裁不能推翻的問題。"""
    problems = []
    numbers = unsupported_numbers(version.body or "", _evidence_text(evidence))
    if numbers:
        problems.append(f"證據中找不到的數字：{', '.join(numbers[:5])}")
    kept = {item.item_id for item in evidence if item.item_id is not None}
    if any(i not in kept for i in version.source_ids or []):
        problems.append("稿件仍引用已刪除的來源")
    missing = out_of_range(version, len(version.source_ids or evidence))
    if missing:
        problems.append(f"正文引用了來源清單沒有的編號：{'、'.join(f'S{n}' for n in missing)}")
    return problems


def _arbitrations(session, edition_date) -> int:
    rows = session.scalars(select(AgentMessage.payload).where(
        AgentMessage.edition_date == edition_date, AgentMessage.run_variant == MAS, AgentMessage.type == "DECISION",
    ))
    return sum(1 for payload in rows if (payload or {}).get("action") == "ARBITRATE")


def arbitrate(session, *, edition_date, story, version, evidence, kind: str, dispute: dict, rebut: str, client,
              clock, corr, log: list[str] | None = None) -> str | None:
    """D3：記者反駁、對方（kind=checker 查核員／editor 分版主編）仍堅持時由總編仲裁。

    回傳 "CHECKER"／"EDITOR"（記者要改）或 "REPORTER"（維持原稿）；回合沒開（超過每期上限、額度或訊息不夠）
    回 None，呼叫端照沒有仲裁的舊流程走。總編回應無效 → 支持提出異議的一方。
    """
    other = "CHECKER" if kind == "checker" else "EDITOR"
    if _arbitrations(session, edition_date) >= ARBITRATE_MAX:
        if log is not None:
            log.append(f"仲裁 {story.id}：本期已仲裁 {ARBITRATE_MAX} 次，跳過")
        return None
    if not can_run(session, client, edition_date, calls=1 + LATE_QUOTA_RESERVE, messages=3, log=log,
                   name=f"仲裁 {story.id}"):
        return None
    text = orch._ask(session, client, role="eic", story_id=story.id, edition_date=edition_date,
                     system=arbitrate_system(kind), user=json.dumps({
                         "dispute": dispute, "rebut": rebut,
                         "story": {"headline": version.headline, "deck": version.deck or "", "body": version.body},
                         "evidence": orch._evidence_block(evidence)}, ensure_ascii=False),
                     schema=arbitrate_schema(kind), temperature=0)
    call = last_record_id()
    data = _json(text)
    side = data.get("side") if isinstance(data, dict) else None
    payload = {"action": "ARBITRATE", "dispute": kind, "side": side if side in (other, "REPORTER") else other,
               "by": "eic" if side in (other, "REPORTER") else "program",
               "why": _short(data.get("why")) if isinstance(data, dict) else ""}
    if side not in (other, "REPORTER"):
        payload["program_reason"] = "總編沒有可用的裁決，支持提出異議的一方"
    problems = program_problems(version, evidence) if kind == "checker" else []
    if payload["side"] == "REPORTER" and problems:
        payload |= {"side": other, "program_reason": "；".join(problems) + "，程式結果不能推翻"}
    _settle(session, post_message(
        session, run_variant=MAS, edition_date=edition_date, sender="eic",
        recipient="fact_checker" if kind == "checker" else "section_editor", type="DECISION",
        now=clock.tick(), story_id=story.id, target_version=version.version, correlation_id=corr,
        llm_call_id=call, payload=payload))
    if log is not None:
        log.append(f"仲裁 {story.id}（{kind}）：{payload['side']}（{payload['by']}）")
    return payload["side"]


# ── D2 分版主編審稿 ───────────────────────────────────────────────────────────────


def guard_desk_review(review, reviewable: set[int]) -> tuple[int, str, str] | None:
    """主編審稿回應套護欄：REQUEST_REVISION、story_id 在本版 checked 稿、detail 非空 → (sid, problem, detail)。"""
    if not isinstance(review, dict) or review.get("action") != "REQUEST_REVISION":
        return None
    sid, detail = review.get("story_id"), _short(review.get("detail"))
    if not _is_id(sid) or sid not in reviewable or not detail:
        return None
    problem = review.get("problem") if review.get("problem") in DESK_PROBLEMS else "CLARITY"
    return sid, problem, detail


def _reporter_fix(session, client, *, edition_date, sid, head: str, version, evidence):
    user = (f"{head}\n請依要求改稿，action 填 REVISE；只能用證據裡的事實。"
            f"不同意就 action 填 REBUT 並在 reason 寫理由。\n\n現稿標題：{version.headline}\n"
            f"現稿導言：{version.deck or ''}\n現稿正文：{version.body}\n\n{orch._evidence_block(evidence)}")
    text = orch._ask(session, client, role="reporter", story_id=sid, edition_date=edition_date,
                     system=REPORTER_SYSTEM, user=user, schema=DRAFT_SCHEMA, temperature=0.3)
    return _parse(text, _Draft), last_record_id()


def desk_review(session, *, edition_date, pitches: list[Pitch], client, clock, hold_ids: set[int], evidence_of: dict,
                result: MasResult, day_context=None) -> None:
    """D2：所有稿查核完、排頭版之前，各版主編審本版 checked 稿，最多退 1 篇。"""
    log = result.discussion_log
    if "reporter" in result.degraded:
        log.append("分版主編審稿：記者已降級，跳過")
        return
    settings = get_settings()
    for section in SECTIONS:
        versions = {}
        for pitch in pitches:
            if pitch.section != section or pitch.story_id in hold_ids or pitch.story_id in versions:
                continue
            version = latest_version(session, pitch.story_id)
            if version is not None and version.status == "checked":
                versions[pitch.story_id] = (pitch, version)
        if not versions:
            continue
        if not can_run(session, client, edition_date, calls=3 + LATE_QUOTA_RESERVE, messages=DESK_MESSAGES, log=log,
                       name=f"{section} 審稿"):
            continue
        text = orch._ask(session, client, role="section_editor", story_id=None, edition_date=edition_date,
                         system=DESK_REVIEW_SYSTEM, user=json.dumps({"section": section, "stories": [
                             {"story_id": sid, "angle": pitch.angle, "headline": v.headline, "deck": v.deck or "",
                              "body": v.body, "why_it_matters": v.why_it_matters or "",
                              "source_title": (evidence_of.get(sid) or [None])[0].title if evidence_of.get(sid) else ""}
                             for sid, (pitch, v) in versions.items()]}, ensure_ascii=False),
                         schema=DESK_REVIEW_SCHEMA, temperature=0)
        review_call = last_record_id()
        request = guard_desk_review(_json(text), set(versions))
        if request is None:
            log.append(f"{section} 審稿：不退稿")
            continue
        sid, problem, detail = request
        version = versions[sid][1]
        story = session.get(Story, sid)
        evidence = version_evidence(version, evidence_of.get(sid) or [])
        corr = correlation_id("DE", edition_date, sid)
        message = post_message(
            session, run_variant=MAS, edition_date=edition_date, sender="section_editor", recipient="reporter",
            type="REQUEST_REVISION", now=clock.tick(), story_id=sid, target_version=version.version,
            correlation_id=corr, llm_call_id=review_call,
            payload={"detail": detail, "problem": problem, "by": "section_editor", "section": section},
        )
        head = f"分版主編 REQUEST_REVISION（{problem}）：{detail}"
        draft, reporter_call = _reporter_fix(session, client, edition_date=edition_date, sid=sid, head=head,
                                             version=version, evidence=evidence)
        if draft is not None and draft.action == "REBUT":
            post_message(session, run_variant=MAS, edition_date=edition_date, sender="reporter",
                         recipient="section_editor", type="REBUT", now=clock.tick(), story_id=sid,
                         correlation_id=corr, llm_call_id=reporter_call,
                         payload={"reason": draft.reason, "target_version": version.version})
            side = arbitrate(session, edition_date=edition_date, story=story, version=version, evidence=evidence,
                             kind="editor", dispute={"problem": problem, "detail": detail}, rebut=draft.reason,
                             client=client, clock=clock, corr=corr, log=log)
            if side != "EDITOR":
                log.append(f"{section} 審稿 {sid}：記者反駁，維持原稿")
                continue
            draft, reporter_call = _reporter_fix(
                session, client, edition_date=edition_date, sid=sid, version=version, evidence=evidence,
                head=f"總編仲裁：採分版主編意見，必須改稿，不能再反駁。{head}")
            if draft is not None and draft.action == "REBUT":
                draft = None
        if draft is None or not draft.body or not draft.headline:
            log.append(f"{section} 審稿 {sid}：記者沒有可用的修改，維持原稿")
            continue
        new = write_story_version(
            session, story_id=sid, run_variant=MAS, expected_latest=version.version, headline=draft.headline,
            deck=draft.deck, body=draft.body, why_it_matters=draft.why_it_matters or version.why_it_matters or "",
            source_ids=list(version.source_ids or []), status="draft", caused_by_message_id=message.id,
            now=clock.tick(), sender="agent",
        )
        post_message(session, run_variant=MAS, edition_date=edition_date, sender="reporter", recipient="section_editor",
                     type="REVISION_DONE", now=clock.tick(), story_id=sid, correlation_id=corr,
                     payload={"new_version": new.version, "change": detail}, llm_call_id=reporter_call)
        final = orch._check_and_maybe_revise(
            session, edition_date=edition_date, story=story, evidence=evidence, version=new, client=client,
            clock=clock, corr=corr, degraded=result.degraded, per_source=settings.fact_checker_per_source,
            day_context=day_context, event_classes=settings.fact_checker_event_classes,
        )
        if final.status == "hold":
            hold_ids.add(sid)
        log.append(f"{section} 審稿 {sid}：記者改到 v{new.version}，重驗後 {final.status}")


# orchestrator 在檔頭 import 本模組；放在最後，兩邊誰先被 import 都能載入（呼叫時才查 orch.X）。
from . import orchestrator as orch  # noqa: E402
