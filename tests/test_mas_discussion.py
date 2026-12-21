"""MAS_DISCUSSION（2026-11-29）：編輯會議、分版主編審稿、總編仲裁。"""

from __future__ import annotations

import json
from types import SimpleNamespace

import pytest
from sqlalchemy import select

from reddit_tracker.config import get_settings
from reddit_tracker.daily.mas import discussion
from reddit_tracker.daily.mas.orchestrator import (
    DRAFT_SCHEMA,
    EIC_SCHEMA,
    PITCH_SCHEMA,
    latest_version,
    review_one,
    run_mas,
)
from reddit_tracker.daily.mas.prompts import (
    DESK_REVIEW_SCHEMA,
    MEETING_ANSWER_SCHEMA,
    MEETING_QUESTION_SCHEMA,
    MEETING_RULING_SCHEMA,
)
from reddit_tracker.daily.mas.protocol import message_limit, post_message
from reddit_tracker.models import AgentMessage, PagePlan
from tests.test_mas_steps import DAY, NOW, SECTIONS, Scripted, _checker, _draft, _ev, _item, _registry, _snapshot, _story

NEW_SCHEMAS = (MEETING_QUESTION_SCHEMA, MEETING_ANSWER_SCHEMA, MEETING_RULING_SCHEMA, DESK_REVIEW_SCHEMA)


@pytest.fixture
def discuss_on(monkeypatch):
    monkeypatch.setenv("MAS_DISCUSSION", "true")
    get_settings.cache_clear()
    yield
    get_settings.cache_clear()


def _messages(session, kind=None):
    rows = session.scalars(select(AgentMessage).order_by(AgentMessage.id)).all()
    return [m for m in rows if kind is None or m.type == kind]


def _decisions(session, action):
    return [m for m in _messages(session, "DECISION") if (m.payload or {}).get("action") == action]


def _run(session, script=None, per_section=6, guard=None):
    """三版各 per_section 篇單一來源稿；script 依回合鍵（question／answer／ruling／desk／desk_fix／arbitrate）給回應。"""
    script = script or {}
    raw = []
    for i, section in enumerate(SECTIONS):
        for j in range(per_section):
            item = _item(session, f"武契奇事件{i}-{j}", "國會選舉結果", url=f"https://www.cna.com.tw/d{i}/{j}")
            raw.append(_snapshot([item.id], i * 10 + j, section=section, score=100 - j))
    seen: dict[str, list] = {k: [] for k in ("question", "answer", "ruling", "desk", "desk_fix", "arbitrate")}
    schemas: list = []

    def handler(kw):
        schema, system = kw["json_schema"], kw["system"]
        content = kw["messages"][0]["content"]
        data = json.loads(content) if content.startswith("{") else None
        schemas.append(schema)
        key = None
        if schema is MEETING_QUESTION_SCHEMA:
            key = "question"
        elif schema is MEETING_ANSWER_SCHEMA:
            key = "answer"
        elif schema is MEETING_RULING_SCHEMA:
            key = "ruling"
        elif schema is DESK_REVIEW_SCHEMA:
            key = "desk"
        elif "仲裁" in system:
            key = "arbitrate"
        elif "分版主編 REQUEST_REVISION" in content:
            key = "desk_fix"
        if key:
            seen[key].append(data if data is not None else content)
            fn = script.get(key)
            return fn(data if data is not None else content) if fn else "不是 JSON"
        if schema is PITCH_SCHEMA:
            return json.dumps({"pitches": [{"story_id": p["story_id"], "angle": "國會", "priority": "front"}
                                           for p in data["candidates"]]})
        if schema is EIC_SCHEMA:
            ids = list(dict.fromkeys(c["story_id"] for c in data["candidates"]))[:6]
            return json.dumps({"lead": ids[0], "second": ids[1:5], "briefs": ids[5:], "links": [],
                               "dropped": [], "reasons": [{"story_id": i, "why": "重要"} for i in ids]})
        if schema is DRAFT_SCHEMA:
            return json.dumps({"action": "DRAFT", "headline": "武契奇選舉", "deck": "導言",
                               "body": "國會選舉結果。[S1]"})
        return _checker("OK", "")

    client = Scripted(handler)
    if guard is not None:
        client.guard, client.model = guard, "fake-model"
    result = run_mas(session, edition_date=DAY, snapshot=SimpleNamespace(candidates=raw), registry=_registry(),
                     client=client, now=NOW)
    plan = session.scalar(select(PagePlan).order_by(PagePlan.plan_version.desc()))
    return result, plan, seen, schemas


