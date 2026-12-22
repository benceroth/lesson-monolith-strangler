"""Idempotent payment capture on sqlite.

With idempotency ON, the idempotency record and the capture row are written in ONE
transaction, so a retry (client timeout, gateway retry, retry storm) replays the stored
response instead of capturing again. With idempotency OFF the store behaves like a naive
endpoint and every retry becomes another capture - this is the "why" demo.

Teaching sample: a real payment provider call also needs the provider's own idempotency key.
"""
from __future__ import annotations

import hashlib
import json
import sqlite3
import threading
import time


class KeyConflict(Exception):
    """Same Idempotency-Key reused with a different request body."""


SCHEMA = """
CREATE TABLE IF NOT EXISTS captures(
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  order_id TEXT NOT NULL, amount TEXT NOT NULL, currency TEXT NOT NULL,
  created_at REAL NOT NULL);
CREATE TABLE IF NOT EXISTS idempotency_keys(
  key TEXT PRIMARY KEY, request_hash TEXT NOT NULL, response TEXT NOT NULL);
"""


class CaptureStore:
    def __init__(self, path=":memory:", provider_latency_s=0.0):
        self._db = sqlite3.connect(path, check_same_thread=False, isolation_level=None)
        self._db.executescript(SCHEMA)
        self._lock = threading.Lock()
        self.provider_latency_s = provider_latency_s

    def close(self):
        self._db.close()

    @staticmethod
    def _hash(order_id, amount, currency):
        return hashlib.sha256(json.dumps([order_id, amount, currency]).encode()).hexdigest()

    def capture(self, order_id, amount, currency, key=None, use_idempotency=True):
        """Returns {captureId, replayed}. Raises KeyConflict on key reuse with different payload."""
        amount = str(amount)
        if self.provider_latency_s:
            time.sleep(self.provider_latency_s)  # simulated slow provider => clients time out and retry
        with self._lock:
            self._db.execute("BEGIN IMMEDIATE")
            try:
                req_hash = self._hash(order_id, amount, currency)
                if use_idempotency and key:
                    row = self._db.execute(
                        "SELECT request_hash, response FROM idempotency_keys WHERE key=?", (key,)).fetchone()
                    if row:
                        self._db.execute("COMMIT")
                        if row[0] != req_hash:
                            raise KeyConflict(key)
                        return {**json.loads(row[1]), "replayed": True}
                cur = self._db.execute(
                    "INSERT INTO captures(order_id, amount, currency, created_at) VALUES (?,?,?,?)",
                    (order_id, amount, currency, time.time()))
                result = {"captureId": cur.lastrowid, "orderId": order_id, "amount": amount, "currency": currency}
                if use_idempotency and key:
                    self._db.execute("INSERT INTO idempotency_keys VALUES (?,?,?)",
                                     (key, req_hash, json.dumps(result)))
                self._db.execute("COMMIT")
                return {**result, "replayed": False}
            except KeyConflict:
                raise
            except Exception:
                self._db.execute("ROLLBACK")
                raise

    def stats(self) -> dict:
        total, distinct = self._db.execute(
            "SELECT COUNT(*), COUNT(DISTINCT order_id) FROM captures").fetchone()
        return {"captures": total, "distinct_orders": distinct, "duplicate_captures": total - distinct}
