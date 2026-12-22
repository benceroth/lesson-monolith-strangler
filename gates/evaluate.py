"""Gate evaluator: reads router metrics (and the monolith ledger), exits non-zero if a gate fails.

  python gates/evaluate.py --router http://127.0.0.1:8080 [--monolith http://127.0.0.1:9001]
                           [--window 300] [--min-samples 20] [--strict] [--json]

Exit codes: 0 all gates pass, 1 at least one gate fails (or NO_DATA with --strict), 2 cannot read metrics.
"""
from __future__ import annotations

import argparse
import json
import os
import sys

ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
sys.path.insert(0, ROOT)

from common import miniyaml  # noqa: E402
from common.util import get_json  # noqa: E402

DEFAULT_GATES = os.path.join(ROOT, "gates", "gates.yaml")


def evaluate(cfg: dict, metrics: dict, min_samples: int, strict: bool = False) -> list[dict]:
    results = []
    have_traffic = metrics.get("new.count", 0) >= min_samples
    for name, g in cfg["gates"].items():
        value = metrics.get(g["metric"])
        limit = g.get("max")
        if "max_of" in g:
            limit = metrics.get(g["max_of"])
        if value is None or limit is None:
            status = "NO_DATA"
        elif g.get("needs_traffic") and not have_traffic:
            status = "NO_DATA"
        elif g.get("samples_metric") and metrics.get(g["samples_metric"], 0) < min_samples:
            status = "NO_DATA"
        else:
            status = "PASS" if value <= limit else "FAIL"
        if status == "NO_DATA" and strict:
            status = "FAIL"
        results.append({"gate": name, "metric": g["metric"], "value": value, "limit": limit, "status": status})
    return results


def collect(router, monolith, window):
    status, metrics = get_json(f"{router}/_router/metrics.json" + (f"?window={window}" if window else ""))
    if status != 200:
        raise OSError(f"router metrics returned {status}")
    if monolith:
        _, ledger = get_json(f"{monolith}/admin/ledger")
        for k, v in ledger.items():
            metrics[f"ledger.{k}"] = v
    return metrics


def main(argv=None):
    p = argparse.ArgumentParser()
    p.add_argument("--router", default="http://127.0.0.1:8080")
    p.add_argument("--monolith")
    p.add_argument("--gates", default=DEFAULT_GATES)
    p.add_argument("--window", type=float)
    p.add_argument("--min-samples", type=int)
    p.add_argument("--strict", action="store_true", help="treat any missing required evidence as a failure")
    p.add_argument("--json", action="store_true")
    a = p.parse_args(argv)
    cfg = miniyaml.load(a.gates)
    try:
        metrics = collect(a.router, a.monolith, a.window or cfg.get("window_seconds"))
    except OSError as exc:
        print(f"cannot read metrics: {exc}", file=sys.stderr)
        return 2
    results = evaluate(cfg, metrics, a.min_samples if a.min_samples is not None else cfg.get("min_samples", 20),
                       a.strict)
    if a.json:
        print(json.dumps({"results": results, "metrics": metrics}, indent=2))
    else:
        for r in results:
            print(f"{r['status']:8} {r['gate']:24} {r['metric']}={r['value']} (limit {r['limit']})")
    return 1 if any(r["status"] == "FAIL" for r in results) else 0


if __name__ == "__main__":
    sys.exit(main())
