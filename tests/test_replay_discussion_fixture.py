"""MAS_DISCUSSION 試跑期（2026-11-29）：2026-11-24 M 組在 Lab 複本開 MAS_DISCUSSION＋MAS_MORE_INTERACTION、
Gemini 3.8 Flash 跑出的真實 build_replay 輸出。只讀 fixture，不碰 DB。試跑紀錄見 docs/eval/mas_discussion_trial.md。"""
import json
from pathlib import Path

from reddit_tracker.daily.replay import build_card, build_lanes, build_threads

FIXTURE = Path(__file__).parent / "fixtures" / "replay" / "2026-11-24_mas_discussion.json"


def _load():
    data = json.loads(FIXTURE.read_text(encoding="utf-8"))
    threads = build_threads(data["beats"])
    return data, threads, build_card(data["beats"], build_lanes(data["beats"]), threads)


def test_meeting_questions_answers_and_ruling():
    data, _, card = _load()
    counts = card["counts"]
    assert (counts["questions"], counts["answers"], counts["meetings"], counts["arbitrations"]) == (3, 3, 1, 1)
    questions = [b for b in data["beats"] if b.get("type") == "QUESTION"]
    assert len(questions) == 3 and all(b["phase"] == "pitch" and b["actor"] == "eic" for b in questions)
    [meeting] = [b for b in data["beats"] if (b.get("detail") or {}).get("action") == "MEETING"]
    assert meeting["say"].startswith("編輯會議裁定（提問 3 題，採納 3 項）")
    swapped = [p for b in data["beats"] if b.get("type") == "PITCH" for p in b["detail"]["pitches"] if p.get("meeting")]
    assert sorted(p["story_id"] for p in swapped) == [108600, 108601, 108611]


def test_desk_review_rebut_goes_to_arbitration():
    """台灣版主編退 108588（誤判「前執行長」），記者引證據反駁，總編仲裁採記者說法。"""
    data, threads, card = _load()
    assert card["matrix"]["section_taiwan"].get("reporter") == 1
    labels = [s["label"] for s in threads["108588"]["steps"]]
    after = labels[labels.index("要求修稿"):]
    assert after[:4] == ["要求修稿", "記者修稿", "反駁", "總編輯"] and after[4] == "總編決定"
    assert threads["108588"]["outcome"] == "RELEASE"
    [ruling] = [b for b in data["beats"] if (b.get("detail") or {}).get("action") == "ARBITRATE"]
    assert ruling["say"].startswith("總編仲裁：採記者說法") and ruling["phase"] == "write"
