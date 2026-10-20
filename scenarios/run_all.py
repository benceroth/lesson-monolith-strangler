"""Run scenarios 01-04 end to end and assert their outcomes.

  python scenarios/run_all.py            # all four
  python scenarios/run_all.py 01 03      # a subset

Writes scenarios/output/results.json (measured values for docs/risk-comparison.md).
Exit code 0 only if every assertion in every scenario passed.
"""
from __future__ import annotations

import json
import os
import sys
import time
import traceback

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
sys.path.insert(0, os.path.join(HERE, ".."))

import s01_shadow, s02_canary, s03_rollback, s04_write_path  # noqa: E402
from harness import OUTPUT  # noqa: E402

SCENARIOS = {"01": s01_shadow, "02": s02_canary, "03": s03_rollback, "04": s04_write_path}


def main(argv):
    wanted = argv or list(SCENARIOS)
    os.makedirs(OUTPUT, exist_ok=True)
    results, failed = {}, []
    for key in wanted:
        mod = SCENARIOS[key]
        print(f"\n=== Scenario {key}: {mod.__doc__.splitlines()[0]}")
        t0 = time.time()
        try:
            results[key] = {"status": "pass", "seconds": round(time.time() - t0, 1), **mod.run()}
            results[key]["seconds"] = round(time.time() - t0, 1)
        except Exception as exc:
            traceback.print_exc()
            failed.append(key)
            results[key] = {"status": "fail", "error": str(exc)}
    with open(os.path.join(OUTPUT, "results.json"), "w", encoding="utf-8") as fh:
        json.dump(results, fh, indent=2)
    print("\n=== Summary")
    for key, r in results.items():
        print(f"  scenario {key}: {r['status'].upper()}")
    if "03" in results and results["03"]["status"] == "pass":
        print(f"  measured time-to-rollback: {results['03']['time_to_rollback_s']}s "
              f"(time-to-detect {results['03']['time_to_detect_s']}s)")
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
