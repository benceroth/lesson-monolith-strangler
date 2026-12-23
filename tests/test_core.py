import unittest

import _paths  # noqa: F401
from common import fixtures, miniyaml
from common.util import load_module, percentile

routing = load_module("router/routing.py")
compare = load_module("shadow/comparator/compare.py")
gates = load_module("gates/evaluate.py")
legacy = load_module("monolith/server.py")
new = load_module("invoice-service/server.py")

FLAGS = {"invoice_reads": {"kill_switch": False, "new_service_weight_percent": 5, "shadow_percent": 20,
                           "internal_cohort_enabled": True, "internal_cohort_header": "X-Internal-User",
                           "override_header": "X-Route-Override", "exclude_accounts": ["acct-fin-001"]}}


class MiniYamlTests(unittest.TestCase):
    def test_repo_files_parse(self):
        flags = miniyaml.load(_path("flags", "flags.yaml"))
        self.assertEqual(flags["invoice_reads"]["exclude_accounts"], ["acct-fin-001", "acct-fin-002"])
        g = miniyaml.load(_path("gates", "gates.yaml"))
        self.assertEqual(g["gates"]["p95_latency_ms"]["max"], 250)
        self.assertEqual(g["gates"]["error_vs_baseline"]["max_of"], "legacy.error_rate")

    def test_scalars_and_comments(self):
        d = miniyaml.loads("a: true  # c\nb:\n  c: 1.5\n  d: [x, y]\ne: 'q # not comment'\n")
        self.assertEqual(d, {"a": True, "b": {"c": 1.5, "d": ["x", "y"]}, "e": "q # not comment"})


def _path(*parts):
    import os
    return os.path.join(_paths.ROOT, *parts)


class RoutingTests(unittest.TestCase):
    def decide(self, headers=None, roll=99.0, shadow=99.0, **over):
        cfg = {"invoice_reads": {**FLAGS["invoice_reads"], **over}}
        return routing.decide(cfg, headers or {}, roll, shadow)

    def test_weighted(self):
        self.assertEqual(self.decide(roll=4.9)[0], "new")
        self.assertEqual(self.decide(roll=5.0)[0], "legacy")

    def test_account_roll_is_sticky_and_proportional(self):
        rolls = {f"acct-{n}": routing.account_roll({"x-account-id": f"acct-{n}"}) for n in range(10_000)}
        self.assertTrue(all(0 <= r < 100 for r in rolls.values()))
        self.assertEqual(rolls["acct-7"], routing.account_roll({"x-account-id": "acct-7"}))
        self.assertAlmostEqual(sum(r < 5 for r in rolls.values()) / 100, 5, delta=1)
        self.assertIsNone(routing.account_roll({}))

    def test_shadow_only_for_legacy(self):
        self.assertTrue(self.decide(roll=50, shadow=10)[2])
        self.assertFalse(self.decide(roll=50, shadow=30)[2])
        self.assertFalse(self.decide(roll=1, shadow=1)[2])

    def test_kill_switch_beats_override_and_cohort(self):
        h = {"x-route-override": "new", "x-internal-user": "true"}
        self.assertEqual(self.decide(h, roll=0, kill_switch=True)[:2], ("legacy", "kill-switch"))

    def test_override_cohort_exclusion(self):
        self.assertEqual(self.decide({"x-route-override": "new"})[0], "new")
        self.assertEqual(self.decide({"x-internal-user": "true"})[0], "new")
        self.assertEqual(self.decide({"x-account-id": "acct-fin-001"}, roll=0)[:2], ("legacy", "excluded-account"))
        self.assertFalse(self.decide({"x-account-id": "acct-fin-001"}, shadow=0)[2])

    def test_zero_weight_is_rollback(self):
        self.assertEqual(self.decide(roll=0.0, new_service_weight_percent=0)[0], "legacy")


