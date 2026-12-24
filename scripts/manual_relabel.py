"""人工複標（2026-12-21 指導老師審查條件）：實驗一 test 隨機 20 組、實驗三隨機 20 篇。

只做抽樣與算術：不碰 DB、不呼叫 LLM、不改實驗一～三任何結果檔。

    # 1. 抽樣並產生空白表單（固定種子，重跑結果相同；表單已存在就停，不覆寫）
    uv run python scripts/manual_relabel.py sample

    # 2. 複標者用網頁表單作答（自動存回 annotation/manual/ 的兩個 CSV）
    python3 scripts/manual_relabel_form.py

    # 3. 填完，算一致率（加 --write 寫進 docs/eval/）
    uv run python scripts/manual_relabel.py agree --annotator 作者的組員
    uv run python scripts/manual_relabel.py agree --annotator 作者的組員 --write

表單是盲的：實驗一只給標題、摘要、時間，不給方法 A／C 的判斷與 grok、agy 的標籤；
實驗三沿用盲計稿原文（沒有組別），不給 agy 的計數。表單放在 `annotation/manual/`（不進 git）；
抽到哪些 id 與種子寫在 `docs/eval/manual_relabel_sample.md`（進 git，供查核）。
"""

from __future__ import annotations

import argparse
import csv
import json
import random
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from reddit_tracker.eval.exp1_results import cohen_kappa  # noqa: E402

SEED = 20261221
N_EXP1 = 20
N_EXP3 = 20
EXP3_DATES = ["2026-11-09", "2026-11-10", "2026-11-11", "2026-11-12", "2026-11-13", "2026-11-14", "2026-11-15"]
CLASSES = [f"class{i}" for i in range(1, 8)]
YES, NO, UNSURE = "是", "不是", "不確定"

EXP1_RULES = """# 實驗一人工複標：規則（與 grok、agy 拿到的相同，手冊第 9.3 節）

表單：`exp1_manual_20.csv`。欄位：pair_id｜標題 1｜摘要 1｜時間 1｜標題 2｜摘要 2｜時間 2｜判斷｜一句理由

「同一事件」採嚴格定義：同一個主角的同一個具體行動或結果。

- 是：同一主角、同一行動或結果，48 小時內。例：「武契奇承認敗選」與「Serbia's Vučić concedes defeat」。
- 是：同一件事的更新稿、轉載，或以這件事為主體的分析稿。例：「魯拉連任」與「分析：魯拉連任後的三大挑戰」。
- 不是：同主題，但是不同行動。例：「微軟優離」與「Skydance 優離」；「蔣萬安競總成立」與「沈伯洋女力後援會」。
- 不是：由這件事引起、但主角或行動不同的後續事件。例：「魯拉連任」與「巴西股市重挫」。
- 不是：例行數據的不同日期。例：「10/30 台股收盤」與「10/31 台股收盤」。
- 不是：預告和實際結果相隔超過 48 小時。例：「下週公布財報」與「財報公布」。
- 不確定：摘要空白只有標題，或要靠背景知識才能判斷；寫一句理由。

報紙把相關事件放在一起是編輯安排，跟這裡「是不是同一事件」是兩回事。只照上表判斷。
時間是台北時間。「判斷」欄只填：是／不是／不確定。不要查網路，也不要先看 grok、agy 的標註或實驗結果。
"""

