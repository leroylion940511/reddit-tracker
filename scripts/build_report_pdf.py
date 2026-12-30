"""把 `docs/report.md` 排成系上格式的 PDF：封面、（同意書）、目錄、圖表目錄、摘要、正文、附錄。

用法（在專案根目錄）：
    uv run --with pypdf python scripts/build_report_pdf.py --out site/report-draft

封面的個資不進 git：第一次執行會在輸出資料夾產生 `cover.json`，填好再跑一次；報告裡的 `{{作者}}` 等代稱也由它代入。
輸出資料夾若有 `同意書.pdf`（掃描檔），會照系上範例放在封面後的第 ii 頁，圖寬與內文相同。
需要 pandoc 與 Google Chrome。做法：先排一次讀出每個標題落在第幾頁，填進目錄後再排，直到頁碼不變；
Chrome 不能從中間重新編頁碼，所以頁碼另外排一份再疊上去（目錄與摘要用羅馬數字，第一章起從 1 編）。

Markdown 的約定：
- 表格前一行 `<!-- cols: 20,80 -->` 指定欄寬（百分比）。
- 圖表說明寫成 `**圖 3.1　中文**\\` 換行 `Figure 3.1　English`。
"""

from __future__ import annotations

import argparse
import html
import json
import re
import shutil
import subprocess
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
CHROME = "/Applications/Google Chrome.app/Contents/MacOS/Google Chrome"
COVER = {"學校系所": "", "報告類別": "學士班專題", "題目": "", "英文題目": "", "指導教授": "", "組員": "", "學號": "", "日期": "",
         "檔名": "", "代稱": {"作者": "", "複標者": "", "組員三": ""}, "影片連結": ""}
PAGE = "@page { size: A4; margin: 2.54cm 3.17cm; }"
CSS = PAGE + """
body { font-family: "Times New Roman", "BiauKaiTC", "標楷體", serif; font-size: 12pt; line-height: 1.5; margin: 0; }
h2 { font-size: 18pt; text-align: center; break-before: page; margin: 0 0 .8em; } h2.flow { break-before: auto; margin-top: 1.6em; }
h3 { font-size: 16pt; margin: 1.2em 0 .4em; } h4 { font-size: 14pt; margin: 1em 0 .3em; } h2, h3, h4, .cap { break-after: avoid; }
p { margin: 0 0 .55em; text-align: justify; text-indent: 2em; } li p, .cap, blockquote p, .ref, figure p { text-indent: 0; }
p, li { orphans: 2; widows: 2; } li { margin-bottom: .25em; } ul, ol { margin: .2em 0 .7em; padding-left: 2em; }
table { border-collapse: collapse; width: 99.7%; table-layout: fixed; font-size: 11pt; line-height: 1.4; margin: .3em 0 1.1em; }
thead { display: table-header-group; } tr, table.short { break-inside: avoid; }
th, td { border: 1px solid #777; padding: 3px 6px; vertical-align: top; text-align: left; overflow-wrap: anywhere; }
th { background: #eee; }
code { font-family: Menlo, "PingFang TC", monospace; font-size: 80%; overflow-wrap: anywhere; }
pre { width: 99.7%; box-sizing: border-box; border: 1px solid #bbb; background: #f7f7f7; padding: .5em .7em; margin: .4em 0 1em; line-height: 1.42; white-space: pre-wrap; }
pre code { font-size: 8.8pt; } div.sourceCode { margin: 0; } pre.short { break-inside: avoid; }
a { color: inherit; text-decoration: none; overflow-wrap: anywhere; }
img { display: block; margin: .6em auto .3em; max-width: 100%; max-height: 14.5cm; }
blockquote { border-left: 3px solid #aaa; margin: .5em 0 .8em; padding: .1em .9em; font-size: 11pt; }
figure { margin: .4em 0 .9em; break-inside: avoid; display: inline-block; width: 100%; } .keep { break-after: avoid; } .label { text-indent: 0; }
.cap { text-align: center; line-height: 1.4; margin: .8em 0 .3em; break-inside: avoid; } .cap strong { font-weight: 700; } .algo { text-align: left; }
.ref { padding-left: 2.2em; text-indent: -2.2em; text-align: left; }
.cover { height: 24.4cm; display: flex; flex-direction: column; justify-content: space-between; align-items: center; text-align: center; }
.cover div { font-size: 20pt; line-height: 1.6; } .cover .s { font-size: 24pt; } .cover .t { font-size: 22pt; font-weight: 700; }
.cover table { width: auto; margin: 0 auto; font-size: 20pt; } .cover td { border: 0; padding: 0 .6em; white-space: nowrap; }
.toc { list-style: none; padding: 0; margin: 0; } .toc li { display: flex; align-items: baseline; line-height: 1.36; margin: 0; }
.toc li.l3 { padding-left: 1.5em; } .toc li.l4 { padding-left: 3em; } .toc .dots { flex: 1; border-bottom: 1px dotted #777; margin: 0 .4em; min-width: 1em; }
"""
CAPTION = re.compile(r"<p><strong>((圖|表|演算法) [\dA-G]\.\d+　.*?)</strong><br\s*/?>\s*(.*?)</p>", re.S)


