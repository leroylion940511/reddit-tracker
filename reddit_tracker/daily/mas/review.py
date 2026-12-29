"""記者撰稿、程式＋查核員 LLM 查核、CHALLENGE 後修稿與 REBUT 裁決（P3-3 第 5 段，從 orchestrator.py 逐字搬出）。

2026-12-21：接受反駁與查核員要求的改稿，都要再過程式重驗（`discussion.program_problems`）才標 checked。
2026-12-29：放行前多查一項，正文的 `[Sn]` 要在來源清單內（`citations.out_of_range`）。

`orchestrator` 以同名重新匯出，舊名稱相容。共用的模型呼叫（`_ask`、`_degrade`、`_quota_left`）、
`_evidence_block`、`CHECKER_MODES` 仍在 orchestrator；會被測試 patch 在 orchestrator 上的
`irrelevant_sources` 也一律用 `orch.X` 在呼叫時查找（兩個模組互相引用，不能在 import 時取名稱）。
"""

from __future__ import annotations

import json
from datetime import date, datetime

from sqlalchemy import select
from sqlalchemy.orm import Session

from ...collection.entities import EntityContext
from ...config import get_settings
from ...llm.records import last_record_id
from ...models import AgentMessage, Story, StoryVersion
from ..citations import out_of_range
from ..evidence import EvidenceItem
from ..store import MAS, latest_version, write_story_version
from ..writer import finalize_story, template_story, unsupported_numbers
from .checks import (
    _Checker,
    _Draft,
    _evidence_text,
    _parse,
    _percent_values,
    checker_says_same_event,
    checker_source_verdicts,
)
from .prompts import (
    CHECKER_EVENT_CLASS_SCHEMA,
    CHECKER_EVENT_CLASS_SUFFIX,
    CHECKER_PER_SOURCE_SCHEMA,
    CHECKER_PER_SOURCE_SUFFIX,
    CHECKER_RELEVANCE_SUFFIX,
    CHECKER_SCHEMA,
    CHECKER_SYSTEM,
    DRAFT_SCHEMA,
    REPORTER_SYSTEM,
)
from .protocol import Clock, call_tool, claim_message, correlation_id, mark_handled, post_message


def cleared_item_ids(session: Session, story_id: int) -> set[int]:
    """查核員判定同一事件而保留的可疑來源（素材 id）；修稿後重驗不再把它們當無關來源。"""
    rows = session.scalars(select(AgentMessage.payload).where(
        AgentMessage.story_id == story_id, AgentMessage.sender_role.in_(("fact_checker", "system")),
    ))
    return {int(i) for payload in rows for i in (payload or {}).get("cleared_item_ids") or []}


def _cleared_payload(cleared: list[tuple[int, EvidenceItem]]) -> dict:
    return {
        "cleared_sids": [index for index, _ in cleared],
        "cleared_item_ids": [item.item_id for _, item in cleared if item.item_id is not None],
    }


def _draft_from_template(evidence: list[EvidenceItem], kind: str):
    story = finalize_story(template_story(evidence, kind), evidence, kind)
    return story.headline, story.deck, story.body, story.why_it_matters


