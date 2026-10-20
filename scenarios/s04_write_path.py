"""Scenario 04 - write path: retry storm with and without idempotency, shadow-write rejection,
and the transactional outbox vs a naive dual write."""
from __future__ import annotations

import os
import sys
import threading

sys.path.insert(0, os.path.dirname(__file__))
from harness import ROOT, Check, Stack  # noqa: E402

sys.path.insert(0, ROOT)
from common.util import get_json, load_module, request  # noqa: E402

outbox = load_module("write-path/outbox/outbox.py")
gates = load_module("gates/evaluate.py")

ORDERS, RETRIES = 20, 5


def retry_storm(base, with_key: bool):
    """Each order is submitted RETRIES times concurrently, like clients/gateways retrying after a timeout."""
    replays = []
    lock = threading.Lock()

    def fire(order):
        import json as _json
        headers = {"Idempotency-Key": f"cap-{order}"} if with_key else {}
        status, _, body = request("POST", f"{base}/payments/capture", headers,
                                  {"orderId": f"ORD-{order:04d}", "amount": "125.00", "currency": "EUR"})
        with lock:
            replays.append((status, _json.loads(body)))

    threads = [threading.Thread(target=fire, args=(o,)) for o in range(ORDERS) for _ in range(RETRIES)]
    for t in threads:
        t.start()
    for t in threads:
        t.join()
    return replays


def run() -> dict:
    chk = Check("04-write-path")
    with Stack("04-write-path") as st:
        naive = st.monolith("naive", idempotency="off")
        safe = st.monolith("safe", idempotency="on")

        r_off = retry_storm(naive, with_key=False)
        r_on = retry_storm(safe, with_key=True)
        led_off = get_json(f"{naive}/admin/ledger")[1]
        led_on = get_json(f"{safe}/admin/ledger")[1]
        print(f"  without idempotency: {led_off}")
        print(f"  with idempotency   : {led_on}")
        chk.ok(all(s == 200 for s, _ in r_off + r_on), "every retry received a successful response")
        chk.ok(led_off["captures"] == ORDERS * RETRIES and led_off["duplicate_captures"] == ORDERS * (RETRIES - 1),
               f"WITHOUT idempotency: {ORDERS} orders became {led_off['captures']} captures "
               f"({led_off['duplicate_captures']} duplicates)")
        chk.ok(led_on["captures"] == ORDERS and led_on["duplicate_captures"] == 0,
               f"WITH idempotency: {ORDERS} orders -> exactly {led_on['captures']} captures, 0 duplicates")
        replayed = sum(1 for _, b in r_on if b.get("replayed"))
        chk.ok(replayed == ORDERS * (RETRIES - 1), f"{replayed} retries were answered from the stored response")

        gate_cfg = gates.miniyaml.load(gates.DEFAULT_GATES)
        verdict_off = gates.evaluate(gate_cfg, {"ledger.duplicate_captures": led_off["duplicate_captures"]}, 0)
        verdict_on = gates.evaluate(gate_cfg, {"ledger.duplicate_captures": led_on["duplicate_captures"]}, 0)
        chk.ok(any(r["gate"] == "duplicate_captures" and r["status"] == "FAIL" for r in verdict_off),
               "gate 'duplicate_captures' fails for the naive endpoint")
        chk.ok(any(r["gate"] == "duplicate_captures" and r["status"] == "PASS" for r in verdict_on),
               "gate 'duplicate_captures' passes with idempotency keys")

        status, _, _ = request("POST", f"{safe}/payments/capture", {"Idempotency-Key": "cap-0"},
                               {"orderId": "ORD-0000", "amount": "999.00", "currency": "EUR"})
        chk.ok(status == 422, "reusing a key with a different payload is rejected (422)")
        status, _, _ = request("POST", f"{safe}/payments/capture", {"X-Shadow": "1", "Idempotency-Key": "shadow-1"},
                               {"orderId": "ORD-SHADOW", "amount": "1.00", "currency": "EUR"})
        chk.ok(status == 409 and get_json(f"{safe}/admin/ledger")[1]["captures"] == ORDERS,
               "a shadow-marked write is rejected and leaves no capture behind")

    # transactional outbox (in-process sqlite)
    lost_events = []
    naive_store = outbox.OutboxStore()
    try:
        naive_store.capture_dual_write("ORD-1", "10.00", lost_events.append, crash_before_publish=True)
    except outbox.SimulatedCrash:
        pass
    chk.ok(naive_store.counts()["captures"] == 1 and lost_events == [],
           "dual write: crash after commit => capture exists but its event is lost forever")

    store = outbox.OutboxStore()
    try:
        store.capture_with_outbox("ORD-2", "10.00", crash_inside_txn=True)
    except outbox.SimulatedCrash:
        pass
    chk.ok(store.counts() == {"captures": 0, "events": 0, "unpublished": 0},
           "outbox: crash inside the transaction => neither capture nor event")
    store.capture_with_outbox("ORD-3", "10.00")
    consumer = outbox.DedupingConsumer()
    try:
        store.relay_once(consumer, crash_after_publish=True)
    except outbox.SimulatedCrash:
        pass
    store.relay_once(consumer)
    chk.ok(consumer.deliveries == 2 and consumer.applied == 1 and store.counts()["unpublished"] == 0,
           "outbox: relay crash => at-least-once redelivery (2 deliveries), consumer applies it once")

    result = {"orders": ORDERS, "retries_per_order": RETRIES,
              "captures_without_idempotency": led_off["captures"],
              "duplicates_without_idempotency": led_off["duplicate_captures"],
              "captures_with_idempotency": led_on["captures"],
              "duplicates_with_idempotency": led_on["duplicate_captures"]}
    chk.finish()
    return result
