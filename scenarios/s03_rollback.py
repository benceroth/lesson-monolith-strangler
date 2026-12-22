"""Scenario 03 - a gate fails during the canary, the rollback script flips traffic back,
and time-to-rollback is measured."""
from __future__ import annotations

import json
import os
import sys
import threading
import time

sys.path.insert(0, os.path.dirname(__file__))
from harness import ROOT, Check, Stack, run_script, wait_until  # noqa: E402

sys.path.insert(0, ROOT)
from common.util import get_json, load_module, request  # noqa: E402

flagctl = load_module("flags/flagctl.py")
loadgen = load_module("load/loadgen.py")

MAX_TIME_TO_ROLLBACK_S = 5.0
MAX_TIME_TO_DETECT_S = 20.0


def run() -> dict:
    chk = Check("03-fail-gate-and-rollback")
    with Stack("03-fail-gate-and-rollback") as st:
        st.monolith()
        st.invoice_service(fixed=True)
        flagctl.set_flag(st.flags, "shadow_percent", 20)
        router = st.router(seed=11)
        gate_args = ["--router", router, "--monolith", st.urls["monolith"], "--window", "3",
                     "--min-samples", "5", "--strict", "--json"]

        ladder_args = ["--router", router, "--monolith", st.urls["monolith"], "--window", "60",
                       "--min-samples", "3", "--strict", "--json"]

        # healthy ladder
        for weight in (1, 5, 25):
            flagctl.set_flag(st.flags, "new_service_weight_percent", weight)
            request("POST", f"{router}/_router/metrics/reset")
            loadgen.run(router, "steady", 2000 if weight == 1 else 800, seed=weight)  # 1% needs volume for enough samples
            chk.ok(wait_until(lambda: get_json(f"{router}/_router/metrics.json")[1]["shadow.compared"] >= 3),
                   f"shadow evidence available at {weight}%")
            code, out = run_script("gates/evaluate.py", *ladder_args)
            chk.ok(code == 0, f"healthy new service passes gates at {weight}%")
            if code:
                print(out)

        # degrade at 25%
        request("POST", f"{router}/_router/metrics/reset")
        stop = threading.Event()
        bg = threading.Thread(target=loadgen.run_for, args=(router, 60), kwargs={"workers": 6, "stop_event": stop})
        bg.start()
        time.sleep(0.8)
        t_fault = time.perf_counter()
        request("POST", f"{st.urls['new']}/_admin/fault", None, {"delay_ms": 400, "error_rate": 0.1})

        failed_gates, detect_deadline = None, t_fault + MAX_TIME_TO_DETECT_S
        while time.perf_counter() < detect_deadline:
            code, out = run_script("gates/evaluate.py", *gate_args)
            if code == 1:
                failed_gates = [r["gate"] for r in json.loads(out)["results"] if r["status"] == "FAIL"]
                break
            time.sleep(0.25)
        t_detect = time.perf_counter()
        chk.ok(failed_gates is not None, f"a gate failed after degradation: {failed_gates}")
        chk.ok(bool(set(failed_gates or []) & {"p95_latency_ms", "error_rate", "error_vs_baseline"}),
               "degradation is detected by latency/error evidence, not just a missing-data gate")

        # rollback via the real script
        rb_code, _ = run_script("flags/flagctl.py", "--flags", st.flags, "rollback")
        t_cmd = time.perf_counter()

        consecutive, verified, probe_deadline = 0, False, t_cmd + 10
        while time.perf_counter() < probe_deadline:
            _, hdrs, _ = request("GET", f"{router}/invoices/INV-000007")
            consecutive = consecutive + 1 if hdrs["x-backend"] == "monolith" else 0
            if consecutive >= 30:
                verified = True
                break
        t_verified = time.perf_counter()
        stop.set()
        bg.join()

        time_to_detect = t_detect - t_fault
        time_to_rollback = t_verified - t_detect
        print(f"  time-to-detect   : {time_to_detect:.2f}s (fault injected -> gate failed)")
        print(f"  time-to-rollback : {time_to_rollback:.2f}s (gate failed -> 30 consecutive monolith responses)")
        chk.ok(rb_code == 0 and verified, "after rollback, requests are served by the monolith")
        chk.ok(time_to_rollback < MAX_TIME_TO_ROLLBACK_S, f"time-to-rollback {time_to_rollback:.2f}s < {MAX_TIME_TO_ROLLBACK_S}s")
        chk.ok(time_to_detect < MAX_TIME_TO_DETECT_S, f"time-to-detect {time_to_detect:.2f}s < {MAX_TIME_TO_DETECT_S}s")

        # post-rollback: 200 reads all on monolith, gates (non-strict) pass
        request("POST", f"{router}/_router/metrics/reset")
        res = loadgen.run(router, "steady", 200, seed=5)
        chk.ok(res.summary()["backends"] == {"monolith": 200}, "200 post-rollback reads: 100% monolith")
        code, _ = run_script("gates/evaluate.py", "--router", router, "--window", "30", "--min-samples", "5")
        chk.ok(code == 0, "non-strict rollback observation has no failed gates; no new-path evidence authorizes promotion")

        # manual stop beats everything
        flagctl.set_flag(st.flags, "new_service_weight_percent", 50)
        run_script("flags/flagctl.py", "--flags", st.flags, "kill")
        backends = {request("GET", f"{router}/invoices/INV-000003", {"X-Route-Override": "new"})[1]["x-backend"]
                    for _ in range(20)}
        chk.ok(backends == {"monolith"}, "kill switch overrides weight 50 and the override header")

        result = {"failed_gates": failed_gates, "time_to_detect_s": round(time_to_detect, 2),
                  "time_to_rollback_s": round(time_to_rollback, 2),
                  "rollback_cmd_s": round(t_cmd - t_detect, 2)}
    chk.finish()
    return result
