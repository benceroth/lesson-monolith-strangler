"""Pure routing decision, kept separate from I/O so it is unit-testable.

Precedence (first match wins):
  1. kill_switch                      -> legacy (beats everything, including the override header)
  2. override header (legacy|new)     -> as requested (for testers and the internal cohort)
  3. excluded account (finance recon) -> legacy, never shadowed
  4. internal cohort header           -> new
  5. weighted                         -> new with new_service_weight_percent, else legacy

The weight is sticky per account: account_roll() maps an account to a fixed point in [0,100), so one
customer does not flip between backends, and accounts in the 1% step stay in when it grows to 5%.
Requests without an account header fall back to a random roll.
Shadow is considered only when the request is served by legacy.
"""
from __future__ import annotations

import hashlib

ROUTED_PREFIX = "/invoices/"


def account_roll(headers: dict) -> float | None:
    """Stable roll in [0,100) for the request's account, or None when it carries no account."""
    account = headers.get("x-account-id")
    if not account:
        return None
    digest = hashlib.sha256(f"invoice-reads:{account}".encode()).hexdigest()
    return int(digest[:8], 16) % 10_000 / 100


def decide(cfg: dict, headers: dict, roll: float, shadow_roll: float):
    """headers: lowercase keys. roll/shadow_roll: uniform [0,100). Returns (backend, reason, shadow)."""
    flags = cfg["invoice_reads"]
    weight = float(flags.get("new_service_weight_percent") or 0)
    shadow_pct = float(flags.get("shadow_percent") or 0)
    override = (headers.get((flags.get("override_header") or "x-route-override").lower()) or "").lower()
    account = headers.get("x-account-id", "")
    excluded = account in (flags.get("exclude_accounts") or [])

    if flags.get("kill_switch"):
        return "legacy", "kill-switch", False
    if override in ("legacy", "new"):
        return override, "override-header", False
    if excluded:
        return "legacy", "excluded-account", False
    cohort_header = (flags.get("internal_cohort_header") or "x-internal-user").lower()
    if flags.get("internal_cohort_enabled") and headers.get(cohort_header, "").lower() == "true":
        return "new", "internal-cohort", False
    if roll < weight:
        return "new", "weighted", False
    return "legacy", "weighted", shadow_roll < shadow_pct
