"""比較數字核對 V1／V2（`NUMBER_CHECK_V2`）在歷史 MAS 稿件上的點名差異。

唯讀開一份 DB（建議用 `rt-backup` 的每日備份），不呼叫模型。證據文字照 `checks._evidence_text`
重建：標題＋摘要前 `EVIDENCE_SUMMARY_CHARS` 字（production 沒開全文）。同時印出重建後
能重現多少則線上實際記錄的數字異議，用來確認重建正確。

用法：
    REDDIT_TRACKER_NO_DOTENV=1 uv run python scripts/compare_number_check.py <db 路徑>
"""

from __future__ import annotations

import json
import re
import sqlite3
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from reddit_tracker.daily import writer  # noqa: E402
from reddit_tracker.daily.evidence import EVIDENCE_SUMMARY_CHARS, _to_traditional  # noqa: E402


def unsupported(text: str, evidence: str, extract) -> list[str]:
    """和 `writer.unsupported_numbers` 相同，只是指定用 V1 或 V2 抽數字。"""
    known = [value for _, value, _ in extract(evidence)]
    missing = [
        raw for raw, value, unit in extract(text)
        if writer._must_check(raw, unit) and not any(writer._close(value, item) for item in known)
    ]
    return list(dict.fromkeys(missing))


def context(body: str, raw: str) -> str:
    flat = body.replace(",", "")
    match = re.search(re.escape(raw), flat)
    return flat[max(0, match.start() - 12):match.end() + 6] if match else "?"


def main(db_path: str) -> None:
    db = sqlite3.connect(f"file:{db_path}?mode=ro", uri=True)
    cache: dict[int, str] = {}

    def evidence_text(ids: list[int]) -> str:
        for item_id in ids:
            if item_id not in cache:
                row = db.execute("select title, summary, lang from source_items where id=?", (item_id,)).fetchone()
                cache[item_id] = "" if row is None else (
                    f"{_to_traditional(row[0], row[2])} "
                    f"{_to_traditional(row[1] or '', row[2])[:EVIDENCE_SUMMARY_CHARS]}"
                )
        return " ".join(cache[item_id] for item_id in ids)

    recorded: dict[int, set[str]] = {}
    for story_id, detail in db.execute(
        "select story_id, json_extract(payload,'$.detail') from agent_messages "
        "where type='CHALLENGE' and json_extract(payload,'$.detail') like '%找不到的數字%'"
    ):
        numbers = detail.split("找不到的數字：")[1].split(",")
        recorded.setdefault(story_id, set()).update(x.strip() for x in numbers if x.strip())

    rows = db.execute(
        "select sv.story_id, sv.version, s.edition_date, sv.body, sv.source_ids "
        "from story_versions sv join stories s on s.id = sv.story_id "
        "where sv.run_variant = 'mas' order by s.edition_date, sv.story_id, sv.version"
    ).fetchall()
    total = flagged_v1 = flagged_v2 = reproduced = recorded_v1 = cleared = 0
    gone, new = [], []
    for story_id, version, edition_date, body, source_ids in rows:
        evidence = evidence_text(json.loads(source_ids or "[]"))
        v1 = unsupported(body, evidence, writer._absolute_numbers_v1)
        v2 = unsupported(body, evidence, writer._absolute_numbers_v2)
        total += 1
        flagged_v1 += bool(v1)
        flagged_v2 += bool(v2)
        if version == 1 and story_id in recorded:
            recorded_v1 += 1
            reproduced += set(v1) >= recorded[story_id]
        if set(v1) - set(v2):
            cleared += not v2
            gone.append((edition_date, story_id, version, sorted(set(v1) - set(v2)), body))
        if set(v2) - set(v1):
            new.append((edition_date, story_id, version, sorted(set(v2) - set(v1)), body))

    print(f"versions={total} flagged V1={flagged_v1} V2={flagged_v2}; "
          f"recorded v1 challenges reproduced {reproduced}/{recorded_v1}; "
          f"V2 少點名 {len(gone)} 版，其中完全不再被點名 {cleared} 版")
    for title, changes in (("V2 少點名（至少一個數字 V2 不再點名；整版不一定不再被點名）", gone), ("V2 新增點名", new)):
        print(f"\n== {title}（{len(changes)} 版）")
        for edition_date, story_id, version, numbers, body in changes:
            shown = " / ".join(f"{x}:「{context(body, x)}」" for x in numbers)
            print(edition_date, story_id, f"v{version}", shown)


if __name__ == "__main__":
    main(sys.argv[1])
