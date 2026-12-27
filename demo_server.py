"""Static demo shim — serves the built frontend and proxies /api/* to the
local backend on :8000. Exists so an unzipped copy shows the UI without
Node: `python demo_server.py` next to frontend/dist/.

Browser-facing /api paths MUST stay relative (the browser is not the
sandbox); the proxy is what glues the static SPA to the API.
"""

from __future__ import annotations

import http.server
import json
import os
import sys
import socketserver
import urllib.request
from pathlib import Path

DIST = Path(__file__).parent / "frontend" / "dist"
BACKEND = "http://127.0.0.1:8000"
PORT = int(os.environ.get("PORT", "5173"))


class Handler(http.server.SimpleHTTPRequestHandler):
    def __init__(self, *a, **kw):
        super().__init__(*a, directory=str(DIST), **kw)

    def _proxy(self, body: bytes | None):
        req = urllib.request.Request(
            BACKEND + self.path,
            data=body,
            method=self.command,
            headers={
                k: v
                for k, v in self.headers.items()
                if k.lower() not in {"host", "content-length", "connection"}
            },
        )
        try:
            with urllib.request.urlopen(req, timeout=30) as resp:
                payload = resp.read()
                self.send_response(resp.status)
                for k, v in resp.headers.items():
                    if k.lower() in {"content-type"}:
                        self.send_header(k, v)
                self.end_headers()
                self.wfile.write(payload)
        except urllib.error.HTTPError as exc:
            payload = exc.read()
            self.send_response(exc.code)
            self.send_header("Content-Type", exc.headers.get("Content-Type", "application/json"))
            self.end_headers()
            self.wfile.write(payload)
        except Exception as exc:  # backend down → honest 502, not a hang
            self.send_response(502)
            self.send_header("Content-Type", "application/json")
            self.end_headers()
            self.wfile.write(json.dumps({"detail": f"backend unreachable: {exc}"}).encode())

    def do_GET(self):
        if self.path.startswith("/api/"):
            self._proxy(None)
            return
        # SPA fallback: unknown paths serve index.html
        target = DIST / self.path.lstrip("/").split("?")[0]
        if not target.exists() and not self.path.startswith("/assets/"):
            self.path = "/index.html"
        super().do_GET()

    def do_POST(self):
        if self.path.startswith("/api/"):
            body = self.rfile.read(int(self.headers.get("Content-Length", 0)) or 0)
            self._proxy(body or None)
            return
        self.send_error(404)

    def do_PATCH(self):
        self.do_POST()

    def do_DELETE(self):
        self.do_POST()

    def log_message(self, fmt, *args):  # quieter demo logs
        pass


if __name__ == "__main__":
    socketserver.allow_reuse_address = True
    if not (DIST / "index.html").exists():
        sys.exit(
            f"frontend/dist/index.html missing — the UI bundle wasn't built/shipped.\n"
            f"  (zip ships it from 2026-11-09 onward; older unzips need:)\n"
            f"  cd frontend && npm install && npm run build"
        )
    with socketserver.ThreadingTCPServer(("0.0.0.0", PORT), Handler) as httpd:
        print(f"demo shim up on :{PORT} (api → {BACKEND})")
        httpd.serve_forever()
