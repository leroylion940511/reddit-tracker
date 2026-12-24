"""把 `docs/report.md` 排成可繳交的 PDF：封面、目錄與圖表目錄帶頁碼、頁尾頁碼。

用法（在專案根目錄）：
    uv run --with pypdf python scripts/build_report_pdf.py --out site/report-draft

封面的個資不進 git：第一次執行會在輸出資料夾產生 `cover.json`，填好再跑一次。
需要 pandoc 與 Google Chrome。做法：先排一次讀出每個標題落在第幾頁，填進目錄後再排一次。
報告裡還沒填的〔…〕會列在最後，定稿前應該是 0 處。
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
COVER = {"學校系所": "", "報告類別": "專題報告", "題目": "", "英文題目": "", "指導教授": "", "組員": "", "學號": "", "日期": ""}
CSS = """
@page { size: A4; margin: 2.5cm 2cm 2.2cm 3cm; @bottom-center { content: counter(page); font: 10pt "Times New Roman"; } }
@page :first { @bottom-center { content: ""; } }
body { font-family: "Times New Roman", "Songti TC", serif; font-size: 11.5pt; line-height: 1.65; margin: 0; }
h1, h2, h3, th, .cover { font-family: "Times New Roman", "PingFang TC", sans-serif; }
h2 { font-size: 17pt; break-before: page; margin: 0 0 .7em; } h2.flow { break-before: auto; margin-top: 1.6em; }
h3 { font-size: 13.5pt; margin: 1.3em 0 .4em; } h2, h3, .cap { break-after: avoid; }
p, li { orphans: 2; widows: 2; } hr { display: none; }
table { border-collapse: collapse; width: 100%; font-size: 9.5pt; line-height: 1.45; margin: .4em 0 1em; }
thead { display: table-header-group; } tr { break-inside: avoid; }
th, td { border: 1px solid #888; padding: 3px 6px; vertical-align: top; text-align: left; overflow-wrap: break-word; }
th { background: #eee; } .wide1 th:first-child { width: 24%; }
code { font-family: Menlo, "PingFang TC", monospace; font-size: 85%; overflow-wrap: anywhere; }
a { color: inherit; text-decoration: none; overflow-wrap: anywhere; }
img { display: block; margin: .8em auto .3em; max-width: 100%; max-height: 9.4cm; break-after: avoid; }
blockquote { border-left: 3px solid #aaa; margin: .6em 0; padding: .1em .9em; font-size: 10.5pt; }
figure { margin: 0; line-height: 1.5; display: inline-block; width: 100%; } .cap { break-inside: avoid; } .figcap { text-align: center; } .note { font-size: 10pt; }
.cover { height: 24cm; display: flex; flex-direction: column; justify-content: space-between; align-items: center; text-align: center; }
.cover div { font-size: 16pt; line-height: 1.9; } .cover .t { font-size: 24pt; font-weight: 700; line-height: 1.5; } .cover .e { font-size: 15pt; }
.toc { list-style: none; padding: 0; margin: 0; } .toc li { display: flex; align-items: baseline; line-height: 1.5; }
.toc li.sub { padding-left: 1.6em; } .toc .dots { flex: 1; border-bottom: 1px dotted #777; margin: 0 .4em; }
"""


def _toc(entries: list[tuple[str, str, bool]], pages: dict[str, int]) -> str:
    rows = (
        f'<li class="{"sub" if sub else ""}"><a href="#{key}">{html.escape(text)}</a>'
        f'<span class="dots"></span><span>{pages.get(key, "")}</span></li>'
        for key, text, sub in entries
    )
    return f'<ul class="toc">{"".join(rows)}</ul>'


def _cover(info: dict[str, str]) -> str:
    def show(key: str) -> str:
        return html.escape(info.get(key) or f"〔{key}待填〕")

    return (
        f'<section class="cover"><div>{show("學校系所")}<br>{html.escape(info.get("報告類別") or "")}</div>'
        f'<div><div class="t">{show("題目")}</div><div class="e">{html.escape(info.get("英文題目") or "")}</div></div>'
        f'<div>指導教授：{show("指導教授")}<br>組員：{show("組員")}<br>學號：{show("學號")}</div><div>{show("日期")}</div></section>'
    )


def build_html(markdown: str, cover: dict[str, str], pages: dict[str, int]) -> tuple[str, dict[str, str]]:
    """回傳（HTML, {id: 標題}）。目錄三段由內文的標題與圖表說明重建。"""
    head, rest = markdown.split("\n## 摘要", 1)
    notes = "\n".join(line for line in head.splitlines()[1:] if not line.startswith("> 封面"))
    front, body = ("## 摘要" + rest).split("\n## 目錄", 1)
    body = body[body.index("\n## 第一章"):]
    done = subprocess.run(["pandoc", "--wrap=none", "-f", "gfm", "-t", "html"], check=True, capture_output=True, text=True,
                          input=f"{front}\n\n@@TOC@@\n\n{body}").stdout
    targets: dict[str, str] = {}
    groups: dict[str, list[tuple[str, str, bool]]] = {"h": [], "圖": [], "表": []}

    def heading(m: re.Match) -> str:
        key, text = f"h{len(targets)}", re.sub(r"<[^>]+>", "", m[2])
        targets[key] = html.unescape(text)
        groups["h"].append((key, html.unescape(text), m[1] == "3"))
        return f'<h{m[1]} id="{key}">{m[2]}</h{m[1]}>'

    def caption(m: re.Match) -> str:
        key, text = f"c{len(targets)}", html.unescape(m[1])
        targets[key] = text
        groups[text[0]].append((key, text, False))
        return f'<p id="{key}" class="cap {"figcap" if text[0] == "圖" else ""}"><strong>{m[1]}</strong>'

    done = re.sub(r"<h([23])[^>]*>(.*?)</h\1>", heading, done, flags=re.S)
    done = re.sub(r"<p><strong>((?:圖|表) [\dA]-\d　[^<]*)</strong>", caption, done)
    # 圖和圖說綁在一起，不讓分頁切開；附錄表的第一欄放寬，避免一字一行
    done = re.sub(r'<p>(<img [^>]*>)</p>\s*(<p id="[^"]*" class="cap figcap">.*?</p>)', r"<figure>\1\2</figure>", done, flags=re.S)
    done = re.sub(r'(表 A-1　.*?)<table>', r'\1<table class="wide1">', done, flags=re.S)
    toc = f'<h2>目錄</h2>{_toc(groups["h"], pages)}<h2>圖目錄</h2>{_toc(groups["圖"], pages)}'
    toc += f'<h2 class="flow">表目錄</h2>{_toc(groups["表"], pages)}'
    done = done.replace("<p>@@TOC@@</p>", toc)
    note = subprocess.run(["pandoc", "--wrap=none", "-f", "gfm", "-t", "html"], check=True, capture_output=True, text=True, input=notes).stdout
    done = done.replace("</h2>", f'</h2><div class="note">{note}</div>', 1)
    page = f'<!doctype html><html lang="zh-Hant"><meta charset="utf-8"><title>{html.escape(cover.get("題目") or "專題報告")}</title><style>{CSS}</style>'
    return f"{page}<body>{_cover(cover)}{done}</body></html>", targets


def print_pdf(page: str, pdf: Path, work: Path) -> None:
    source = work / "report.html"
    source.write_text(page, encoding="utf-8")
    subprocess.run([CHROME, "--headless=new", "--disable-gpu", "--no-pdf-header-footer", f"--user-data-dir={work / 'chrome'}",
                    f"--print-to-pdf={pdf}", source.as_uri()], check=True, capture_output=True)


def heading_pages(pdf: Path) -> dict[str, int]:
    from pypdf import PdfReader

    reader = PdfReader(pdf)
    return {name.lstrip("/"): reader.get_destination_page_number(dest) + 1 for name, dest in reader.named_destinations.items()}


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
    pdf = args.out / "專題報告.pdf"
    with tempfile.TemporaryDirectory() as tmp:
        work = Path(tmp)
        shutil.copytree(args.source.parent / "figures", work / "figures")
        pages: dict[str, int] = {}
        for _ in range(4):  # 填入頁碼可能讓目錄變長，排到頁碼不再變動為止
            page, targets = build_html(markdown, cover, pages)
            print_pdf(page, pdf, work)
            found = heading_pages(pdf)
            missing = [text for key, text in targets.items() if key not in found]
            if missing:
                raise SystemExit(f"PDF 找不到這些標題的位置：{missing}")
            if found == pages:
                break
            pages = found
        else:
            raise SystemExit("目錄頁碼排了 4 次仍不穩定")
    print(f"{pdf}（{max(pages.values())} 頁以上）")
    todo = re.findall(r"〔[^〕]*(?:待|填)[^〕]*〕", re.sub(r"^> 封面.*$|^〔頁碼.*$", "", markdown, flags=re.M))
    todo += [f"封面：{key}" for key, value in cover.items() if not value]
    print(f"還沒填的有 {len(todo)} 處")
    for item in todo:
        print(" -", item[:80])


if __name__ == "__main__":
    main()
