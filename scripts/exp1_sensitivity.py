"""實驗一敏感度分析：換標註標準重算 test 的結果表（2026-12-21 指導老師審查要求）。

只讀凍結的 `docs/eval/cluster_pairs_v1.csv`，不改任何結果檔、不碰 DB、不呼叫 LLM。

    uv run python scripts/exp1_sensitivity.py

- 最終標籤（`final`）：grok 標 100 組、agy 複標 30 組；兩者不一致時一律採 agy（9 組都是 grok「是」、agy「不是」），
  沒有 agy 複標的 70 組直接用 grok。
- 只用 grok（`label_a`）：不採 agy，「不確定」併成「不是」（test 沒有「不確定」）。
"""

from __future__ import annotations

import csv
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from reddit_tracker.eval.exp1_results import mcnemar_exact  # noqa: E402

STANDARDS = (("最終標籤（不一致採 agy）", "final"), ("只用 grok", "label_a"))


def metrics(rows: list[dict], truth: str, method: str) -> dict:
    tp = fp = fn = tn = 0
    for row in rows:
        positive, merged = row[truth] == "是", row[f"{method}_merged"] == "True"
        tp += positive and merged
        fp += (not positive) and merged
        fn += positive and not merged
        tn += (not positive) and not merged
    precision, recall = tp / (tp + fp), tp / (tp + fn)
    return {"tp": tp, "fp": fp, "fn": fn, "tn": tn, "precision": precision, "recall": recall,
            "f1": 2 * precision * recall / (precision + recall), "fmr": fp / (fp + tn)}


def mcnemar(rows: list[dict], truth: str) -> tuple[int, int, float]:
    right = {m: [(r[f"{m}_merged"] == "True") == (r[truth] == "是") for r in rows] for m in ("a", "c")}
    a_only = sum(a and not c for a, c in zip(right["a"], right["c"]))
    c_only = sum(c and not a for a, c in zip(right["a"], right["c"]))
    return a_only, c_only, mcnemar_exact(a_only, c_only)


def main() -> int:
    with (ROOT / "docs" / "eval" / "cluster_pairs_v1.csv").open(encoding="utf-8-sig") as fh:
        rows = [row for row in csv.DictReader(fh) if row["split"] == "test"]
    print("| 標註標準 | 方法 | Precision | Recall | F1 | 錯誤合併率 | TP／FP／FN／TN | exact McNemar（只有 A 對／只有 C 對） |")
    print("| --- | --- | --- | --- | --- | --- | --- | --- |")
    for name, column in STANDARDS:
        a_only, c_only, p = mcnemar(rows, column)
        for method in ("a", "c"):
            m = metrics(rows, column, method)
            test = f"{a_only} 對 {c_only}，p = {p:.3f}" if method == "a" else ""
            print(f"| {name if method == 'a' else ''} | {method.upper()} | {m['precision']:.2f} | {m['recall']:.2f} | "
                  f"{m['f1']:.2f} | {m['fmr']:.2f}（{m['fp']}/{m['fp'] + m['tn']}） | "
                  f"{m['tp']}／{m['fp']}／{m['fn']}／{m['tn']} | {test} |")
    changed = sorted(r["pair_id"] for r in rows if r["final"] != r["label_a"])
    print(f"\n兩個標準不同的 test 配對（{len(changed)} 組）：{'、'.join(changed)}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