def _pandoc(text: str) -> str:
    return subprocess.run(["pandoc", "--wrap=none", "--no-highlight", "-f", "gfm", "-t", "html"], check=True,
                          capture_output=True, text=True, input=text).stdout


def _plain(fragment: str) -> str:
    return html.unescape(re.sub(r"<[^>]+>", "", fragment))


def _toc(entries: list[tuple[str, str, str]], pages: dict[str, str]) -> str:
    rows = (
        f'<li class="l{level}"><a href="#{key}">{html.escape(text)}</a>'
        f'<span class="dots"></span><span>{pages.get(key, "")}</span></li>'
        for key, text, level in entries
    )
    return f'<ul class="toc">{"".join(rows)}</ul>'


def _names(info: dict, key: str) -> list[str]:
    return [x for x in re.split(r"[、,，\s]+", info.get(key) or "") if x]


def _cover(info: dict) -> str:
    def show(key: str) -> str:
        return html.escape(info.get(key) or f"〔{key}待填〕")

    members = "".join(f"<tr><td>{html.escape(sid)}</td><td>{html.escape(name)}</td></tr>"
                      for sid, name in zip(_names(info, "學號"), _names(info, "組員"), strict=True))
    # 照系上範例：校名系名一行，學號姓名上面另有「學系別」一行
    parts = (info.get("學校系所") or "").split()
    school = html.escape("".join(parts)) or "〔學校系所待填〕"
    department = f"<div>學系別：{html.escape(parts[-1])}</div>" if len(parts) > 1 else ""
    return (
        f'<section class="cover"><div class="s">{school}<br>{show("報告類別")}</div>'
        f'<div class="t">{show("題目")}<br>{show("英文題目")}</div>'
        f'<div>{department}<table>{members}</table></div><div>指導教授：{show("指導教授")}</div><div>{show("日期")}</div></section>'
    )


def _aliases(cover: dict) -> dict[str, str]:
    """內文 `{{…}}` 的代入值；影片連結不公開，所以也不寫進 git。"""
    return {**(cover.get("代稱") or {}), "影片連結": cover.get("影片連結") or ""}


def _consent(scan: Path, work: Path) -> str:
    """同意書掃描頁：取出原始掃描圖，放在封面後自成一頁。沒有檔案就不放。"""
    if not scan.exists():
        return ""
    subprocess.run(["pdfimages", "-png", "-f", "1", "-l", "1", str(scan), str(work / "consent")], check=True)
    image, *others = sorted(work.glob("consent-*.png"))
    if others:
        raise SystemExit("同意書第 1 頁有多張圖，請改用單張掃描的 PDF")
    return f'<section style="break-after:page;text-align:center"><img src="{image.name}" style="width:100%;max-height:24cm"></section>'


