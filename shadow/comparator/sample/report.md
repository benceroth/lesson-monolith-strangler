# Shadow comparison report

- Pairs compared: **300**
- Identical after rules: **266**
- Invoices with mismatches: **34** (critical: 34)
- Normalized (timestamp/format) diffs: 300; tolerated numeric diffs: 300

## For finance

- Null handling: 20 invoices where one side has no value (legacy 'UNKNOWN' vs null). Fields: taxJurisdiction (20).
- Rounding: tax/total differ by 0.01 on 14 invoices (net EUR -0.28). Fields: tax (14), total (14).

## Categories

| Category | Invoices | Fields |
|---|---|---|
| null-handling | 20 | taxJurisdiction |
| rounding | 14 | tax, total |