class ComparatorTests(unittest.TestCase):
    rules = compare.load_rules()

    def test_normalizes_timestamps_and_tolerates_float_noise(self):
        a, b = legacy.render_legacy(1), new.render_new(1, fixed=True)
        r = compare.compare_documents(a, b, self.rules)
        self.assertTrue(r["equal"], r["diffs"])
        self.assertTrue(r["normalized"] and r["tolerated"])

    def test_planted_discrepancies_detected_and_categorized(self):
        cats = {}
        for i in range(1, fixtures.INVOICE_COUNT + 1):
            r = compare.compare_documents(legacy.render_legacy(i), new.render_new(i, fixed=False), self.rules)
            for d in r["diffs"]:
                cats.setdefault(d["category"], set()).add(i)
        self.assertTrue(cats["rounding"])
        self.assertTrue(cats["null-handling"])
        self.assertEqual(set(cats), {"rounding", "null-handling"})

    def test_v2_has_no_discrepancies(self):
        for i in range(1, fixtures.INVOICE_COUNT + 1):
            r = compare.compare_documents(legacy.render_legacy(i), new.render_new(i, fixed=True), self.rules)
            self.assertTrue(r["equal"], (i, r["diffs"]))

    def test_value_mismatch_beyond_rounding_threshold(self):
        a = {"total": "10.00", "tax": "1.00"}
        b = {"total": "10.50", "tax": "1.00"}
        r = compare.compare_documents(a, b, self.rules)
        self.assertEqual(r["diffs"][0]["category"], "value")

    def test_status_mismatch(self):
        pair = {"legacy": {"status": 200, "body": {}}, "shadow": {"status": 500, "body": {}}}
        self.assertEqual(compare.compare_pair(pair, self.rules)["diffs"][0]["category"], "status")


class ContractTests(unittest.TestCase):
    def test_same_fields(self):
        self.assertEqual(set(legacy.render_legacy(3)), set(new.render_new(3, fixed=False)))

    def test_rounding_differs_on_a_tie(self):
        # subtotal 10.02 at 25% => tax 2.505: HALF_UP 2.51, HALF_EVEN 2.50
        from decimal import Decimal
        from common import pricing
        lines = [{"qty": 1, "unitPriceCents": 1002}]
        up = pricing.compute(lines, Decimal("0.25"), pricing.ROUND_HALF_UP)["tax"]
        even = pricing.compute(lines, Decimal("0.25"), pricing.ROUND_HALF_EVEN)["tax"]
        self.assertEqual((str(up), str(even)), ("2.51", "2.50"))


class GateTests(unittest.TestCase):
    cfg = miniyaml.load(_path("gates", "gates.yaml"))
    base = {"new.count": 50, "new.p95_ms": 100.0, "new.error_rate": 0.0, "legacy.error_rate": 0.0,
            "shadow.total_mismatches": 0, "shadow.compared": 50, "ledger.duplicate_captures": 0}

    def status(self, **over):
        res = gates.evaluate(self.cfg, {**self.base, **over}, 20)
        return {r["gate"]: r["status"] for r in res}

    def test_all_pass(self):
        self.assertTrue(all(s == "PASS" for s in self.status().values()))

    def test_each_gate_can_fail(self):
        self.assertEqual(self.status(**{"new.p95_ms": 251.0})["p95_latency_ms"], "FAIL")
        self.assertEqual(self.status(**{"new.error_rate": 0.006})["error_rate"], "FAIL")
        self.assertEqual(self.status(**{"new.error_rate": 0.001})["error_vs_baseline"], "FAIL")
        self.assertEqual(self.status(**{"shadow.total_mismatches": 1})["invoice_total_mismatch"], "FAIL")
        self.assertEqual(self.status(**{"ledger.duplicate_captures": 1})["duplicate_captures"], "FAIL")

    def test_no_traffic_is_no_data_unless_strict(self):
        res = gates.evaluate(self.cfg, {**self.base, "new.count": 0}, 20)
        self.assertEqual({r["status"] for r in res if r["gate"] == "p95_latency_ms"}, {"NO_DATA"})
        strict = gates.evaluate(self.cfg, {**self.base, "new.count": 0}, 20, strict=True)
        self.assertTrue(any(r["status"] == "FAIL" for r in strict))

    def test_percentile(self):
        self.assertEqual(percentile(list(range(1, 101)), 95), 95.0)
        self.assertEqual(percentile([], 95), 0.0)

    def test_strict_rejects_missing_business_evidence(self):
        for missing in ("ledger.duplicate_captures", "shadow.total_mismatches"):
            metrics = {k: v for k, v in self.base.items() if k != missing}
            results = gates.evaluate(self.cfg, metrics, 20, strict=True)
            self.assertTrue(any(r["status"] == "FAIL" for r in results), missing)

    def test_zero_mismatches_without_comparisons_is_not_evidence(self):
        results = gates.evaluate(self.cfg, {**self.base, "shadow.compared": 0}, 20, strict=True)
        self.assertEqual(next(r["status"] for r in results if r["gate"] == "invoice_total_mismatch"), "FAIL")


if __name__ == "__main__":
    unittest.main()
