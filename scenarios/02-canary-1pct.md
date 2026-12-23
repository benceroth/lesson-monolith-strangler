# Scenario 02 - Canary at 1%

**Story section:** "Move traffic in small steps". **Code:** [s02_canary.py](s02_canary.py)

```powershell
python scenarios/run_all.py 02
```

## Steps
1. Shadow the fixed service (v2): the comparison report must show **0 mismatches**.
2. Set weight to 1%, shadow to 20%. Check the routing rules:
   - finance reconciliation accounts always go to the monolith;
   - `X-Internal-User: true` goes to the new service;
   - `X-Route-Override` wins over weights and cohort;
   - an account stays on the same backend for every request (the weight is hashed from `X-Account-Id`).
3. Run 1500 reads with the `month-end` profile (hot set of invoices, 16 workers).
4. Evaluate gates with `--strict` (missing traffic counts as failure): P95, error rate, error vs baseline, totals, duplicate captures.

## Asserted
Observed share is > 0 and <= 3% (about 1% of 1,000 accounts), no errors, zero shadow total mismatches, all gates PASS.

## Why `--strict` and volume matter
At 1% of a small sample the new path may receive only a handful of requests. Without `--strict` an empty window would look green; with it, "no data" blocks the next step.

Next: [scenario 03](03-fail-gate-and-rollback.md).
