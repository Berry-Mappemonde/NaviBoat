from math import ceil

from app.models.compliance import (
    CredentialGrant,
    InsurancePolicy,
    NauticalCV,
    SkipperCredential,
    Vessel,
)
from app.models.enums import LegalMode, OfferType
from app.models.offer import Offer
from app.models.user import User
from app.models.voyage import VoyageLeg
from app.time_utils import utc_now
from sqlalchemy import select
from sqlalchemy.orm import Session


class OfferValidationError(Exception):
    def __init__(self, message: str):
        self.message = message
        super().__init__(message)


COMMERCIAL_TYPES = {OfferType.bareboat, OfferType.skippered_charter, OfferType.cabin}
SKIPPERED_TYPES = {OfferType.skippered_charter, OfferType.cabin, OfferType.voyage_leg}
NUC_EVIDENCE_REQUIRED = "Select a vessel with approved NUC evidence."
SKIPPER_EVIDENCE_REQUIRED = "Select an approved, current professional skipper credential."
INSURANCE_EVIDENCE_REQUIRED = (
    "Select approved, active passenger liability insurance for this vessel."
)


def validate_offer_compliance(offer: Offer, *, require_declarations: bool = True) -> list[str]:
    errors: list[str] = []
    if offer.offer_type in COMMERCIAL_TYPES and offer.legal_mode != LegalMode.commercial_charter:
        errors.append(f"{offer.offer_type.value} requires legal_mode commercial_charter (Mode B).")

    if offer.legal_mode == LegalMode.co_navigation:
        if offer.price_on_request:
            if offer.base_amount_cents != 0 or offer.daily_cost_cap_per_person_cents is not None:
                errors.append("An on-request Mode A offer has no published amount or daily cap.")
        elif (
            offer.daily_cost_cap_per_person_cents is None
            or offer.daily_cost_cap_per_person_cents <= 0
        ):
            errors.append("Mode A requires a positive daily cost cap per person in cents.")
        if not offer.skipper_equal_share:
            errors.append("Mode A requires skipper equal share in cost sharing.")
        if not offer.zero_profit_acknowledged:
            errors.append("Mode A requires zero profit acknowledgment.")
        if offer.deposit_amount_cents is not None:
            errors.append("Mode A forbids deposits.")
        if offer.commercial_invoice_requested:
            errors.append("Mode A forbids commercial invoices.")

    if offer.legal_mode == LegalMode.commercial_charter and require_declarations:
        if offer.price_on_request and offer.catalog_kind == "expedition":
            if (
                offer.base_amount_cents != 0
                or offer.deposit_amount_cents is not None
                or offer.nuc_flag is not None
                or offer.passenger_liability_insurance_ref
                or offer.skipper_credential
            ):
                errors.append(
                    "An on-request expedition cabin has no published tariff or sample evidence."
                )
        elif offer.nuc_flag is not True:
            errors.append("Mode B requires a vessel with NUC verification.")
        if not (offer.price_on_request and offer.catalog_kind == "expedition"):
            if not offer.passenger_liability_insurance_ref:
                errors.append("Mode B requires passenger liability insurance.")
            # Seeded cabin offers predate professional skipper verification.
            if (
                offer.offer_type in SKIPPERED_TYPES
                and (offer.offer_type != OfferType.cabin or offer.owner_id is not None)
                and not offer.skipper_credential
            ):
                errors.append("Mode B requires a verified professional skipper credential.")

    if offer.offer_type == OfferType.voyage_leg:
        if not offer.origin_port_id or not offer.dest_port_id:
            errors.append("voyage_leg requires origin and destination ports.")
        if not offer.voyage_id:
            errors.append("voyage_leg must be attached to a Voyage.")

    return errors


def assert_offer_valid(offer: Offer, *, require_declarations: bool = True) -> None:
    errors = validate_offer_compliance(offer, require_declarations=require_declarations)
    if errors:
        raise OfferValidationError("; ".join(errors))


def assert_offer_itinerary(db: Session, offer: Offer) -> None:
    leg = db.get(VoyageLeg, offer.voyage_leg_id) if offer.voyage_leg_id else None
    if offer.voyage_leg_id and (
        leg is None
        or offer.offer_type not in {OfferType.voyage_leg, OfferType.cabin}
        or (leg.voyage_id, leg.origin_port_id, leg.dest_port_id)
        != (offer.voyage_id, offer.origin_port_id, offer.dest_port_id)
    ):
        raise OfferValidationError("Linked leg must match the offer's voyage and ports.")

    if offer.legal_mode != LegalMode.co_navigation:
        return
    days = 1
    if leg and leg.departure_at and leg.arrival_eta:
        days = max(1, ceil((leg.arrival_eta - leg.departure_at).total_seconds() / 86400))
    cap = offer.daily_cost_cap_per_person_cents
    if cap is not None and offer.base_amount_cents > cap * days:
        raise OfferValidationError(
            f"Mode A participation amount exceeds the daily cap for {days} day(s)."
        )


def commercial_evidence(
    db: Session, offer: Offer, *, lock: bool = False
) -> tuple[list[str], Vessel | None, SkipperCredential | None, InsurancePolicy | None]:
    errors: list[str] = []
    today = utc_now().date()
    options = {"with_for_update": lock, "populate_existing": lock}
    vessel = db.get(Vessel, offer.vessel_id, **options) if offer.vessel_id else None
    if (
        vessel is None
        or vessel.owner_id != offer.owner_id
        or vessel.archived_at is not None
        or not vessel.nuc_verified
        or vessel.nuc_verified_at is None
    ):
        errors.append(NUC_EVIDENCE_REQUIRED)

    credential = None
    if offer.offer_type in SKIPPERED_TYPES or offer.skipper_credential_id:
        if offer.skipper_credential_id:
            credential = db.get(SkipperCredential, offer.skipper_credential_id, **options)
        if (
            credential is None
            or not _skipper_available(db, credential, offer.owner_id)
            or credential.archived_at is not None
            or credential.verified_at is None
            or credential.verified_by is None
            or not credential.issued_at <= today <= credential.expires_at
        ):
            errors.append(SKIPPER_EVIDENCE_REQUIRED)

    policy = (
        db.get(InsurancePolicy, offer.insurance_policy_id, **options)
        if offer.insurance_policy_id
        else None
    )
    if (
        vessel is None
        or policy is None
        or policy.vessel_id != vessel.id
        or policy.archived_at is not None
        or not policy.passenger_liability_covered
        or policy.verified_at is None
        or not policy.valid_from <= today <= policy.valid_until
    ):
        errors.append(INSURANCE_EVIDENCE_REQUIRED)
    return errors, vessel, credential, policy


def _skipper_available(
    db: Session, credential: SkipperCredential, publisher_id: str | None
) -> bool:
    if publisher_id is None:
        return False
    skipper = db.get(User, credential.user_id)
    if skipper is None or not skipper.is_active:
        return False
    if skipper.id == publisher_id:
        return True
    grant = db.get(CredentialGrant, (credential.id, publisher_id), populate_existing=True)
    return grant is not None and grant.revoked_at is None


def instant_book_eligible(db: Session, guest: User) -> bool:
    cv = db.scalar(select(NauticalCV).where(NauticalCV.user_id == guest.id).with_for_update())
    return bool(
        cv
        and cv.archived_at is None
        and cv.id_verified_at is not None
        and cv.cv_verified_at is not None
    )
