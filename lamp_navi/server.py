import json
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

STATIC = Path(__file__).resolve().parent / "static"


def make_handler(nav):
    class Handler(BaseHTTPRequestHandler):
        def log_message(self, *args):
            pass

        def _send(self, code, body, ctype):
            self.send_response(code)
            self.send_header("Content-Type", ctype)
            self.send_header("Cache-Control", "no-store")
            self.end_headers()
            self.wfile.write(body)

        def do_GET(self):
            path = self.path.split("?")[0]
            if path in ("/", "/index.html"):
                self._send(200, (STATIC / "index.html").read_bytes(), "text/html; charset=utf-8")
            elif path == "/api/state":
                self._send(200, json.dumps(nav.state(), ensure_ascii=False).encode("utf-8"),
                           "application/json; charset=utf-8")
            else:
                self._send(404, b"not found", "text/plain")

        def do_POST(self):
            if self.path == "/api/rebuild":
                nav.rebuild_menu()
                self._send(200, b"{}", "application/json")
            elif self.path == "/api/tables":
                try:
                    body = json.loads(self.rfile.read(int(self.headers.get("Content-Length") or 0)) or b"{}")
                    tables = body["tables"]
                    if not isinstance(tables, list):
                        raise ValueError
                except (ValueError, KeyError, TypeError):
                    self._send(400, b'{"error": "tables must be a list"}', "application/json")
                    return
                nav.set_active_tables([str(t) for t in tables])
                self._send(200, b"{}", "application/json")
            elif self.path == "/api/reload":
                nav.load()
                self._send(200, b"{}", "application/json")
            else:
                self._send(404, b"not found", "text/plain")

    return Handler


def serve(nav, port):
    httpd = ThreadingHTTPServer(("127.0.0.1", port), make_handler(nav))
    return httpd
