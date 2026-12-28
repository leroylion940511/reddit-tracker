"""把 `docs/demo_slides.md` 排成簡報 PDF，封面姓名與影片 QR code 由 `cover.json` 代入（不進 git）。

用法（在專案根目錄）：
    uv run --with segno python scripts/build_slides.py --out site/report-draft
"""

from __future__ import annotations

import argparse
import html
import json
import subprocess
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
PEOPLE, VIDEO = "〔組員姓名、學號〕　〔指導老師〕", "<!-- 影片 -->"


def fill(markdown: str, info: dict) -> str:
    for mark in (PEOPLE, VIDEO):
        if markdown.count(mark) != 1:
            raise SystemExit(f"簡報裡應該剛好有一處「{mark}」")
    names, numbers = info.get("組員", "").split("、"), info.get("學號", "").split("、")
    if info.get("組員") and info.get("指導教授"):
        members = "　".join(f"{name}（{number}）" for name, number in zip(names, numbers, strict=True))
        markdown = markdown.replace(PEOPLE, f"{html.escape(members)}<br>指導教授：{html.escape(info['指導教授'])}")
    if url := info.get("影片連結"):
        import segno

        qr = segno.make(url, error="m").svg_data_uri(border=2, scale=8)
        markdown = markdown.replace(VIDEO, f'<img src="{qr}" style="width:170px"><br><span class="small">成果影片　{html.escape(url)}</span>')
    return markdown


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--out", type=Path, required=True)
    out = parser.parse_args().out.resolve()
    info = json.loads((out / "cover.json").read_text(encoding="utf-8"))
    pdf = out / f"{info.get('檔名', '專題').removesuffix('報告書')}簡報.pdf"
    with tempfile.TemporaryDirectory() as work:
        source = Path(work) / "slides.md"
        source.write_text(fill((ROOT / "docs/demo_slides.md").read_text(encoding="utf-8"), info), encoding="utf-8")
        subprocess.run(["marp", "--no-stdin", str(source), "--html", "--pdf", "-o", str(pdf)], check=True)
    print(pdf)


if __name__ == "__main__":
    main()
