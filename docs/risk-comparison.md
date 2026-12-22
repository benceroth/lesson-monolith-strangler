# Compare migration risk through the failure path

Northstar is fictional. These exercises demonstrate controls; they do not forecast incident counts or recovery times for a business.

## What happens when the new path is wrong?

In a single cutover, the new implementation becomes authoritative for all routed traffic. A discrepancy can reach customers until someone detects it and restores a working path. A staged migration gives you several opportunities to discover it before expanding exposure:

- **Shadow comparison:** the monolith still serves the customer. Inspect a null-handling case and a rounding case in [scenario 01](../scenarios/01-shadow.md). Decide which behavior is correct before adjusting the comparator.
- **Bounded canary:** the new service serves only a chosen cohort. In [scenario 02](../scenarios/02-canary-1pct.md), check which backend served the reads and whether the business gates had enough observations to make a decision.
- **Practiced recovery:** [scenario 03](../scenarios/03-fail-gate-and-rollback.md) introduces a fault, fails a gate and routes back. Verify the backend of subsequent requests. A successful flag update alone does not establish recovery.
- **Safe retry of a write:** [scenario 04](../scenarios/04-write-path.md) repeats capture requests. Inspect the ledger and idempotency records, rather than trusting the final success message. Local atomicity does not establish how an external payment provider behaves.

## Read the local results in context

`python scenarios/run_all.py` records observations in `scenarios/output/results.json`. Counts are fixture-dependent, and timings describe local fakes with injected faults. They are useful for finding a broken mechanism, not for estimating production impact.

The repository does not run a separate big-bang counterfactual. Do not restate shadow mismatches as measured customer incidents in another rollout strategy.

For your system, estimate exposure from its traffic and the affected business cases. Measure detection and recovery using your own gates and a drill. Track remaining in-flight work, reconciliation and duplicate effects after routing changes. Controlled reversals are useful evidence when they catch a fault before it spreads.
