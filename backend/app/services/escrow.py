from app.models.booking import Booking, EscrowAuthorization
from app.models.enums import BookingStatus, CaptureTrigger, EscrowStatus
from app.models.offer import Offer
from app.models.voyage import VoyageLeg
from app.money import eur_to_cents
from app.services.pricing import compute_price_breakdown_from_cents
from app.services.validation import OfferValidationError
from app.time_utils import utc_now
from sqlalchemy.orm import Session


class EscrowTransitionError(Exception):
    def __init__(self, message: str):
        self.message = message
        super().__init__(message)


class BerthCapacityError(Exception):
    def __init__(self, message: str):
        self.message = message
        super().__init__(message)


ALLOWED_TRANSITIONS: dict[EscrowStatus, set[EscrowStatus]] = {
    EscrowStatus.authorized: {EscrowStatus.capture_pending, EscrowStatus.refunded},
    EscrowStatus.capture_pending: {EscrowStatus.captured, EscrowStatus.refunded},
    EscrowStatus.captured: {EscrowStatus.released},
    EscrowStatus.released: set(),
    EscrowStatus.refunded: set(),
}


def _transition(escrow: EscrowAuthorization, new_status: EscrowStatus) -> None:
    allowed = ALLOWED_TRANSITIONS.get(escrow.status, set())
    if new_status not in allowed:
        raise EscrowTransitionError(
            f"Cannot transition escrow from {escrow.status.value} to {new_status.value}"
        )
    escrow.status = new_status


def _reserve_berths(db: Session, offer_id: str, berths_reserved: int) -> None:
    if berths_reserved < 1:
        raise BerthCapacityError("At least one berth must be reserved.")
    offer = db.query(Offer).filter(Offer.id == offer_id).first()
    if not offer or not offer.voyage_leg_id:
        return
    leg = db.get(VoyageLeg, offer.voyage_leg_id, with_for_update=True)
    if leg is None:
        return
    if leg.berths_left < berths_reserved:
        raise BerthCapacityError(
            f"Requested {berths_reserved} berth(s) but only {leg.berths_left} remaining."
        )
    leg.berths_left -= berths_reserved


def create_booking_with_escrow(
    db: Session,
    booking_id: str,
    offer_id: str,
    guest_name: str,
    base_amount_eur: float | None = None,
    base_amount_cents: int | None = None,
    capture_trigger: CaptureTrigger = CaptureTrigger.leg_departure,
    berths_reserved: int = 1,
    booking_status: BookingStatus = BookingStatus.confirmed,
    guest_user_id: str | None = None,
    instant_book: bool = False,
) -> tuple[Booking, EscrowAuthorization]:
    if base_amount_cents is None:
        if base_amount_eur is None:
            raise ValueError("base_amount_eur or base_amount_cents is required")
        base_amount_cents = eur_to_cents(base_amount_eur)

    breakdown = compute_price_breakdown_from_cents(db, base_amount_cents)
    if breakdown.total_amount_cents > 2**63 - 1:
        raise OfferValidationError("Booking total exceeds the supported cents range.")
    _reserve_berths(db, offer_id, berths_reserved)
    booking = Booking(
        id=booking_id,
        offer_id=offer_id,
        guest_name=guest_name,
        guest_user_id=guest_user_id,
        instant_book=instant_book,
        status=booking_status,
    )
    escrow = EscrowAuthorization(
        id=f"esc_{booking_id}",
        booking_id=booking_id,
        status=EscrowStatus.authorized,
        capture_trigger=capture_trigger,
        authorized_amount_cents=breakdown.total_amount_cents,
    )
    db.add(booking)
    db.add(escrow)
    db.commit()
    db.refresh(booking)
    db.refresh(escrow)
    return booking, escrow


def on_leg_departure(db: Session, escrow_id: str) -> EscrowAuthorization:
    escrow = db.query(EscrowAuthorization).filter(EscrowAuthorization.id == escrow_id).first()
    if not escrow:
        raise EscrowTransitionError("Escrow not found")
    if escrow.booking.status != BookingStatus.confirmed:
        raise EscrowTransitionError("Booking must be confirmed before capture.")
    if escrow.capture_trigger not in (CaptureTrigger.leg_departure, CaptureTrigger.checkin):
        raise EscrowTransitionError("Capture trigger is not leg_departure")
    _transition(escrow, EscrowStatus.capture_pending)
    _transition(escrow, EscrowStatus.captured)
    escrow.captured_at = utc_now()
    db.commit()
    db.refresh(escrow)
    return escrow


def on_leg_arrival(db: Session, escrow_id: str) -> EscrowAuthorization:
    escrow = db.query(EscrowAuthorization).filter(EscrowAuthorization.id == escrow_id).first()
    if not escrow:
        raise EscrowTransitionError("Escrow not found")
    if escrow.booking.status != BookingStatus.confirmed:
        raise EscrowTransitionError("Booking must be confirmed before capture.")
    if escrow.capture_trigger != CaptureTrigger.leg_arrival:
        raise EscrowTransitionError("Capture trigger is not leg_arrival")
    if escrow.status == EscrowStatus.authorized:
        _transition(escrow, EscrowStatus.capture_pending)
    if escrow.status == EscrowStatus.capture_pending:
        _transition(escrow, EscrowStatus.captured)
        escrow.captured_at = utc_now()
    db.commit()
    db.refresh(escrow)
    return escrow


def release_after_payout_window(db: Session, escrow_id: str) -> EscrowAuthorization:
    escrow = db.query(EscrowAuthorization).filter(EscrowAuthorization.id == escrow_id).first()
    if not escrow:
        raise EscrowTransitionError("Escrow not found")
    if escrow.status != EscrowStatus.captured:
        raise EscrowTransitionError("Escrow must be captured before release")
    _transition(escrow, EscrowStatus.released)
    escrow.released_at = utc_now()
    db.commit()
    db.refresh(escrow)
    return escrow
