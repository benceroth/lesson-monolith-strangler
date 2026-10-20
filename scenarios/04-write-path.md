# Scenario 04 - Protect the write path

**Post section:** step 6 "Move a write path with safeguards". **Code:** [s04_write_path.py](s04_write_path.py), [write-path/](../write-path/)

```powershell
python scenarios/run_all.py 04
python -m unittest discover -s write-path/tests
```

## A. Retry storm
20 orders, each submitted 5 times concurrently (clients and gateways retrying after a timeout).

| Endpoint | Captures | Duplicates |
|---|---|---|
| without idempotency (`--idempotency off`) | 100 | 80 |
| with `Idempotency-Key` (`--idempotency on`) | 20 | 0 |

The idempotency record and the capture row commit in **one sqlite transaction**; retries replay the stored response (`replayed: true`). Reusing a key with a different payload returns 422. The `duplicate_captures` gate fails for the naive endpoint and passes for the safe one. A shadow-marked write (`X-Shadow`) is rejected with 409 and leaves no capture.

## B. Transactional outbox ([outbox.py](../write-path/outbox/outbox.py))
- **Dual write** (commit, then publish): crash in between -> capture exists, event lost forever.
- **Outbox:** crash inside the transaction -> neither exists; capture and event commit atomically.
- **Relay crash after publish:** the event is delivered twice (at-least-once); the consumer de-duplicates by event id and applies it once.

## Limits
A real provider call also needs the provider's idempotency key and reconciliation; legacy stays authoritative until replay and rollback are tested.
