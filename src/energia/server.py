"""Development server for the UI scaffold; not the production backend."""

import json
import logging
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import urlsplit

from energia import __version__

UI_ROOT = Path(__file__).with_name("ui")
ASSETS = {
    "/": ("index.html", "text/html; charset=utf-8"),
    "/assets/app.js": ("assets/app.js", "text/javascript; charset=utf-8"),
    "/assets/styles.css": ("assets/styles.css", "text/css; charset=utf-8"),
}


class DevelopmentHandler(BaseHTTPRequestHandler):
    def do_GET(self) -> None:
        self._respond(include_body=True)

    def do_HEAD(self) -> None:
        self._respond(include_body=False)

    def _respond(self, *, include_body: bool) -> None:
        path = urlsplit(self.path).path
        if path == "/api/health":
            body = json.dumps({"status": "ok", "service": "energia", "version": __version__}).encode()
            content_type = "application/json; charset=utf-8"
        elif path in ASSETS:
            filename, content_type = ASSETS[path]
            body = (UI_ROOT / filename).read_bytes()
        else:
            self.send_error(404)
            return
        self.send_response(200)
        self.send_header("Content-Type", content_type)
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        self.send_header("X-Content-Type-Options", "nosniff")
        self.end_headers()
        if include_body:
            self.wfile.write(body)

    def log_message(self, format: str, *args: object) -> None:
        logging.getLogger("energia.http").info("%s", format % args)


def create_server(host: str = "127.0.0.1", port: int = 8097) -> ThreadingHTTPServer:
    return ThreadingHTTPServer((host, port), DevelopmentHandler)
