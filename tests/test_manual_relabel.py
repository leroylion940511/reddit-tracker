"""作者人工複標的抽樣與切稿（scripts/manual_relabel.py）。"""

import csv
import importlib.util
import json
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
spec = importlib.util.spec_from_file_location("manual_relabel", ROOT / "scripts" / "manual_relabel.py")
mr = importlib.util.module_from_spec(spec)
spec.loader.exec_module(mr)


def _pairs():
    with (ROOT / "docs" / "eval" / "cluster_pairs_v1.csv").open(encoding="utf-8-sig") as fh:
        return list(csv.DictReader(fh))


def test_samples_are_fixed_and_match_manifest():
    ids = mr.sample_exp1(_pairs())
    assert len(ids) == 20 and all(i.startswith("T") for i in ids) and ids == mr.sample_exp1(_pairs())
    labels = json.loads((ROOT / "docs" / "eval" / "exp3" / "B_labels.json").read_text(encoding="utf-8"))
    arts = mr.sample_exp3(labels)
    assert len(arts) == len(set(arts)) == 20 and {d for d, _ in arts} <= set(mr.EXP3_DATES)
    manifest = (ROOT / "docs" / "eval" / "manual_relabel_sample.md").read_text(encoding="utf-8")
    assert "、".join(ids) in manifest
    assert "、".join(f"{d[5:]}#{n}" for d, n in arts) in manifest


def test_split_blind_and_blind_rules():
    text = "# 盲計 2026-11-09｜共 2 篇\n\n#1\n版：台灣\n標題：甲\n\n#2\n版：國際\n標題：乙\n"
    assert mr.split_blind(text) == {1: "版：台灣\n標題：甲", 2: "版：國際\n標題：乙"}
    for rules in (mr.EXP1_RULES, mr.EXP3_RULES):
        assert "grok" not in rules.split("（")[0] and "agy" not in rules.split("（")[0]