def _section_ids(plan, section):
    return [slot["story_id"] for slot in plan.slots["sections"].get(section, [])]


# ── 開關關閉 ───────────────────────────────────────────────────────────────────────


def test_off_by_default_sends_nothing_new(session):
    assert get_settings().mas_discussion is False and message_limit() == 80
    result, plan, seen, schemas = _run(session)
    assert not any(s in NEW_SCHEMAS for s in schemas)
    assert not _messages(session, "QUESTION") and not _messages(session, "ANSWER")
    assert not _decisions(session, "MEETING") and result.discussion_log == []
    assert all(len(v) == 0 for v in seen.values())


def test_message_limit_follows_switch(discuss_on, monkeypatch):
    assert message_limit() == 120
    monkeypatch.setenv("MAS_MAX_MESSAGES", "90")
    get_settings.cache_clear()
    assert message_limit() == 90


# ── 護欄 ───────────────────────────────────────────────────────────────────────────


def test_guard_questions_rules():
    section_of = {1: "world", 2: "world", 3: "tech", 4: "taiwan", 5: "taiwan"}
    bench = {"world": [11], "tech": [21]}
    got = discussion.guard_questions([
        {"story_id": 9, "issue": "WEAK", "question": "不在提案"},
        {"story_id": 1, "issue": "WEAK", "question": " 為什麼收 ", "suggest_story_id": 11},
        {"story_id": 2, "issue": "ANGLE", "question": "同版第二題"},
        {"story_id": 3, "issue": "BOGUS", "question": "issue 不合法"},
        {"story_id": 3, "issue": "FRONT", "question": "", "suggest_story_id": None},
        {"story_id": 3, "issue": "FRONT", "question": "頭版？", "suggest_story_id": 11},
        "不是 dict", {"story_id": True, "issue": "WEAK", "question": "bool"},
        {"story_id": 4, "issue": "DUPLICATE", "question": "重複", "suggest_story_id": None},
        {"story_id": 5, "issue": "WEAK", "question": "超過上限"},
    ], section_of, bench)
    assert [(q["story_id"], q["suggest_story_id"]) for q in got] == [(1, 11), (3, None), (4, None)]
    assert got[0]["question"] == "為什麼收" and got[0]["section"] == "world"
    assert discussion.guard_questions(None, section_of, bench) == []


def test_guard_answer_rules():
    def g(answer, count=4):
        return discussion.guard_answer(answer, bench_ids=[11, 12], section_count=count, section_min=1)

    assert g(None)[0]["response"] == "KEEP" and g(None)[1]
    assert g({"response": "REANGLE", "new_angle": " 經濟面 ", "why": "w"})[0]["new_angle"] == "經濟面"
    assert g({"response": "REANGLE", "new_angle": "", "why": "w"})[0]["response"] == "KEEP"
    # 11/30 第一期：52 字的新角度不能被截斷；超過 ANGLE_CHARS 才截
    long_angle = "杜特蒂涉反人類罪受審即將開庭，菲律賓受害家屬爭取遲來正義，焦點轉向國際刑事法院對前國家元首的追責意義"
    assert g({"response": "SWAP", "swap_in": 11, "new_angle": long_angle, "why": "w"})[0]["new_angle"] == long_angle
    assert len(g({"response": "REANGLE", "new_angle": "甲" * 200, "why": "w"})[0]["new_angle"]) == discussion.ANGLE_CHARS
    assert g({"response": "SWAP", "swap_in": 12, "why": "w"}) == (
        {"response": "SWAP", "new_angle": "", "swap_in": 12, "why": "w"}, None)
    assert g({"response": "SWAP", "swap_in": 99, "why": "w"})[0]["response"] == "KEEP"
    assert g({"response": "WITHDRAW", "why": "w"})[0]["response"] == "WITHDRAW"
    keep, problem = g({"response": "WITHDRAW", "why": "w"}, count=1)
    assert keep["response"] == "KEEP" and "少於" in problem


