"""產生報告的向量圖（docs/figures/*.svg）。圖的內容改了就重跑：python3 scripts/report_figures.py"""

from __future__ import annotations

from html import escape
from pathlib import Path

OUT = Path(__file__).resolve().parent.parent / "docs/figures"
FONT = "'PingFang TC','Heiti TC','Microsoft JhengHei',sans-serif"
INK, LINE, SOFT = "#1f1f1f", "#444", "#f3f3f3"
HALO = ' stroke="#fff" stroke-width="4" paint-order="stroke"'


class Svg:
    def __init__(self, width: int, height: int):
        self.w, self.h, self.items = width, height, []

    def text(self, x, y, value, size=19, anchor="middle", weight=400, fill=INK, mono=False, halo=False):
        family = "Menlo,'PingFang TC',monospace" if mono else FONT
        self.items.append(f'<text x="{x}" y="{y}" font-size="{size}" text-anchor="{anchor}" font-weight="{weight}" '
                          f'fill="{fill}" font-family="{family}"{HALO if halo else ""}>{escape(value)}</text>')

    def box(self, x, y, w, h, lines, fill="#fff", stroke=LINE, size=19, radius=6, dash="", mono_from=99):
        extra = f' stroke-dasharray="{dash}"' if dash else ""
        self.items.append(f'<rect x="{x}" y="{y}" width="{w}" height="{h}" rx="{radius}" fill="{fill}" stroke="{stroke}" stroke-width="1.6"{extra}/>')
        step = size * 1.4
        top = y + h / 2 - step * (len(lines) - 1) / 2 + size * .36
        for n, line in enumerate(lines):
            small = n > 0
            self.text(x + w / 2, round(top + n * step, 1), line, size=size - (3 if small else 0), weight=600 if n == 0 else 400,
                      fill=INK if n == 0 else "#444", mono=n >= mono_from)

    def group(self, x, y, w, h, title, fill=SOFT):
        self.items.append(f'<rect x="{x}" y="{y}" width="{w}" height="{h}" rx="8" fill="{fill}" stroke="#aaa" stroke-width="1.2"/>')
        self.text(x + 14, y + 26, title, size=18, anchor="start", weight=600, fill="#555")

    def line(self, points, label="", lx=None, ly=None, dash="", arrow=True, anchor="middle", color=LINE, size=16):
        path = " ".join(f"{'M' if n == 0 else 'L'}{x},{y}" for n, (x, y) in enumerate(points))
        extra = (f' stroke-dasharray="{dash}"' if dash else "") + (' marker-end="url(#a)"' if arrow else "")
        self.items.append(f'<path d="{path}" fill="none" stroke="{color}" stroke-width="1.8"{extra}/>')
        if label:
            if lx is None:
                lx, ly = (points[0][0] + points[-1][0]) / 2, (points[0][1] + points[-1][1]) / 2 - 7
            self.text(lx, ly, label, size=size, anchor=anchor, fill="#333", halo=True)

    def save(self, name):
        body = "\n".join(self.items)
        (OUT / name).write_text(
            f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {self.w} {self.h}" width="{self.w}" height="{self.h}">\n'
            '<defs><marker id="a" viewBox="0 0 10 10" refX="9" refY="5" markerWidth="8" markerHeight="8" orient="auto">'
            f'<path d="M0,0 L10,5 L0,10 z" fill="{LINE}"/></marker></defs>\n<rect width="100%" height="100%" fill="#fff"/>\n{body}\n</svg>\n',
            encoding="utf-8")


