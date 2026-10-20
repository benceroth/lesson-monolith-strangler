"""Small shared utilities: module loader, HTTP helpers, percentiles, free ports."""
from __future__ import annotations

import http.client
import importlib.util
import json
import os
import socket
import sys
import time
import urllib.parse

ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))


def load_module(relpath: str):
    """Import a module by repo-relative path (several folders have hyphens in their names)."""
    path = os.path.join(ROOT, *relpath.split("/"))
    name = "ns_" + relpath.replace("/", "_").replace("-", "_").removesuffix(".py")
    if name in sys.modules:
        return sys.modules[name]
    spec = importlib.util.spec_from_file_location(name, path)
    mod = importlib.util.module_from_spec(spec)
    sys.modules[name] = mod
    spec.loader.exec_module(mod)
    return mod


def free_port() -> int:
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


def request(method: str, url: str, headers=None, body=None, timeout=5.0):
    """Returns (status, headers_dict_lowercase, body_bytes). Raises OSError on connection problems."""
    u = urllib.parse.urlsplit(url)
    conn = http.client.HTTPConnection(u.hostname, u.port, timeout=timeout)
    try:
        path = u.path + (("?" + u.query) if u.query else "")
        data = body
        if isinstance(body, (dict, list)):
            data = json.dumps(body).encode()
            headers = {"Content-Type": "application/json", **(headers or {})}
        conn.request(method, path or "/", body=data, headers=headers or {})
        resp = conn.getresponse()
        payload = resp.read()
        return resp.status, {k.lower(): v for k, v in resp.getheaders()}, payload
    finally:
        conn.close()


def get_json(url: str, headers=None, timeout=5.0):
    status, hdrs, body = request("GET", url, headers, None, timeout)
    return status, json.loads(body.decode() or "null")


def wait_healthy(url: str, timeout=10.0):
    deadline = time.time() + timeout
    while time.time() < deadline:
        try:
            if request("GET", url, timeout=1.0)[0] == 200:
                return
        except OSError:
            pass
        time.sleep(0.05)
    raise RuntimeError(f"{url} did not become healthy within {timeout}s")


def percentile(values, pct: float) -> float:
    """Nearest-rank percentile; 0.0 for empty input."""
    if not values:
        return 0.0
    ordered = sorted(values)
    rank = max(1, -(-len(ordered) * pct // 100))
    return float(ordered[int(rank) - 1])
