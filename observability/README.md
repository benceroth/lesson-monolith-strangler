# Observability (optional, UNVERIFIED)

These files and the root `docker-compose.yml` were written **without Docker available and have never been run**. They may need small fixes. The supported, CI-tested path is `python scenarios/run_all.py`, which reads the same metrics from `/_router/metrics.json`.

- `prometheus.yml` scrapes the router's `/metrics` (request/error counters per backend, P95 gauge over 60 s, shadow counters).
- `grafana/` provisions a Prometheus datasource and one dashboard: requests by backend, P95, errors, shadow mismatches.

```
docker compose up
docker compose --profile load run --rm load      # promo-profile traffic
python flags/flagctl.py set new_service_weight_percent 5   # watch the "new" line appear, then rollback
```

If you capture a dashboard screenshot for the article, note it came from this optional path.
