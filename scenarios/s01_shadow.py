"""Scenario 01 - shadow first: a planted discrepancy is found before any user is affected."""
from __future__ import annotations

import json
import os
import sys

sys.path.insert(0, os.path.dirname(__file__))
from harness import ROOT, Check, Stack, run_script, wait_until  # noqa: E402

sys.path.insert(0, ROOT)
from common import fixtures  # noqa: E402
from common.util import get_json, load_module, request  # noqa: E402

flagctl = load_module("flags/flagctl.py")


def planted_expected():
    """Independent ground truth: invoices where legacy and v1 rendering really differ in money/jurisdiction."""
    legacy = load_module("monolith/server.py")
    new = load_module("invoice-service/server.py")
    rounding, nulls = set(), set()
    for i in range(1, fixtures.INVOICE_COUNT + 1):
        a, b = legacy.render_legacy(i), new.render_new(i, fixed=False)
        if a["tax"] != b["tax"]:
            rounding.add(a["id"])
        if a["taxJurisdiction"] != b["taxJurisdiction"]:
            nulls.add(a["id"])
    return rounding, nulls


def run() -> dict:
    chk = Check("01-shadow")
    with Stack("01-shadow") as st:
        st.monolith()
        st.invoice_service(fixed=False)
        flagctl.set_flag(st.flags, "new_service_weight_percent", 0)
        flagctl.set_flag(st.flags, "shadow_percent", 100)
        router = st.router()

        served_by = set()
        for i in range(1, fixtures.INVOICE_COUNT + 1):
            status, hdrs, body = request("GET", f"{router}/invoices/{fixtures.invoice_id(i)}")
            served_by.add(hdrs.get("x-backend"))
            assert status == 200
        chk.ok(served_by == {"monolith"}, "every user-facing response came from the monolith")

        def metrics():
            return get_json(f"{router}/_router/metrics.json")[1]

        wait_until(lambda: metrics()["shadow.compared"] + metrics()["shadow.dropped"]
                   >= fixtures.INVOICE_COUNT, timeout=15)
        m = metrics()
        chk.ok(m["new.count"] == 0, "the new service served 0 live requests (shadow only)")
        chk.ok(m["shadow.compared"] == fixtures.INVOICE_COUNT and m["shadow.dropped"] == 0,
               f"all {fixtures.INVOICE_COUNT} reads were mirrored and compared")

        raw = open(st.sink, encoding="utf-8").read()
        chk.ok("example.invalid" not in raw and "Synthetic Customer" not in raw,
               "sensitive fields are tokenized in the stored shadow pairs")

        out = os.path.join(st.dir, "report")
        code, text = run_script("shadow/comparator/compare.py", "--pairs", st.sink, "--out", out)
        report = json.load(open(os.path.join(out, "report.json"), encoding="utf-8"))
        rounding, nulls = planted_expected()
        found_round = set(report["categories"].get("rounding", {}).get("invoice_ids", []))
        found_null = set(report["categories"].get("null-handling", {}).get("invoice_ids", []))
        chk.ok(bool(rounding) and found_round == rounding,
               f"comparator found exactly the planted rounding set ({len(rounding)} invoices)")
        chk.ok(bool(nulls) and found_null == nulls,
               f"comparator found exactly the planted null-handling set ({len(nulls)} invoices)")
        chk.ok(set(report["mismatching_invoices"]) == rounding | nulls,
               "no other mismatches: timestamp format, taxRate float noise, request ids were normalized")
        chk.ok(report["normalized_field_diffs"] > 0 and report["tolerated_field_diffs"] > 0,
               "tolerance rules were exercised (timestamps normalized, taxRate noise tolerated)")
        chk.ok(code == 1, "comparator exits non-zero while critical mismatches exist")

        gate_code, gate_out = run_script("gates/evaluate.py", "--router", router, "--window", "300")
        chk.ok(gate_code == 1 and "FAIL" in gate_out and "invoice_total_mismatch" in gate_out,
               "the gate evaluator blocks promotion because totals mismatch")
        print(text)

        result = {
            "pairs_compared": report["pairs_compared"],
            "rounding_invoices": len(rounding),
            "null_handling_invoices": len(nulls),
            "users_affected": 0,
            "finance_summary": load_module("shadow/comparator/compare.py").finance_summary(report),
        }
    chk.finish()
    return result
