"""Ledger hooks the copied Channel3 modules import.

Expedition funding itself is stored on ``expedition_gear_pledges``. These helpers
keep the copied wishlist and funding modules importable without Mongo.
"""

from __future__ import annotations

from datetime import UTC, datetime
from typing import Any


def now_iso() -> str:
    return datetime.now(UTC).isoformat()


def _mongo_wanted() -> bool:
    return False


def _entry_for_project_target(entry: dict[str, Any], token: str) -> bool:
    wanted = str(token or "").strip().casefold()
    if not wanted:
        return False
    for key in ("project_id", "target_id", "milestone_id"):
        if str(entry.get(key) or "").strip().casefold() == wanted:
            return True
    return False


async def list_finance_entries() -> list[dict[str, Any]]:
    return []


async def fund_for_milestone(project_id: str) -> dict[str, Any]:
    return {
        "milestone_id": project_id,
        "currency": "EUR",
        "captured_eur": "0.00",
        "amount_eur": "0.00",
        "donation_count": 0,
    }