def build_html(markdown: str, cover: dict, pages: dict[str, str], consent: str = "") -> tuple[str, dict[str, str]]:
    """回傳（HTML, {id: 標題}）。目錄三段由內文的標題與圖表說明重建。"""
    for key, value in _aliases(cover).items():
        markdown = markdown.replace("{{%s}}" % key, value or "{{%s}}" % key)
    body = "## 摘要" + markdown.split("\n## 摘要", 1)[1]
    done = _pandoc(body)
    targets: dict[str, str] = {}
    groups: dict[str, list[tuple[str, str, str]]] = {"h": [], "圖": [], "表": []}

    def heading(m: re.Match) -> str:
        key = f"h{len(targets)}"
        targets[key] = _plain(m[2])
        groups["h"].append((key, targets[key], m[1]))
        return f'<h{m[1]} id="{key}">{m[2]}</h{m[1]}>'

    def caption(m: re.Match) -> str:
        if m[2] == "演算法":
            return f'<p class="cap algo"><strong>{m[1]}</strong><br>{m[3]}</p>'
        key = f"c{len(targets)}"
        targets[key] = _plain(m[1])
        groups[m[2]].append((key, targets[key], "2"))
        return f'<p id="{key}" class="cap {"figcap" if m[2] == "圖" else ""}"><strong>{m[1]}</strong><br>{m[3]}</p>'

    def columns(m: re.Match) -> str:
        cols = "".join(f'<col style="width:{w.strip()}%">' for w in m[1].split(","))
        return f"{m[2]}<table><colgroup>{cols}</colgroup>"

    done = re.sub(r"<h([234])[^>]*>(.*?)</h\1>", heading, done, flags=re.S)
    done = CAPTION.sub(caption, done)
    # 圖和圖說綁在一起，不讓分頁切開；短的程式區塊也不切開
    done = re.sub(r'<p>(<img [^>]*>)</p>\s*(<p id="[^"]*" class="cap figcap">.*?</p>)', r"<figure>\1\2</figure>", done, flags=re.S)
    done = re.sub(r"<!-- cols: ([\d, ]+) -->(.*?)<table>", columns, done, flags=re.S)
    done = re.sub(r"<pre( [^>]*)?>(.*?)</pre>",
                  lambda m: f'<pre{" class=short" if m[2].count(chr(10)) < 26 else ""}>{m[2]}</pre>', done, flags=re.S)
    # 短表不切開；冒號結尾的段落與單獨成段的粗體標題，要和後面的表、清單、程式留在同一頁
    done = re.sub(r"<table>(.*?)</table>",
                  lambda m: f'<table{" class=short" if m[1].count("<tr") <= 12 else ""}>{m[1]}</table>', done, flags=re.S)
    done = re.sub(r"<p>(<strong>[^<]*</strong>)</p>", r'<p class="keep label">\1</p>', done)
    done = re.sub(r"<p>((?:(?!</p>).)*：)</p>", r'<p class="keep">\1</p>', done, flags=re.S)
    done = re.sub(r"<p>(\[\d+\] )", r'<p class="ref">\1', done)
    toc = f'<h2>目錄</h2>{_toc(groups["h"], pages)}<h2>圖目錄</h2>{_toc(groups["圖"], pages)}'
    toc += f'<h2 class="flow">表目錄</h2>{_toc(groups["表"], pages)}'
    page = f'<!doctype html><html lang="zh-Hant"><meta charset="utf-8"><title>{html.escape(cover.get("題目") or "專題報告")}</title><style>{CSS}</style>'
    return f"{page}<body>{_cover(cover)}{consent}{toc}{done}</body></html>", targets


def print_pdf(page: str, pdf: Path, work: Path) -> None:
    source = work / f"{pdf.stem}.html"
    source.write_text(page, encoding="utf-8")
    subprocess.run([CHROME, "--headless=new", "--disable-gpu", "--no-pdf-header-footer", f"--user-data-dir={work / 'chrome'}",
                    f"--print-to-pdf={pdf}", source.as_uri()], check=True, capture_output=True)