def overview():
    s = Svg(900, 760)
    s.group(10, 10, 880, 160, "收集與聚合（每 15 分鐘）")
    s.box(30, 55, 240, 95, ["① 來源登錄表", "104 個啟用來源", "RSS、本機 RSSHub"])
    s.box(330, 55, 240, 95, ["② 收集", "正規化、去重、標轉載", "source_items"])
    s.box(630, 55, 240, 95, ["③ 事件聚合", "TF-IDF＋共同實體", "story_clusters"])
    s.line([(270, 102), (328, 102)]); s.line([(570, 102), (628, 102)])
    s.group(10, 210, 880, 330, "編採（每天 06:00）")
    s.box(30, 320, 220, 125, ["④ 評分、分版、選題", "跨語言合併", "凍結成當期快照", "daily_snapshots"])
    s.box(320, 255, 270, 85, ["P 流水線（對照組）", "一版一次呼叫寫完"])
    s.box(320, 375, 270, 140, ["M 六角色編輯室", "提案→寫稿→查核→改稿", "→排版→文稿編輯", "訊息、稿件、版面逐筆存檔"])
    s.box(660, 320, 210, 125, ["⑤ 程式檢查", "數字有沒有出處", "長度、雜訊", "警語"])
    s.line([(750, 150), (750, 190), (215, 190), (215, 318)])
    s.line([(250, 360), (285, 360), (285, 297), (318, 297)]); s.line([(250, 405), (285, 405), (285, 445), (318, 445)])
    s.line([(590, 297), (625, 297), (625, 360), (658, 360)]); s.line([(590, 445), (625, 445), (625, 405), (658, 405)])
    s.group(10, 580, 880, 165, "排版與發行（08:35）")
    s.box(30, 625, 250, 95, ["⑥ 報紙與 Telegram", "只發 M 組", "HTML 報紙＋精選訊息"])
    s.box(325, 625, 250, 95, ["影子版", "P 組只存不發", "供比較"])
    s.box(620, 625, 250, 95, ["回放頁", "協商串、泳道圖", "3D 編輯室"])
    s.line([(765, 445), (765, 560), (245, 560), (245, 623)]); s.line([(450, 560), (450, 623)]); s.line([(745, 560), (745, 623)])
    s.save("fig3-1_overview.svg")


def modules():
    s = Svg(900, 700)
    s.box(30, 20, 840, 62, ["newsroom　常駐排程（361 行）", "每 15 分鐘收集聚合、06:00 準備、08:35 發行、每日備份"], fill="#e9eef5")
    s.box(30, 130, 250, 150, ["collection（1,794 行）", "抓取、正規化、去重", "事件聚合、實體抽取", "clustering.py、entities.py"])
    s.box(325, 130, 250, 150, ["daily（5,335 行）", "評分、分版、快照", "P 組撰稿、排版、發行", "回放頁 replay.py"])
    s.box(620, 130, 250, 150, ["daily/mas（3,357 行）", "六角色編輯室", "protocol.py、review.py", "orchestrator.py"])
    s.box(325, 340, 545, 95, ["llm（1,352 行）", "Codex／Gemini／重播／假模型共用一個介面", "請求雜湊、紀錄、額度、截止時間"])
    s.box(30, 340, 250, 95, ["eval（1,698 行）", "實驗一～三", "抽樣、盲計匯出、統計"], dash="6 4")
    s.box(30, 500, 840, 70, ["models（761 行）、config（216 行）、seeds、db", "資料表定義、功能開關、來源登錄表與譯名表"], fill="#f3f3f3")
    s.box(30, 610, 400, 70, ["SQLite", "唯一的狀態來源，模組之間透過資料表交接"], fill="#f3f3f3")
    s.box(470, 610, 400, 70, ["web（185 行）", "FastAPI 檢視器與回放頁，只綁本機"], dash="6 4")
    s.line([(155, 82), (155, 128)]); s.line([(450, 82), (450, 128)])
    s.line([(325, 205), (282, 205)]); s.line([(575, 190), (618, 190)]); s.line([(620, 222), (577, 222)])
    s.line([(450, 280), (450, 338)]); s.line([(745, 280), (745, 338)])
    s.line([(598, 435), (598, 498)]); s.line([(155, 280), (155, 310), (300, 310), (300, 498)])
    s.line([(230, 570), (230, 608)]); s.line([(670, 610), (670, 572)])
    s.save("fig3-6_modules.svg")