def test_guard_rulings_defaults_to_overrule():
    got = discussion.guard_rulings([{"story_id": 1, "verdict": "ACCEPT", "why": "好"},
                                    {"story_id": 1, "verdict": "OVERRULE", "why": "重複"},
                                    {"story_id": 3, "verdict": "ACCEPT", "why": "不在名單"}], [1, 2])
    assert got == {1: ("ACCEPT", "好"), 2: ("OVERRULE", "")}
    assert discussion.guard_rulings("x", [1]) == {1: ("OVERRULE", "")}


def test_guard_desk_review_rules():
    assert discussion.guard_desk_review({"action": "OK", "story_id": None}, {1}) is None
    assert discussion.guard_desk_review({"action": "REQUEST_REVISION", "story_id": 9, "detail": "x"}, {1}) is None
    assert discussion.guard_desk_review({"action": "REQUEST_REVISION", "story_id": 1, "detail": " "}, {1}) is None
    assert discussion.guard_desk_review(
        {"action": "REQUEST_REVISION", "story_id": 1, "problem": "ODD", "detail": "導言太長"}, {1},
    ) == (1, "CLARITY", "導言太長")


# ── D1 編輯會議 ───────────────────────────────────────────────────────────────────


def _ask_world(data):
    pitch = next(p for p in data["pitches"] if p["section"] == "world")
    return json.dumps({"questions": [{"story_id": pitch["story_id"], "issue": "WEAK", "question": "這篇夠強嗎？",
                                      "suggest_story_id": data["bench"]["world"][0]["story_id"]}]})


def _swap(data):
    return json.dumps({"response": "SWAP", "new_angle": "", "swap_in": data["bench"][0]["story_id"],
                       "why": "候選那篇更新"})


def test_meeting_swap_accepted_changes_section(session, discuss_on):
    result, plan, seen, _ = _run(session, {
        "question": _ask_world, "answer": _swap,
        "ruling": lambda d: json.dumps({"rulings": [{"story_id": d["exchanges"][0]["story_id"],
                                                     "verdict": "ACCEPT", "why": "同意"}]}),
    })
    [question_req] = seen["question"]
    assert question_req["max_questions"] == 3 and len(question_req["pitches"]) == 12
    assert question_req["pitches"][0]["summary"] == "國會選舉結果"
    assert [len(question_req["bench"][s]) for s in SECTIONS] == [2, 2, 2]
    [q] = _messages(session, "QUESTION")
    [a] = _messages(session, "ANSWER")
    assert q.correlation_id.startswith("MT-") and a.correlation_id == q.correlation_id
    assert a.payload["response"] == "SWAP"
    old, new = q.story_id, a.payload["swap_in"]
    world = _section_ids(plan, "world")
    assert new in world and old not in world and len(world) == 4
    [meeting] = _decisions(session, "MEETING")
    assert meeting.payload["by"] == "eic" and meeting.payload["changes"] == [f"{old} 換成 {new}"]
    swap_pitch = [m for m in _messages(session, "PITCH") if (m.payload or {}).get("meeting")]
    assert [m.story_id for m in swap_pitch] == [new] and swap_pitch[0].payload["replaces"] == old
    # 沒給 new_angle：換入稿的角度用它的標題，不沿用被換下那篇的「國會」
    assert swap_pitch[0].payload["angle"].startswith("武契奇事件1-")
    assert meeting.status == "handled"
    assert latest_version(session, new) is not None and latest_version(session, old) is None
    assert any("編輯會議" in line for line in result.discussion_log)


def test_meeting_swap_uses_answer_angle(session, discuss_on):
    def swap(data):
        return json.dumps({"response": "SWAP", "new_angle": "選後政局", "swap_in": data["bench"][0]["story_id"],
                           "why": "更新"})

    _run(session, {"question": _ask_world, "answer": swap,
                   "ruling": lambda d: json.dumps({"rulings": [{"story_id": d["exchanges"][0]["story_id"],
                                                                "verdict": "ACCEPT", "why": "同意"}]})})
    [swap_pitch] = [m for m in _messages(session, "PITCH") if (m.payload or {}).get("meeting")]
    assert swap_pitch.payload["angle"] == "選後政局"


def test_meeting_overrule_keeps_pitch(session, discuss_on):
    _, plan, _, _ = _run(session, {
        "question": _ask_world, "answer": _swap,
        "ruling": lambda d: json.dumps({"rulings": [{"story_id": d["exchanges"][0]["story_id"],
                                                     "verdict": "OVERRULE", "why": "原稿較重要"}]}),
    })
    [q] = _messages(session, "QUESTION")
    assert q.story_id in _section_ids(plan, "world")
    [meeting] = _decisions(session, "MEETING")
    assert meeting.payload["changes"] == [] and meeting.payload["rulings"][0]["verdict"] == "OVERRULE"


