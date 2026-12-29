"""引用編號：合併寫法轉連結、退稿時的證據包對齊來源清單、放行前檢查（2026-12-28 指導老師複審）。"""

from __future__ import annotations

import json
from types import SimpleNamespace

import pytest

from reddit_tracker.config import get_settings
from reddit_tracker.daily.citations import out_of_range
from reddit_tracker.daily.mas import desk_v3, discussion
from reddit_tracker.daily.mas.checks import Pitch, version_evidence
from reddit_tracker.daily.mas.orchestrator import MasResult, review_one
from reddit_tracker.daily.mas.prompts import DESK_REVIEW_SCHEMA, DRAFT_SCHEMA, EIC_REVIEW_SCHEMA
from reddit_tracker.daily.mas.protocol import Clock
from reddit_tracker.daily.render import _cite
from reddit_tracker.daily.store import add_page_plan, latest_version, write_story_version
from tests.test_mas_steps import DAY, NOW, Scripted, _checker, _draft, _ev, _story


def _link(n):
    return f'<a href="#a-{n}">[{n}]</a>'


@pytest.mark.parametrize("text, expected", [
    ("甲[S1]", "甲" + _link(1)),
    ("甲[1]", "甲" + _link(1)),
    ("甲[S1][S2]", "甲" + _link(1) + _link(2)),
    ("甲[S1, S2]", "甲" + _link(1) + _link(2)),
    ("甲[S1、S3]", "甲" + _link(1) + _link(3)),
    ("甲[S1，S2, S3]", "甲" + _link(1) + _link(2) + _link(3)),
    ("甲[S1, S4]", "甲" + _link(1) + "[S4]"),  # 對不到的編號留著，不假裝有連結
])
def test_cite_links_every_source(text, expected):
    assert _cite(text, "a", 3) == expected


@pytest.mark.parametrize("text", ["甲[S4]", "甲[S4, S5]", "區間[0, 1]", "登上 PS5 平台"])
def test_cite_leaves_non_citations_alone(text):
    assert _cite(text, "a", 3, fill=False) == text


def test_grouped_citation_no_longer_appends_all_sources():
    # 修正前整段沒有可轉換的引用，程式會在段尾補上全部來源
    assert _cite("甲[S1, S2]", "a", 3).count("<a href=") == 2


def _version(body, why="", source_ids=(1, 2)):
    return SimpleNamespace(body=body, why_it_matters=why, source_ids=list(source_ids))


def test_out_of_range_reads_body_and_why():
    assert out_of_range(_version("甲[S1, S3]。乙[S2]", "丙[S4]"), 2) == [3, 4]
    assert out_of_range(_version("甲[S1][S2]，PS5 上市，[2026] 年"), 2) == []


def test_version_evidence_follows_source_list():
    full = [_ev(f"武契奇{i}", "國會選舉", item_id=i) for i in (11, 12, 13)]
    assert [e.item_id for e in version_evidence(_version("", source_ids=[11, 13]), full)] == [11, 13]
    assert version_evidence(_version("", source_ids=[]), full) is full


# ── 退稿：查核時刪掉中間的 S2，記者改稿只能看到剩下的兩個來源 ───────────────────


@pytest.fixture
def pruned(session, monkeypatch):
    """v1 用三個來源，查核後 v2 刪掉第 2 個；當時的完整證據包仍在 evidence_of。"""
    monkeypatch.setenv("MAS_DISCUSSION", "true")
    get_settings.cache_clear()
    story = _story(session, 9)
    full = [_ev("武契奇承認敗選", "國會選舉", item_id=11), _ev("英超賽程", "足球", item_id=12),
            _ev("武契奇談國會選舉", "國會選舉", item_id=13)]
    common = {"story_id": story.id, "run_variant": "mas", "headline": "武契奇選舉", "deck": "", "why_it_matters": "",
              "now": NOW, "sender": "agent"}
    write_story_version(session, expected_latest=0, body="國會選舉[S1][S2][S3]", source_ids=[11, 12, 13],
                        status="draft", **common)
    write_story_version(session, expected_latest=1, body="國會選舉[S1][S2]", source_ids=[11, 13],
                        status="checked", **common)
    yield story, full
    get_settings.cache_clear()


