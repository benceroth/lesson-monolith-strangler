# Scenario 01 - Shadow first

**Post section:** "Shadow first, then serve real traffic". **Code:** [s01_shadow.py](s01_shadow.py)

```powershell
python scenarios/run_all.py 01
```

## Setup
Monolith + invoice-service **v1** (with planted discrepancies) behind the router, weight 0, shadow 100%. 300 invoice reads, one per synthetic invoice.

## The planted discrepancies (v1)
1. **Tax rounding:** the monolith rounds half-up, the new service rounds half-even (banker's). On exact ties (e.g. 25% of 10.02 = 2.505) tax and total differ by 0.01.
2. **Null handling:** credit notes with no tax jurisdiction are `"UNKNOWN"` in the monolith and `null` in the new service.

Deliberately *harmless* differences the comparator must normalize or tolerate: timestamp format (`+00:00` vs `Z`), `taxRate` float noise (`1e-9`), per-request ids, `servedBy`.

## Asserted
- Every user-facing response came from the monolith (users affected: 0).
- All 300 reads were mirrored and compared; none dropped.
- Stored pairs contain no raw email/name (tokenized).
- The comparator's mismatching set equals the independently computed planted set, split into `rounding` and `null-handling`; nothing else mismatches.
- The gate evaluator fails `invoice_total_mismatch`, so promotion is blocked.

The report ([rules](../shadow/comparator/rules.yaml)) speaks finance, e.g. "Rounding: tax/total differ by 0.01 on N invoices". Output lands in `scenarios/output/01-shadow/report/`.

## Next
Fix the service (`--fixed`, v2) and re-shadow: [scenario 02](02-canary-1pct.md).