def test_meeting_keep_answer_needs_no_ruling(session, discuss_on):
    _, _, seen, _ = _run(session, {
        "question": _ask_world,
        "answer": lambda d: json.dumps({"response": "KEEP", "new_angle": "", "swap_in": None, "why": "夠強"}),
    })
    assert seen["ruling"] == []
    [meeting] = _decisions(session, "MEETING")
    assert meeting.payload["rulings"][0]["verdict"] == "KEEP" and meeting.llm_call_id is None


def test_meeting_bad_question_reply_changes_nothing(session, discuss_on):
    result, plan, seen, _ = _run(session)  # 每個新回合都回「不是 JSON」
    assert len(seen["question"]) == 1 and seen["answer"] == []
    assert not _messages(session, "QUESTION") and not _decisions(session, "MEETING")
    assert "編輯會議：總編沒有可用的回應，維持原提案" in result.discussion_log
    assert all(len(_section_ids(plan, s)) == 4 for s in SECTIONS)


def test_meeting_no_questions_posts_pass(session, discuss_on):
    _run(session, {"question": lambda d: json.dumps({"questions": []})})
    [meeting] = _decisions(session, "MEETING")
    assert meeting.payload["questions"] == 0 and meeting.payload["why"] == "提案全數通過"


def test_meeting_skipped_when_quota_is_short(session, discuss_on):
    guard = SimpleNamespace(daily_limit=30, used=lambda model: 0)
    result, _, seen, _ = _run(session, {"question": _ask_world}, guard=guard)
    assert seen["question"] == []
    assert any(line.startswith("編輯會議：額度剩 30 格") for line in result.discussion_log)


def test_meeting_skipped_when_messages_are_short(session, discuss_on, monkeypatch):
    monkeypatch.setenv("MAS_MAX_MESSAGES", "20")
    get_settings.cache_clear()
    result, _, seen, _ = _run(session, {"question": _ask_world})
    assert seen["question"] == [] and any("訊息只剩" in line for line in result.discussion_log)


# ── D2 分版主編審稿 ───────────────────────────────────────────────────────────────


def _desk_first(data):
    return json.dumps({"action": "REQUEST_REVISION", "story_id": data["stories"][0]["story_id"],
                       "problem": "LEDE", "detail": "導言沒抓到重點"})


def _revise(content):
    return json.dumps({"action": "REVISE", "headline": "武契奇承認國會選舉結果", "deck": "新導言",
                       "body": "國會選舉結果。[S1]", "why_it_matters": "", "reason": ""})


def test_desk_review_revision_rechecked(session, discuss_on):
    result, _, seen, _ = _run(session, {"desk": _desk_first, "desk_fix": _revise})
    assert len(seen["desk"]) == 3
    assert set(seen["desk"][0]["stories"][0]) == {"story_id", "angle", "headline", "deck", "body",
                                                  "why_it_matters", "source_title"}
    reqs = [m for m in _messages(session, "REQUEST_REVISION") if m.sender_role == "section_editor"]
    assert len(reqs) == 3 and all(r.correlation_id.startswith("DE-") for r in reqs)
    assert "導言沒抓到重點" in seen["desk_fix"][0]
    done = [m for m in _messages(session, "REVISION_DONE") if m.recipient_role == "section_editor"]
    assert len(done) == 3
    for req in reqs:
        version = latest_version(session, req.story_id)
        assert version.version == 2 and version.status == "checked" and version.headline == "武契奇承認國會選舉結果"
    assert sum("審稿" in line and "重驗後 checked" in line for line in result.discussion_log) == 3


def test_desk_review_ok_sends_nothing(session, discuss_on):
    result, _, _, _ = _run(session, {"desk": lambda d: json.dumps(
        {"action": "OK", "story_id": None, "problem": "LEDE", "detail": ""})})
    assert not [m for m in _messages(session, "REQUEST_REVISION") if m.sender_role == "section_editor"]
    assert sum(line.endswith("審稿：不退稿") for line in result.discussion_log) == 3


