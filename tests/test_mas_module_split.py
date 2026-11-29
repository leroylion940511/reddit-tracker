"""P3-3：拆 orchestrator.py 之後（prompts.py、checks.py、desk_v3.py、front.py、review.py、trace.py），舊的 `orchestrator.X` 名稱仍指向同一個物件。"""

from reddit_tracker.daily.mas import orchestrator, prompts

# MAS_DISCUSSION（2026-11-29）的提示詞只給 discussion.py 用，不經 orchestrator 重新匯出
DISCUSSION_PREFIXES = ("MEETING_", "DESK_", "ARBITRATE_")
PROMPT_NAMES = [n for n in vars(prompts) if n.isupper() and not n.startswith(DISCUSSION_PREFIXES)]


def test_prompts_module_has_all_role_prompts():
    for name in ("REPORTER_SYSTEM", "CHECKER_SYSTEM", "EIC_SYSTEM", "COPY_SYSTEM", "PITCH_SYSTEM",
                 "OPEN_PITCH_SYSTEM", "APPEAL_SYSTEM", "PAGE_REVIEW_SYSTEM"):
        assert name in PROMPT_NAMES


def test_orchestrator_reexports_prompts_by_identity():
    assert len(PROMPT_NAMES) == 32
    for name in PROMPT_NAMES:
        assert getattr(orchestrator, name) is getattr(prompts, name), name


def test_prompts_module_has_no_runtime_dependencies():
    # 提示詞模組只放常數，不能反過來 import orchestrator（避免循環匯入）
    src = open(prompts.__file__, encoding="utf-8").read()
    assert "import" not in src.replace("from __future__ import annotations", "")


CHECK_NAMES = [
    "CHECKER_MIN_ZH_FRAGMENTS", "FRONT_CAPACITY", "INJECTION_MARKERS", "Pitch", "_Checker", "_Decision",
    "_Draft", "_decision_problems", "_evidence_text", "_has_marker", "_parse", "_percent_values", "_sid",
    "_usable_fulltext", "checker_says_same_event", "checker_source_verdicts", "evidence_has_injection",
    "guard_pitches", "irrelevant_sources",
]


def test_orchestrator_reexports_checks_by_identity():
    from reddit_tracker.daily.mas import checks

    for name in CHECK_NAMES:
        assert getattr(orchestrator, name) is getattr(checks, name), name


def test_checks_module_does_not_import_orchestrator_or_db():
    # 純判斷模組：不碰 DB、不呼叫模型，也不能反過來 import orchestrator（避免循環匯入）
    from reddit_tracker.daily.mas import checks

    imports = [line for line in open(checks.__file__, encoding="utf-8") if line.startswith(("import ", "from "))]
    for banned in ("orchestrator", "sqlalchemy", "llm", "models", "store"):
        assert not any(banned in line for line in imports), banned


DESK_V3_NAMES = [
    "_appeal_trim", "_eic_revisions", "_front_ids", "_open_section_pitches", "_page_review", "_section_counts",
    "_trim_edition", "appeal_section", "guard_appeal_ruling", "guard_eic_requests", "guard_open_pitches",
    "guard_page_proposal", "guard_trim", "program_trim",
]


def test_orchestrator_reexports_desk_v3_by_identity():
    from reddit_tracker.daily.mas import desk_v3

    for name in DESK_V3_NAMES:
        assert getattr(orchestrator, name) is getattr(desk_v3, name), name
        assert getattr(desk_v3, name).__module__ == desk_v3.__name__, name


def test_desk_v3_and_orchestrator_import_in_either_order():
    # 兩個模組互相引用（desk_v3 在檔尾 import orchestrator），新的直譯器裡先 import 哪一個都要能載入
    import subprocess
    import sys

    for first in ("desk_v3", "orchestrator"):
        code = (f"import reddit_tracker.daily.mas.{first}\n"
                "from reddit_tracker.daily.mas import desk_v3, orchestrator\n"
                "assert desk_v3.orch is orchestrator and orchestrator.guard_trim is desk_v3.guard_trim\n")
        done = subprocess.run([sys.executable, "-c", code], capture_output=True, text=True)
        assert done.returncode == 0, (first, done.stderr)


def test_desk_v3_trim_reads_patched_layout_module(monkeypatch):
    # _trim_edition 透過 layout.layout_limits 查設定：patch layout 模組就生效
    from reddit_tracker.daily.mas import desk_v3, layout

    def bad():
        raise ValueError("bad")

    monkeypatch.setattr(layout, "layout_limits", bad)
    pitches = [orchestrator.Pitch(section="world", story_id=1, angle="world", priority="section")]
    out = desk_v3._trim_edition(None, edition_date=None, pitches=pitches, stories={}, evidence_of={}, reasons={},
                                client=None, clock=None, result=None)
    assert out is pitches


