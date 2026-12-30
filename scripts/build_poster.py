"""把 `docs/presentation/poster.html` 排成 A1 直式海報 PDF。

用法（在專案根目錄）：
    uv run --with pypdf --with segno python scripts/build_poster.py --out site/report-draft

姓名等個資讀輸出資料夾的 `cover.json`（和報告共用，不進 git）；填了 `影片連結` 就畫成 QR code，沒填先留虛線框。
"""

from __future__ import annotations

import argparse
import html
import json
import tempfile
from pathlib import Path

from build_report_pdf import ROOT, print_pdf

INK, RED, BLUE, LINE = "#17181a", "#b0182b", "#e4ebf3", "#55585d"


def workflow() -> str:
    """協作流程圖。1 單位＝0.5 mm，字級 17 約等於 24 pt。"""
    items: list[str] = []

    def box(x: int, y: int, who: str, what: str, note: str = "", model: bool = True, star: bool = False, w: int = 120) -> None:
        items.append(f'<rect x="{x}" y="{y}" width="{w}" height="86" fill="{BLUE if model else "#fff"}" stroke="{INK}" stroke-width="1.4"'
                     f'{" stroke-dasharray=\'6 4\'" if star else ""}/>')
        for dy, size, weight, fill, value in ((24, 15, 400, LINE, who), (47, 19, 600, INK, what), (71, 13.5, 400, LINE, note)):
            items.append(f'<text x="{x + w / 2}" y="{y + dy}" font-size="{size}" font-weight="{weight}" fill="{fill}" text-anchor="middle">{value}</text>')

    def arrow(*points: tuple[int, int], label: str = "", at: tuple[int, int] = (0, 0), color: str = INK) -> None:
        path = " ".join(f"{'L' if n else 'M'}{x},{y}" for n, (x, y) in enumerate(points))
        items.append(f'<path d="{path}" fill="none" stroke="{color}" stroke-width="2" marker-end="url(#{"r" if color == RED else "k"})"/>')
        if label:
            items.append(f'<text x="{at[0]}" y="{at[1]}" font-size="15" font-weight="600" fill="{color}" text-anchor="middle">{label}</text>')

    top = [("分版主編", "提案", "角度與版位", True, False), ("總編", "編輯會議 ★", "提問，可換稿", True, True),
           ("記者", "寫稿", "一篇一次呼叫", True, False), ("程式", "檢查", "來源與數字", False, False),
           ("程式", "放行", "記錄後往下走", False, False), ("分版主編", "讀稿 ★", "可以退稿", True, True),
           ("總編", "排頭版", "版面編輯可異議★", True, False), ("文稿編輯", "看頭版稿", "標題與正文", True, False)]
    for n, (who, what, note, model, star) in enumerate(top):
        box(1 + n * 140, 2, who, what, note, model, star)
        if n:
            arrow((n * 140 - 19, 45), (n * 140 - 1, 45))
    box(421, 136, "查核員", "判斷", "是否真的有問題")
    box(601, 136, "記者", "改稿或反駁", "留下新版本")
    box(781, 136, "程式", "重驗", "再查一次", model=False)
    box(961, 136, "結果", "只出標題", "停在「有異議」", model=False)
    arrow((481, 88), (481, 134), label="有可疑", at=(452, 114), color=RED)
    arrow((541, 179), (599, 179), label="異議", at=(568, 171), color=RED)
    arrow((721, 179), (779, 179))
    arrow((901, 179), (959, 179), label="不過", at=(928, 171), color=RED)
    arrow((520, 136), (520, 112), (600, 112), (600, 90), label="沒問題", at=(560, 106))
    arrow((841, 136), (841, 112), (642, 112), (642, 90), label="通過", at=(745, 106))
    for x, fill, dash, label in ((1, BLUE, "", "呼叫語言模型"), (1, "#fff", "", "程式執行")):
        y = 144 if fill == BLUE else 172
        items.append(f'<rect x="{x}" y="{y}" width="26" height="17" fill="{fill}" stroke="{INK}"/><text x="36" y="{y + 14}" font-size="15" fill="{LINE}">{label}</text>')
    items.append(f'<text x="1" y="214" font-size="15" fill="{LINE}">★ 11 月 30 日加入，實驗時還沒有</text>')
    heads = "".join(f'<marker id="{i}" viewBox="0 0 10 10" refX="9" refY="5" markerWidth="6" markerHeight="6" orient="auto">'
                    f'<path d="M0,0 L10,5 L0,10 z" fill="{c}"/></marker>' for i, c in (("k", INK), ("r", RED)))
    return f'<svg viewBox="0 0 1102 224"><defs>{heads}</defs>{"".join(items)}</svg>'


REPO = "https://github.com/leroylion940511/reddit-tracker"


def qr(url: str, label: str) -> str:
    if not url:
        return f'<div class="qr none">{label}<br>QR code<br>（待補）</div>'
    import segno

    return f'<div><div class="qr">{segno.make(url, error="m").svg_inline(omitsize=True, border=0)}</div><small>{label}</small></div>'


def days(total: int = 64, pipeline: int = 4) -> str:
    """出刊紀錄：一格一期，前 4 期是流水線，之後是六角色編輯室（報告 4.1.4）。"""
    return f'<div class="days">{"<i class=p></i>" * pipeline}{"<i></i>" * (total - pipeline)}</div>'


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--out", type=Path, required=True)
    out = parser.parse_args().out.resolve()
    info = json.loads((out / "cover.json").read_text(encoding="utf-8"))
    page = (ROOT / "docs/presentation/poster.html").read_text(encoding="utf-8")
    missing = [key for key in ("海報標頭", "題目", "英文題目", "指導教授", "組員") if not info.get(key)]
    for key in ("海報標頭", "題目", "英文題目", "指導教授", "組員"):
        page = page.replace("{{%s}}" % key, html.escape(info.get(key) or f"〔{key}〕"))
    page = (page.replace("{{流程圖}}", workflow()).replace("{{影片}}", qr(info.get("影片連結", ""), "demo 影片")).replace("{{程式碼}}", qr(REPO, "程式碼 GitHub")).replace("{{出刊}}", days())
            .replace("{{圖}}", (ROOT / "docs/figures").as_uri()))
    pdf = out / f"{info.get('檔名', '專題').removesuffix('報告書')}海報.pdf"
    with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as work:
        print_pdf(page, pdf, Path(work))
    from pypdf import PdfReader

    sheets = PdfReader(pdf).pages
    size = [round(float(v) * 25.4 / 72) for v in sheets[0].mediabox[2:]]
    print(f"{pdf}（{len(sheets)} 頁，{size[0]}×{size[1]} mm）")
    if len(sheets) != 1:
        print("內容超出一頁，要刪字或縮圖")
    if missing or not info.get("影片連結"):
        print("還沒填：" + "、".join(missing + ([] if info.get("影片連結") else ["影片連結"])))


if __name__ == "__main__":
    main()