def review_one(
    session: Session,
    *,
    edition_date: date,
    story: Story,
    evidence: list[EvidenceItem],
    client,
    now: datetime,
    degraded: list[str] | None = None,
    per_source: bool | None = None,
    checker_mode: str = "full",
    draft: tuple[str, str, str, str] | None = None,
    day_context: EntityContext | None = None,
    event_classes: bool | None = None,
) -> StoryVersion:
    """記者寫 v1，程式查核；有問題才 CHALLENGE，通過則 checked。

    `per_source` 沒給就看 `FACT_CHECKER_PER_SOURCE`（預設 false＝舊提示詞與舊 schema）。
    `checker_mode`、`draft` 只給實驗二用（手冊 8.2）：線上一律是預設值，請求與行為不變。
    - `checker_mode`：`full`＝程式工具＋查核員 LLM；`program`＝只開程式工具；`off`＝查核員全關（數字檢查照開）。
    - `draft`：已存檔的 v1（headline, deck, body, why_it_matters），有給就不呼叫記者。
    `day_context`：當天素材的 EntityContext，給了查核員程式點名才比中文片段（`FACT_CHECKER_ZH_FRAGMENTS`）。
    `event_classes` 沒給就看 `FACT_CHECKER_EVENT_CLASSES`（預設 false）；true 時查核員對點名來源回事件四分類，
    優先於 `per_source`。
    """
    if checker_mode not in orch.CHECKER_MODES:
        raise ValueError(f"checker_mode 只能是 {orch.CHECKER_MODES}：{checker_mode!r}")
    degraded = degraded if degraded is not None else []
    if per_source is None:
        per_source = get_settings().fact_checker_per_source
    if event_classes is None:
        event_classes = get_settings().fact_checker_event_classes
    clock = Clock(now)
    corr = correlation_id("T2", edition_date, story.id)
    source_ids = [item.item_id for item in evidence if item.item_id is not None]
    headline, deck, body, why = draft or reporter_draft(
        session, client, edition_date=edition_date, story=story, evidence=evidence, degraded=degraded,
    )
    version = write_story_version(
        session, story_id=story.id, run_variant=MAS, expected_latest=0, headline=headline, deck=deck,
        body=body, why_it_matters=why, source_ids=source_ids, status="draft", now=clock.tick(), sender="agent",
    )
    return _check_and_maybe_revise(
        session, edition_date=edition_date, story=story, evidence=evidence, version=version, client=client,
        clock=clock, corr=corr, degraded=degraded, per_source=per_source, checker_mode=checker_mode,
        day_context=day_context, event_classes=event_classes,
    )


def reporter_draft(session, client, *, edition_date, story, evidence, degraded) -> tuple[str, str, str, str]:
    """記者的 v1（headline, deck, body, why_it_matters）；沒有可用的回應就用模板稿。"""
    user = f"事件板塊：{story.section}。請寫一則稿，action 填 DRAFT。\n\n{orch._evidence_block(evidence)}"
    text = orch._ask(
        session, client, role="reporter", story_id=story.id, edition_date=edition_date,
        system=REPORTER_SYSTEM, user=user, schema=DRAFT_SCHEMA, temperature=0.3,
    )
    draft = _parse(text, _Draft)
    if draft is None or not draft.headline or not draft.body:
        if text is None and orch._quota_left(client) == 0 and "reporter" not in degraded:
            orch._degrade(degraded, "reporter")
        return _draft_from_template(evidence, story.kind)
    return draft.headline, draft.deck, draft.body, draft.why_it_matters


def _checker_relevance_prompt(version, evidence, bad, per_source: bool,
                              event_classes: bool = False) -> tuple[str, str, dict]:
    """可疑時那一次查核員請求（system, user, schema）。兩個開關都關時與 2026-11-01 前逐字相同。"""
    system = CHECKER_SYSTEM + CHECKER_RELEVANCE_SUFFIX
    user = f"稿件：{version.body}\n\n{orch._evidence_block(evidence)}"
    if not per_source and not event_classes:
        return system, user, CHECKER_SCHEMA
    listed = "、".join(f"S{index}" for index, _ in bad) or "（沒有）"
    user = f"程式點名的可疑來源：{listed}\n\n{user}"
    if event_classes:
        return system + CHECKER_EVENT_CLASS_SUFFIX, user, CHECKER_EVENT_CLASS_SCHEMA
    return system + CHECKER_PER_SOURCE_SUFFIX, user, CHECKER_PER_SOURCE_SCHEMA


