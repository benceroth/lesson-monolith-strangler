"""Transactional outbox on sqlite, contrasted with a naive dual write.

Naive: commit the capture, then publish. A crash in between loses the event forever.
Outbox: capture row and event row commit atomically; a relay publishes later (at-least-once);
the consumer de-duplicates by event id, so redelivery after a relay crash is harmless.
"""
from __future__ import annotations

import json
import sqlite3
import time
import uuid

SCHEMA = """
CREATE TABLE IF NOT EXISTS captures(order_id TEXT PRIMARY KEY, amount TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS outbox(
  event_id TEXT PRIMARY KEY, type TEXT NOT NULL, payload TEXT NOT NULL,
  created_at REAL NOT NULL, published_at REAL);
"""


class SimulatedCrash(Exception):
    pass


class OutboxStore:
    def __init__(self, path=":memory:"):
        self.db = sqlite3.connect(path, check_same_thread=False, isolation_level=None)
        self.db.executescript(SCHEMA)

    def close(self):
        self.db.close()

    def capture_dual_write(self, order_id, amount, publish, crash_before_publish=False):
        """The anti-pattern: DB commit and message publish are two separate steps."""
        self.db.execute("INSERT INTO captures VALUES (?,?)", (order_id, str(amount)))
        if crash_before_publish:
            raise SimulatedCrash("process died after commit, before publish")
        publish({"event_id": str(uuid.uuid4()), "type": "PaymentCaptured", "order_id": order_id})

    def capture_with_outbox(self, order_id, amount, crash_inside_txn=False):
        self.db.execute("BEGIN IMMEDIATE")
        try:
            self.db.execute("INSERT INTO captures VALUES (?,?)", (order_id, str(amount)))
            payload = json.dumps({"order_id": order_id, "amount": str(amount)})
            self.db.execute("INSERT INTO outbox(event_id,type,payload,created_at) VALUES (?,?,?,?)",
                            (str(uuid.uuid4()), "PaymentCaptured", payload, time.time()))
            if crash_inside_txn:
                raise SimulatedCrash("process died before commit")
            self.db.execute("COMMIT")
        except Exception:
            self.db.execute("ROLLBACK")
            raise

    def relay_once(self, publish, crash_after_publish=False):
        """Publish unpublished events; mark them afterwards (at-least-once delivery)."""
        rows = self.db.execute(
            "SELECT event_id, type, payload FROM outbox WHERE published_at IS NULL ORDER BY created_at").fetchall()
        for event_id, etype, payload in rows:
            publish({"event_id": event_id, "type": etype, **json.loads(payload)})
            if crash_after_publish:
                raise SimulatedCrash("relay died after publish, before marking published")
            self.db.execute("UPDATE outbox SET published_at=? WHERE event_id=?", (time.time(), event_id))
        return len(rows)

    def counts(self):
        return {
            "captures": self.db.execute("SELECT COUNT(*) FROM captures").fetchone()[0],
            "events": self.db.execute("SELECT COUNT(*) FROM outbox").fetchone()[0],
            "unpublished": self.db.execute("SELECT COUNT(*) FROM outbox WHERE published_at IS NULL").fetchone()[0],
        }


class DedupingConsumer:
    def __init__(self):
        self.seen = set()
        self.deliveries = 0
        self.applied = 0

    def __call__(self, event):
        self.deliveries += 1
        if event["event_id"] in self.seen:
            return
        self.seen.add(event["event_id"])
        self.applied += 1
