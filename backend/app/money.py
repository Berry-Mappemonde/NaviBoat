"""Monetary amounts in integer minor units (EUR centimes) for exact ledger math."""

from decimal import ROUND_HALF_UP, Decimal


def eur_to_cents(amount: float | Decimal | str) -> int:
    quantized = Decimal(str(amount)).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)
    return int(quantized * 100)


def cents_to_eur(cents: int) -> float:
    return cents / 100.0


def cents_to_decimal(cents: int) -> Decimal:
    return (Decimal(cents) / Decimal(100)).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)
