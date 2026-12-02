"""Offer creation and updates with ADR-001 compliance and publication rules."""

from __future__ import annotations

from typing import Any

from app.models.enums import LegalMode
from app.models.offer import CostShareLedger, Offer
from app.money import eur_to_cents
from app.services.audit import append_audit_log
from app.services.validation import OfferValidationError, assert_offer_valid
from sqlalchemy.orm import Session


class LegalModeImmutableError(Exception):
    """Raised when legal_mode is changed on a published (active) offer."""


def assert_legal_mode_mutable(offer: Offer, new_mode: LegalMode | None) -> None:
    if new_mode is None:
        return
    if offer.is_active and new_mode != offer.legal_mode:
        raise LegalModeImmutableError(
            "legal_mode cannot be changed after the offer is published (is_active=true)."
        )


def offer_to_audit_payload(offer: Offer) -> dict[str, Any]:
    return {
        "id": offer.id,
        "offer_type": offer.offer_type.value,
        "legal_mode": offer.legal_mode.value,
        "title": offer.title,
        "base_amount_cents": offer.base_amount_cents,
        "is_active": offer.is_active,
    }


def build_offer_from_dict(data: dict[str, Any]) -> Offer:
    base_cents = data.get("base_amount_cents")
    if base_cents is None and "base_amount_eur" in data:
        base_cents = eur_to_cents(data["base_amount_eur"])
    if base_cents is None:
        raise OfferValidationError("base_amount_eur or base_amount_cents is required")

    daily_cap_cents = data.get("daily_cost_cap_per_person_cents")
    if daily_cap_cents is None and data.get("daily_cost_cap_per_person_eur") is not None:
        daily_cap_cents = eur_to_cents(data["daily_cost_cap_per_person_eur"])

    deposit_cents = data.get("deposit_amount_cents")
    if deposit_cents is None and data.get("deposit_amount_eur") is not None:
        deposit_cents = eur_to_cents(data["deposit_amount_eur"])

    return Offer(
        id=data["id"],
        offer_type=data["offer_type"],
        legal_mode=data["legal_mode"],
        title=data["title"],
        description=data.get("description"),
        origin_port_id=data.get("origin_port_id"),
        dest_port_id=data.get("dest_port_id"),
        voyage_id=data.get("voyage_id"),
        voyage_leg_id=data.get("voyage_leg_id"),
        base_amount_cents=int(base_cents),
        currency=data.get("currency") or "EUR",
        daily_cost_cap_per_person_cents=daily_cap_cents,
        zero_profit_acknowledged=bool(data.get("zero_profit_acknowledged", False)),
        skipper_equal_share=bool(data.get("skipper_equal_share", False)),
        nuc_flag=data.get("nuc_flag"),
        skipper_credential=data.get("skipper_credential"),
        passenger_liability_insurance_ref=data.get("passenger_liability_insurance_ref"),
        deposit_amount_cents=deposit_cents,
        is_active=bool(data.get("is_active", True)),
    )


def create_offer(db: Session, data: dict[str, Any], *, actor_id: str | None = None) -> Offer:
    if db.get(Offer, data["id"]):
        raise OfferValidationError(f"Offer id already exists: {data['id']}")

    offer = build_offer_from_dict(data)
    assert_offer_valid(offer)
    db.add(offer)

    if offer.legal_mode == LegalMode.co_navigation and offer.daily_cost_cap_per_person_cents:
        db.add(
            CostShareLedger(
                offer_id=offer.id,
                daily_cap_per_person_cents=offer.daily_cost_cap_per_person_cents,
                cap_respected=True,
                skipper_share_included=offer.skipper_equal_share,
            )
        )

    append_audit_log(
        db,
        action="offer.created",
        entity_type="offer",
        entity_id=offer.id,
        payload=offer_to_audit_payload(offer),
        actor_id=actor_id,
    )
    db.commit()
    db.refresh(offer)
    return offer


def update_offer(
    db: Session,
    offer_id: str,
    patch: dict[str, Any],
    *,
    actor_id: str | None = None,
) -> Offer:
    offer = db.get(Offer, offer_id)
    if offer is None:
        raise KeyError(offer_id)

    if "legal_mode" in patch:
        new_mode = patch["legal_mode"]
        assert_legal_mode_mutable(offer, new_mode)
        if new_mode != offer.legal_mode:
            offer.legal_mode = new_mode

    if "title" in patch and patch["title"] is not None:
        offer.title = patch["title"]
    if "description" in patch:
        offer.description = patch["description"]
    if "is_active" in patch and patch["is_active"] is not None:
        offer.is_active = bool(patch["is_active"])

    if patch.get("base_amount_eur") is not None:
        offer.base_amount_cents = eur_to_cents(patch["base_amount_eur"])
    elif patch.get("base_amount_cents") is not None:
        offer.base_amount_cents = int(patch["base_amount_cents"])

    assert_offer_valid(offer)

    append_audit_log(
        db,
        action="offer.updated",
        entity_type="offer",
        entity_id=offer.id,
        payload={**offer_to_audit_payload(offer), "patch_keys": sorted(patch.keys())},
        actor_id=actor_id,
    )
    db.commit()
    db.refresh(offer)
    return offer
