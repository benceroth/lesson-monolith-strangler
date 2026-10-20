"""A tiny YAML-subset reader so the sample needs no third-party packages.

Supported: nested maps by indentation, block lists of scalars ("- x"),
inline lists ("[a, b]"), strings, numbers, booleans, null, and # comments.
Anything fancier (anchors, multi-line strings, lists of maps) is out of scope.
"""
from __future__ import annotations


def _strip_comment(line: str) -> str:
    quote = None
    for i, ch in enumerate(line):
        if quote:
            if ch == quote:
                quote = None
        elif ch in "\"'":
            quote = ch
        elif ch == "#" and (i == 0 or line[i - 1] in " \t"):
            return line[:i]
    return line


def _scalar(text: str):
    s = text.strip()
    if s.startswith("[") and s.endswith("]"):
        inner = s[1:-1].strip()
        return [] if not inner else [_scalar(x) for x in inner.split(",")]
    if len(s) >= 2 and s[0] == s[-1] and s[0] in "\"'":
        return s[1:-1]
    low = s.lower()
    if low in ("true", "false"):
        return low == "true"
    if low in ("null", "~", ""):
        return None
    for conv in (int, float):
        try:
            return conv(s)
        except ValueError:
            pass
    return s


def loads(text: str):
    items = []
    for raw in text.splitlines():
        line = _strip_comment(raw).rstrip()
        if line.strip():
            items.append((len(line) - len(line.lstrip(" ")), line.strip()))
    if not items:
        return {}
    pos = 0

    def block(indent):
        nonlocal pos
        if items[pos][1].startswith("- "):
            out_list = []
            while pos < len(items) and items[pos][0] == indent and items[pos][1].startswith("- "):
                out_list.append(_scalar(items[pos][1][2:]))
                pos += 1
            return out_list
        out = {}
        while pos < len(items) and items[pos][0] == indent:
            key, _, val = items[pos][1].partition(":")
            pos += 1
            val = val.strip()
            if val == "":
                if pos < len(items) and items[pos][0] > indent:
                    out[key.strip()] = block(items[pos][0])
                else:
                    out[key.strip()] = None
            else:
                out[key.strip()] = _scalar(val)
        return out

    return block(items[0][0])


def load(path):
    with open(path, "r", encoding="utf-8") as fh:
        return loads(fh.read())
