# Rollback drill

A rollback only counts if it has been practiced. The post practices it at 1% during office hours; this runbook is the local rehearsal and the template for the real one.

## Local rehearsal (scripted)

```powershell
python runbooks/rollback_drill.py
```

The script runs scenario 03 end to end, checks the canary gate, flag rollback, post-rollback traffic, and kill switch, then saves the full console transcript to [`rollback-drill-output.txt`](rollback-drill-output.txt). A checked-in capture makes the result inspectable without running it. Timings are localhost numbers; regenerate the capture with the same command.

## Manual drill (against a running stack)

1. Put the new service at a small weight: `python flags/flagctl.py set new_service_weight_percent 5`.
2. Generate traffic: `python load/loadgen.py --url http://127.0.0.1:8080 --profile steady --requests 2000`.
3. Note the time, then **roll back**: `python flags/flagctl.py rollback` (or `kill` for the manual stop).
4. Confirm all three signals:
   - **Requests:** responses carry `X-Backend: monolith`; `curl http://127.0.0.1:8080/_router/metrics.json?window=5` shows `new.count` no longer growing.
   - **Alerts/gates:** `python gates/evaluate.py --router http://127.0.0.1:8080 --window 5` returns to green.
   - **Dashboards:** (optional) Grafana panel "requests by backend" shows the new line dropping to zero.
5. Record time-to-rollback and anything surprising (stale caches, in-flight requests, a person who did not know the command).

## Pass criteria

- Rollback is a flag change; no deploy, restore, or meeting.
- Time from decision to 100% legacy is within the objective for the step (the sample asserts < 5 s locally).
- Alerts and dashboards agree with the router state.
- The kill switch works even when a tester sends `X-Route-Override: new`.
