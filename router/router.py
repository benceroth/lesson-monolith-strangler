"""Weighted strangler router (stdlib reverse proxy) with header override, kill switch,
live-reloaded flags, shadow mirroring and metrics for the gate evaluator.

  python router/router.py --port 8080 --monolith http://127.0.0.1:9001 \
      --new-service http://127.0.0.1:9002 --flags flags/flags.yaml
"""
from __future__ import annotations

import argparse
import http.client
import json
import os
import random
import sys
import threading
import time
import urllib.parse
import uuid
from http.server import BaseHTTPRequestHandler

ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
sys.path.insert(0, ROOT)
sys.path.insert(0, os.path.dirname(__file__))

from common import miniyaml  # noqa: E402
from common.httpserver import QuietServer  # noqa: E402
from common.util import load_module  # noqa: E402
import metrics as metrics_mod  # noqa: E402
import routing  # noqa: E402

HOP_BY_HOP = {"connection", "keep-alive", "transfer-encoding", "te", "upgrade", "proxy-authorization",
              "proxy-authenticate", "trailers", "host", "content-length"}


class FlagStore:
    """Re-reads the flags file when it changes; keeps the last good config on parse/IO errors."""

    def __init__(self, path):
        self.path = path
        self._cfg = None
        self._mtime = None
        self._lock = threading.Lock()
        self.refresh(force=True)

    def refresh(self, force=False):
        try:
            mtime = os.stat(self.path).st_mtime_ns
            if not force and mtime == self._mtime:
                return
            cfg = miniyaml.load(self.path)
            assert "invoice_reads" in cfg
            with self._lock:
                self._cfg, self._mtime = cfg, mtime
        except (OSError, AssertionError, ValueError):
            if self._cfg is None:
                raise

    def get(self):
        self.refresh()
        return self._cfg


class RouterState:
    def __init__(self, a):
        self.monolith = a.monolith.rstrip("/")
        self.new = a.new_service.rstrip("/")
        self.flags = FlagStore(a.flags)
        self.metrics = metrics_mod.Metrics()
        self.rng = random.Random(a.seed)
        self.rng_lock = threading.Lock()
        mirror_mod = load_module("shadow/mirror/mirror.py")
        self.mirror = mirror_mod.Mirror(self.new, self.metrics, sink_path=a.shadow_sink)
        self.timeout = a.upstream_timeout

    def rolls(self):
        with self.rng_lock:
            return self.rng.uniform(0, 100), self.rng.uniform(0, 100)


def forward(base, method, path, headers, body, timeout):
    u = urllib.parse.urlsplit(base)
    conn = http.client.HTTPConnection(u.hostname, u.port, timeout=timeout)
    try:
        conn.request(method, path, body=body or None, headers=headers)
        r = conn.getresponse()
        return r.status, r.read()
    finally:
        conn.close()


def make_handler(state: RouterState):
    class Handler(BaseHTTPRequestHandler):
        def log_message(self, *args):
            pass

        def _reply(self, status, payload: bytes, extra=None, ctype="application/json"):
            self.send_response(status)
            self.send_header("Content-Type", ctype)
            self.send_header("Content-Length", str(len(payload)))
            for k, v in (extra or {}).items():
                self.send_header(k, v)
            self.end_headers()
            self.wfile.write(payload)

        def _admin(self, method, path, query):
            q = urllib.parse.parse_qs(query)
            if path == "/_router/health":
                return self._reply(200, b'{"status":"ok"}')
            if path == "/_router/metrics.json":
                window = float(q["window"][0]) if "window" in q else None
                return self._reply(200, json.dumps(state.metrics.snapshot(window)).encode())
            if path == "/metrics":
                return self._reply(200, state.metrics.prometheus().encode(), ctype="text/plain; version=0.0.4")
            if path == "/_router/state":
                return self._reply(200, json.dumps(state.flags.get()).encode())
            if method == "POST" and path == "/_router/metrics/reset":
                state.metrics.reset()
                return self._reply(200, b'{"reset":true}')
            self._reply(404, b'{"error":"unknown admin path"}')

        def _handle(self, method):
            path, _, query = self.path.partition("?")
            if path.startswith("/_router/") or path == "/metrics":
                return self._admin(method, path, query)
            length = int(self.headers.get("Content-Length") or 0)
            body = self.rfile.read(length) if length else b""
            headers = {k: v for k, v in self.headers.items() if k.lower() not in HOP_BY_HOP}
            request_id = self.headers.get("X-Request-Id") or uuid.uuid4().hex[:12]
            headers["X-Request-Id"] = request_id
            lower = {k.lower(): v for k, v in self.headers.items()}

            backend, reason, shadow = "legacy", "non-routed-path", False
            if method == "GET" and path.startswith(routing.ROUTED_PREFIX):
                roll, shadow_roll = state.rolls()
                sticky = routing.account_roll(lower)
                roll = roll if sticky is None else sticky
                backend, reason, shadow = routing.decide(state.flags.get(), lower, roll, shadow_roll)
            base = state.new if backend == "new" else state.monolith
            t0 = time.perf_counter()
            try:
                status, payload = forward(base, method, self.path, headers, body, state.timeout)
            except TimeoutError:
                status, payload = 504, b'{"error":"upstream timeout"}'
            except OSError:
                status, payload = 502, b'{"error":"upstream unavailable"}'
            ms = (time.perf_counter() - t0) * 1000
            if method == "GET" and path.startswith(routing.ROUTED_PREFIX):
                state.metrics.record(backend, status, ms)
            self._reply(status, payload, {
                "X-Backend": "invoice-service" if backend == "new" else "monolith",
                "X-Route-Reason": reason, "X-Request-Id": request_id})
            if shadow:
                state.mirror.submit(self.path, request_id, status, payload)

        def do_GET(self):
            self._handle("GET")

        def do_POST(self):
            self._handle("POST")

    return Handler


def main():
    p = argparse.ArgumentParser()
    p.add_argument("--port", type=int, default=8080)
    p.add_argument("--monolith", default="http://127.0.0.1:9001")
    p.add_argument("--new-service", default="http://127.0.0.1:9002")
    p.add_argument("--flags", default=os.path.join(ROOT, "flags", "flags.yaml"))
    p.add_argument("--shadow-sink", default=None, help="JSONL file for tokenized shadow pairs")
    p.add_argument("--seed", type=int, default=None)
    p.add_argument("--upstream-timeout", type=float, default=3.0)
    a = p.parse_args()
    state = RouterState(a)
    server = QuietServer((os.environ.get("NS_BIND_HOST", "127.0.0.1"), a.port), make_handler(state))
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        pass


if __name__ == "__main__":
    main()