def workflow():
    s = Svg(900, 1010)
    cx = 300
    def step(y, lines, fill="#fff", h=66, x=110, w=380, dash=""):
        s.box(x, y, w, h, lines, fill=fill, dash=dash)
    blue = "#e9eef5"
    step(15, ["當期快照", "三個內版各 4 篇候選與證據素材"], fill="#f3f3f3")
    step(115, ["分版主編提案", "每篇的角度、要不要推頭版"], fill=blue)
    step(215, ["編輯會議 ★", "總編提問、主編答辯，可換稿"], fill=blue, dash="6 4")
    step(315, ["記者寫 v1", "一篇一次呼叫"], fill=blue)
    step(415, ["程式檢查", "來源有沒有共同名字、數字有沒有出處"])
    step(565, ["查核員模型判斷", "只有程式點名可疑時才呼叫"], fill=blue, x=520, w=360)
    step(665, ["記者改稿或反駁", "改完再跑一次程式檢查"], fill=blue, x=520, w=360)
    step(615, ["放行（checked）", "RELEASE"], fill="#e8f3ea", h=66)
    step(720, ["分版主編讀稿 ★", "每版最多退 1 篇；記者反駁由總編仲裁"], fill=blue, dash="6 4")
    step(820, ["總編排頭版", "程式驗規則；版面編輯可提異議 ★"], fill=blue)
    step(920, ["縮主稿、文稿編輯看頭版稿", "逾 300 字才縮；標題與正文是否一致"], fill=blue)
    for a, b in ((81, 113), (181, 213), (281, 313), (381, 413), (681, 718), (786, 818), (886, 918)):
        s.line([(cx, a), (cx, b)])
    s.line([(cx, 481), (cx, 613)], "沒有可疑", 292, 555, anchor="end")
    s.line([(490, 448), (700, 448), (700, 563)], "有可疑", 600, 440)
    s.line([(700, 631), (700, 663)], "提出異議", 712, 653, anchor="start", size=15)
    s.line([(520, 598), (440, 598), (440, 613)], "沒問題", 476, 590, size=15)
    s.line([(520, 698), (505, 698), (505, 660), (492, 660)], "")
    s.text(700, 752, "重驗通過 → 放行", size=16); s.text(700, 778, "重驗不過 → 停在「有異議」，只出標題", size=16)
    s.box(590, 850, 24, 18, [""], fill=blue); s.text(622, 866, "呼叫語言模型", size=16, anchor="start")
    s.box(590, 880, 24, 18, [""]); s.text(622, 896, "程式執行", size=16, anchor="start")
    s.text(590, 926, "★ 2026 年 11 月 30 日起才有", size=16, anchor="start")
    s.save("fig3-2_workflow.svg")


def states():
    s = Svg(900, 470)
    s.box(30, 185, 130, 70, ["draft", "草稿"])
    s.box(385, 185, 150, 70, ["checked", "查核通過"], fill="#e8f3ea")
    s.box(210, 330, 170, 70, ["challenged", "有異議"], fill="#fdf0dd")
    s.box(385, 20, 150, 70, ["hold", "暫扣"], fill="#f9e3e1")
    s.box(700, 185, 160, 70, ["approved", "人工核可"])
    s.box(660, 330, 210, 70, ["刊出全文"], fill="#f3f3f3"); s.box(660, 20, 210, 70, ["只出標題"], fill="#f3f3f3")
    s.line([(160, 215), (383, 215)], "程式檢查通過", 272, 206)
    s.line([(95, 255), (95, 365), (208, 365)], "收到異議", 103, 316, anchor="start")
    s.line([(330, 330), (330, 240), (383, 240)], "改寫新版、重驗通過", 322, 290, anchor="end", size=15)
    s.line([(420, 255), (420, 350), (382, 350)], "文稿編輯", 430, 300, anchor="start", size=15)
    s.text(430, 320, "提出異議", size=15, anchor="start")
    s.line([(95, 185), (95, 55), (383, 55)], "查核員沒有可用的回應、輸出混進雜訊", 240, 46, size=15)
    s.line([(460, 185), (460, 92)], "同一串第 3 則異議", 452, 134, anchor="end", size=15)
    s.text(452, 156, "或人工暫扣", size=15, anchor="end")
    s.line([(535, 55), (658, 55)])
    s.line([(535, 220), (698, 220)], "人工核可開啟時", 617, 211, size=15)
    s.line([(780, 255), (780, 328)]); s.line([(510, 255), (510, 365), (658, 365)], "核可關閉時直接刊出", 585, 356, size=15)
    s.line([(295, 400), (295, 445), (885, 445), (885, 55), (872, 55)], "重驗不過、沒有再改：發行時只出標題（2026 年 11 月 26 日起）", 590, 437, size=15)
    s.save("fig3-4_states.svg")


