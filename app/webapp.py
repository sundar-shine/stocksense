"""Local web dashboard (standard library only, no extra install needed).

    python -m app.webapp            -> http://127.0.0.1:8765

Pages: Overview, Products (click a product for sold / revenue / forecast), Ask the assistant,
Upload. Only the ACTIVE uploaded dataset is shown (see app/workspace.py).

NOTE: this local app has no login. It is meant for one person on their own computer.
For a shared deployment put it behind company sign-in (docs/security.md).
"""
from __future__ import annotations

import json
import mimetypes
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, urlparse

from app import assistant
from app.analytics import Engine
from app.ingestion import IngestionError
from app.workspace import Workspace

WEB_DIR = Path(__file__).resolve().parent.parent / "web"
MAX_UPLOAD = 50 * 1024 * 1024


class State:
    def __init__(self, folder=None):
        self.ws = Workspace(folder)
        self.lock = threading.RLock()
        self._engine = None
        self.version = 0

    def bump(self):
        self.version += 1
        self._engine = None

    def engine(self) -> Engine:
        with self.lock:
            if self._engine is None:
                self._engine = Engine(self.ws.db, self.ws.settings)
            return self._engine


def make_handler(state: State):
    class Handler(BaseHTTPRequestHandler):
        server_version = "KGITDash/1.0"

        def log_message(self, *a):  # quiet
            pass

        # ---------------------------------------------------------- helpers
        def _json(self, obj, code=200):
            body = json.dumps(obj, default=str).encode()
            self.send_response(code)
            self.send_header("Content-Type", "application/json; charset=utf-8")
            self.send_header("Content-Length", str(len(body)))
            self.send_header("Cache-Control", "no-store")
            self.end_headers()
            self.wfile.write(body)

        def _body(self) -> bytes:
            n = int(self.headers.get("Content-Length") or 0)
            if n > MAX_UPLOAD:
                raise IngestionError("File is too large (limit 50 MB)")
            return self.rfile.read(n)

        def _static(self, path):
            rel = "index.html" if path in ("/", "") else path.lstrip("/")
            f = (WEB_DIR / rel).resolve()
            if WEB_DIR not in f.parents or not f.is_file():
                self.send_error(404)
                return
            data = f.read_bytes()
            self.send_response(200)
            self.send_header("Content-Type", (mimetypes.guess_type(str(f))[0] or "application/octet-stream") + "; charset=utf-8")
            self.send_header("Content-Length", str(len(data)))
            self.end_headers()
            self.wfile.write(data)

        # ---------------------------------------------------------- routes
        def do_GET(self):
            u = urlparse(self.path)
            q = {k: v[0] for k, v in parse_qs(u.query).items()}
            try:
                if u.path == "/favicon.ico":
                    self.send_response(204)
                    self.end_headers()
                    return
                if not u.path.startswith("/api/"):
                    return self._static(u.path)
                with state.lock:
                    if u.path == "/api/state":
                        s = state.ws.summary()
                        s["shop_list"] = state.engine().shops() if s["has_data"] else []
                        return self._json(s)
                    if not state.ws.has_data:
                        return self._json({"error": "no_data"}, 409)
                    e = state.engine()
                    shop = q.get("shop") or None
                    if u.path == "/api/overview":
                        return self._json(e.overview(shop, int(q.get("days", 30))))
                    if u.path == "/api/products":
                        return self._json({"rows": e.product_rows(shop, int(q["days"]) if q.get("days") else None),
                                           "has_revenue": e.has_revenue, "has_stock": e.has_stock})
                    if u.path == "/api/product":
                        d = e.product_detail(q.get("sku", ""), shop, int(q.get("days", 30)))
                        return self._json(d) if d else self._json({"error": "unknown product"}, 404)
                self._json({"error": "not found"}, 404)
            except Exception as ex:  # keep the server alive, show a clear message
                self._json({"error": f"{type(ex).__name__}: {ex}"}, 500)

        def do_POST(self):
            u = urlparse(self.path)
            try:
                body = self._body()
                h = self.headers
                with state.lock:
                    if u.path == "/api/preview":
                        return self._json(state.ws.preview(body, h.get("X-File-Name", "upload.csv"), h.get("X-Sheet") or None, h.get("X-Dataset") or None))
                    if u.path == "/api/upload":
                        mapping = json.loads(h.get("X-Mapping") or "null") or None
                        res = state.ws.load(body, h.get("X-File-Name", "upload.csv"), h.get("X-Dataset") or None,
                                            mapping, h.get("X-Sheet") or None)
                        state.bump()
                        return self._json(res)
                    if u.path == "/api/sample":
                        res = state.ws.load_sample()
                        state.bump()
                        return self._json(res)
                    if u.path == "/api/clear":
                        state.ws.reset()
                        state.bump()
                        return self._json({"ok": True})
                    if u.path == "/api/settings":
                        d = json.loads(body or b"{}")
                        s = state.ws.set_settings(d.get("lead_time_days"), d.get("safety_days"))
                        state.bump()
                        return self._json(s)
                    if u.path == "/api/chat":
                        d = json.loads(body or b"{}")
                        return self._json(assistant.answer(d.get("question", ""), state.ws))
                self._json({"error": "not found"}, 404)
            except IngestionError as ex:
                self._json({"error": str(ex)}, 400)
            except Exception as ex:
                self._json({"error": f"{type(ex).__name__}: {ex}"}, 500)

    return Handler


def serve(host="127.0.0.1", port=8765, folder=None):
    state = State(folder)
    srv = ThreadingHTTPServer((host, port), make_handler(state))
    print(f"Dashboard running at http://{host}:{port}  (Ctrl+C to stop)")
    try:
        srv.serve_forever()
    except KeyboardInterrupt:
        pass
    return srv


if __name__ == "__main__":
    serve()
