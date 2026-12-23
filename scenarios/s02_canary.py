"""Scenario 02 - canary at 1% after the planted discrepancy is fixed (v2); gates pass."""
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
loadgen = load_module("load/loadgen.py")


def run() -> dict:
    chk = Check("02-canary-1pct")
    with Stack("02-canary-1pct") as st:
        st.monolith()
        st.invoice_service(fixed=True)
        flagctl.set_flag(st.flags, "new_service_weight_percent", 0)
        flagctl.set_flag(st.flags, "shadow_percent", 100)
        router = st.router(seed=7)

        def metrics():
            return get_json(f"{router}/_router/metrics.json")[1]

        # 1. re-shadow v2: the report must now be clean
        for i in range(1, fixtures.INVOICE_COUNT + 1):
            request("GET", f"{router}/invoices/{fixtures.invoice_id(i)}")
        wait_until(lambda: metrics()["shadow.compared"] >= fixtures.INVOICE_COUNT, timeout=15)
        out = os.path.join(st.dir, "report")
        code, _ = run_script("shadow/comparator/compare.py", "--pairs", st.sink, "--out", out)
        report = json.load(open(os.path.join(out, "report.json"), encoding="utf-8"))
        chk.ok(code == 0 and report["mismatching_invoices"] == [],
               f"shadow of fixed service v2: 0 mismatches in {report['pairs_compared']} pairs")

        # 2. routing rules
        flagctl.set_flag(st.flags, "new_service_weight_percent", 1)
        flagctl.set_flag(st.flags, "shadow_percent", 20)
        fin = [request("GET", f"{router}/invoices/INV-000050", {"X-Account-Id": "acct-fin-001"})[1]["x-backend"]
               for _ in range(40)]
        chk.ok(set(fin) == {"monolith"}, "finance reconciliation accounts are excluded from the canary")
        cohort = [request("GET", f"{router}/invoices/INV-000001", {"X-Internal-User": "true"})[1]["x-backend"]
                  for _ in range(20)]
        chk.ok(set(cohort) == {"invoice-service"}, "internal cohort is served by the new service")
        ov = request("GET", f"{router}/invoices/INV-000001", {"X-Route-Override": "new"})[1]["x-backend"]
        ov2 = request("GET", f"{router}/invoices/INV-000001", {"X-Route-Override": "legacy",
                                                                "X-Internal-User": "true"})[1]["x-backend"]
        chk.ok(ov == "invoice-service" and ov2 == "monolith", "X-Route-Override header wins over weights and cohort")

        accounts = [f"acct-{n:03d}" for n in range(1, 1001)]
        routing = load_module("router/routing.py")
        canary = next(a for a in accounts if (routing.account_roll({"x-account-id": a}) or 0) < 1)
        control = next(a for a in accounts if (routing.account_roll({"x-account-id": a}) or 0) >= 1)
        seen = {a: {request("GET", f"{router}/invoices/INV-000001", {"X-Account-Id": a})[1]["x-backend"]
                    for _ in range(20)} for a in (canary, control)}
        chk.ok(seen == {canary: {"invoice-service"}, control: {"monolith"}},
               "each account stays on one backend for the whole canary step")

        # 3. the 1% canary under the month-end profile
        get_json(f"{router}/_router/state")
        request("POST", f"{router}/_router/metrics/reset")
        res = loadgen.run(router, "month-end", 1500, seed=3, account_pool=accounts)
        s = res.summary()
        new_n = s["backends"].get("invoice-service", 0)
        share = new_n / s["requests"]
        print(f"  canary: {new_n}/{s['requests']} served by new service ({share:.2%})")
        chk.ok(s["errors"] == 0, "no errors during the canary run")
        chk.ok(0 < share <= 0.03, f"about 1% of reads reached the new service (observed {share:.2%})")

        # 4. gates (strict: needs traffic on the new path)
        wait_until(lambda: metrics()["shadow.compared"] > 0, timeout=10)
        gate_code, gate_out = run_script("gates/evaluate.py", "--router", router, "--monolith", st.urls["monolith"],
                                         "--window", "120", "--min-samples", "5", "--strict")
        print(gate_out)
        chk.ok(gate_code == 0, "all rollout gates pass at 1%")
        m = metrics()
        result = {"canary_requests": s["requests"], "served_by_new": new_n, "observed_share": round(share, 4),
                  "new_p95_ms": m["new.p95_ms"], "legacy_p95_ms": m["legacy.p95_ms"],
                  "shadow_compared": m["shadow.compared"], "shadow_total_mismatches": m["shadow.total_mismatches"]}
        chk.ok(m["shadow.total_mismatches"] == 0, "shadow totals during the canary: 0 mismatches")
    chk.finish()
    return result
