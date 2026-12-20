"""Exact integer-paise monetary helpers for MediStock."""

from decimal import Decimal, InvalidOperation, ROUND_HALF_UP


def to_paise(amount):
    """Convert a rupee amount (int, float, str, or Decimal) into integer paise."""
    if amount is None:
        return 0
    if isinstance(amount, bool):
        raise ValueError("Monetary amount cannot be a boolean.")
    try:
        dec = Decimal(str(amount))
    except (InvalidOperation, ValueError) as error:
        raise ValueError(f"Invalid monetary amount: {amount}") from error
    if not dec.is_finite():
        raise ValueError("Monetary amount must be finite.")
    return int((dec * Decimal("100")).quantize(Decimal("1"), rounding=ROUND_HALF_UP))


def from_paise(paise):
    """Convert integer paise back to a 2-decimal float for display/compat."""
    if paise is None:
        return 0.0
    return float((Decimal(int(paise)) / Decimal("100")).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP))


def mul_paise(unit_paise, quantity):
    """Multiply unit price in paise by an integer quantity."""
    return int(unit_paise) * int(quantity)
