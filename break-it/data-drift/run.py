"""Break the sample by introducing a critical mismatch in replicated data."""
from __future__ import annotations

import os
import sys

ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", ".."))
sys.path.insert(0, ROOT)

from common.util import load_module  # noqa: E402

compare = load_module("shadow/comparator/compare.py")


def main() -> int:
    pair = {
        "path": "/invoices/INV-DRIFT-0001",
        "legacy": {"status": 200, "body": {"id": "INV-DRIFT-0001", "total": "100.00"}},
        "shadow": {"status": 200, "body": {"id": "INV-DRIFT-0001", "total": "99.00"}},
    }
    result = compare.compare_pair(pair, compare.load_rules())
    report = compare.build_report([pair], compare.load_rules())
    detected = (
        not result["equal"]
        and any(diff["path"] == "total" and diff["critical"] for diff in result["diffs"])
        and report["critical_mismatching_invoices"] == ["INV-DRIFT-0001"]
    )
    print("PASS: critical total drift detected before data ownership transfer" if detected
          else "FAIL: critical total drift was not detected")
    return 0 if detected else 1


if __name__ == "__main__":
    raise SystemExit(main())
