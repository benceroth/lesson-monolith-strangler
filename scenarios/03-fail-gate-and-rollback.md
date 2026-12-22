# Scenario 03 - Fail a gate, roll back, measure it

**Post section:** "Make every step reversible". **Code:** [s03_rollback.py](s03_rollback.py), [flags/flagctl.py](../flags/flagctl.py), [gates/evaluate.py](../gates/evaluate.py)

```powershell
python scenarios/run_all.py 03
```

## Steps
1. Ladder 1% -> 5% -> 25% with a healthy v2 service; gates pass at each stage.
2. At 25% with continuous background load, inject a fault into the new service (400 ms delay, 10% errors) and start the clock. This is an *injected* degradation, not an organic one.
3. Poll `gates/evaluate.py` (3-second window, `--strict`) until it exits non-zero. Time from fault to failed gate = **time-to-detect**.
4. Run `flags/flagctl.py rollback` (weight -> 0).
5. Probe until 30 consecutive responses carry `X-Backend: monolith`. Time from failed gate to that point = **time-to-rollback**.
6. Verify: 200 post-rollback reads are 100% monolith. Non-strict observation has no failed gates; missing new-path data does not authorize a new promotion.
7. Manual stop: with weight 50 and `kill_switch: true`, even `X-Route-Override: new` is served by the monolith.

## Asserted
A gate failed; rollback verified; time-to-rollback < 5 s; time-to-detect < 20 s. Measured values are printed and written to `scenarios/output/results.json`; recorded runs are in [docs/risk-comparison.md](../docs/risk-comparison.md).

## Caveat
The router re-reads `flags.yaml` on every request when it changes, so local rollback is near-instant. Real routers, caches, and connection pools add delay; measure yours with [runbooks/rollback-drill.md](../runbooks/rollback-drill.md).
