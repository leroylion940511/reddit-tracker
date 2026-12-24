"""人工複標的網頁表單：在瀏覽器讀題、點選作答，直接存回 `annotation/manual/` 的兩個 CSV。

    python3 scripts/manual_relabel_form.py          # 開 http://127.0.0.1:8770/，Ctrl+C 結束

手機要填時，用 Tailscale 把本機埠轉給自己的裝置（不公開到網際網路），再加 `--host <這台的 ts.net 名稱>`：
    tailscale serve --bg --http=8770 http://127.0.0.1:8770      # 關掉：tailscale serve --http=8770 off

只聽本機、不連網、不呼叫模型，也不讀 grok、agy 的標註：畫面上只有規則、題目與作者自己的答案。
每次點選就存檔，關掉再開會接著上次的進度。填完用 `scripts/manual_relabel.py agree` 算一致率。
"""

from __future__ import annotations

import argparse
import csv
import json
import os
import re
import socketserver
import threading
import webbrowser
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
PAGE = Path(__file__).with_suffix(".html")
FILES = {"exp1": "exp1_manual_20.csv", "exp3": "exp3_manual_20.csv"}
CLASSES = [f"class{i}" for i in range(1, 8)]
ALLOWED = {
    "exp1": {"判斷": {"", "是", "不是", "不確定"}, "一句理由": None},
    "exp3": {**{c: {"", "0", "1"} for c in CLASSES}, "reason": None},
}


def read_rows(path: Path) -> tuple[list[str], list[dict]]:
    with path.open(encoding="utf-8-sig", newline="") as fh:
        reader = csv.DictReader(fh)
        return list(reader.fieldnames or []), list(reader)


def write_rows(path: Path, fields: list[str], rows: list[dict]) -> None:
    """先寫暫存檔再換過去，寫到一半中斷也不會弄壞原檔。"""
    tmp = path.with_suffix(".tmp")
    with tmp.open("w", encoding="utf-8-sig", newline="") as fh:
        writer = csv.DictWriter(fh, fieldnames=fields)
        writer.writeheader()
        writer.writerows(rows)
    os.replace(tmp, path)


def parse_articles(text: str) -> dict[str, dict]:
    """`exp3_manual_20.md` → {key: 版、標題、正文段落、來源}。來源後面混到的空白計分表不算。"""
    found = {}
    for part in re.split(r"^## \d+\. ", text, flags=re.M)[1:]:
        key, rest = part.split("\n", 1)
        head, _, tail = rest.partition("\n來源：\n")
        section, headline, body = re.search(r"版：(.*)\n標題：(.*)\n正文：\n(.*)", head, flags=re.S).groups()
        sources = []
        for line in tail.splitlines():
            if line.startswith("- "):
                outlet, title, summary = (line[2:].split("｜", 2) + ["", ""])[:3]
                sources.append({"outlet": outlet, "title": title, "summary": summary})
        found[key.strip()] = {"section": section, "headline": headline, "sources": sources,
                              "body": [p.strip() for p in body.split("\n") if p.strip()]}
    return found


def load(folder: Path) -> dict:
    """給畫面的資料。題號只用順序，不送 pair_id 與日期，免得對到報告裡提過的案例。"""
    _, exp1 = read_rows(folder / FILES["exp1"])
    _, exp3 = read_rows(folder / FILES["exp3"])
    articles = parse_articles((folder / "exp3_manual_20.md").read_text(encoding="utf-8"))
    return {
        "exp1": [{"items": [{"title": r[f"標題 {i}"], "summary": r[f"摘要 {i}"], "time": r[f"時間 {i}"]} for i in (1, 2)],
                  "answer": {k: r[k] for k in ALLOWED["exp1"]}} for r in exp1],
        "exp3": [{**articles[r["key"]], "answer": {k: r[k] for k in ALLOWED["exp3"]}} for r in exp3],
    }


def save(folder: Path, form: str, index: int, answer: dict) -> None:
    rules = ALLOWED[form]
    if set(answer) != set(rules):
        raise ValueError("欄位不對")
    clean = {k: " ".join(str(v).split()) for k, v in answer.items()}
    for key, allowed in rules.items():
        if allowed is not None and clean[key] not in allowed:
            raise ValueError(f"{key} 不能填 {clean[key]!r}")
    path = folder / FILES[form]
    fields, rows = read_rows(path)
    if not 0 <= index < len(rows):
        raise ValueError("沒有這一題")
    rows[index].update(clean)
    write_rows(path, fields, rows)


class LocalServer(ThreadingHTTPServer):
    def server_bind(self) -> None:
        # HTTPServer 會反查主機名稱，這台 Mac 上要卡 35 秒；只聽本機用不到。
        socketserver.TCPServer.server_bind(self)
        self.server_name, self.server_port = self.server_address[:2]


def make_server(folder: Path, port: int, hosts: tuple[str, ...] = ()) -> LocalServer:
    allowed = {"127.0.0.1", "localhost", *hosts}
    lock = threading.Lock()

    class Handler(BaseHTTPRequestHandler):
        def _send(self, status: int, body: bytes, kind: str) -> None:
            self.send_response(status)
            self.send_header("Content-Type", f"{kind}; charset=utf-8")
            self.send_header("Content-Length", str(len(body)))
            self.send_header("Cache-Control", "no-store")
            self.end_headers()
            self.wfile.write(body)

        def _json(self, status: int, data) -> None:
            self._send(status, json.dumps(data, ensure_ascii=False).encode(), "application/json")

        def _local(self) -> bool:
            host = (self.headers.get("Host") or "").split(":")[0].lower()
            return host in allowed

        def do_GET(self) -> None:
            if not self._local():
                self._json(403, {"error": "不接受這個主機名稱"})
            elif self.path == "/":
                self._send(200, PAGE.read_bytes(), "text/html")
            elif self.path == "/api/data":
                with lock:
                    data = load(folder)
                self._json(200, data)
            else:
                self._json(404, {"error": "沒有這一頁"})

        def do_POST(self) -> None:
            is_json = (self.headers.get("Content-Type") or "").startswith("application/json")
            if not self._local() or not is_json or self.path != "/api/save":
                self._json(403, {"error": "不接受"})
                return
            try:
                data = json.loads(self.rfile.read(int(self.headers.get("Content-Length") or 0)))
                with lock:
                    save(folder, data["form"], int(data["index"]), data["answer"])
            except (KeyError, ValueError, TypeError) as error:
                self._json(400, {"error": str(error)})
            else:
                self._json(200, {"ok": True})

        def log_message(self, *args) -> None:
            pass

    return LocalServer(("127.0.0.1", port), Handler)


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--folder", type=Path, default=ROOT / "annotation" / "manual")
    parser.add_argument("--port", type=int, default=8770)
    parser.add_argument("--host", action="append", default=[], help="另外接受的主機名稱（Tailscale 轉接用，可重複）")
    parser.add_argument("--no-open", action="store_true", help="不要自動開瀏覽器")
    args = parser.parse_args()
    load(args.folder)  # 表單缺檔或壞掉就先停在這裡
    server = make_server(args.folder, args.port, tuple(args.host))
    url = f"http://127.0.0.1:{server.server_address[1]}/"
    print(f"複標表單：{url}（Ctrl+C 結束，答案會自動存檔）", flush=True)
    if not args.no_open:
        webbrowser.open(url)
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        pass


if __name__ == "__main__":
    main()
