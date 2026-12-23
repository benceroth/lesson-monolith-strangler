# Rollout rules

These follow the rules in the story, kept here so changes are code-reviewed. The machine-readable versions are [`flags/flags.yaml`](../flags/flags.yaml) and [`gates/gates.yaml`](../gates/gates.yaml); `scenarios/run_all.py` exercises them.

## First canary (invoice reads)

| Rule | Where it lives |
|---|---|
| 99% of live reads to legacy, 1% to the new service, by account | `new_service_weight_percent` |
| Shadow 20% of reads that would otherwise go to legacy | `shadow_percent` |
| Exclude finance reconciliation accounts (control group stays stable) | `exclude_accounts` |
| Shadow requests have side effects disabled; shadow failures are ignored | mirror is GET-only; services reject `X-Shadow` writes (409); failures only increment counters |
| Traffic to zero if five-minute error rate > 0.5%, five-minute P95 > 250 ms, or totals mismatch | `gates/gates.yaml` (`window_seconds: 300`) |

The 1%, 0.5% and 250 ms values are the story's **illustrative** thresholds; the 20% shadow sample is this repo's choice; scenarios use shorter windows (3-120 s) so they finish in seconds.

## Routing precedence

1. `kill_switch: true` -> legacy, always (manual stop for surprises)
2. `X-Route-Override: legacy|new` -> as asked (testers)
3. excluded account -> legacy, never shadowed
4. `X-Internal-User: true` -> new (internal cohort)
5. `new_service_weight_percent`, sticky per `X-Account-Id` (random when the header is missing)

## Step rules

- Every step ships with its success measures **and** rollback action in the same change (checklist below).
- Rollback must be a flag change. If it needs a deploy, a restore, or a meeting, the step is too big.
- Ladder: internal cohort -> 1% -> 5% -> 25% -> 50%. Do not advance without a green `gates/evaluate.py --strict` for the current stage and enough samples.
- Schedule canaries around business events (month-end, promotions, settlement), not just quiet times. Rehearse with `load/loadgen.py --profile month-end|promo`.
- Writes: never shadow. Shared idempotency keys + outbox before any write moves; legacy stays authoritative until replay and rollback are tested.
- Retire the old path when ownership has moved: routes, jobs, tables, dashboards, procedures.

## Change-record checklist

- [ ] New weight / shadow percent
- [ ] Gates that must be green (and window)
- [ ] Rollback action: `python flags/flagctl.py rollback` (manual stop: `kill`)
- [ ] Who watches, and until when
- [ ] Business events in the window (month-end, promo)
