"""Local offer catalogue pinned with a SHA-256 checksum.

The file is the public ``OfferOut`` rows from ``list_offers`` after
``seed_catalogue``. It is a copy of that seed, not the live catalogue,
and it has no retrieval date. Offer searches read it only when the live
site action cannot run, including a direct call with no server key.
A checksum mismatch lists nothing from the file.
"""

from __future__ import annotations

import hashlib
import json
from pathlib import Path
from typing import Any

from sqlalchemy.orm import Session

_DATA = Path(__file__).resolve().parent / "data" / "offers"
CATALOGUE_PATH = _DATA / "catalogue.json"

# SHA-256 of catalogue.json, the OfferOut serialization of seed_catalogue.
# This is the only copy of the checksum.
PINNED_SHA256 = "411631c40875b97154096e34b30e7bdc37f5ab91bf77b8afd36f238588630d75"

# Same default as ``website_search_offers`` in frontend/public/site-actions.js.
SEARCH_LIMIT = 10


class CatalogueChecksumError(Exception):
    """The local catalogue bytes do not match the SHA-256 checksum."""


def offer_search_filters(text: str) -> dict[str, str | int] | None:
    """Same offer-search filters as the deterministic rules mode."""
    if not text.startswith(("search ", "find offers")):
        return None
    filters: dict[str, str | int] = {}
    if "mode a" in text:
        filters["legal_mode"] = "co_navigation"
    elif "mode b" in text:
        filters["legal_mode"] = "commercial_charter"
    for label, offer_type in (
        ("bareboat", "bareboat"),
        ("skippered", "skippered_charter"),
        ("cabin", "cabin"),
        ("leg", "voyage_leg"),
    ):
        if label in text:
            filters["offer_type"] = offer_type
            break
    return filters


def canonical_catalogue_bytes(db: Session) -> bytes:
    """Serialize the seeded public catalogue with the existing offer schema."""
    from app.api.routes.offers import list_offers
    from app.schemas.common import OfferOut

    rows = [
        OfferOut.model_validate(offer).model_dump(mode="json") for offer in list_offers(db, None)
    ]
    rows.sort(key=lambda row: str(row["id"]))
    text = json.dumps({"offers": rows}, ensure_ascii=False, indent=2, sort_keys=True) + "\n"
    return text.encode("utf-8")


def load_pinned_offers() -> list[dict[str, Any]]:
    """Return the pinned offers, or raise when the SHA-256 checksum does not match."""
    try:
        raw = CATALOGUE_PATH.read_bytes()
    except OSError as exc:
        raise CatalogueChecksumError("unreadable catalogue") from exc
    if hashlib.sha256(raw).hexdigest() != PINNED_SHA256:
        raise CatalogueChecksumError("SHA-256 mismatch")
    try:
        payload = json.loads(raw)
    except json.JSONDecodeError as exc:
        raise CatalogueChecksumError("catalogue is not JSON") from exc
    offers = payload.get("offers") if isinstance(payload, dict) else None
    if not isinstance(offers, list) or any(not isinstance(row, dict) for row in offers):
        raise CatalogueChecksumError("catalogue shape")
    return offers


def matching_offers(
    rows: list[dict[str, Any]], filters: dict[str, str | int]
) -> list[dict[str, Any]]:
    legal = filters.get("legal_mode")
    offer_type = filters.get("offer_type")
    selected: list[dict[str, Any]] = []
    for row in rows:
        if row.get("is_active") is not True:
            continue
        if legal is not None and row.get("legal_mode") != legal:
            continue
        if offer_type is not None and row.get("offer_type") != offer_type:
            continue
        selected.append(row)
    return selected


def _offer_lines(rows: list[dict[str, Any]]) -> list[str]:
    lines: list[str] = []
    for item in rows:
        title = item.get("title")
        offer_id = item.get("id")
        if isinstance(title, str) and isinstance(offer_id, str) and title and offer_id:
            line = f"{title} ({offer_id})"
            if item.get("catalog_kind") == "example":
                line += " — Example listing / Exemple"
            lines.append(line)
    return lines


def pinned_search_reply(prompt: str) -> str | None:
    """Seed-copy text for an offer search.

    None when the prompt is not a search, or when the checksum does not match.
    The caller then keeps the live site action.
    """
    filters = offer_search_filters(prompt.lower())
    if filters is None:
        return None
    try:
        rows = matching_offers(load_pinned_offers(), filters)
    except CatalogueChecksumError:
        return None
    shown = rows[:SEARCH_LIMIT]
    listed = "\n".join(_offer_lines(shown)) or (
        "No matching records. Aucun enregistrement correspondant."
    )
    return (
        "Offline assistant. Local offer catalogue (SHA-256 checksum), "
        "a copy of the seed, not the live catalogue. "
        "Catalogue d'offres local (empreinte SHA-256), "
        "copie du seed, pas le catalogue en ligne.\n"
        f"{listed}\n"
        f"matching_count: {len(rows)}"
    )
