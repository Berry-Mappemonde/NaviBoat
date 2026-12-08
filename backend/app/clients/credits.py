"""Credit strings for any UI surface.

See the README section "Data credits" and ``DATA_SOURCES.md``.
"""

from __future__ import annotations

import json
from datetime import date, datetime

from app.clients.protectedseas import (
    PROTECTEDSEAS_CREDIT,
    UNESCO_ATTRIBUTION,
    UNESCO_ATTRIBUTION_URL,
    UNESCO_LICENCE,
    UNESCO_PUBLISHER,
    credit_line,
)

SOURCE_PROTECTEDSEAS = "protectedseas-navigator"
SOURCE_UNESCO = "unesco-marine-sites"


def credit_for(
    source_id: str,
    retrieved_on: date | datetime | None = None,
) -> str:
    """Return the credit string for ``source_id``.

    ``retrieved_on`` is the date the data was actually retrieved. When it is
    omitted, the fixed citation is returned without a visit date.
    """
    if source_id == SOURCE_PROTECTEDSEAS:
        if retrieved_on is None:
            return PROTECTEDSEAS_CREDIT
        return credit_line(retrieved_on)
    if source_id == SOURCE_UNESCO:
        if retrieved_on is None:
            return UNESCO_ATTRIBUTION
        visited = credit_line(retrieved_on)
        suffix = visited[len(PROTECTEDSEAS_CREDIT):]
        return f"{UNESCO_ATTRIBUTION}{suffix}"
    raise KeyError(f"unknown data source: {source_id}")


def credits_register() -> dict[str, dict[str, str]]:
    """Credit metadata a UI can read without calling a data provider."""
    return {
        SOURCE_PROTECTEDSEAS: {
            "credit": PROTECTEDSEAS_CREDIT,
            "licence": "CC BY 4.0",
            "licence_source": "master §3.18",
            "use": "internal",
            "public_redistribution": "pending written agreement",
        },
        SOURCE_UNESCO: {
            "credit": UNESCO_ATTRIBUTION,
            "licence": UNESCO_LICENCE,
            "licence_source": UNESCO_ATTRIBUTION_URL,
            "use": "internal",
            "publisher": UNESCO_PUBLISHER,
        },
    }


def credits_json() -> str:
    """JSON form of :func:`credits_register` (trademark sign kept as itself)."""
    return json.dumps(credits_register(), indent=2, ensure_ascii=False) + "\n"
