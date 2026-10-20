"""Northstar legacy monolith (teaching sample): invoices (read), pricing, payment capture (write)."""
from __future__ import annotations

import argparse
import json
import os
import sys

ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
sys.path.insert(0, ROOT)

from common import fixtures, pricing  # noqa: E402
from common.httpserver import serve  # noqa: E402
from common.util import load_module  # noqa: E402

capture_store = load_module("write-path/idempotency/capture_store.py")


def render_legacy(i: int) -> dict:
    """Legacy contract. Tax rounds HALF_UP; credit notes without jurisdiction report 'UNKNOWN'."""
    src = fixtures.source_invoice(i)
    calc = pricing.compute(src["lines"], src["taxRate"], pricing.ROUND_HALF_UP)
    return {
        "id": src["id"],
        "accountId": src["accountId"],
        "state": src["state"],
        "currency": src["currency"],
        "taxJurisdiction": src["jurisdiction"] or "UNKNOWN",
        "taxRate": float(src["taxRate"]),
        "lines": [{"sku": l["sku"], "qty": l["qty"], "unitPrice": str(pricing.money(l["unitPriceCents"]))}
                  for l in src["lines"]],
        "subtotal": str(calc["subtotal"]),
        "tax": str(calc["tax"]),
        "total": str(calc["total"]),
        "issuedAt": _iso_offset(src["issuedAtEpoch"]),
        "customerName": src["customerName"],
        "customerEmail": src["customerEmail"],
        "cardLast4": src["cardLast4"],
        "requestId": os.urandom(4).hex(),
        "servedBy": "monolith",
    }


def _iso_offset(epoch: int) -> str:
    import datetime as dt
    return dt.datetime.fromtimestamp(epoch, dt.timezone.utc).isoformat()  # ...+00:00


def build_routes(store, idempotency_default: bool):
    def routes(h, method, path, query, body):
        if path == "/health":
            return 200, {"status": "ok", "service": "monolith"}
        if method == "GET" and path.startswith("/invoices/"):
            n = fixtures.parse_invoice_id(path[len("/invoices/"):])
            return (200, render_legacy(n)) if n else (404, {"error": "invoice not found"})
        if method == "POST" and path == "/pricing/quote":
            req = json.loads(body or b"{}")
            rate = fixtures.JURISDICTIONS.get(req.get("jurisdiction"))
            if rate is None:
                return 422, {"error": "unknown jurisdiction"}
            from decimal import Decimal
            lines = [{"qty": int(l["qty"]), "unitPriceCents": int(l["unitPriceCents"])} for l in req["lines"]]
            calc = pricing.compute(lines, Decimal(rate), pricing.ROUND_HALF_UP)
            return 200, {k: str(v) for k, v in calc.items()}
        if method == "POST" and path == "/payments/capture":
            if h.headers.get("X-Shadow"):
                return 409, {"error": "shadow-marked writes are rejected"}
            req = json.loads(body or b"{}")
            key = h.headers.get("Idempotency-Key")
            use = idempotency_default
            try:
                result = store.capture(req["orderId"], req["amount"], req.get("currency", "EUR"), key, use)
            except capture_store.KeyConflict:
                return 422, {"error": "Idempotency-Key reused with a different payload"}
            return 200, result
        if method == "GET" and path == "/admin/ledger":
            return 200, store.stats()
        return None

    return routes


def main():
    p = argparse.ArgumentParser()
    p.add_argument("--port", type=int, default=9001)
    p.add_argument("--idempotency", choices=["on", "off"], default="on",
                   help="off reproduces a naive capture endpoint (used to demonstrate duplicates)")
    p.add_argument("--db", default=":memory:")
    p.add_argument("--provider-latency-ms", type=int, default=0)
    a = p.parse_args()
    store = capture_store.CaptureStore(a.db, a.provider_latency_ms / 1000)
    serve(a.port, build_routes(store, a.idempotency == "on"), "monolith")


if __name__ == "__main__":
    main()