def _check_and_maybe_revise(session, *, edition_date, story, evidence, version, client, clock, corr, degraded,
                            per_source: bool = False, checker_mode: str = "full",
                            day_context: EntityContext | None = None, event_classes: bool = False) -> StoryVersion:
    evidence_text = _evidence_text(evidence)
    use_llm = checker_mode == "full"
    bad = [] if checker_mode == "off" else call_tool(
        "fact_checker", "check_relevance", orch.irrelevant_sources, evidence, day_context,
    )
    numbers = call_tool("fact_checker", "check_numbers", unsupported_numbers, version.body, evidence_text)
    assessment = None
    checker_call = None
    cleared: list[tuple[int, EvidenceItem]] = []
    if bad or numbers:
        # 可疑時才請查核員判斷。數字：程式結果不能被模型的 OK 覆蓋。
        # 來源：程式只看標題、抓不到中文與跨語言的同一事件（2026-10-31／11-01 把多來源稿刪到剩 1 家），
        # 所以查核員 LLM 判定同一事件時保留：逐來源判斷 KEEP 的，或舊格式回 OK（全部）；
        # REMOVE、CHALLENGE 或沒有判斷才照程式刪。
        if use_llm and "fact_checker" not in degraded and orch._quota_left(client) != 0:
            system, user, schema = _checker_relevance_prompt(version, evidence, bad, per_source, event_classes)
            assessment = orch._ask(
                session, client, role="fact_checker", story_id=story.id, edition_date=edition_date,
                system=system, user=user, schema=schema, temperature=0,
            )
            checker_call = last_record_id()
        elif use_llm and orch._quota_left(client) == 0:
            orch._degrade(degraded, "fact_checker")
        if bad:
            keep = checker_source_verdicts(assessment, [index for index, _ in bad])
            cleared = [x for x in bad if keep[x[0]]]
            bad = [x for x in bad if not keep[x[0]]]
    missing = out_of_range(version, len(version.source_ids or evidence))
    if bad or numbers or missing:
        detail_parts = []
        if bad:
            listed = "、".join(f"S{index}（{item.display_name}｜{item.title}）" for index, item in bad)
            detail_parts.append(f"{listed}與事件沒有共同實體")
        if numbers:
            detail_parts.append(f"證據中找不到的數字：{', '.join(numbers[:5])}")
        if missing:
            detail_parts.append(f"正文引用了來源清單沒有的編號：{'、'.join(f'S{n}' for n in missing)}")
        problem, action = (
            ("IRRELEVANT_SOURCE", "刪除無關來源並確認正文沒有引用") if bad
            else ("UNSUPPORTED_NUMBER", "刪掉沒有出處的數字") if numbers
            else ("BAD_CITATION", "只能引用來源清單裡的編號")
        )
        payload = {
            "problem": problem,
            "detail": "；".join(detail_parts),
            "required_action": action,
            "drop_sids": [index for index, _ in bad],
            "llm_assessment": assessment,
        }
        if cleared:
            payload |= _cleared_payload(cleared)
        message = post_message(
            session, run_variant=MAS, edition_date=edition_date, sender="fact_checker", recipient="reporter",
            type="CHALLENGE", now=clock.tick(), story_id=story.id, target_version=version.version,
            correlation_id=corr, payload=payload, llm_call_id=checker_call,
        )
        if claim_message(session, message.id):
            mark_handled(session, message.id)
        kept = [item for index, item in enumerate(evidence, start=1) if index not in {i for i, _ in bad}]
        return _revise(session, edition_date=edition_date, story=story, evidence=kept, removed=[item for _, item in bad],
                       version=version, client=client, clock=clock, corr=corr, challenge=message, degraded=degraded,
                       checker_mode=checker_mode, day_context=day_context)
    # 百分比那一問只有查核員 LLM 能答；實驗二的 off／program 兩組不問、也不因為「LLM 停了」而 HOLD。
    percents = _percent_values(evidence, version.body) if use_llm else set()
    if cleared and checker_says_same_event(assessment):
        # 查核員這次已經看過整篇（含數字）且回 OK，不再為百分比多問一次。
        percents = set()
    if len(percents) >= 2 and "fact_checker" not in degraded and orch._quota_left(client) != 0:
        return _checker_llm(
            session, edition_date=edition_date, story=story, evidence=evidence, version=version, client=client,
            clock=clock, corr=corr, degraded=degraded,
        )
    if len(percents) >= 2 and (orch._quota_left(client) == 0 or "fact_checker" in degraded):
        if "fact_checker" not in degraded:
            orch._degrade(degraded, "fact_checker")
        post_message(
            session, run_variant=MAS, edition_date=edition_date, sender="system", recipient="human", type="HOLD",
            now=clock.tick(), story_id=story.id, correlation_id=corr,
            payload={"detail": "查核員 LLM 已停，可疑稿一律 HOLD"},
        )
        return latest_version(session, story.id) or version
    version.status = "checked"
    session.flush()
    release = {"detail": "重驗：來源都有共同實體、數字都找得到"}
    if cleared:
        listed = "、".join(f"S{index}" for index, _ in cleared)
        release = {
            "detail": f"重驗：{listed} 與 S1 沒有共同名字，查核員判定同一事件，保留；數字都找得到",
            "llm_assessment": assessment, **_cleared_payload(cleared),
        }
    post_message(
        session, run_variant=MAS, edition_date=edition_date, sender="system", recipient="eic", type="RELEASE",
        now=clock.tick(), story_id=story.id, target_version=version.version, correlation_id=corr,
        payload=release, llm_call_id=checker_call if cleared else None,
    )
    # RELEASE 不該把 checked 改掉；hold_story 只在 HOLD。system RELEASE 是放行紀錄。
    version.status = "checked"
    session.flush()
    return version


