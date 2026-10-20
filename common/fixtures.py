"""Deterministic, fully synthetic invoice fixtures. No real customer data."""
from __future__ import annotations

import random
from decimal import Decimal

INVOICE_COUNT = 300
JURISDICTIONS = {"NS-A": "0.20", "NS-B": "0.25", "NS-C": "0.10", "NS-D": "0.05", "NS-E": "0.075"}
FINANCE_ACCOUNTS = ["acct-fin-001", "acct-fin-002"]


def invoice_id(i: int) -> str:
    return f"INV-{i:06d}"


def parse_invoice_id(text: str):
    if text.startswith("INV-") and text[4:].isdigit():
        n = int(text[4:])
        if 1 <= n <= INVOICE_COUNT:
            return n
    return None


def source_invoice(i: int) -> dict:
    """Raw invoice facts shared by monolith and new service (both render them differently)."""
    rnd = random.Random(i * 7919)
    state = rnd.choices(["paid", "open", "credited"], weights=[6, 3, 2])[0]
    jurisdiction = rnd.choice(list(JURISDICTIONS))
    if state == "credited" and rnd.random() < 0.4:
        jurisdiction = None  # legacy quirk: credit notes without a tax jurisdiction
    lines = []
    for n in range(rnd.randint(1, 4)):
        lines.append({
            "sku": f"SKU-{rnd.randint(100, 999)}",
            "qty": rnd.randint(1, 5),
            "unitPriceCents": rnd.randint(500, 25000),
        })
    account = FINANCE_ACCOUNTS[i % 2] if i % 50 == 0 else f"acct-{rnd.randint(1, 40):03d}"
    return {
        "id": invoice_id(i),
        "accountId": account,
        "state": state,
        "currency": "EUR",
        "jurisdiction": jurisdiction,
        "taxRate": Decimal(JURISDICTIONS[jurisdiction]) if jurisdiction else Decimal("0"),
        "lines": lines,
        "issuedAtEpoch": 1_790_000_000 + i * 3600,
        "customerName": f"Synthetic Customer {i:04d}",
        "customerEmail": f"customer{i:04d}@example.invalid",
        "cardLast4": f"{rnd.randint(0, 9999):04d}",
    }
