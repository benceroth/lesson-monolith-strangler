# Data drift before ownership transfer

This runner creates two synthetic invoice results with a one-euro total drift, feeds the pair through the production comparator rules, and asserts the critical mismatch is caught before ownership changes.

From the repository root:

```powershell
python break-it/data-drift/run.py
```

Expected: exit code 0 means the deliberately bad data was detected and identified as critical; an undetected mismatch makes the runner fail.
