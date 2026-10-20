"""Break the sample by exercising shadow mismatches before a cutover."""
from __future__ import annotations

import os
import subprocess
import sys

ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", ".."))


if __name__ == "__main__":
    result = subprocess.run(
        [sys.executable, os.path.join(ROOT, "scenarios", "run_all.py"), "01"],
        cwd=ROOT,
        check=False,
    )
    raise SystemExit(result.returncode)
