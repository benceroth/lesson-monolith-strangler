"""Invoice arithmetic. The rounding mode is the planted difference between systems."""
from __future__ import annotations

from decimal import ROUND_HALF_EVEN, ROUND_HALF_UP, Decimal

CENT = Decimal("0.01")


def money(cents: int) -> Decimal:
    return (Decimal(cents) / 100).quantize(CENT)


def compute(lines, tax_rate: Decimal, rounding=ROUND_HALF_UP) -> dict:
    """lines: iterable of {qty, unitPriceCents}. Tax is rounded once per invoice."""
    subtotal = sum((money(l["unitPriceCents"]) * l["qty"] for l in lines), Decimal("0.00"))
    tax = (subtotal * tax_rate).quantize(CENT, rounding=rounding)
    return {"subtotal": subtotal, "tax": tax, "total": subtotal + tax}


__all__ = ["compute", "money", "ROUND_HALF_UP", "ROUND_HALF_EVEN"]
