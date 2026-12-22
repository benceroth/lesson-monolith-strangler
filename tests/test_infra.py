import json
import os
import tempfile
import threading
import time
import unittest
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

import _paths  # noqa: F401
from common.util import free_port, load_module

mirror_mod = load_module("shadow/mirror/mirror.py")
metrics_mod = load_module("router/metrics.py")
flagctl = load_module("flags/flagctl.py")


class SlowHandler(BaseHTTPRequestHandler):
    def log_message(self, *a):
        pass

    def do_GET(self):
        time.sleep(0.5)
        self.send_response(200)
        self.send_header("Content-Length", "2")
        self.end_headers()
        self.wfile.write(b"{}")


class MirrorTests(unittest.TestCase):
    def test_tokenize_is_stable_and_hides_values(self):
        key = b"k"
        doc = {"customerEmail": "a@example.invalid", "cardLast4": "1234", "total": "1.00"}
        t1, t2 = mirror_mod.tokenize(doc, key), mirror_mod.tokenize(doc, key)
        self.assertEqual(t1, t2)
        self.assertNotIn("example.invalid", json.dumps(t1))
        self.assertEqual(t1["total"], "1.00")
        self.assertNotEqual(mirror_mod.tokenize(doc, b"other")["customerEmail"], t1["customerEmail"])

    def test_slow_shadow_never_blocks_submit(self):
        port = free_port()
        srv = ThreadingHTTPServer(("127.0.0.1", port), SlowHandler)
        threading.Thread(target=srv.serve_forever, daemon=True).start()
        m = metrics_mod.Metrics()
        mirror = mirror_mod.Mirror(f"http://127.0.0.1:{port}", m, queue_size=5, workers=1, timeout=0.2)
        t0 = time.perf_counter()
        accepted = sum(mirror.submit("/invoices/INV-000001", "r", 200, b"{}") for _ in range(500))
        elapsed = time.perf_counter() - t0
        srv.shutdown()
        srv.server_close()
        self.assertLess(elapsed, 0.5)
        self.assertLess(accepted, 500)
        self.assertGreater(m.snapshot()["shadow.dropped"], 400)

    def test_unreachable_shadow_target_is_counted_not_raised(self):
        m = metrics_mod.Metrics()
        mirror = mirror_mod.Mirror(f"http://127.0.0.1:{free_port()}", m, timeout=0.2)
        mirror.submit("/invoices/INV-000001", "r", 200, b"{}")
        mirror.drain(5)
        self.assertEqual(m.snapshot()["shadow.errors"], 1)


class MetricsTests(unittest.TestCase):
    def test_shadow_evidence_expires_with_the_gate_window(self):
        now = [100.0]
        m = metrics_mod.Metrics(clock=lambda: now[0])
        m.shadow_event("compared", 50)
        self.assertEqual(m.snapshot(30)["shadow.compared"], 50)
        now[0] = 131.0
        self.assertEqual(m.snapshot(30)["shadow.compared"], 0)

    def test_window_and_error_rate(self):
        m = metrics_mod.Metrics()
        for ms in range(1, 101):
            m.record("new", 200, ms)
        m.record("new", 503, 5)
        s = m.snapshot()
        self.assertEqual(s["new.count"], 101)
        self.assertAlmostEqual(s["new.error_rate"], 1 / 101, places=5)
        self.assertEqual(s["legacy.count"], 0)
        self.assertIn('router_requests_total{backend="new"} 101', m.prometheus())


class FlagCtlTests(unittest.TestCase):
    def test_set_and_rollback_keep_comments(self):
        src = os.path.join(_paths.ROOT, "flags", "flags.yaml")
        with tempfile.TemporaryDirectory() as d:
            path = os.path.join(d, "flags.yaml")
            with open(src, encoding="utf-8") as fh, open(path, "w", encoding="utf-8") as out:
                out.write(fh.read())
            flagctl.set_flag(path, "new_service_weight_percent", 25)
            flagctl.set_flag(path, "kill_switch", True)
            with open(path, encoding="utf-8") as fh:
                text = fh.read()
            self.assertIn("new_service_weight_percent: 25", text)
            self.assertIn("# share of live reads served by the new service", text)
            flagctl.rollback(path)
            from common import miniyaml as my
            cfg = my.load(path)["invoice_reads"]
            self.assertEqual(cfg["new_service_weight_percent"], 0)
            self.assertTrue(cfg["kill_switch"])
            with self.assertRaises(KeyError):
                flagctl.set_flag(path, "nope", 1)


if __name__ == "__main__":
    unittest.main()
