# Risk comparison: big-bang vs staged

Two kinds of numbers appear here and are never mixed:

- **Illustrative** - the post's hypothetical planning model for Northstar. Not client data, not a benchmark.
- **Measured on the sample** - produced by `python scenarios/run_all.py` on one Windows machine (Python 3.14, localhost). Values come from `scenarios/output/results.json`; expect small variation per run.

## Illustrative (from the post)

| | Big-bang | Incremental |
|---|---|---|
| Traffic moved per change | 100% | 1-25% |
| Time to detect a mismatch | 6 hours | 12 minutes |
| Rollback | one, partly successful | seven successful drills |
| Customer incidents | 3 | 1 |
| Reconciliation | 14 hours | 35 minutes |

## Measured on the sample

| What the scenario shows | Measured |
|---|---|
| Planted discrepancy found by shadow before any user saw it (01) | 34 of 300 invoices differ (14 rounding, 20 null handling); users affected: **0** |
| Same discrepancy if the new service had been cut over big-bang | The same 34 of 300 invoices (11%) would have gone to customers; there was no comparison step to catch them |
| Canary exposure at the first step (02) | 20 of 1500 reads (1.33%) reached the new service; gates passed |
| Time from fault to failed gate (03) | 0.65 s (3-second gate window, polled every ~0.25 s) |
| Time from failed gate to verified rollback (03) | 0.57 s (rollback command itself ~0.15 s, then 30 consecutive monolith responses) |
| Write path under a retry storm (04) | Without idempotency: 20 orders -> 100 captures (80 duplicates). With idempotency keys: 20 -> 20 |

## How to read this

- The **blast radius** is the lever: the same defect touches 11% of invoices in a naive cutover (measured here only as "what the comparator found"), and 0 users in shadow. The *magnitude* in production depends on data; the *ordering* of exposure does not.
- **Detection and rollback times** are localhost, injected-fault, tiny-window numbers. They show the mechanism is fast when it is a flag flip and gates are automated; they do not predict your production numbers. The post's 12 minutes vs 6 hours remain illustrative.
- **No counterfactual was run.** The repo does not simulate a big-bang cutover; the "big-bang" row in the measured table is the shadow finding, restated, not a separate experiment.
- Rollbacks are controlled reversals, not failures: track impact radius, time to detection, and quality of recovery.
