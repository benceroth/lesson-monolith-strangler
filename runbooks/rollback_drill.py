"""Run scenario 03 and persist its complete rollback-drill console transcript."""
from __future__ import annotations

import os
import subprocess
import sys

ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
OUTPUT = os.path.join(os.path.dirname(__file__), "rollback-drill-output.txt")


def main() -> int:
    run = subprocess.run(
        [sys.executable, os.path.join(ROOT, "scenarios", "run_all.py"), "03"],
        cwd=ROOT,
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
    )
    transcript = run.stdout + run.stderr
    with open(OUTPUT, "w", encoding="utf-8", newline="\n") as fh:
        fh.write(transcript)
    print(transcript, end="")
    print(f"Captured output: {os.path.relpath(OUTPUT, ROOT)}")
    return run.returncode


if __name__ == "__main__":
    raise SystemExit(main())