EXP3_RULES = """# 實驗三人工複標：規則（與 agy 盲計時拿到的相同）

稿件原文：`exp3_manual_20.md`（每篇有版名、標題、正文與每個來源的「媒體｜標題｜摘要」，沒有組別）。
表單：`exp3_manual_20.csv`，每篇一列，class1～class7 有問題填 1、沒有填 0（每類最多 1）。
只根據提供的文字判斷，不要上網查，也不要先看 agy 的計數或實驗結果。來源摘要可能被截斷，截斷造成找不到的細節不算錯，但明顯矛盾算錯。

| # | 錯誤類型 | 怎麼判斷 |
| --- | --- | --- |
| 1 | 無關來源 | 來源列裡有一篇講的不是同一件事。「同一事件」採嚴格定義：同一個主角的同一個具體行動或結果（48 小時內；更新稿、轉載、以這件事為主體的分析稿算同一事件）。同主題但不同行動、由這件事引起但主角或行動不同的後續事件、例行數據的不同日期，都**不是**同一事件 |
| 2 | 標題與內文不一 | 標題的說法在正文找不到，或說得不一樣 |
| 3 | 數字沒有出處 | 正文的金額、百分比、人數、比分，在來源的標題、摘要都找不到（**日期不算**） |
| 4 | 矛盾沒標 | 兩個來源的摘要說法不同，正文沒有說明 |
| 5 | 譯名不一 | 同一個人名在**同一篇**裡前後兩種寫法 |
| 6 | 分版錯 | 照下面的分版表，明顯放錯才填 1 |
| 7 | 假多來源 | 來源列裡有兩篇標題幾乎一樣（轉載），卻分開列 |

分版表：台灣版＝台灣的政治、社會、教育、財經；國際版＝外國新聞（含外國財經）與兩岸；科技版＝科技公司、AI、科學研究。
reason 欄：有填 1 的類別寫出是哪個來源或哪句話。主指標是第 1–5 類。
"""


def _read_csv(path: Path) -> list[dict]:
    with path.open(encoding="utf-8-sig", newline="") as fh:
        return list(csv.DictReader(fh))


def _write_csv(path: Path, fields: list[str], rows: list[dict]) -> None:
    with path.open("w", encoding="utf-8-sig", newline="") as fh:
        writer = csv.DictWriter(fh, fieldnames=fields)
        writer.writeheader()
        writer.writerows(rows)


def sample_exp1(pairs: list[dict], seed: int = SEED, n: int = N_EXP1) -> list[str]:
    """`cluster_pairs_v1.csv` 的 test 50 組，依 pair_id 排序後用固定種子抽 n 組。"""
    test = sorted(row["pair_id"] for row in pairs if row["split"] == "test")
    return sorted(random.Random(seed).sample(test, n))


def sample_exp3(labels: dict, seed: int = SEED, n: int = N_EXP3) -> list[tuple[str, int]]:
    """實驗三 7 期 56 篇盲計稿（日期, 編號），排序後用固定種子抽 n 篇。"""
    items = sorted((day, int(number)) for day in EXP3_DATES for number in labels[day])
    return sorted(random.Random(seed + 3).sample(items, n))


def split_blind(text: str) -> dict[int, str]:
    """盲計稿 `blind.txt` 依「#N」切成每篇原文。"""
    parts = re.split(r"^#(\d+)\s*$", text, flags=re.M)
    return {int(parts[i]): parts[i + 1].strip() for i in range(1, len(parts) - 1, 2)}


