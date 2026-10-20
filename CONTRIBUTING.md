# Contributing

Small, focused changes are welcome.

1. Keep it stdlib-only Python; no new runtime dependencies.
2. Run before opening a PR:
   ```
   python -m unittest discover -s tests
   python -m unittest discover -s write-path/tests
   python scenarios/run_all.py
   ```
3. If you change behaviour a scenario asserts, update the matching `scenarios/0X-*.md` and `docs/`.
4. Numbers in docs must come from `scenarios/output/results.json` or be labelled *illustrative*.
5. Synthetic data only.