def _revise(session, *, edition_date, story, evidence, removed, version, client, clock, corr, challenge, degraded,
            checker_mode: str = "full", day_context: EntityContext | None = None) -> StoryVersion:
    user = (
        f"查核員 CHALLENGE：{json.dumps(challenge.payload, ensure_ascii=False)}\n"
        f"請刪除被點名的來源後重寫，action 填 REVISE。\n\n{orch._evidence_block(evidence)}"
    )
    text = orch._ask(
        session, client, role="reporter", story_id=story.id, edition_date=edition_date,
        system=REPORTER_SYSTEM, user=user, schema=DRAFT_SCHEMA, temperature=0.3,
    )
    reporter_call = last_record_id()
    draft = _parse(text, _Draft)
    if draft is None or draft.action == "REBUT":
        # 反駁要查核員 LLM 裁決；off／program 兩組沒有查核員 LLM，照程式結果用模板稿。
        if draft is not None and draft.action == "REBUT" and checker_mode == "full":
            post_message(
                session, run_variant=MAS, edition_date=edition_date, sender="reporter", recipient="fact_checker",
                type="REBUT", now=clock.tick(), story_id=story.id, correlation_id=corr,
                payload={"reason": draft.reason, "target_version": version.version}, llm_call_id=reporter_call,
            )
            return _checker_llm(
                session, edition_date=edition_date, story=story, evidence=evidence, version=version, client=client,
                clock=clock, corr=corr, degraded=degraded, rebut=draft.reason,
            )
        headline, deck, body, why = _draft_from_template(evidence, story.kind)
    else:
        headline, deck, body, why = draft.headline, draft.deck, draft.body, draft.why_it_matters
        if any((item.title or "")[:12] and (item.title or "")[:12] in body for item in removed):
            headline, deck, body, why = _draft_from_template(evidence, story.kind)
    new = write_story_version(
        session, story_id=story.id, run_variant=MAS, expected_latest=version.version, headline=headline, deck=deck,
        body=body, why_it_matters=why, source_ids=[item.item_id for item in evidence if item.item_id is not None],
        status="draft", caused_by_message_id=challenge.id, now=clock.tick(), sender="agent",
    )
    done = post_message(
        session, run_variant=MAS, edition_date=edition_date, sender="reporter", recipient="fact_checker",
        type="REVISION_DONE", now=clock.tick(), story_id=story.id, correlation_id=corr,
        payload={"new_version": new.version, "change": f"來源改為 {len(evidence)} 家"}, llm_call_id=reporter_call,
    )
    if claim_message(session, done.id):
        mark_handled(session, done.id)
    keep = cleared_item_ids(session, story.id)
    still_irrelevant = [] if checker_mode == "off" else [
        x for x in orch.irrelevant_sources(evidence, day_context) if x[1].item_id not in keep
    ]
    still_bad = still_irrelevant or unsupported_numbers(
        new.body, " ".join(f"{item.title} {item.summary}" for item in evidence)
    ) or out_of_range(new, len(new.source_ids or evidence))
    if still_bad:
        post_message(
            session, run_variant=MAS, edition_date=edition_date, sender="fact_checker", recipient="reporter",
            type="CHALLENGE", now=clock.tick(), story_id=story.id, target_version=new.version, correlation_id=corr,
            payload={"problem": "STILL_BAD", "detail": "修訂後仍有問題"},
        )
        return latest_version(session, story.id) or new
    new.status = "checked"
    session.flush()
    post_message(
        session, run_variant=MAS, edition_date=edition_date, sender="system", recipient="reporter", type="RELEASE",
        now=clock.tick(), story_id=story.id, target_version=new.version, correlation_id=corr,
        payload={"detail": f"重驗：{len(evidence)} 個來源都有共同實體、數字都找得到"},
    )
    new.status = "checked"
    session.flush()
    return new


