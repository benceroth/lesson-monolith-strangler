"""Python load generator (replaces k6 for the no-Docker path).

  python load/loadgen.py --url http://127.0.0.1:8080 --profile steady --requests 500

Profiles:
  steady     uniform invoice ids, moderate concurrency
  month-end  hot set of 20 invoices (finance pulling the same statements), higher concurrency
  promo      concurrency ramps up in three bursts
"""
from __future__ import annotations

import argparse
import json
import os
import random
import sys
import threading
import time

ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
sys.path.insert(0, ROOT)

from common import fixtures  # noqa: E402
from common.util import percentile, request  # noqa: E402

PROFILES = {
    "steady": {"workers": [8], "hot_set": None},
    "month-end": {"workers": [16], "hot_set": 20},
    "promo": {"workers": [4, 16, 32], "hot_set": 60},
}


class Result:
    def __init__(self):
        self.latencies, self.statuses, self.backends = [], [], []
        self.lock = threading.Lock()

    def add(self, ms, status, backend):
        with self.lock:
            self.latencies.append(ms)
            self.statuses.append(status)
            self.backends.append(backend)

    def summary(self):
        n = len(self.statuses)
        errors = sum(1 for s in self.statuses if s >= 500 or s == 0)
        backends = {}
        for b in self.backends:
            backends[b] = backends.get(b, 0) + 1
        return {"requests": n, "errors": errors, "p50_ms": round(percentile(self.latencies, 50), 2),
                "p95_ms": round(percentile(self.latencies, 95), 2), "backends": backends}


def _fire(url, ids, rnd, headers, result):
    inv = fixtures.invoice_id(rnd.choice(ids))
    t0 = time.perf_counter()
    try:
        status, hdrs, _ = request("GET", f"{url}/invoices/{inv}", headers, None, 5.0)
        backend = hdrs.get("x-backend", "?")
    except OSError:
        status, backend = 0, "unreachable"
    result.add((time.perf_counter() - t0) * 1000, status, backend)


def run(url, profile="steady", requests=500, seed=1, headers=None, account_pool=None) -> Result:
    """Send `requests` invoice reads in total, split across the profile's concurrency stages."""
    prof = PROFILES[profile]
    rnd_master = random.Random(seed)
    hot = prof["hot_set"]
    ids = list(range(1, (hot or fixtures.INVOICE_COUNT) + 1))
    result = Result()
    stages = prof["workers"]
    per_stage = requests // len(stages)
    for workers in stages:
        counter = {"left": per_stage}
        lock = threading.Lock()

        def worker(wseed):
            rnd = random.Random(wseed)
            while True:
                with lock:
                    if counter["left"] <= 0:
                        return
                    counter["left"] -= 1
                h = dict(headers or {})
                if account_pool:
                    h["X-Account-Id"] = rnd.choice(account_pool)
                _fire(url, ids, rnd, h, result)

        threads = [threading.Thread(target=worker, args=(rnd_master.random(),)) for _ in range(workers)]
        for t in threads:
            t.start()
        for t in threads:
            t.join()
    return result


def run_for(url, seconds, workers=6, seed=1, headers=None, stop_event=None) -> Result:
    """Continuous load for a duration (used while gates are being polled)."""
    result, rnd_master = Result(), random.Random(seed)
    ids = list(range(1, fixtures.INVOICE_COUNT + 1))
    stop_at = time.time() + seconds

    def worker(wseed):
        rnd = random.Random(wseed)
        while time.time() < stop_at and not (stop_event and stop_event.is_set()):
            _fire(url, ids, rnd, headers or {}, result)

    threads = [threading.Thread(target=worker, args=(rnd_master.random(),)) for _ in range(workers)]
    for t in threads:
        t.start()
    for t in threads:
        t.join()
    return result


def main():
    p = argparse.ArgumentParser()
    p.add_argument("--url", default="http://127.0.0.1:8080")
    p.add_argument("--profile", choices=PROFILES, default="steady")
    p.add_argument("--requests", type=int, default=500)
    p.add_argument("--seed", type=int, default=1)
    a = p.parse_args()
    print(json.dumps(run(a.url, a.profile, a.requests, a.seed).summary(), indent=2))


if __name__ == "__main__":
    main()
