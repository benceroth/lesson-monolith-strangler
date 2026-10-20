# Break it before production

Run each failure-first drill from the repository root. A passing runner means the sample detected the planted failure and preserved its safety boundary.

| Scenario | Command | Expected result |
|---|---|---|
| [Shadow mismatch before cutover](shadow-mismatch/README.md) | `python break-it/shadow-mismatch/run.py` | The legacy response remains authoritative; planted mismatches block promotion. |
| [Bad cutover, then rollback](bad-cutover/README.md) | `python break-it/bad-cutover/run.py` | A failed canary gate is followed by verified routing back to the monolith. |
| [Data drift before ownership transfer](data-drift/README.md) | `python break-it/data-drift/run.py` | A critical invoice-total mismatch is detected before ownership changes. |

These are synthetic teaching drills, not production tooling. See [the rollback transcript](../runbooks/rollback-drill-output.txt) and the [extension exercises](../README.md#extend-it).
