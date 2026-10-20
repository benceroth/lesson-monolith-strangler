"""Process harness for scenarios: starts the monolith, invoice-service and router as plain
subprocesses on free ports, with per-scenario work directories, and always cleans them up."""
from __future__ import annotations

import os
import shutil
import subprocess
import sys
import time

ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
sys.path.insert(0, ROOT)

from common.util import free_port, wait_healthy  # noqa: E402

OUTPUT = os.path.join(ROOT, "scenarios", "output")


class Check:
    """Collects assertions so a scenario reports every failure, then raises once."""

    def __init__(self, name):
        self.name, self.failures, self.passed = name, [], []

    def ok(self, cond, message):
        (self.passed if cond else self.failures).append(message)
        print(f"  [{'PASS' if cond else 'FAIL'}] {message}")
        return cond

    def finish(self):
        if self.failures:
            raise AssertionError(f"{self.name}: {len(self.failures)} assertion(s) failed: {self.failures}")


class Stack:
    def __init__(self, name):
        self.name = name
        self.dir = os.path.join(OUTPUT, name)
        shutil.rmtree(self.dir, ignore_errors=True)
        os.makedirs(self.dir)
        self.procs = []
        self.urls = {}
        self.flags = os.path.join(self.dir, "flags.yaml")
        shutil.copy(os.path.join(ROOT, "flags", "flags.yaml"), self.flags)

    def _spawn(self, key, script, args, health):
        port = free_port()
        log = open(os.path.join(self.dir, f"{key}.log"), "w")
        proc = subprocess.Popen([sys.executable, os.path.join(ROOT, script), "--port", str(port), *args],
                                stdout=log, stderr=subprocess.STDOUT, cwd=ROOT)
        self.procs.append((proc, log))
        self.urls[key] = f"http://127.0.0.1:{port}"
        wait_healthy(self.urls[key] + health)
        return self.urls[key]

    def monolith(self, key="monolith", idempotency="on", extra=()):
        return self._spawn(key, "monolith/server.py", ["--idempotency", idempotency, *extra], "/health")

    def invoice_service(self, fixed=False):
        return self._spawn("new", "invoice-service/server.py", ["--fixed"] if fixed else [], "/health")

    def router(self, seed=42, shadow_sink=True):
        args = ["--monolith", self.urls["monolith"], "--new-service", self.urls["new"],
                "--flags", self.flags, "--seed", str(seed)]
        self.sink = os.path.join(self.dir, "shadow-pairs.jsonl")
        if shadow_sink:
            args += ["--shadow-sink", self.sink]
        return self._spawn("router", "router/router.py", args, "/_router/health")

    def stop(self):
        for proc, log in self.procs:
            proc.terminate()
        for proc, log in self.procs:
            try:
                proc.wait(timeout=5)
            except subprocess.TimeoutExpired:
                proc.kill()
            log.close()

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        self.stop()


def run_script(script, *args):
    """Run a repo script as a real subprocess; returns (exit_code, stdout)."""
    proc = subprocess.run([sys.executable, os.path.join(ROOT, script), *args], capture_output=True,
                          text=True, cwd=ROOT)
    return proc.returncode, proc.stdout + proc.stderr


def wait_until(pred, timeout=10.0, step=0.05):
    deadline = time.time() + timeout
    while time.time() < deadline:
        if pred():
            return True
        time.sleep(step)
    return False
