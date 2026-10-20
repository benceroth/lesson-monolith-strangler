"""Edit flags.yaml in place (keeps comments) and run the rollback.

  python flags/flagctl.py set new_service_weight_percent 5
  python flags/flagctl.py rollback        # weight -> 0
  python flags/flagctl.py kill            # kill switch on
  python flags/flagctl.py show
"""
from __future__ import annotations

import argparse
import os
import re
import sys
import time

ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
sys.path.insert(0, ROOT)

from common import miniyaml  # noqa: E402

DEFAULT = os.path.join(ROOT, "flags", "flags.yaml")


def set_flag(path, key, value):
    with open(path, "r", encoding="utf-8") as fh:
        text = fh.read()
    rendered = str(value).lower() if isinstance(value, bool) else str(value)
    new, n = re.subn(rf"(?m)^(\s*{re.escape(key)}:\s*)[^#\r\n]*?(\s*(#.*)?)$",
                     lambda m: m.group(1) + rendered + (m.group(2) if m.group(2).strip() else ""), text, count=1)
    if n != 1:
        raise KeyError(key)
    tmp = path + ".tmp"
    with open(tmp, "w", encoding="utf-8", newline="\n") as fh:
        fh.write(new)
    for attempt in range(20):  # Windows may briefly lock the target while the router reads it
        try:
            os.replace(tmp, path)
            return
        except PermissionError:
            time.sleep(0.02)
    raise PermissionError(path)


def rollback(path):
    set_flag(path, "new_service_weight_percent", 0)


def kill(path):
    set_flag(path, "kill_switch", True)


def main():
    p = argparse.ArgumentParser()
    p.add_argument("--flags", default=DEFAULT)
    sub = p.add_subparsers(dest="cmd", required=True)
    s = sub.add_parser("set")
    s.add_argument("key")
    s.add_argument("value")
    sub.add_parser("rollback")
    sub.add_parser("kill")
    sub.add_parser("show")
    a = p.parse_args()
    if a.cmd == "set":
        v = miniyaml._scalar(a.value)
        set_flag(a.flags, a.key, v)
    elif a.cmd == "rollback":
        rollback(a.flags)
    elif a.cmd == "kill":
        kill(a.flags)
    print(miniyaml.load(a.flags)["invoice_reads"])


if __name__ == "__main__":
    main()
