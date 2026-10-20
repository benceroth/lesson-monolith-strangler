# Bad cutover, then rollback

This runner drives the real canary through 1%, 5%, and 25%, injects a service fault, waits for a failed gate, and checks that the routing flag returns all requests to the monolith.

From the repository root:

```powershell
python break-it/bad-cutover/run.py
```

Expected: scenario 03 passes, measures detection and rollback, confirms 200 post-rollback reads use the monolith, and verifies that the kill switch beats overrides.