def _checker_llm(session, *, edition_date, story, evidence, version, client, clock, corr, degraded, rebut: str = "") -> StoryVersion:
    user = (
        f"事件標題：{evidence[0].title if evidence else ''}\n稿件：{version.body}\n"
        + (f"記者反駁：{rebut}\n" if rebut else "")
        + orch._evidence_block(evidence)
    )
    text = orch._ask(
        session, client, role="fact_checker", story_id=story.id, edition_date=edition_date,
        system=CHECKER_SYSTEM, user=user, schema=CHECKER_SCHEMA, temperature=0,
    )
    checker_call = last_record_id()
    parsed = _parse(text, _Checker)
    if parsed is None:
        if "fact_checker" not in degraded and text is None:
            orch._degrade(degraded, "fact_checker")
        post_message(
            session, run_variant=MAS, edition_date=edition_date, sender="system", recipient="human", type="HOLD",
            now=clock.tick(), story_id=story.id, correlation_id=corr,
            payload={"detail": "查核員沒有給出可用的判斷，HOLD"},
        )
        return latest_version(session, story.id) or version
    if parsed.action != "CHALLENGE":
        problems = discussion.program_problems(version, evidence) if rebut else []
        if problems:
            # 查核員模型接受反駁，但程式查到的無出處數字、已刪除的來源不能被模型的 OK 推翻（報告 3.2；
            # 2026-12-21 指導老師審查指出這裡原本直接放行）。停在 challenged，發行時依 DAILY_WITHHOLD_CHALLENGED 處理。
            post_message(
                session, run_variant=MAS, edition_date=edition_date, sender="fact_checker", recipient="reporter",
                type="CHALLENGE", now=clock.tick(), story_id=story.id, target_version=version.version,
                correlation_id=corr, llm_call_id=checker_call,
                payload={"problem": "STILL_BAD", "detail": "查核員接受反駁，但程式重驗仍不過：" + "；".join(problems)},
            )
            return latest_version(session, story.id) or version
        version.status = "checked"
        session.flush()
        if rebut:
            # 接受反駁時一律補一則放行（程式重驗已過），協商串才有結局
            post_message(
                session, run_variant=MAS, edition_date=edition_date, sender="system", recipient="reporter",
                type="RELEASE", now=clock.tick(), story_id=story.id, target_version=version.version,
                correlation_id=corr, payload={"detail": "查核員接受記者反駁，程式重驗通過，放行"},
                llm_call_id=checker_call,
            )
        return version
    message = post_message(
        session, run_variant=MAS, edition_date=edition_date, sender="fact_checker", recipient="reporter",
        type="CHALLENGE", now=clock.tick(), story_id=story.id, target_version=version.version, correlation_id=corr,
        payload={"problem": parsed.problem, "detail": parsed.detail, "required_action": parsed.required_action},
        llm_call_id=checker_call,
    )
    if message.type == "HOLD":
        return latest_version(session, story.id) or version
    if claim_message(session, message.id):
        mark_handled(session, message.id)
    ruled = None
    if rebut and discussion.enabled():
        # MAS_DISCUSSION D3：記者反駁、查核員仍堅持 → 總編仲裁（程式查到的問題不能判記者贏）
        ruled = discussion.arbitrate(
            session, edition_date=edition_date, story=story, version=version, evidence=evidence, kind="checker",
            dispute=dict(message.payload or {}), rebut=rebut, client=client, clock=clock, corr=corr,
        )
        if ruled == "REPORTER":
            version.status = "checked"
            session.flush()
            post_message(
                session, run_variant=MAS, edition_date=edition_date, sender="system", recipient="reporter",
                type="RELEASE", now=clock.tick(), story_id=story.id, target_version=version.version,
                correlation_id=corr, payload={"detail": "總編仲裁採記者說法，放行"},
            )
            return version
    follow = (
        ("總編仲裁：採查核員意見，必須改稿，不能再反駁。" if ruled == "CHECKER" else "")
        + f"查核員再 CHALLENGE：{parsed.detail}。要求：{parsed.required_action}。"
        f"請改稿，action 填 REVISE。\n\n{orch._evidence_block(evidence)}"
    )
    text = orch._ask(
        session, client, role="reporter", story_id=story.id, edition_date=edition_date,
        system=REPORTER_SYSTEM, user=follow, schema=DRAFT_SCHEMA, temperature=0.3,
    )
    reporter_call = last_record_id()
    draft = _parse(text, _Draft)
    if ruled == "CHECKER" and (draft is None or draft.action == "REBUT" or not draft.body):
        post_message(
            session, run_variant=MAS, edition_date=edition_date, sender="system", recipient="human", type="HOLD",
            now=clock.tick(), story_id=story.id, correlation_id=corr,
            payload={"detail": "總編仲裁要求改稿，記者沒有可用的修改，HOLD"},
        )
        return latest_version(session, story.id) or version
    if draft is not None and draft.action == "REBUT":
        post_message(
            session, run_variant=MAS, edition_date=edition_date, sender="reporter", recipient="fact_checker",
            type="REBUT", now=clock.tick(), story_id=story.id, correlation_id=corr, payload={"reason": draft.reason},
            llm_call_id=reporter_call,
        )
        return _checker_llm(
            session, edition_date=edition_date, story=story, evidence=evidence, version=version, client=client,
            clock=clock, corr=corr, degraded=degraded, rebut=draft.reason,
        )
    if draft is None or not draft.body:
        # 記者沒有可用的修改：原本會把被質疑的原文照抄成新版再標 checked；改成異議沒有解決。
        post_message(
            session, run_variant=MAS, edition_date=edition_date, sender="fact_checker", recipient="reporter",
            type="CHALLENGE", now=clock.tick(), story_id=story.id, target_version=version.version,
            correlation_id=corr, payload={"problem": "STILL_BAD", "detail": "記者沒有可用的修改，查核員的異議沒有解決"},
        )
        return latest_version(session, story.id) or version
    headline, deck, body, why = draft.headline or version.headline, draft.deck, draft.body, draft.why_it_matters
    new = write_story_version(
        session, story_id=story.id, run_variant=MAS, expected_latest=version.version, headline=headline, deck=deck,
        body=body, why_it_matters=why, source_ids=list(version.source_ids or []), status="draft",
        caused_by_message_id=message.id, now=clock.tick(), sender="agent",
    )
    post_message(
        session, run_variant=MAS, edition_date=edition_date, sender="reporter", recipient="fact_checker",
        type="REVISION_DONE", now=clock.tick(), story_id=story.id, correlation_id=corr,
        payload={"new_version": new.version, "change": parsed.required_action}, llm_call_id=reporter_call,
    )
    # 新稿要過程式重驗才標 checked（2026-12-21 指導老師審查指出這裡原本沒重驗）
    problems = discussion.program_problems(new, evidence)
    if problems:
        post_message(
            session, run_variant=MAS, edition_date=edition_date, sender="fact_checker", recipient="reporter",
            type="CHALLENGE", now=clock.tick(), story_id=story.id, target_version=new.version, correlation_id=corr,
            payload={"problem": "STILL_BAD", "detail": "修訂後程式重驗仍不過：" + "；".join(problems)},
        )
        return latest_version(session, story.id) or new
    new.status = "checked"
    session.flush()
    post_message(
        session, run_variant=MAS, edition_date=edition_date, sender="system", recipient="reporter", type="RELEASE",
        now=clock.tick(), story_id=story.id, target_version=new.version, correlation_id=corr,
        payload={"detail": "重驗：數字都找得到、沒有引用已刪除的來源"},
    )
    new.status = "checked"
    session.flush()
    return new


# orchestrator 在檔頭 import 本模組；放在最後，兩邊誰先被 import 都能載入（呼叫時才查 orch.X）。
from . import discussion  # noqa: E402
from . import orchestrator as orch  # noqa: E402
