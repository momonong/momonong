"""Run a loopback-only, offline Career Workspace. No public files are served by path."""
import argparse
from contextlib import nullcontext
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import json
import os
from pathlib import Path
import secrets
import sys
from tempfile import TemporaryDirectory
import webbrowser

from workspace import Workspace, Invalid, field, seed_demo

HERE = Path(__file__).resolve().parent
ASSETS = {
    "/": (HERE / "ui.html", "text/html; charset=utf-8"),
    "/style.css": (HERE / "style.css", "text/css; charset=utf-8"),
    "/app.js": (HERE / "app.js", "text/javascript; charset=utf-8"),
    "/instrument.woff2": (HERE / "media/instrument-sans.woff2", "font/woff2"),
    "/favicon.svg": (HERE / "media/favicon.svg", "image/svg+xml"),
}
POLICY = ("default-src 'none'; script-src 'self'; style-src 'self'; font-src 'self'; "
          "connect-src 'self'; img-src 'self'; frame-ancestors 'none'; base-uri 'none'; form-action 'none'")


def command(store, data, demo):
    action = field(data, "action")
    if action == "list":
        return dict(rows=store.summary(), cards=store.cards, demo=demo, templates=bool(store.templates))
    if action == "view":
        return store.view(field(data, "id"))
    if action == "history":
        rev = data.get("rev")
        if type(rev) is not int or not 0 < rev < 2**32:
            raise Invalid("請選擇快照。")
        with store.conn() as db:
            return {"snapshot": store.get(db, field(data, "id"), rev)}
    if action == "export":
        return store.export({k: v for k, v in data.items() if k != "action"})
    key = store.save(data)
    return {"id": key}


class LocalServer(ThreadingHTTPServer):
    def __init__(self, store, demo=False):
        super().__init__(("127.0.0.1", 0), Handler)
        self.store, self.demo = store, demo
        self.host = "127.0.0.1:" + str(self.server_port)
        self.secret = secrets.token_urlsafe(32)

    def get_request(self):
        sock, addr = super().get_request()
        sock.settimeout(8)
        return sock, addr

    def handle_error(self, request, client_address):
        # Never send exceptions or request contents to logs.
        pass


class Handler(BaseHTTPRequestHandler):
    def log_message(self, *args):
        pass

    def send_error(self, code, *args, **kwargs):
        self.respond(code)

    def respond(self, code, body=b"", kind="text/plain"):
        self.send_response(code)
        self.send_header("Content-Type", kind)
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store, private")
        self.send_header("X-Content-Type-Options", "nosniff")
        self.send_header("Referrer-Policy", "no-referrer")
        self.send_header("Content-Security-Policy", POLICY)
        self.send_header("Cross-Origin-Resource-Policy", "same-origin")
        self.end_headers()
        self.wfile.write(body)

    def allowed(self):
        return self.headers.get_all("Host") == [self.server.host]

    def do_GET(self):
        if not self.allowed() or self.path not in ASSETS:
            return self.respond(404)
        path, kind = ASSETS[self.path]
        if not path.is_file() or path.resolve() != path:
            return self.respond(404)
        self.respond(200, path.read_bytes(), kind)

    def reply(self, status, obj):
        self.respond(status, json.dumps(obj, ensure_ascii=False).encode(), "application/json")

    def authorize_api(self):
        return (self.allowed() and self.headers.get_all("Origin") == ["http://" + self.server.host] and
                secrets.compare_digest(self.headers.get("X-Workspace", "").encode(), self.server.secret.encode()))

    def execute(self, data):
        return command(self.server.store, data, self.server.demo)

    def do_POST(self):
        if self.path != "/api" or not self.authorize_api():
            return self.respond(403)
        if (self.headers.get_content_type() != "application/json" or "Transfer-Encoding" in self.headers or
                len(self.headers.get_all("Content-Length", [])) != 1):
            return self.respond(415)
        try:
            size = int(self.headers.get("Content-Length", "0"))
            if not 0 < size <= 512000:
                raise Invalid("資料大小超出限制。")
            data = json.loads(self.rfile.read(size).decode("utf-8"))
            if not isinstance(data, dict):
                raise Invalid("需要表單物件。")
        except (ValueError, RecursionError):
            return self.reply(400, {"error": "請確認表單格式與長度。"})
        try:
            result = self.execute(data)
        except Invalid as exc:
            return self.reply(409, dict(error=str(exc), duplicate=exc.duplicate))
        except Exception:
            return self.reply(500, {"error": "無法完成操作，請核對本機目錄權限並重新開啟確認狀態。"})
        self.reply(200, result)


def run(folder, args):
    store = Workspace(folder, templates=args.templates)
    if args.demo:
        seed_demo(store)
    with LocalServer(store, args.demo) as server:
        opener = store.folder / f"open-{server.server_port}.html"
        # The fragment never appears in HTTP requests. The app immediately drops it.
        link = f"http://{server.host}/#{server.secret}"
        with opener.open("x", encoding="utf-8") as f:
            f.write('<!doctype html><meta charset=utf-8><meta name=referrer content=no-referrer>'
                    '<title>Career Workspace</title><script>location.replace(' + json.dumps(link) +
                    ')</script><p>請允許本機 JavaScript，並以一般瀏覽器開啟。</p>')
        try:
            print(opener.as_uri(), flush=True)
            if args.open:
                webbrowser.open(opener.as_uri())
            server.serve_forever()
        finally:
            opener.unlink(missing_ok=True)


def main():
    parser = argparse.ArgumentParser(description="私人求職工作台，僅監聽本機。Ctrl+C 結束。")
    parser.add_argument("--demo", action="store_true", help="使用獨立暫存資料，結束時移除")
    parser.add_argument("--open", action="store_true", help="啟動時開啟預設瀏覽器")
    parser.add_argument("--templates", type=Path, help="信任的本機 LaTeX 模板根目錄")
    args = parser.parse_args()
    os.umask(0o077)
    real = Path.home() / ".local" / "share" / "career-workspace-v1"
    try:
        with (TemporaryDirectory(prefix="career-demo-", dir="/tmp") if args.demo else nullcontext(real)) as folder:
            run(folder, args)
    except KeyboardInterrupt:
        pass
    except (Invalid, OSError) as exc:
        sys.exit(str(exc) if isinstance(exc, Invalid) else "啟動失敗，請檢查本機目錄權限和可用連接埠。")


if __name__ == "__main__":
    main()