def sequence():
    lanes = [("分版主編", 70), ("記者", 215), ("查核員", 360), ("程式", 505), ("總編", 650), ("版面／文稿", 805)]
    x = dict(lanes)
    rows = [
        ("分版主編", "總編", "PITCH 提案"),
        ("總編", "分版主編", "QUESTION／ANSWER／DECISION 編輯會議"),
        ("記者", "程式", "寫 v1"),
        ("程式", "查核員", "點名可疑來源或數字"),
        ("查核員", "記者", "CHALLENGE"),
        ("記者", "程式", "REVISION_DONE（v2）"),
        ("程式", "記者", "重驗通過：RELEASE"),
        ("分版主編", "記者", "REQUEST_REVISION"),
        ("記者", "分版主編", "REBUT 反駁"),
        ("總編", "分版主編", "DECISION 仲裁"),
        ("總編", "版面／文稿", "DECISION 頭版"),
        ("版面／文稿", "總編", "PAGE_OBJECTION"),
        ("總編", "記者", "REQUEST_REVISION"),
        ("記者", "程式", "REVISION_DONE（v3）"),
        ("程式", "總編", "重驗通過：RELEASE"),
        ("版面／文稿", "記者", "CHALLENGE（沒問題就不發）"),
    ]
    top, gap = 62, 41
    height = top + gap * (len(rows) + 1)
    s = Svg(890, height)
    for name, px in lanes:
        s.items.append(f'<path d="M{px},52 L{px},{height - 12}" stroke="#bbb" stroke-width="1.4" stroke-dasharray="4 4"/>')
        s.box(px - 62, 12, 124, 40, [name], fill="#e9eef5" if name != "程式" else "#f3f3f3", size=18)
    for n, (a, b, label) in enumerate(rows):
        y = top + gap * (n + 1) - 6
        dash = "6 4" if label.startswith("CHALLENGE（") else ""
        s.line([(x[a], y), (x[b] + (-3 if x[b] > x[a] else 3), y)], label, (x[a] + x[b]) / 2, y - 7, dash=dash, size=15)
        s.text(8, y + 5, str(n + 1), size=13, anchor="start", fill="#888")
    s.save("fig3-3_sequence.svg")


def er():
    s = Svg(900, 640)
    def table(x, y, name, fields, w=250, fill="#fff"):
        h = 34 + 21 * len(fields)
        s.items.append(f'<rect x="{x}" y="{y}" width="{w}" height="{h}" fill="{fill}" stroke="{LINE}" stroke-width="1.5"/>')
        s.items.append(f'<rect x="{x}" y="{y}" width="{w}" height="28" fill="#e9eef5" stroke="{LINE}" stroke-width="1.5"/>')
        s.text(x + w / 2, y + 20, name, size=16, weight=600, mono=True)
        for n, field in enumerate(fields):
            s.text(x + 10, y + 48 + 21 * n, field, size=14, anchor="start", mono=True, fill="#333")
        return h
    table(20, 20, "source_items", ["id", "canonical_url", "duplicate_of_id", "cluster_id →"])
    table(20, 215, "story_clusters", ["id", "outlet_count", "t1_count"])
    table(20, 385, "daily_articles", ["edition_id →", "cluster_id →", "section, is_front"])
    table(20, 540, "daily_editions", ["id, edition_date", "status, stats"])
    table(325, 20, "daily_snapshots", ["edition_date", "candidates (JSON)"])
    table(325, 170, "stories", ["id", "edition_date, run_variant", "keeper_cluster_id", "section, score"])
    table(325, 360, "story_versions", ["story_id →, version", "body, source_ids", "status", "caused_by_message_id"])
    table(630, 20, "llm_records", ["id", "request_hash", "prompt_text, response_text", "role, latency_ms"])
    table(630, 225, "agent_messages", ["id", "story_id", "sender_role, type", "payload, correlation_id", "status", "llm_call_id"])
    table(630, 460, "page_plans", ["edition_date, plan_version", "slots (JSON)", "decided_by_message_id"])
    d = "5 4"
    s.line([(145, 138), (145, 213)], "多對一", 153, 182, anchor="start", size=14)
    s.line([(145, 385), (145, 314)], "", arrow=True)
    s.line([(145, 482), (145, 538)])
    s.line([(450, 170), (450, 98)], "同一期", 458, 140, anchor="start", size=14, dash=d)
    s.line([(325, 250), (272, 250)], dash=d)
    s.line([(450, 360), (450, 290)], "一篇多版", 458, 330, anchor="start", size=14)
    s.line([(630, 280), (577, 280)], dash=d)
    s.line([(755, 225), (755, 140)], "哪一次呼叫", 763, 187, anchor="start", size=14, dash=d)
    s.line([(575, 430), (602, 430), (602, 350), (628, 350)], dash=d)
    s.line([(755, 460), (755, 387)], "哪一則決定", 763, 430, anchor="start", size=14, dash=d)
    s.line([(330, 585), (385, 585)]); s.text(395, 590, "資料庫外鍵", size=15, anchor="start")
    s.line([(330, 615), (385, 615)], dash=d); s.text(395, 620, "以 id 對應，沒有外鍵限制", size=15, anchor="start")
    s.save("fig3-5_er.svg")


if __name__ == "__main__":
    for draw in (overview, modules, workflow, states, sequence, er):
        draw()