def _rebut(content):
    return json.dumps({"action": "REBUT", "headline": "", "deck": "", "body": "", "why_it_matters": "",
                       "reason": "導言已經寫到重點"})


def test_desk_rebut_reporter_wins_arbitration(session, discuss_on):
    _, _, seen, _ = _run(session, {
        "desk": _desk_first, "desk_fix": _rebut,
        "arbitrate": lambda d: json.dumps({"side": "REPORTER", "why": "原導言已足夠"}),
    })
    assert len(seen["arbitrate"]) == 3 and seen["arbitrate"][0]["rebut"] == "導言已經寫到重點"
    rulings = _decisions(session, "ARBITRATE")
    assert len(rulings) == 3 and all(r.payload["side"] == "REPORTER" and r.payload["dispute"] == "editor"
                                     and r.recipient_role == "section_editor" for r in rulings)
    assert all(latest_version(session, r.story_id).version == 1 for r in rulings)
    assert all(r.status == "handled" for r in rulings)


def test_desk_rebut_editor_wins_then_reporter_revises(session, discuss_on):
    calls = {"n": 0}

    def fix(content):
        calls["n"] += 1
        return _revise(content) if "總編仲裁" in content else _rebut(content)

    _run(session, {"desk": _desk_first, "desk_fix": fix,
                   "arbitrate": lambda d: json.dumps({"side": "EDITOR", "why": "導言確實太弱"})})
    rulings = _decisions(session, "ARBITRATE")
    assert len(rulings) == 3 and calls["n"] == 6
    assert all(latest_version(session, r.story_id).version == 2 for r in rulings)


# ── D3 總編仲裁（T2 查核） ─────────────────────────────────────────────────────────


def _t2(session, side, *, checker_after_rebut="CHALLENGE", body="收盤漲 14%，開盤曾漲 17%。[S1]", third="REVISE"):
    story = _story(session, 9)
    state = {"reporter": 0, "checker": 0}

    def handler(kw):
        if "仲裁" in kw["system"]:
            return json.dumps({"side": side, "why": "看證據"})
        if "查核員" in kw["system"]:
            state["checker"] += 1
            return _checker() if state["checker"] == 1 else _checker(checker_after_rebut)
        state["reporter"] += 1
        if state["reporter"] == 1:
            return _draft(body)
        if state["reporter"] == 2:
            return _draft(body, action="REBUT", reason="14 是收盤、17 是開盤")
        return _draft("收盤漲 14%，開盤曾漲 17%，兩者不是同一時點。[S1]", action=third, reason="還是不同意")

    version = review_one(session, edition_date=DAY, story=story, evidence=[_ev("股市", "收盤 14% 開盤 17%", item_id=3)],
                         client=Scripted(handler), now=NOW)
    return version, state


def test_t2_arbitration_reporter_wins(session, discuss_on):
    version, state = _t2(session, "REPORTER")
    [ruling] = _decisions(session, "ARBITRATE")
    assert ruling.payload == {"action": "ARBITRATE", "dispute": "checker", "side": "REPORTER", "by": "eic",
                              "why": "看證據"}
    assert version.version == 1 and version.status == "checked" and state["reporter"] == 2
    assert _messages(session, "RELEASE")[-1].payload["detail"] == "總編仲裁採記者說法，放行"


def test_t2_arbitration_checker_wins_reporter_must_revise(session, discuss_on):
    version, state = _t2(session, "CHECKER")
    [ruling] = _decisions(session, "ARBITRATE")
    assert ruling.payload["side"] == "CHECKER" and version.version == 2 and state["reporter"] == 3


def test_t2_arbitration_checker_wins_reporter_rebuts_again_holds(session, discuss_on):
    version, _ = _t2(session, "CHECKER", third="REBUT")
    hold = _messages(session, "HOLD")[-1]
    assert hold.payload["detail"].startswith("總編仲裁要求改稿") and version.status == "hold"


def test_t2_arbitration_cannot_overrule_program_numbers(session, discuss_on):
    version, _ = _t2(session, "REPORTER", body="收盤漲 14%，開盤曾漲 17%，成交 999 億。[S1]")
    [ruling] = _decisions(session, "ARBITRATE")
    assert ruling.payload["side"] == "CHECKER" and "999" in ruling.payload["program_reason"]
    assert version.version >= 2