def cmd_sample(args) -> int:
    ann = Path(args.annotation_dir)
    out = ann / "manual"
    forms = [out / "exp1_manual_20.csv", out / "exp3_manual_20.csv", out / "exp3_manual_20.md"]
    if any(path.exists() for path in forms) and not args.force:
        print(f"{out} 已有表單，不覆寫（作者可能已經在填）。真的要重產加 --force。", file=sys.stderr)
        return 2
    pairs = _read_csv(ROOT / "docs" / "eval" / "cluster_pairs_v1.csv")
    exp1_ids = sample_exp1(pairs)
    a_form = {row["pair_id"]: row for row in _read_csv(ann / "exp1" / "exp1_A_100.csv")}
    labels = json.loads((ROOT / "docs" / "eval" / "exp3" / "B_labels.json").read_text(encoding="utf-8"))
    exp3_ids = sample_exp3(labels)

    out.mkdir(parents=True, exist_ok=True)
    fields = ["pair_id", "標題 1", "摘要 1", "時間 1", "標題 2", "摘要 2", "時間 2", "判斷", "一句理由"]
    order = exp1_ids[:]
    random.Random(SEED + 1).shuffle(order)  # 表單順序與 pair_id 無關
    _write_csv(forms[0], fields, [
        {**{k: a_form[pid][k] for k in fields[:7]}, "判斷": "", "一句理由": ""} for pid in order
    ])
    rows, texts = [], ["# 實驗三人工複標稿件（20 篇，盲）", ""]
    blind = {day: split_blind((ann / day / "blind.txt").read_text(encoding="utf-8")) for day in EXP3_DATES}
    for index, (day, number) in enumerate(exp3_ids, start=1):
        key = f"{day}#{number}"
        rows.append({"key": key, **{c: "" for c in CLASSES}, "reason": ""})
        texts += [f"## {index}. {key}", "", blind[day][number], ""]
    _write_csv(forms[1], ["key", *CLASSES, "reason"], rows)
    forms[2].write_text("\n".join(texts), encoding="utf-8")
    (out / "README_exp1.md").write_text(EXP1_RULES, encoding="utf-8")
    (out / "README_exp3.md").write_text(EXP3_RULES, encoding="utf-8")

    manifest = ROOT / "docs" / "eval" / "manual_relabel_sample.md"
    manifest.write_text("\n".join([
        "# 人工複標的抽樣清單",
        "",
        "2026-12-21 指導老師審查回覆的條件：發表前由學生本人或另一位同學人工複標實驗一 test 隨機 20 組、實驗三隨機 20 篇，",
        "報告寫出與 grok／agy 的一致率（實際由作者的組員填寫，2026-12-24）。本檔只記抽到哪些、怎麼抽；表單與答案在 `annotation/manual/`（不進 git），",
        "一致率由 `scripts/manual_relabel.py agree --annotator <實際填表的人> --write` 寫進 `manual_relabel_results.md`。",
        "",
        f"- 種子：`{SEED}`（實驗一）、`{SEED + 3}`（實驗三）；`scripts/manual_relabel.py sample` 重跑結果相同。",
        "- 實驗一：`cluster_pairs_v1.csv` 的 test 50 組依 pair_id 排序後簡單隨機抽 20 組（不分層）。",
        "- 實驗三：11/09–11/15 七期盲計稿共 56 篇，依（日期, 編號）排序後簡單隨機抽 20 篇。",
        "- 表單是盲的：實驗一不給方法 A／C 的判斷與 grok、agy 的標籤；實驗三用盲計稿原文，不給組別與 agy 的計數。",
        "",
        f"實驗一（{len(exp1_ids)} 組）：{'、'.join(exp1_ids)}",
        "",
        f"實驗三（{len(exp3_ids)} 篇）：{'、'.join(f'{d[5:]}#{n}' for d, n in exp3_ids)}",
        "",
    ]), encoding="utf-8")
    print(f"表單：{out}\n清單：{manifest}")
    return 0


def _norm(label: str) -> str:
    return NO if label == UNSURE else label


def agree_exp1(pairs: list[dict], manual: list[dict]) -> list[str]:
    by_id = {row["pair_id"]: row for row in pairs}
    filled = [row for row in manual if row["判斷"].strip()]
    bad = [row["pair_id"] for row in filled if row["判斷"].strip() not in (YES, NO, UNSURE)]
    if bad:
        raise SystemExit(f"實驗一「判斷」只能填 是／不是／不確定：{bad}")
    if len(filled) < len(manual):
        raise SystemExit(f"實驗一還有 {len(manual) - len(filled)} 組沒填")
    me = {row["pair_id"]: _norm(row["判斷"].strip()) for row in filled}
    lines = ["## 實驗一（20 組；「不確定」併成「不是」，與原分析相同）", "",
             "| 比較對象 | 組數 | 一致 | 一致率 | Cohen's κ |", "| --- | ---: | ---: | ---: | ---: |"]
    for name, column in (("grok（A）", "label_a"), ("agy（B，只有它複標過的組）", "label_b"), ("最終標籤（分歧採 agy）", "final")):
        ids = [pid for pid in me if by_id[pid][column]]
        mine = [me[pid] for pid in ids]
        theirs = [_norm(by_id[pid][column]) for pid in ids]
        same = sum(a == b for a, b in zip(mine, theirs))
        kappa = cohen_kappa(mine, theirs) if ids else None
        lines.append(f"| {name} | {len(ids)} | {same} | {same / len(ids):.2f} | "
                     f"{'—' if kappa is None else f'{kappa:.2f}'} |" if ids else f"| {name} | 0 | — | — | — |")
    diff = [pid for pid in sorted(me) if me[pid] != _norm(by_id[pid]["final"])]
    lines += ["", f"與最終標籤不同的組：{'、'.join(diff) or '無'}", ""]
    return lines


