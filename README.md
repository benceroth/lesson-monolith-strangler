# lesson-monolith-strangler

**The question this repo answers:** *how do you move a revenue-critical capability out of a monolith in steps small enough to reverse in under a second?*

**After running it you can:** put a routing facade in front of a legacy app, shadow-compare a new service against it, canary behind automated gates, rehearse a rollback with a measured time, and show why write paths need idempotency keys.

Companion code for the article *How to Modernize a Monolith Without Breaking the Business* (fictional company: **Northstar Commerce**). Read the story: [Modernizing Without Burning the Business](https://medium.com/@benceroth/modernizing-without-burning-the-business-62ba8a7f67b1).

> **Teaching sample, not production tooling.** Everything runs as plain local processes using only the Python standard library. No Docker, no cloud, no paid services, no real data (all fixtures are synthetic). Numbers printed by this repo are **measured on this sample, on your machine**; numbers copied from the article are labelled *illustrative*.

## Run it (2 minutes)

Requires Python 3.12+ (developed on 3.14). No `pip install` needed.

```powershell
python -m unittest discover -s tests            # unit + contract tests
python -m unittest discover -s write-path/tests # idempotency + outbox tests
python scenarios/run_all.py                     # scenarios 01-04, asserted
```

CI runs exactly these three commands ([.github/workflows/ci.yml](.github/workflows/ci.yml)).

`run_all.py` starts a monolith, a new invoice-service and a router as local processes, drives load, and asserts:

| # | Scenario | What is asserted |
|---|---|---|
| 01 | [Shadow](scenarios/01-shadow.md) | Users only ever get monolith answers; the comparator finds **exactly** the planted discrepancies (tax rounding, null handling) while normalizing harmless differences; pairs are tokenized; gates block promotion |
| 02 | [Canary 1%](scenarios/02-canary-1pct.md) | After the fix, shadow is clean; ~1% of reads hit the new service; finance accounts excluded; cohort and override header work; gates pass |
| 03 | [Fail a gate, roll back](scenarios/03-fail-gate-and-rollback.md) | Degrade the new service at 25%; a gate fails; the rollback script flips traffic; **time-to-rollback is measured**; kill switch beats everything |
| 04 | [Write path](scenarios/04-write-path.md) | Retry storm: without idempotency 20 orders -> 100 captures, with it -> 20; outbox vs dual write |

## How it fits together

```
client -> router (weights, header override, kill switch, flags.yaml live reload)
            |-- monolith (invoices, pricing, capture)         <- authoritative
            |-- invoice-service (planted differences in v1)    <- canary share
            '-- shadow mirror -> comparator -> report
router metrics (/_router/metrics.json) -> gates/evaluate.py (exit code) -> flagctl rollback
```

Details: [docs/architecture.md](docs/architecture.md). Measured comparison of big-bang vs staged: [docs/risk-comparison.md](docs/risk-comparison.md). Rules as docs: [runbooks/rollout-rules.md](runbooks/rollout-rules.md), [runbooks/rollback-drill.md](runbooks/rollback-drill.md).

Run the one-command rollback rehearsal with `python runbooks/rollback_drill.py`; it saves its transcript to [`runbooks/rollback-drill-output.txt`](runbooks/rollback-drill-output.txt).

Before data ownership changes, run `python break-it/data-drift/run.py` to prove critical data drift is detected.

## Try the pieces by hand

```powershell
python monolith/server.py --port 9001
python invoice-service/server.py --port 9002            # add --fixed for v2
python router/router.py --port 8080 --monolith http://127.0.0.1:9001 --new-service http://127.0.0.1:9002 --shadow-sink pairs.jsonl
python load/loadgen.py --url http://127.0.0.1:8080 --profile month-end --requests 500
python flags/flagctl.py set new_service_weight_percent 5
python gates/evaluate.py --router http://127.0.0.1:8080 --monolith http://127.0.0.1:9001 --strict --min-samples 5
python flags/flagctl.py rollback
python shadow/comparator/compare.py --pairs pairs.jsonl --out report
python shadow/comparator/generate_sample.py # regenerate the committed synthetic mismatch report
```

The deterministic [sample report](shadow/comparator/sample/report.md) uses synthetic invoice fixtures and tokenizes sensitive fields.

Try the routing boundary with `python scenarios/run_all.py 02` ([canary scenario](scenarios/02-canary-1pct.md)). For payment-capture retries, run `python scenarios/run_all.py 04` ([write-path scenario](scenarios/04-write-path.md)).

In this mode `flagctl` edits `flags/flags.yaml` in place (scenarios use private copies under `scenarios/output/`).

## Layout

`monolith/` legacy app - `invoice-service/` new service - `router/` weighted router - `shadow/mirror` + `shadow/comparator` - `flags/` rollout flags + `flagctl` - `gates/` gate definitions + evaluator - `write-path/` idempotency + outbox + tests - `load/` load generator (replaces k6) - `scenarios/` scripted, asserted scenarios - `runbooks/` - `docs/` - `observability/` + `docker-compose.yml` (optional).

## Break it before production

The [failure-first drills](break-it/README.md) cover a shadow mismatch caught before cutover, a bad canary rolled back to legacy, and critical data drift detected before ownership transfer. Each has its own README and runner.

## Extend it

1. Add a pricing shadow run for month-end and promotion calculations without posting either result.
2. Add a business-facing rollout gate (such as support contacts or reconciliation variance) and prove it fails on a planted regression.
3. Extend the data-drift drill with a replay/backfill check before making the new store authoritative.

## Optional extras (unverified in the authoring environment)

`docker-compose.yml` and `observability/` (Prometheus + Grafana provisioning) are for readers who have Docker. They were **written but never run** where this repo was authored (no Docker available). The main path above does not need them. See [observability/README.md](observability/README.md).

## Known limits

- The router is a small Python reverse proxy, not YARP/nginx/Envoy; it shows the *rules*, not production proxy behaviour (no TLS, keep-alive, retries, or circuit breaking).
- The "new service degrades" step in scenario 03 is **injected** (`/_admin/fault`), not an organic failure.
- Latency numbers are localhost numbers; absolute values mean little, relative behaviour does.
- Pricing is exposed as a monolith endpoint only; the invoice-read slice is the one fully migrated. Parallel pricing runs, data-ownership transfer (post step 7) and retirement (step 8) are described in docs but not built.
- Idempotency covers the local capture store only; a real payment provider also needs its own idempotency key and reconciliation.
- The YAML reader is a deliberate subset (see `common/miniyaml.py`).
- At 1% weight you need enough volume for gates to have data (`--strict` fails on "no data").
- Annotated tags `step-1` through `step-8` link to the migration snapshots used in the article.

## License

MIT - see [LICENSE](LICENSE). Security notes: [SECURITY.md](SECURITY.md). Contributing: [CONTRIBUTING.md](CONTRIBUTING.md).

<sub>[Bence Roth](https://broth.hu/)</sub>
