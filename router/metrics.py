"""Router metrics: sliding-window stats per backend, shadow counters, Prometheus text output."""
from __future__ import annotations

import os
import sys
import threading
import time
from collections import deque

ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
sys.path.insert(0, ROOT)

from common.util import percentile  # noqa: E402

BACKENDS = ("legacy", "new")
SHADOW_KEYS = ("compared", "mismatches", "total_mismatches", "dropped", "errors")


class Metrics:
    def __init__(self, max_events=200_000, clock=None):
        self._clock = clock or time.time
        self._lock = threading.Lock()
        self._events = deque(maxlen=max_events)  # (ts, backend, status, latency_ms)
        self._shadow = {k: 0 for k in SHADOW_KEYS}
        self._shadow_events = deque(maxlen=max_events)
        self._totals = {b: {"requests": 0, "errors": 0} for b in BACKENDS}

    def record(self, backend, status, latency_ms):
        with self._lock:
            self._events.append((self._clock(), backend, status, latency_ms))
            self._totals[backend]["requests"] += 1
            if status >= 500:
                self._totals[backend]["errors"] += 1

    def shadow_event(self, key, n=1):
        with self._lock:
            self._shadow[key] += n
            self._shadow_events.append((self._clock(), key, n))

    def reset(self):
        with self._lock:
            self._events.clear()
            self._shadow = {k: 0 for k in SHADOW_KEYS}
            self._shadow_events.clear()
            self._totals = {b: {"requests": 0, "errors": 0} for b in BACKENDS}

    def snapshot(self, window_s: float | None = None) -> dict:
        """Flat metric dict, e.g. {'new.p95_ms': 12.3, 'new.error_rate': 0.0, 'shadow.total_mismatches': 0}."""
        cutoff = self._clock() - window_s if window_s else 0
        with self._lock:
            events = [e for e in self._events if e[0] >= cutoff]
            shadow = {k: 0 for k in SHADOW_KEYS}
            for timestamp, key, n in self._shadow_events:
                if timestamp >= cutoff:
                    shadow[key] += n
        out = {"window_seconds": window_s or 0}
        for b in BACKENDS:
            rows = [e for e in events if e[1] == b]
            lat = [e[3] for e in rows]
            errs = sum(1 for e in rows if e[2] >= 500)
            out[f"{b}.count"] = len(rows)
            out[f"{b}.errors"] = errs
            out[f"{b}.error_rate"] = round(errs / len(rows), 6) if rows else 0.0
            out[f"{b}.p50_ms"] = round(percentile(lat, 50), 2)
            out[f"{b}.p95_ms"] = round(percentile(lat, 95), 2)
        total = out["legacy.count"] + out["new.count"]
        out["new.share"] = round(out["new.count"] / total, 4) if total else 0.0
        for k, v in shadow.items():
            out[f"shadow.{k}"] = v
        return out

    def prometheus(self) -> str:
        with self._lock:
            totals = {b: dict(v) for b, v in self._totals.items()}
            shadow = dict(self._shadow)
        snap = self.snapshot(60)
        lines = ["# TYPE router_requests_total counter"]
        for b, v in totals.items():
            lines.append(f'router_requests_total{{backend="{b}"}} {v["requests"]}')
        lines.append("# TYPE router_errors_total counter")
        for b, v in totals.items():
            lines.append(f'router_errors_total{{backend="{b}"}} {v["errors"]}')
        lines.append("# TYPE router_latency_p95_ms gauge")
        for b in BACKENDS:
            lines.append(f'router_latency_p95_ms{{backend="{b}"}} {snap[f"{b}.p95_ms"]}')
        lines.append("# TYPE router_shadow_total counter")
        for k, v in shadow.items():
            lines.append(f'router_shadow_total{{kind="{k}"}} {v}')
        return "\n".join(lines) + "\n"
