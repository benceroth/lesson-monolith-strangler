# Shadow mismatch before cutover

This runner exercises the real shadow-only scenario. It confirms that mismatches are reported while every user response still comes from the monolith and before any live traffic is sent to the new service.

From the repository root:

```powershell
python break-it/shadow-mismatch/run.py
```

Expected: scenario 01 passes, reports the planted tax-rounding and null-handling differences, and reports zero affected users.