FRONT_NAMES = [
    "LEAD_MAX_CHARS", "_conflicts", "_copy_confirm", "_copy_edit_front", "_current_front", "_maybe_shorten_lead",
    "_resolve_t1", "_resolve_t3", "_section_pitches", "_story_card", "merge_t1_decision",
]


def test_orchestrator_reexports_front_by_identity():
    from reddit_tracker.daily.mas import front

    for name in FRONT_NAMES:
        assert getattr(orchestrator, name) is getattr(front, name), name
        if callable(getattr(front, name)):
            assert getattr(front, name).__module__ == front.__name__, name
    assert front.LEAD_MAX_CHARS == 300


def test_front_desk_v3_and_orchestrator_import_in_any_order():
    import subprocess
    import sys

    for first in ("front", "desk_v3", "orchestrator"):
        code = (f"import reddit_tracker.daily.mas.{first}\n"
                "from reddit_tracker.daily.mas import desk_v3, front, orchestrator\n"
                "assert front.orch is orchestrator and desk_v3.orch is orchestrator\n"
                "assert orchestrator._resolve_t1 is front._resolve_t1\n")
        done = subprocess.run([sys.executable, "-c", code], capture_output=True, text=True)
        assert done.returncode == 0, (first, done.stderr)


def test_front_section_pitches_reads_patched_layout_and_orchestrator(monkeypatch):
    # _section_pitches 透過 layout.layout_limits 查設定、透過 orch._ask 呼叫模型：patch 這兩處都要生效
    from reddit_tracker.daily.mas import front, layout

    def bad():
        raise ValueError("bad")

    asked = []
    monkeypatch.setattr(layout, "layout_limits", bad)
    monkeypatch.setattr(orchestrator, "_ask", lambda *a, **k: asked.append(k["role"]) or "{}")
    log: list[str] = []
    out = front._section_pitches(None, None, [], {}, None, layout_log=log)
    assert out == []
    assert log and "設定不合法" in log[0]
    assert asked == ["section_editor"] * len(orchestrator.SECTIONS)


REVIEW_NAMES = [
    "_check_and_maybe_revise", "_checker_llm", "_checker_relevance_prompt", "_cleared_payload",
    "_draft_from_template", "_revise", "cleared_item_ids", "reporter_draft", "review_one",
]


def test_orchestrator_reexports_review_and_trace_by_identity():
    from reddit_tracker.daily.mas import review, trace

    for name in REVIEW_NAMES:
        assert getattr(orchestrator, name) is getattr(review, name), name
        assert getattr(review, name).__module__ == review.__name__, name
    assert orchestrator.format_trace is trace.format_trace
    assert trace.format_trace.__module__ == trace.__name__


def test_review_and_orchestrator_import_in_any_order():
    import subprocess
    import sys

    for first in ("review", "trace", "front", "desk_v3", "orchestrator"):
        code = (f"import reddit_tracker.daily.mas.{first}\n"
                "from reddit_tracker.daily.mas import desk_v3, front, orchestrator, review\n"
                "assert review.orch is orchestrator and front.orch is orchestrator and desk_v3.orch is orchestrator\n"
                "assert orchestrator.review_one is review.review_one\n")
        done = subprocess.run([sys.executable, "-c", code], capture_output=True, text=True)
        assert done.returncode == 0, (first, done.stderr)


def test_trace_module_does_not_import_orchestrator_or_llm():
    # 只讀訊息與版本的 CLI 輸出：不呼叫模型，也不 import orchestrator
    from reddit_tracker.daily.mas import trace

    imports = [line for line in open(trace.__file__, encoding="utf-8") if line.startswith(("import ", "from "))]
    for banned in ("orchestrator", "llm", "store"):
        assert not any(banned in line for line in imports), banned


def test_review_looks_up_patched_orchestrator_helpers(monkeypatch):
    # 記者 v1 走 orch._ask；沒有可用回應時改用模板稿（orch._quota_left 為 0 才降級）
    from reddit_tracker.daily.mas import review
    from reddit_tracker.daily.evidence import EvidenceItem

    asked = []
    monkeypatch.setattr(orchestrator, "_ask", lambda *a, **k: asked.append(k["role"]) or None)
    monkeypatch.setattr(orchestrator, "_quota_left", lambda client: 0)
    degraded: list[str] = []

    class _S:
        id, section, kind = 1, "world", "single_source"

    item = EvidenceItem(outlet="cna", source_id="cna", source_name="中央社", tier="T1", lang="zh-Hant",
                        title="武契奇宣布提前選舉", summary="塞爾維亞總統武契奇宣布提前舉行國會選舉。",
                        url="https://www.cna.com.tw/a", published_at="", item_id=7)
    out = review.reporter_draft(None, None, edition_date=None, story=_S(), evidence=[item], degraded=degraded)
    assert asked == ["reporter"]
    assert "reporter" in degraded
    assert out == review._draft_from_template([item], "single_source")