def _return_story(session, by, story, full, reporter, result):
    prompts, checked = [], []

    def handler(kw):
        content = kw["messages"][0]["content"]
        if kw["json_schema"] is DESK_REVIEW_SCHEMA:
            return json.dumps({"action": "REQUEST_REVISION", "story_id": story.id, "problem": "LEDE", "detail": "重寫導言"})
        if kw["json_schema"] is EIC_REVIEW_SCHEMA:
            return json.dumps({"requests": [{"story_id": story.id, "detail": "重寫導言"}]})
        if kw["json_schema"] is DRAFT_SCHEMA:
            prompts.append(content)
            return _draft(reporter(len(prompts)), action="REVISE")
        checked.append(content)
        return _checker("OK", "")  # 查核員這次改判保留（稿件 129064 的情形）

    client, clock = Scripted(handler), Clock(NOW)
    common = {"edition_date": DAY, "client": client, "clock": clock, "hold_ids": set(),
              "evidence_of": {story.id: full}, "result": result}
    if by == "desk":
        discussion.desk_review(session, pitches=[Pitch(story.section, story.id, "國會")], **common)
    else:
        add_page_plan(session, edition_date=DAY, run_variant="mas", now=NOW,
                      slots={"front": {"lead": story.id, "second": [], "briefs": []}, "sections": {}})
        desk_v3._eic_revisions(session, **common)
    return prompts, checked


@pytest.mark.parametrize("by", ["desk", "eic"])
def test_returned_story_gets_pruned_evidence(session, pruned, by):
    story, full = pruned
    prompts, checked = _return_story(session, by, story, full, lambda n: "國會選舉[S1][S2]", MasResult())
    assert len(prompts) == 1 and "<<<S2>>>" in prompts[0] and "<<<S3>>>" not in prompts[0]
    assert "英超賽程" not in prompts[0]  # 已刪除的來源不再給記者
    assert prompts[0].index("<<<S2>>>") < prompts[0].index("武契奇談國會選舉")  # 刪掉中間的，後面的往前遞補
    assert checked == []  # 重驗用同一份證據包，被刪的來源不會再被點名
    version = latest_version(session, story.id)
    assert version.version == 3 and version.status == "checked" and version.source_ids == [11, 13]


@pytest.mark.parametrize("by", ["desk", "eic"])
def test_returned_story_with_bad_citation_is_challenged(session, pruned, by):
    story, full = pruned
    prompts, _ = _return_story(session, by, story, full,
                               lambda n: "國會選舉[S1][S3]" if n == 1 else "國會選舉[S1][S2]", MasResult())
    assert len(prompts) == 2 and "BAD_CITATION" in prompts[1] and "S3" in prompts[1]
    version = latest_version(session, story.id)
    assert version.version == 4 and version.status == "checked" and version.source_ids == [11, 13]


def test_first_draft_with_bad_citation_never_released(session):
    """改了一次還是超出範圍：停在 challenged，發行時只出標題。"""
    story = _story(session, 9)
    client = Scripted(lambda kw: _draft("國會選舉[S1, S2]"))
    version = review_one(session, edition_date=DAY, story=story, evidence=[_ev("武契奇", "國會選舉", item_id=11)],
                         client=client, now=NOW)
    assert version.version == 2 and version.status == "challenged"


def test_program_problems_reports_bad_citation():
    evidence = [_ev("武契奇", "國會選舉", item_id=1), _ev("武契奇", "國會選舉", item_id=2)]
    assert discussion.program_problems(_version("甲[S3]"), evidence) == ["正文引用了來源清單沒有的編號：S3"]
    assert discussion.program_problems(_version("甲[S1, S2]"), evidence) == []
