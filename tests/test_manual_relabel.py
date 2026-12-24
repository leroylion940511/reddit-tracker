"""作者人工複標的抽樣與切稿（scripts/manual_relabel.py）。"""

import csv
import importlib.util
import json
import threading
import urllib.error
import urllib.request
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


form_spec = importlib.util.spec_from_file_location("manual_relabel_form", ROOT / "scripts" / "manual_relabel_form.py")
form = importlib.util.module_from_spec(form_spec)
form_spec.loader.exec_module(form)

ARTICLE = """# 稿件

## 1. 2026-11-09#8

版：台灣
標題：甲
正文：
第一段。[S1]

第二段。
來源：
- cna｜標題一｜摘要｜含分隔號
- ltn｜標題二｜

編號,第1類,第2類
1,,,
"""


def _forms(folder: Path) -> Path:
    mr._write_csv(folder / "exp1_manual_20.csv",
                  ["pair_id", "標題 1", "摘要 1", "時間 1", "標題 2", "摘要 2", "時間 2", "判斷", "一句理由"],
                  [{"pair_id": "T1", "標題 1": "甲", "摘要 1": "a", "時間 1": "2026-10-31 19:44",
                    "標題 2": "乙", "摘要 2": "", "時間 2": "2026-10-31 20:44", "判斷": "", "一句理由": ""}])
    mr._write_csv(folder / "exp3_manual_20.csv", ["key", *mr.CLASSES, "reason"],
                  [{"key": "2026-11-09#8", **{c: "" for c in mr.CLASSES}, "reason": ""}])
    (folder / "exp3_manual_20.md").write_text(ARTICLE, encoding="utf-8")
    return folder


def test_form_shows_article_without_ids_or_stray_table(tmp_path):
    data = form.load(_forms(tmp_path))
    article = data["exp3"][0]
    assert (article["section"], article["headline"], article["body"]) == ("台灣", "甲", ["第一段。[S1]", "第二段。"])
    assert [(s["outlet"], s["title"], s["summary"]) for s in article["sources"]] == [
        ("cna", "標題一", "摘要｜含分隔號"), ("ltn", "標題二", "")]
    assert "T1" not in json.dumps(data) and "2026-11-09#8" not in json.dumps(data)


def test_form_saves_only_answers_and_rejects_bad_values(tmp_path):
    folder = _forms(tmp_path)
    form.save(folder, "exp1", 0, {"判斷": "是", "一句理由": "同一\n件事"})
    _, rows = form.read_rows(folder / "exp1_manual_20.csv")
    assert (rows[0]["pair_id"], rows[0]["標題 1"], rows[0]["判斷"], rows[0]["一句理由"]) == ("T1", "甲", "是", "同一 件事")
    zeros = {c: "0" for c in mr.CLASSES}
    for bad in (("exp1", 0, {"判斷": "可能", "一句理由": ""}), ("exp3", 0, {**zeros, "class1": "2", "reason": ""}),
                ("exp3", 5, {**zeros, "reason": ""}), ("exp1", 0, {"判斷": "是", "一句理由": "", "pair_id": "X"})):
        try:
            form.save(folder, *bad)
        except ValueError:
            continue
        raise AssertionError(bad)


def test_form_page_uses_the_same_rules_as_the_ai_annotators():
    page = form.PAGE.read_text(encoding="utf-8")
    for line in mr.EXP1_RULES.splitlines():
        if line.startswith("- "):
            assert line.split("：", 1)[1] in page
    for line in mr.EXP3_RULES.splitlines():
        if line.startswith("| ") and line[2].isdigit():
            name, rule = [cell.strip().replace("**", "").replace("下面的", "") for cell in line.split("|")[2:4]]
            assert name in page and rule.split("。")[0].split("，明顯")[0].split("（")[0] in page
    table = next(line for line in mr.EXP3_RULES.splitlines() if line.startswith("分版表："))
    assert table.removeprefix("分版表：").rstrip("。") in page


def _ask(server, path="/api/data", body=None, **headers):
    request = urllib.request.Request(f"http://127.0.0.1:{server.server_port}{path}", data=body, headers=headers)
    try:
        with urllib.request.urlopen(request, timeout=5) as reply:
            return reply.status
    except urllib.error.HTTPError as error:
        return error.code


def test_form_server_local_mode_and_public_mode(tmp_path):
    folder = _forms(tmp_path)
    key = form.public_key(folder)
    assert len(key) >= 32 and form.public_key(folder) == key and (folder / ".form_key").stat().st_mode & 0o077 == 0
    local, public = form.make_server(folder, 0), form.make_server(folder, 0, key)
    anyone = form.make_server(folder, 0, open_access=True)
    for server in (local, public, anyone):
        threading.Thread(target=server.serve_forever, daemon=True).start()
    try:
        assert [_ask(local, Host=h) for h in ("127.0.0.1:1", "evil.example")] == [200, 403]
        # 公開模式：冒充本機的 Host 也沒用，讀取與存檔都要金鑰
        assert _ask(public, Host="127.0.0.1") == 403 and _ask(public, Cookie="form_key=wrong") == 403
        assert _ask(public, "/?k=wrong") == 403 and _ask(public, Cookie=f"form_key={key}") == 200
        body = json.dumps({"form": "exp1", "index": 0, "answer": {"判斷": "是", "一句理由": ""}}).encode()
        assert _ask(public, "/api/save", body, **{"Content-Type": "application/json"}) == 403
        assert form.read_rows(folder / "exp1_manual_20.csv")[1][0]["判斷"] == ""
        assert _ask(public, "/api/save", body, **{"Content-Type": "application/json", "Cookie": f"form_key={key}"}) == 200
        assert form.read_rows(folder / "exp1_manual_20.csv")[1][0]["判斷"] == "是"
        assert len((folder / ".history.jsonl").read_text(encoding="utf-8").splitlines()) == 1
        assert _ask(anyone, Host="tunnel.example") == 200
    finally:
        for server in (local, public, anyone):
            server.shutdown()
            server.server_close()