def test_t2_checker_concedes_after_rebut_releases(session, discuss_on):
    version, _ = _t2(session, "REPORTER", checker_after_rebut="OK")
    assert not _decisions(session, "ARBITRATE")
    assert _messages(session, "RELEASE")[-1].payload["detail"] == "查核員接受記者反駁，程式重驗通過，放行"
    assert version.status == "checked"


def test_t2_rebut_without_switch_has_no_arbitration(session):
    version, _ = _t2(session, "REPORTER")
    assert not _decisions(session, "ARBITRATE") and version.version == 2


def test_arbitration_cap_per_edition(session, discuss_on):
    story = _story(session, 9)
    for _ in range(discussion.ARBITRATE_MAX):
        post_message(session, run_variant="mas", edition_date=DAY, sender="eic", recipient="fact_checker",
                     type="DECISION", now=NOW, payload={"action": "ARBITRATE"})
    log: list[str] = []
    side = discussion.arbitrate(session, edition_date=DAY, story=story, version=None, evidence=[], kind="checker",
                                dispute={}, rebut="", client=Scripted(lambda kw: "x"), clock=None, corr="c", log=log)
    assert side is None and "已仲裁 3 次" in log[0]


# ── 回放頁與 trace ────────────────────────────────────────────────────────────────


def test_replay_shows_meeting_desk_review_and_arbitration(session, discuss_on):
    from reddit_tracker.daily.mas.orchestrator import format_trace
    from reddit_tracker.daily.replay import build_replay

    _run(session, {
        "question": _ask_world, "answer": _swap,
        "ruling": lambda d: json.dumps({"rulings": [{"story_id": d["exchanges"][0]["story_id"],
                                                     "verdict": "ACCEPT", "why": "同意換稿"}]}),
        "desk": _desk_first, "desk_fix": _rebut,
        "arbitrate": lambda d: json.dumps({"side": "REPORTER", "why": "原導言已足夠"}),
    })
    data = build_replay(session, DAY)
    beats = {b.get("type"): [x for x in data["beats"] if x.get("type") == b.get("type")] for b in data["beats"]}
    [question] = beats["QUESTION"]
    assert question["type_label"] == "提問" and question["phase"] == "pitch" and "這篇夠強嗎" in question["say"]
    [answer] = beats["ANSWER"]
    assert answer["say"].startswith("換稿，換成《") and answer["phase"] == "pitch"
    # ANSWER 的 payload 沒有 section：版別要從提問的稿件找回來，不能預設成台灣版
    assert question["to"] == "section_world" and answer["actor"] == "section_world"
    assert answer["title"].startswith("國際版主編 → 總編輯")
    meeting = [b for b in beats["DECISION"] if b["detail"].get("action") == "MEETING"]
    assert len(meeting) == 1 and meeting[0]["phase"] == "pitch" and meeting[0]["say"].startswith("編輯會議裁定（提問 1 題，採納 1 項）：《")
    assert meeting[0]["say"].endswith("：同意（同意換稿）")
    arbitrations = [b for b in beats["DECISION"] if b["detail"].get("action") == "ARBITRATE"]
    assert len(arbitrations) == 3 and arbitrations[0]["phase"] == "write"
    assert arbitrations[0]["say"].startswith("總編仲裁：採記者說法")
    desk = [b for b in beats["REQUEST_REVISION"] if b["actor"].startswith("section_")]
    assert len(desk) == 3 and all(b["phase"] == "write" for b in desk)
    assert {b["actor"] for b in desk} == {"section_taiwan", "section_world", "section_tech"}
    for request in desk:  # 記者反駁、總編仲裁都要指回退稿的那一版
        rebut = next(b for b in beats["REBUT"] if b["story_id"] == request["story_id"])
        ruling = next(b for b in arbitrations if b["story_id"] == request["story_id"])
        assert rebut["to"] == request["actor"] and ruling["to"] == request["actor"]
    world = next(b for b in data["beats"] if b.get("type") == "PITCH" and "國際" in b["title"])
    assert [p for p in world["detail"]["pitches"] if p.get("meeting")]
    counts = data["card"]["counts"]
    assert counts["questions"] == 1 and counts["answers"] == 1 and counts["meetings"] == 1
    assert counts["arbitrations"] == 3
    trace = format_trace(session, DAY, "mas")
    assert "eic → section_editor QUESTION" in trace and "section_editor → eic ANSWER" in trace
