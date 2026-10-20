"""Shadow mirror: copies live GET requests to the new service, discards the shadow response
for the caller, tokenizes sensitive fields, and feeds the comparator.

Failure isolation: submit() never blocks (bounded queue; overflow is dropped and counted),
the shadow call has its own short timeout, and shadow failures only increment counters.
Only GET is ever mirrored; the services additionally reject X-Shadow writes with 409.
"""
from __future__ import annotations

import hashlib
import hmac
import json
import os
import queue
import sys
import threading
import time

ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", ".."))
sys.path.insert(0, ROOT)

from common.util import load_module, request  # noqa: E402

SENSITIVE_FIELDS = ("customerName", "customerEmail", "cardLast4")


def tokenize(doc, key: bytes):
    """Replace sensitive values with stable HMAC tokens (equal inputs -> equal tokens, so diffs still work)."""
    if not isinstance(doc, dict):
        return doc
    out = dict(doc)
    for f in SENSITIVE_FIELDS:
        if out.get(f) is not None:
            out[f] = "tok_" + hmac.new(key, str(out[f]).encode(), hashlib.sha256).hexdigest()[:12]
    return out


class Mirror:
    def __init__(self, target_base, metrics, sink_path=None, rules=None, token_key=None,
                 queue_size=256, workers=2, timeout=1.0):
        self.target = target_base.rstrip("/")
        self.metrics = metrics
        self.sink_path = sink_path
        self.timeout = timeout
        self.key = token_key or os.urandom(16)
        self.compare = load_module("shadow/comparator/compare.py")
        self.rules = rules if rules is not None else self.compare.load_rules()
        self.q = queue.Queue(maxsize=queue_size)
        self._sink_lock = threading.Lock()
        for _ in range(workers):
            threading.Thread(target=self._worker, daemon=True).start()

    def submit(self, path, request_id, legacy_status, legacy_body: bytes) -> bool:
        try:
            self.q.put_nowait((path, request_id, legacy_status, legacy_body))
            return True
        except queue.Full:
            self.metrics.shadow_event("dropped")
            return False

    def _worker(self):
        while True:
            item = self.q.get()
            try:
                self._process(*item)
            except Exception:
                self.metrics.shadow_event("errors")
            finally:
                self.q.task_done()

    def _process(self, path, request_id, legacy_status, legacy_body):
        t0 = time.perf_counter()
        try:
            status, _, body = request("GET", self.target + path,
                                      {"X-Shadow": "1", "X-Request-Id": request_id}, None, self.timeout)
        except OSError:
            self.metrics.shadow_event("errors")
            return
        shadow_ms = (time.perf_counter() - t0) * 1000
        pair = {
            "path": path,
            "legacy": {"status": legacy_status, "body": tokenize(_json(legacy_body), self.key)},
            "shadow": {"status": status, "body": tokenize(_json(body), self.key), "latency_ms": round(shadow_ms, 2)},
        }
        result = self.compare.compare_pair(pair, self.rules)
        self.metrics.shadow_event("compared")
        if not result["equal"]:
            self.metrics.shadow_event("mismatches")
        if any(d["critical"] and d["path"] in ("total", "subtotal", "tax") for d in result["diffs"]):
            self.metrics.shadow_event("total_mismatches")
        if self.sink_path:
            with self._sink_lock, open(self.sink_path, "a", encoding="utf-8") as fh:
                fh.write(json.dumps(pair) + "\n")

    def drain(self, timeout=10.0):
        deadline = time.time() + timeout
        while time.time() < deadline and self.q.unfinished_tasks:
            time.sleep(0.02)


def _json(raw: bytes):
    try:
        return json.loads(raw.decode())
    except ValueError:
        return None
