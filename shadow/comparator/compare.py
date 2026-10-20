"""Shadow comparator: field-level diff with tolerance rules and a finance-readable report.

Usage: python shadow/comparator/compare.py --pairs pairs.jsonl --out report-dir
"""
from __future__ import annotations

import argparse
import datetime as dt
import json
import os
import re
import sys
from collections import defaultdict
from decimal import Decimal, InvalidOperation

ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", ".."))
sys.path.insert(0, ROOT)

from common import miniyaml  # noqa: E402

DEFAULT_RULES = os.path.join(os.path.dirname(__file__), "rules.yaml")
MONEY_FIELDS = {"subtotal", "tax", "total"}


def load_rules(path=DEFAULT_RULES):
    return miniyaml.load(path)


def flatten(doc, prefix=""):
    out = {}
    if isinstance(doc, dict):
        for k, v in doc.items():
            out.update(flatten(v, f"{prefix}.{k}" if prefix else k))
    elif isinstance(doc, list):
        out[f"{prefix}.length"] = len(doc)
        for i, v in enumerate(doc):
            out.update(flatten(v, f"{prefix}[{i}]"))
    else:
        out[prefix] = doc
    return out


def norm_path(path):
    return re.sub(r"\[\d+\]", "[*]", path)


def _dec(v):
    try:
        return Decimal(str(v))
    except (InvalidOperation, ValueError):
        return None


def _instant(v):
    try:
        return dt.datetime.fromisoformat(str(v).replace("Z", "+00:00"))
    except ValueError:
        return None


def compare_documents(legacy: dict, new: dict, rules: dict) -> dict:
    """Returns {equal, diffs, tolerated, normalized, ignored}. 'equal' ignores tolerated/normalized."""
    ignore = set(rules.get("ignore") or [])
    stamps = set(rules.get("timestamps") or [])
    tol = rules.get("numeric_tolerance") or {}
    critical = set(rules.get("critical_fields") or [])
    threshold = Decimal(str(rules.get("rounding_threshold", 0.01)))
    a, b = flatten(legacy), flatten(new)
    diffs, tolerated, normalized = [], [], []
    for path in sorted(set(a) | set(b)):
        n = norm_path(path)
        if n in ignore:
            continue
        va, vb = a.get(path), b.get(path)
        if va == vb:
            continue
        if n in stamps:
            ia, ib = _instant(va), _instant(vb)
            if ia is not None and ia == ib:
                normalized.append({"path": path, "legacy": va, "new": vb, "rule": "timestamp"})
                continue
        if n in tol:
            da, db = _dec(va), _dec(vb)
            if da is not None and db is not None:
                delta = abs(da - db)
                if delta <= Decimal(str(tol[n])):
                    bucket = tolerated if delta else normalized
                    bucket.append({"path": path, "legacy": va, "new": vb, "rule": f"numeric<={tol[n]}"})
                    continue
        if va is None or vb is None:
            category = "null-handling"
        elif n in MONEY_FIELDS and _dec(va) is not None and _dec(vb) is not None \
                and abs(_dec(va) - _dec(vb)) <= threshold:
            category = "rounding"
        else:
            category = "value"
        entry = {"path": path, "legacy": va, "new": vb, "category": category, "critical": n in critical}
        if category == "rounding":
            entry["delta"] = str(_dec(vb) - _dec(va))
        diffs.append(entry)
    return {"equal": not diffs, "diffs": diffs, "tolerated": tolerated, "normalized": normalized}


def compare_pair(pair: dict, rules: dict) -> dict:
    l, s = pair["legacy"], pair["shadow"]
    if l["status"] != s["status"]:
        diff = {"path": "(http status)", "legacy": l["status"], "new": s["status"],
                "category": "status", "critical": True}
        return {"equal": False, "diffs": [diff], "tolerated": [], "normalized": []}
    if l["status"] != 200:
        return {"equal": True, "diffs": [], "tolerated": [], "normalized": []}
    return compare_documents(l["body"], s["body"], rules)


