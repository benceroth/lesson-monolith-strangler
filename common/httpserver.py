"""Minimal threaded JSON HTTP server base used by monolith and invoice-service."""
from __future__ import annotations

import json
import os
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer


class QuietServer(ThreadingHTTPServer):
    daemon_threads = True
    allow_reuse_address = True
    request_queue_size = 128


def make_handler(routes, served_by):
    """routes(handler, method, path, query, body_bytes) -> (status, obj) or None for 404."""

    class Handler(BaseHTTPRequestHandler):
        def log_message(self, *args):
            pass

        def _serve(self, method):
            length = int(self.headers.get("Content-Length") or 0)
            body = self.rfile.read(length) if length else b""
            path, _, query = self.path.partition("?")
            try:
                result = routes(self, method, path, query, body)
            except Exception as exc:  # surfaces as a 500 so error-rate gates can see it
                result = (500, {"error": type(exc).__name__})
            status, obj = result if result else (404, {"error": "not found"})
            payload = json.dumps(obj).encode()
            self.send_response(status)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(payload)))
            self.send_header("X-Served-By", served_by)
            self.end_headers()
            self.wfile.write(payload)

        def do_GET(self):
            self._serve("GET")

        def do_POST(self):
            self._serve("POST")

    return Handler


def serve(port, routes, served_by):
    host = os.environ.get("NS_BIND_HOST", "127.0.0.1")  # only the optional docker-compose path overrides this
    server = QuietServer((host, port), make_handler(routes, served_by))
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        pass