def heading_pages(pdf: Path) -> dict[str, int]:
    from pypdf import PdfReader

    reader = PdfReader(pdf)
    return {name.lstrip("/"): reader.get_destination_page_number(dest) for name, dest in reader.named_destinations.items()}


def _roman(n: int) -> str:
    out = ""
    for value, mark in ((10, "x"), (9, "ix"), (5, "v"), (4, "iv"), (1, "i")):
        while n >= value:
            out, n = out + mark, n - value
    return out


def page_label(index: int, first: int) -> str:
    """第 index 頁（從 0 起）的頁碼：封面沒有，第一章（first）之前用羅馬數字。"""
    if index == 0:
        return ""
    return _roman(index + 1) if index < first else str(index - first + 1)


def finish(draft: Path, output: Path, first: int, work: Path) -> int:
    """疊上頁碼，回傳總頁數。"""
    from pypdf import PdfReader, PdfWriter

    writer = PdfWriter(clone_from=draft)
    marks = "".join(f'<div style="height:29.6cm;position:relative;break-after:page"><p style="position:absolute;bottom:1.2cm;width:100%;'
                    f'text-align:center;margin:0">{page_label(i, first)}</p></div>' for i in range(len(writer.pages)))
    numbers = work / "numbers.pdf"
    print_pdf(f'<!doctype html><meta charset="utf-8"><style>@page{{size:A4;margin:0}}body{{margin:0;font:11pt "Times New Roman"}}</style>{marks}',
              numbers, work)
    overlay = PdfReader(numbers)
    for page, mark in zip(writer.pages, overlay.pages):
        page.merge_page(mark)
    writer.compress_identical_objects()
    writer.write(output)
    return len(writer.pages)


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--source", type=Path, default=ROOT / "docs/report.md")
    parser.add_argument("--out", type=Path, default=ROOT / "site/report-draft")
    args = parser.parse_args()
    args.out.mkdir(parents=True, exist_ok=True)
    cover_path = args.out / "cover.json"
    if not cover_path.exists():
        cover_path.write_text(json.dumps(COVER, ensure_ascii=False, indent=2), encoding="utf-8")
    cover = json.loads(cover_path.read_text(encoding="utf-8"))
    markdown = args.source.read_text(encoding="utf-8")
    output = args.out / f"{cover.get('檔名') or '專題報告'}.pdf"
    consent = args.out / "同意書.pdf"
    with tempfile.TemporaryDirectory() as tmp:
        work = Path(tmp)
        shutil.copytree(args.source.parent / "figures", work / "figures")
        draft = work / "report.pdf"
        labels: dict[str, str] = {}
        consent_page = _consent(consent, work)
        for _ in range(5):  # 填入頁碼可能讓目錄變長，排到頁碼不再變動為止
            page, targets = build_html(markdown, cover, labels, consent_page)
            print_pdf(page, draft, work)
            where = heading_pages(draft)
            missing = [text for key, text in targets.items() if key not in where]
            if missing:
                raise SystemExit(f"PDF 找不到這些標題的位置：{missing}")
            first = where[next(key for key, text in targets.items() if text.startswith("第一章"))]
            found = {key: page_label(index, first) for key, index in where.items()}
            if found == labels:
                break
            labels = found
        else:
            raise SystemExit("目錄頁碼排了 5 次仍不穩定")
        total = finish(draft, output, first, work)
    print(f"{output}（共 {total} 頁，正文從第 {first + 1} 頁起）")
    todo = re.findall(r"〔[^〕]*(?:待|填)[^〕]*〕", markdown)
    todo += [f"封面：{key}" for key, value in cover.items() if not value]
    todo += [f"代稱：{key}" for key in dict.fromkeys(re.findall(r"\{\{(.+?)\}\}", markdown.split("\n## 摘要", 1)[1]))
             if not _aliases(cover).get(key)]
    if not consent.exists():
        todo.append("指導教授同意書：掃描後存成 同意書.pdf 放在輸出資料夾")
    print(f"還沒填的有 {len(todo)} 處")
    for item in todo:
        print(" -", item[:80])


if __name__ == "__main__":
    main()