def build_report(pairs, rules):
    by_category = defaultdict(lambda: {"fields": defaultdict(int), "invoices": set(), "sum_delta": Decimal("0")})
    mismatching, critical_ids = set(), set()
    tolerated_n = normalized_n = 0
    for p in pairs:
        r = compare_pair(p, rules)
        tolerated_n += len(r["tolerated"])
        normalized_n += len(r["normalized"])
        inv = (p["legacy"].get("body") or {}).get("id") or p.get("path")
        for d in r["diffs"]:
            c = by_category[d["category"]]
            c["fields"][norm_path(d["path"])] += 1
            c["invoices"].add(inv)
            if "delta" in d:
                c["sum_delta"] += Decimal(d["delta"])
            mismatching.add(inv)
            if d["critical"]:
                critical_ids.add(inv)
    categories = {
        name: {"invoices": len(v["invoices"]), "fields": dict(v["fields"]), "net_delta": str(v["sum_delta"]),
               "invoice_ids": sorted(v["invoices"])}
        for name, v in by_category.items()}
    return {
        "pairs_compared": len(pairs),
        "pairs_identical_after_rules": len(pairs) - len(mismatching),
        "mismatching_invoices": sorted(mismatching),
        "critical_mismatching_invoices": sorted(critical_ids),
        "tolerated_field_diffs": tolerated_n,
        "normalized_field_diffs": normalized_n,
        "categories": categories,
    }


def finance_summary(report: dict) -> list[str]:
    lines = []
    for name, c in sorted(report["categories"].items()):
        fields = ", ".join(f"{f} ({n})" for f, n in sorted(c["fields"].items()))
        if name == "rounding":
            lines.append(f"Rounding: tax/total differ by 0.01 on {c['invoices']} invoices "
                         f"(net EUR {c['net_delta']}). Fields: {fields}.")
        elif name == "null-handling":
            lines.append(f"Null handling: {c['invoices']} invoices where one side has no value "
                         f"(legacy 'UNKNOWN' vs null). Fields: {fields}.")
        else:
            lines.append(f"{name}: {c['invoices']} invoices. Fields: {fields}.")
    return lines or ["No mismatches after tolerance rules."]


def render_markdown(report: dict) -> str:
    out = ["# Shadow comparison report", "",
           f"- Pairs compared: **{report['pairs_compared']}**",
           f"- Identical after rules: **{report['pairs_identical_after_rules']}**",
           f"- Invoices with mismatches: **{len(report['mismatching_invoices'])}** "
           f"(critical: {len(report['critical_mismatching_invoices'])})",
           f"- Normalized (timestamp/format) diffs: {report['normalized_field_diffs']}; "
           f"tolerated numeric diffs: {report['tolerated_field_diffs']}", "", "## For finance", ""]
    out += [f"- {s}" for s in finance_summary(report)]
    out += ["", "## Categories", "", "| Category | Invoices | Fields |", "|---|---|---|"]
    for name, c in sorted(report["categories"].items()):
        out.append(f"| {name} | {c['invoices']} | {', '.join(sorted(c['fields']))} |")
    return "\n".join(out) + "\n"


def read_pairs(path):
    with open(path, "r", encoding="utf-8") as fh:
        return [json.loads(l) for l in fh if l.strip()]


def main():
    p = argparse.ArgumentParser()
    p.add_argument("--pairs", required=True)
    p.add_argument("--rules", default=DEFAULT_RULES)
    p.add_argument("--out", required=True)
    a = p.parse_args()
    report = build_report(read_pairs(a.pairs), load_rules(a.rules))
    os.makedirs(a.out, exist_ok=True)
    with open(os.path.join(a.out, "report.json"), "w", encoding="utf-8") as fh:
        json.dump(report, fh, indent=2)
    md = render_markdown(report)
    with open(os.path.join(a.out, "report.md"), "w", encoding="utf-8") as fh:
        fh.write(md)
    print(md)
    return 1 if report["critical_mismatching_invoices"] else 0


if __name__ == "__main__":
    sys.exit(main())
