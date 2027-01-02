"""The offline app: a small web server that only this computer can reach."""

from __future__ import annotations

import json
import sys
import webbrowser
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from importlib import resources

from .api import handle

FILES = {
    "/": ("index.html", "text/html"),
    "/index.html": ("index.html", "text/html"),
    "/style.css": ("style.css", "text/css"),
    "/drone.html": ("drone.html", "text/html"),
    "/drone-parts.html": ("drone-parts.html", "text/html"),
    "/drone.js": ("drone.js", "text/javascript"),
    "/app.js": ("app.js", "text/javascript"),
    "/engine.js": ("engine.js", "text/javascript"),
    "/chat.js": ("chat.js", "text/javascript"),
    "/feedback.js": ("feedback.js", "text/javascript"),
}
LIMIT = 1_000_000  # bytes; far more than any robot description


class Handler(BaseHTTPRequestHandler):
    def _send(self, status: int, kind: str, body: bytes) -> None:
        self.send_response(status)
        self.send_header("Content-Type", f"{kind}; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        self.send_header("X-Content-Type-Options", "nosniff")
        self.end_headers()
        self.wfile.write(body)

    def _local(self) -> bool:
        """Refuse other host names, so a web page elsewhere cannot reach the app."""
        port = self.server.server_address[1]
        return self.headers.get("Host") in (f"127.0.0.1:{port}", f"localhost:{port}")

    def do_GET(self) -> None:
        path = self.path.split("?", 1)[0]
        if not self._local():
            self._send(403, "text/plain", b"forbidden")
        elif path == "/config.js":
            self._send(200, "text/javascript", b'window.PP_CONFIG = {mode: "local"};\n')
        elif path in FILES:
            name, kind = FILES[path]
            body = resources.files(__package__).joinpath("web", name).read_bytes()
            self._send(200, kind, body)
        else:
            self._send(404, "text/plain", b"not found")

    def do_POST(self) -> None:
        kind = self.headers.get("Content-Type", "")
        length = self.headers.get("Content-Length", "")
        # Another site cannot send JSON here without permission, which is never given.
        if not self._local() or not kind.startswith("application/json"):
            return self._send(403, "text/plain", b"forbidden")
        if not self.path.startswith("/api/") or not length.isdigit() or int(length) > LIMIT:
            return self._send(400, "text/plain", b"bad request")
        try:
            payload = json.loads(self.rfile.read(int(length)) or b"{}")
        except (ValueError, RecursionError):
            return self._send(400, "text/plain", b"bad request")
        body = json.dumps(handle(self.path[5:], payload), default=str)
        self._send(200, "application/json", body.encode())

    def log_message(self, *args: object) -> None:
        pass  # keep the terminal quiet


class Server(ThreadingHTTPServer):
    # On Windows, "reusing" an address lets two apps listen on the same port.
    allow_reuse_address = sys.platform != "win32"


def make_server(port: int) -> ThreadingHTTPServer:
    try:
        return Server(("127.0.0.1", port), Handler)
    except OSError:  # port in use: take any free one
        return Server(("127.0.0.1", 0), Handler)


def serve(port: int, open_browser: bool) -> None:
    with make_server(port) as server:
        url = f"http://127.0.0.1:{server.server_address[1]}/"
        print(f"PowerPreflight is running at {url}\nPress Ctrl+C to stop.", flush=True)
        if open_browser:
            webbrowser.open(url)
        try:
            server.serve_forever()
        except KeyboardInterrupt:
            print("\nStopped.")
