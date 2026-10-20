"""New invoice-service: same contract as the monolith's GET /invoices/{id}, with planted differences.

Planted discrepancies (v1, the default):
  1. Tax rounding uses banker's rounding (HALF_EVEN) instead of the legacy HALF_UP.
  2. Credit notes without a tax jurisdiction return null instead of "UNKNOWN".
Harmless differences the comparator must normalize: timestamp format, float noise in taxRate,
per-request ids, and the servedBy marker.

--fixed (or INVOICE_SERVICE_FIXED=1) is "v2": the discrepancies are corrected.
Fault injection (POST /_admin/fault) simulates a degrading service for the rollback scenario.
"""
from __future__ import annotations

import argparse
import datetime as dt
import json
import os
import sys
import threading
import time

ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
sys.path.insert(0, ROOT)

from common import fixtures, pricing  # noqa: E402
from common.httpserver import serve  # noqa: E402


def render_new(i: int, fixed: bool) -> dict:
    src = fixtures.source_invoice(i)
    mode = pricing.ROUND_HALF_UP if fixed else pricing.ROUND_HALF_EVEN
    calc = pricing.compute(src["lines"], src["taxRate"], mode)
    jurisdiction = src["jurisdiction"] or ("UNKNOWN" if fixed else None)
    when = dt.datetime.fromtimestamp(src["issuedAtEpoch"], dt.timezone.utc)
    return {
        "id": src["id"],
        "accountId": src["accountId"],
        "state": src["state"],
        "currency": src["currency"],
        "taxJurisdiction": jurisdiction,
        "taxRate": float(src["taxRate"]) + 1e-9,  # float noise inside the comparator tolerance
        "lines": [{"sku": l["sku"], "qty": l["qty"], "unitPrice": f"{pricing.money(l['unitPriceCents']):.2f}"}
                  for l in src["lines"]],
        "subtotal": str(calc["subtotal"]),
        "tax": str(calc["tax"]),
        "total": str(calc["total"]),
        "issuedAt": when.strftime("%Y-%m-%dT%H:%M:%SZ"),
        "customerName": src["customerName"],
        "customerEmail": src["customerEmail"],
        "cardLast4": src["cardLast4"],
        "requestId": os.urandom(4).hex(),
        "servedBy": "invoice-service",
    }


def build_routes(fixed: bool):
    fault = {"delay_ms": 0, "error_rate": 0.0}
    counter = {"n": 0}
    lock = threading.Lock()

    def routes(h, method, path, query, body):
        if path == "/health":
            return 200, {"status": "ok", "service": "invoice-service", "fixed": fixed}
        if method == "POST" and path == "/_admin/fault":
            fault.update(json.loads(body or b"{}"))
            return 200, dict(fault)
        if method == "GET" and path.startswith("/invoices/"):
            if fault["delay_ms"]:
                time.sleep(fault["delay_ms"] / 1000)
            if fault["error_rate"]:
                with lock:
                    counter["n"] += 1
                    n = counter["n"]
                if (n * 0.6180339887) % 1 < fault["error_rate"]:  # deterministic pseudo-random
                    return 503, {"error": "injected fault"}
            n = fixtures.parse_invoice_id(path[len("/invoices/"):])
            return (200, render_new(n, fixed)) if n else (404, {"error": "invoice not found"})
        if method == "POST" and h.headers.get("X-Shadow"):
            return 409, {"error": "shadow-marked writes are rejected"}
        return None

    return routes


def main():
    p = argparse.ArgumentParser()
    p.add_argument("--port", type=int, default=9002)
    p.add_argument("--fixed", action="store_true", default=os.environ.get("INVOICE_SERVICE_FIXED") == "1")
    a = p.parse_args()
    serve(a.port, build_routes(a.fixed), "invoice-service")


if __name__ == "__main__":
    main()
