import os
import sys
import threading
import unittest

sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..", "..")))
from common.util import load_module  # noqa: E402

cap = load_module("write-path/idempotency/capture_store.py")
ob = load_module("write-path/outbox/outbox.py")


def storm(store, with_key, orders=10, retries=6):
    def fire(o):
        store.capture(f"ORD-{o}", "50.00", "EUR", key=f"k-{o}" if with_key else None, use_idempotency=with_key)

    threads = [threading.Thread(target=fire, args=(o,)) for o in range(orders) for _ in range(retries)]
    [t.start() for t in threads]
    [t.join() for t in threads]


class DuplicateCaptureTests(unittest.TestCase):
    def test_retry_storm_without_idempotency_duplicates(self):
        s = cap.CaptureStore()
        self.addCleanup(s.close)
        storm(s, with_key=False)
        self.assertEqual(s.stats(), {"captures": 60, "distinct_orders": 10, "duplicate_captures": 50})

    def test_retry_storm_with_idempotency_captures_once(self):
        s = cap.CaptureStore()
        self.addCleanup(s.close)
        storm(s, with_key=True)
        self.assertEqual(s.stats(), {"captures": 10, "distinct_orders": 10, "duplicate_captures": 0})

    def test_replay_returns_original_response(self):
        s = cap.CaptureStore()
        self.addCleanup(s.close)
        a = s.capture("O1", "5.00", "EUR", key="k")
        b = s.capture("O1", "5.00", "EUR", key="k")
        self.assertFalse(a["replayed"])
        self.assertTrue(b["replayed"])
        self.assertEqual(a["captureId"], b["captureId"])

    def test_key_reuse_with_different_payload_conflicts(self):
        s = cap.CaptureStore()
        self.addCleanup(s.close)
        s.capture("O1", "5.00", "EUR", key="k")
        with self.assertRaises(cap.KeyConflict):
            s.capture("O1", "6.00", "EUR", key="k")
        self.assertEqual(s.stats()["captures"], 1)


class OutboxTests(unittest.TestCase):
    def test_atomicity_and_at_least_once(self):
        s = ob.OutboxStore()
        self.addCleanup(s.close)
        with self.assertRaises(ob.SimulatedCrash):
            s.capture_with_outbox("O1", "1.00", crash_inside_txn=True)
        self.assertEqual(s.counts()["captures"], 0)
        s.capture_with_outbox("O2", "1.00")
        c = ob.DedupingConsumer()
        with self.assertRaises(ob.SimulatedCrash):
            s.relay_once(c, crash_after_publish=True)
        self.assertEqual(s.counts()["unpublished"], 1)
        s.relay_once(c)
        self.assertEqual((c.deliveries, c.applied, s.counts()["unpublished"]), (2, 1, 0))

    def test_dual_write_loses_event(self):
        s, sent = ob.OutboxStore(), []
        self.addCleanup(s.close)
        with self.assertRaises(ob.SimulatedCrash):
            s.capture_dual_write("O1", "1.00", sent.append, crash_before_publish=True)
        self.assertEqual((s.counts()["captures"], sent), (1, []))


if __name__ == "__main__":
    unittest.main()