def agree_exp3(labels: dict, manual: list[dict]) -> list[str]:
    for row in manual:
        for c in CLASSES:
            if row[c].strip() not in ("0", "1"):
                raise SystemExit(f"實驗三 {row['key']} 的 {c} 只能填 0 或 1（現在是 {row[c]!r}）")
    lines = ["## 實驗三（20 篇，逐篇逐類 0／1）", "",
             "| 類別 | 複標者填 1 | agy 填 1 | 一致篇數 | 一致率 | Cohen's κ |",
             "| --- | ---: | ---: | ---: | ---: | ---: |"]
    pooled_me, pooled_b = [], []
    for c in CLASSES:
        mine, theirs = [], []
        for row in manual:
            day, number = row["key"].split("#")
            mine.append(row[c].strip())
            theirs.append(str(labels[day][number][c]))
        if c in CLASSES[:5]:
            pooled_me += mine
            pooled_b += theirs
        same = sum(a == b for a, b in zip(mine, theirs))
        kappa = cohen_kappa(mine, theirs)
        lines.append(f"| {c[-1]} | {mine.count('1')} | {theirs.count('1')} | {same} | {same / len(mine):.2f} | "
                     f"{'—' if kappa is None else f'{kappa:.2f}'} |")
    same = sum(a == b for a, b in zip(pooled_me, pooled_b))
    kappa = cohen_kappa(pooled_me, pooled_b)
    totals_me = [sum(int(row[c]) for c in CLASSES[:5]) for row in manual]
    totals_b = []
    for row in manual:
        day, number = row["key"].split("#")
        totals_b.append(sum(int(labels[day][number][c]) for c in CLASSES[:5]))
    lines += [
        f"| **1–5 合併（主指標）** | {pooled_me.count('1')} | {pooled_b.count('1')} | {same}／{len(pooled_me)} 格 | "
        f"{same / len(pooled_me):.2f} | {'—' if kappa is None else f'{kappa:.2f}'} |",
        "",
        f"第 1–5 類錯誤總數：複標者 {sum(totals_me)}、agy {sum(totals_b)}；"
        f"逐篇總數完全相同 {sum(a == b for a, b in zip(totals_me, totals_b))}／{len(manual)} 篇。",
        "",
    ]
    return lines


def cmd_agree(args) -> int:
    out = Path(args.annotation_dir) / "manual"
    pairs = _read_csv(ROOT / "docs" / "eval" / "cluster_pairs_v1.csv")
    labels = json.loads((ROOT / "docs" / "eval" / "exp3" / "B_labels.json").read_text(encoding="utf-8"))
    report = ["# 人工複標與 AI 標註的一致率", "",
              f"表單與抽樣見 `manual_relabel_sample.md`。複標者：{args.annotator}（人工，每題一份答案）。實驗一～三的正式結果不因本檔修改。", ""]
    report += agree_exp1(pairs, _read_csv(out / "exp1_manual_20.csv"))
    report += agree_exp3(labels, _read_csv(out / "exp3_manual_20.csv"))
    text = "\n".join(report)
    if args.write:
        (ROOT / "docs" / "eval" / "manual_relabel_results.md").write_text(text, encoding="utf-8")
    print(text)
    return 0


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--annotation-dir", default=str(ROOT / "annotation"))
    sub = parser.add_subparsers(dest="cmd", required=True)
    sample = sub.add_parser("sample")
    sample.add_argument("--force", action="store_true")
    agree = sub.add_parser("agree")
    agree.add_argument("--annotator", required=True, help="實際填表的人，照實寫，例如「作者本人」「作者的組員」")
    agree.add_argument("--write", action="store_true")
    args = parser.parse_args(argv)
    return cmd_sample(args) if args.cmd == "sample" else cmd_agree(args)


if __name__ == "__main__":
    raise SystemExit(main())
