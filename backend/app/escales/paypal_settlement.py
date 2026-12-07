"""EUR net helpers imported by the copied Channel3 funding module.

NaviBoat does not settle PayPal balances into a spendable Channel3 checkout.
Captured expedition pledges stay sandbox donations toward gear.
"""

from __future__ import annotations

from decimal import Decimal, InvalidOperation
from typing import Any


def _decimal(raw: Any) -> Decimal:
    try:
        return Decimal(str(raw).replace(",", "."))
    except (InvalidOperation, ValueError):
        return Decimal("0.00")


def finance_entry_received_net_eur(entry: dict[str, Any]) -> Decimal:
    if str(entry.get("kind") or "") != "pledge_captured":
        return Decimal("0.00")
    if entry.get("received_net_eur") is None:
        return Decimal("0.00")
    amount = _decimal(entry.get("received_net_eur"))
    return amount if amount > 0 else Decimal("0.00")


def finance_entry_refund_net_eur(entry: dict[str, Any]) -> Decimal:
    if str(entry.get("kind") or "") != "pledge_refunded":
        return Decimal("0.00")
    if entry.get("received_net_eur") is None:
        return Decimal("0.00")
    amount = _decimal(entry.get("received_net_eur"))
    return amount if amount > 0 else Decimal("0.00")
