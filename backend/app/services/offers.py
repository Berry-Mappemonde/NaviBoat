"""Offer drafts and publication with compliance and audit checks."""

from typing import Any

from app.models.enums import LegalMode, UserRole
from app.models.offer import CostShareLedger, Offer
from app.models.user import User
from app.money import eur_to_cents
from app.services.audit import append_audit_log
from app.services.validation import (
    OfferValidationError,
    assert_offer_itinerary,
    assert_offer_valid,
    commercial_evidence,
)
from app.time_utils import utc_now
from sqlalchemy.orm import Session


class LegalModeImmutableError(Exception):
    """Raised when the legal mode of a previously published offer changes."""


def assert_legal_mode_mutable(offer: Offer, new_mode: LegalMode | None) -> None:
    if (
        new_mode is not None
        and (offer.is_active or offer.published_at)
        and new_mode != offer.legal_mode
    ):
        raise LegalModeImmutableError("Legal mode cannot be changed after publication.")


def may_manage_offer(offer: Offer, user: User | None) -> bool:
    return user is not None and (offer.owner_id == user.id or user.role == UserRole.admin)


def _managed_offer(db: Session, offer_id: str, actor: User) -> Offer:
    offer = db.get(Offer, offer_id, with_for_update=True, populate_existing=True)
    if offer is None or not may_manage_offer(offer, actor):
        raise KeyError(offer_id)
    return offer


def _assign_fields(offer: Offer, data: dict[str, Any]) -> None:
    fields = data.copy()
    for name in ("base_amount", "daily_cost_cap_per_person", "deposit_amount"):
        key = f"{name}_eur"
        if key in fields:
            value = fields.pop(key)
            if value is not None or name != "base_amount":
                fields[f"{name}_cents"] = eur_to_cents(value) if value is not None else None
    for name, value in fields.items():
        if name in {"title", "legal_mode", "base_amount_cents"} and value is None:
            continue
        setattr(offer, name, value)


def _sync_cost_share_ledger(offer: Offer) -> None:
    cap = offer.daily_cost_cap_per_person_cents
    if offer.legal_mode != LegalMode.co_navigation or cap is None:
        return
    if offer.cost_share_ledger is None:
        offer.cost_share_ledger = CostShareLedger(daily_cap_per_person_cents=cap)
    else:
        offer.cost_share_ledger.daily_cap_per_person_cents = cap


def _activate(db: Session, offer: Offer, actor: User) -> None:
    if offer.owner_id is None:
        offer.owner_id = actor.id
    if offer.legal_mode == LegalMode.commercial_charter:
        errors, vessel, credential, policy = commercial_evidence(db, offer, lock=True)
        if errors:
            raise OfferValidationError(" ".join(errors))
        offer.nuc_flag = vessel is not None
        offer.skipper_credential = credential.credential_type.value if credential else None
        offer.passenger_liability_insurance_ref = policy.id if policy else None
    assert_offer_valid(offer)
    offer.is_active = True
    offer.published_at = offer.published_at or utc_now()
    _sync_cost_share_ledger(offer)


def _commit_offer(
    db: Session, offer: Offer, actor: User, action: str, *, patch_keys: list[str] | None = None
) -> Offer:
    payload: dict[str, Any] = {
        "id": offer.id,
        "offer_type": offer.offer_type.value,
        "legal_mode": offer.legal_mode.value,
        "title": offer.title,
        "base_amount_cents": offer.base_amount_cents,
        "is_active": offer.is_active,
        "vessel_id": offer.vessel_id,
        "skipper_credential_id": offer.skipper_credential_id,
        "insurance_policy_id": offer.insurance_policy_id,
    }
    if patch_keys is not None:
        payload["patch_keys"] = patch_keys
    append_audit_log(
        db,
        action=action,
        entity_type="offer",
        entity_id=offer.id,
        payload=payload,
        actor_id=actor.id,
    )
    db.commit()
    db.refresh(offer)
    return offer


def create_offer(db: Session, data: dict[str, Any], *, actor: User) -> Offer:
    if db.get(Offer, data["id"]):
        raise OfferValidationError(f"Offer id already exists: {data['id']}")
    fields = {
        name: value
        for name, value in data.items()
        if name
        not in {"is_active", "nuc_flag", "skipper_credential", "passenger_liability_insurance_ref"}
    }
    offer = Offer(owner_id=actor.id, is_active=False)
    _assign_fields(offer, fields)
    assert_offer_valid(offer, require_declarations=False)
    assert_offer_itinerary(db, offer)
    if data.get("is_active"):
        _activate(db, offer, actor)
    db.add(offer)
    return _commit_offer(
        db, offer, actor, "offer.published" if offer.is_active else "offer.created"
    )


def publish_offer(db: Session, offer_id: str, *, actor: User) -> Offer:
    offer = _managed_offer(db, offer_id, actor)
    if offer.is_active:
        return offer
    assert_offer_valid(offer, require_declarations=False)
    assert_offer_itinerary(db, offer)
    _activate(db, offer, actor)
    return _commit_offer(db, offer, actor, "offer.published")


def update_offer(db: Session, offer_id: str, patch: dict[str, Any], *, actor: User) -> Offer:
    offer = _managed_offer(db, offer_id, actor)
    assert_legal_mode_mutable(offer, patch.get("legal_mode"))
    _assign_fields(offer, {name: value for name, value in patch.items() if name != "is_active"})
    assert_offer_valid(offer, require_declarations=False)
    if offer.owner_id is not None or patch.get("is_active") is True and not offer.is_active:
        assert_offer_itinerary(db, offer)
    if patch.get("is_active") is False:
        if offer.is_active and offer.published_at is None:
            offer.published_at = offer.created_at
        offer.is_active = False
    elif (offer.is_active and offer.owner_id is not None) or (
        not offer.is_active and patch.get("is_active") is True
    ):
        _activate(db, offer, actor)
    return _commit_offer(db, offer, actor, "offer.updated", patch_keys=sorted(patch))
