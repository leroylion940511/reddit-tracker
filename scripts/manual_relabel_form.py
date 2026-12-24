"""人工複標的網頁表單：在瀏覽器讀題、點選作答，直接存回 `annotation/manual/` 的兩個 CSV。

    python3 scripts/manual_relabel_form.py          # 開 http://127.0.0.1:8770/，Ctrl+C 結束

手機要填時加 `--public`，再用通道把本機埠接到公網（網址每次不同）：
    python3 scripts/manual_relabel_form.py --public
    ssh -F /dev/null -p 443 -o PubkeyAuthentication=no -R 0:127.0.0.1:8770 a.pinggy.io   # 免費版 60 分鐘
`--public` 時每個請求都要金鑰：第一次開 `<通道網址>/?k=<金鑰>`，之後靠 cookie。金鑰存在表單資料夾的
`.form_key`（不進 git），刪掉檔案再重啟就換一把。加 `--no-key` 就不用金鑰：知道網址的人都能看、能改，填完要馬上關。
每次存檔另外記一行到 `.history.jsonl`，答案被改掉時可以對回來。

程式本身只聽本機、不呼叫模型，也不讀 grok、agy 的標註：畫面上只有規則、題目與作者自己的答案。
每次點選就存檔，關掉再開會接著上次的進度。填完用 `scripts/manual_relabel.py agree --annotator <實際填表的人>` 算一致率。
"""

from __future__ import annotations

import argparse
import csv
import gzip
import json
import os
import re
import secrets
import socketserver
import threading
import webbrowser
from datetime import datetime
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, urlsplit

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
    with (folder / ".history.jsonl").open("a", encoding="utf-8") as log:
        entry = {"at": datetime.now().isoformat(timespec="seconds"), "form": form, "index": index, "answer": clean}
        log.write(json.dumps(entry, ensure_ascii=False) + "\n")


class LocalServer(ThreadingHTTPServer):
    def server_bind(self) -> None:
        # HTTPServer 會反查主機名稱，這台 Mac 上要卡 35 秒；只聽本機用不到。
        socketserver.TCPServer.server_bind(self)
        self.server_name, self.server_port = self.server_address[:2]


def public_key(folder: Path) -> str:
    path = folder / ".form_key"
    if not path.exists():
        path.touch(mode=0o600)
        path.write_text(secrets.token_urlsafe(24), encoding="utf-8")
    return path.read_text(encoding="utf-8").strip()


def make_server(folder: Path, port: int, key: str | None = None, open_access: bool = False) -> LocalServer:
    """`key` 有值＝公開模式：不看主機名稱（通道會原樣轉送，不能信），一律要金鑰。`open_access`＝誰都能進。"""
    lock = threading.Lock()

    class Handler(BaseHTTPRequestHandler):
        timeout = 20

        def _send(self, status: int, body: bytes, kind: str) -> None:
            packed = len(body) > 1000 and "gzip" in (self.headers.get("Accept-Encoding") or "")
            body = gzip.compress(body) if packed else body  # 免費通道很慢，壓縮後約剩三分之一
            self.send_response(status)
            if packed:
                self.send_header("Content-Encoding", "gzip")
            self.send_header("Content-Type", f"{kind}; charset=utf-8")
            self.send_header("Content-Length", str(len(body)))
            self.send_header("Cache-Control", "no-store")
            self.send_header("Referrer-Policy", "no-referrer")
            self.send_header("X-Robots-Tag", "noindex")
            self.end_headers()
            self.wfile.write(body)

        def _json(self, status: int, data) -> None:
            self._send(status, json.dumps(data, ensure_ascii=False).encode(), "application/json")

        def _allowed(self) -> bool:
            if open_access:
                return True
            if key is None:
                return (self.headers.get("Host") or "").split(":")[0].lower() in ("127.0.0.1", "localhost")
            cookies = (self.headers.get("Cookie") or "").split(";")
            return any(secrets.compare_digest(c.strip().encode(), f"form_key={key}".encode()) for c in cookies)

        def _login(self) -> bool:
            """`/?k=金鑰` 換成 cookie 再轉回 `/`，網址列就不留金鑰。"""
            url = urlsplit(self.path)
            given = parse_qs(url.query).get("k", [""])[0]
            if key is None or url.path != "/" or not secrets.compare_digest(given.encode(), key.encode()):
                return False
            self.send_response(303)
            self.send_header("Set-Cookie", f"form_key={key}; Path=/; Max-Age=1209600; HttpOnly; SameSite=Lax")
            self.send_header("Location", "/")
            self.send_header("Referrer-Policy", "no-referrer")
            self.send_header("Content-Length", "0")
            self.end_headers()
            return True

        def do_GET(self) -> None:
            if self._login():
                return
            if not self._allowed():
                self._json(403, {"error": "沒有權限，請用完整的網址開啟"})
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
            size = int(self.headers.get("Content-Length") or 0)
            if not self._allowed() or not is_json or not 0 < size < 20_000 or self.path != "/api/save":
                self._json(403, {"error": "不接受"})
                return
            try:
                data = json.loads(self.rfile.read(size))
                with lock:
                    save(folder, data["form"], int(data["index"]), data["answer"])
            except (KeyError, ValueError, TypeError) as error:
                self._json(400, {"error": str(error)})
            else:
                self._json(200, {"ok": True})

        def log_request(self, code="-", size="-") -> None:
            # 只記時間、方法、路徑（不含金鑰）、狀態與裝置，查「連不進去」用
            agent = (self.headers.get("User-Agent") or "")[:60] if self.headers else ""
            print(f"{datetime.now():%H:%M:%S} {self.command} {urlsplit(self.path).path} {int(code)} {agent}", flush=True)

        def log_message(self, *args) -> None:
            pass

    return LocalServer(("127.0.0.1", port), Handler)


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--folder", type=Path, default=ROOT / "annotation" / "manual")
    parser.add_argument("--port", type=int, default=8770)
    parser.add_argument("--public", action="store_true", help="給通道用：每個請求都要金鑰")
    parser.add_argument("--no-key", action="store_true", help="配合 --public：不要金鑰，知道網址就能看和改")
    parser.add_argument("--no-open", action="store_true", help="不要自動開瀏覽器")
    args = parser.parse_args()
    load(args.folder)  # 表單缺檔或壞掉就先停在這裡
    key = public_key(args.folder) if args.public and not args.no_key else None
    server = make_server(args.folder, args.port, key, open_access=args.public and args.no_key)
    url = f"http://127.0.0.1:{server.server_address[1]}/" + (f"?k={key}" if key else "")
    print(f"複標表單：{url}（Ctrl+C 結束，答案會自動存檔）", flush=True)
    if not args.no_open:
        webbrowser.open(url)
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        pass


if __name__ == "__main__":
    main()
