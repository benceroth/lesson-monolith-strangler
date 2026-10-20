"""Generate a deterministic shadow-mismatch report from synthetic invoices."""
from __future__ import annotations

import json
import os
import sys

ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", ".."))
sys.path.insert(0, ROOT)

from common import fixtures  # noqa: E402
from common.util import load_module  # noqa: E402

legacy = load_module("monolith/server.py")
new = load_module("invoice-service/server.py")
mirror = load_module("shadow/mirror/mirror.py")
compare = load_module("shadow/comparator/compare.py")


def main() -> int:
    pairs = []
    token_key = b"lesson-synthetic-report-key"
    for i in range(1, fixtures.INVOICE_COUNT + 1):
        path = f"/invoices/{fixtures.invoice_id(i)}"
        pairs.append({
            "path": path,
            "legacy": {"status": 200, "body": mirror.tokenize(legacy.render_legacy(i), token_key)},
            "shadow": {"status": 200, "body": mirror.tokenize(new.render_new(i, fixed=False), token_key)},
        })

    report = compare.build_report(pairs, compare.load_rules())
    sample_dir = os.path.join(os.path.dirname(__file__), "sample")
    os.makedirs(sample_dir, exist_ok=True)
    with open(os.path.join(sample_dir, "report.json"), "w", encoding="utf-8", newline="\n") as fh:
        json.dump(report, fh, indent=2)
        fh.write("\n")
    markdown = compare.render_markdown(report)
    with open(os.path.join(sample_dir, "report.md"), "w", encoding="utf-8", newline="\n") as fh:
        fh.write(markdown)
    print(markdown, end="")
    return 0 if report["critical_mismatching_invoices"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
