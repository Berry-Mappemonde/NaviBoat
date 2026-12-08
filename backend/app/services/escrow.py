from datetime import date
from enum import Enum

from app.models.booking import Booking, EscrowAuthorization
from app.models.enums import BookingStatus, CaptureTrigger, EscrowStatus, LegalMode, OfferType
from app.models.finance import Account, JournalEntry
from app.models.offer import Offer
from app.models.voyage import VoyageLeg
from app.money import eur_to_cents
from app.services.ledger import Posting, post_entry
from app.services.payments import payment_provider, simulated_payment_provider
from app.services.pricing import MAX_CENTS, compute_price_breakdown_from_cents
from app.services.settlement import cash_box_items, settle_cash_box
from app.services.validation import OfferValidationError
from app.time_utils import utc_now
from sqlalchemy import select
from sqlalchemy.orm import Session


class EscrowTransitionError(ValueError):
    pass


class BerthCapacityError(ValueError):
    pass


class BookingPeriodConflict(ValueError):
    pass


class EscrowEvent(str, Enum):
    departure = "departure"
    arrival = "arrival"
    cancel = "cancel"
    weather_clause = "weather_clause"
    release = "release"
    dispute = "dispute"


WHOLE_BOAT = {OfferType.bareboat, OfferType.skippered_charter}
INACTIVE_BOOKINGS = {BookingStatus.cancelled, BookingStatus.voided, BookingStatus.refunded}
UNFUNDED = {EscrowStatus.authorized, EscrowStatus.capture_scheduled}

ALLOWED_TRANSITIONS = {
    EscrowStatus.authorized: {EscrowStatus.capture_scheduled, EscrowStatus.voided},
    EscrowStatus.capture_scheduled: {EscrowStatus.captured, EscrowStatus.voided},
    EscrowStatus.captured: {
        EscrowStatus.payout_pending,
        EscrowStatus.refunded,
        EscrowStatus.disputed,
    },
    EscrowStatus.payout_pending: {
        EscrowStatus.paid_out,
        EscrowStatus.refunded,
        EscrowStatus.disputed,
    },
    EscrowStatus.disputed: {EscrowStatus.paid_out, EscrowStatus.refunded},
    EscrowStatus.paid_out: set(),
    EscrowStatus.voided: set(),
    EscrowStatus.refunded: set(),
}


def _transition(escrow: EscrowAuthorization, new_status: EscrowStatus) -> None:
    if new_status not in ALLOWED_TRANSITIONS[escrow.status]:
        raise EscrowTransitionError(
            f"Cannot move escrow from {escrow.status.value} to {new_status.value}."
        )
    escrow.status = new_status


def _lock_leg(db: Session, leg_id: str) -> VoyageLeg | None:
    return db.get(VoyageLeg, leg_id, with_for_update=True, populate_existing=True)


def _lock_available_berths(db: Session, offer: Offer, seats: int) -> VoyageLeg:
    leg = _lock_leg(db, offer.voyage_leg_id) if offer.voyage_leg_id else None
    if leg is None:
        raise BerthCapacityError("This offer has no voyage leg with bookable berths.")
    if seats > leg.berths_left:
        raise BerthCapacityError(
            f"Requested {seats} berth(s) but only {leg.berths_left} remaining."
        )
    return leg


def check_rental_period(
    db: Session, offer: Offer, start_date: date | None, end_date: date | None
) -> None:
    if start_date is None or end_date is None or start_date >= end_date:
        raise OfferValidationError("Select a start date and a later end date.")
    active = select(Booking.id).where(
        Booking.offer_id == offer.id, Booking.status.not_in(INACTIVE_BOOKINGS)
    )
    if db.scalar(
        active.where(
            Booking.start_date.is_(None),
            Booking.status.in_((BookingStatus.pending, BookingStatus.confirmed)),
        ).limit(1)
    ):
        raise BookingPeriodConflict("An existing undated charter needs to be resolved.")
    if db.scalar(
        active.where(
            Booking.start_date < end_date,
            Booking.end_date > start_date,
        ).limit(1)
    ):
        raise BookingPeriodConflict("The selected dates are already reserved.")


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
    *,
    start_date: date | None = None,
    end_date: date | None = None,
    access_token_hash: str | None = None,
    simulation: bool = False,
    expected_total_amount_cents: int | None = None,
) -> tuple[Booking, EscrowAuthorization]:
    offer = db.get(Offer, offer_id, with_for_update=True, populate_existing=True)
    if offer is None:
        raise OfferValidationError("Offer not found.")
    if offer.price_on_request:
        raise OfferValidationError(
            "This offer is on request. It cannot be reserved until a price is published."
        )
    if berths_reserved < 1:
        raise BerthCapacityError("At least one berth must be reserved.")
    if base_amount_cents is None:
        base_amount_cents = (
            offer.checkout_base_amount_cents
            if base_amount_eur is None
            else eur_to_cents(base_amount_eur)
        )
    leg = None
    if offer.offer_type in WHOLE_BOAT:
        check_rental_period(db, offer, start_date, end_date)
        if berths_reserved != 1:
            raise OfferValidationError(
                "Whole-boat charters reserve the boat, without seat selection."
            )
    else:
        if start_date is not None or end_date is not None:
            raise OfferValidationError("Seat bookings use the published voyage leg dates.")
        leg = _lock_available_berths(db, offer, berths_reserved)

    days, daily_cap = None, None
    deposit = offer.deposit_amount_cents
    contract: str | None = f"SIM-CONTRACT-{booking_id}"
    if offer.legal_mode == LegalMode.co_navigation:
        if deposit is not None:
            raise OfferValidationError("Mode A forbids deposits.")
        if offer.cost_share_ledger is not None and offer.cost_share_ledger.settled_at is not None:
            raise BookingPeriodConflict("Ship’s Cash Box has closed for this departure.")
        contract = None
        daily_cap = offer.daily_cost_cap_per_person_cents
        days = offer.cost_share_days
        if daily_cap is None or base_amount_cents > daily_cap * days:
            raise OfferValidationError("Mode A participation exceeds the daily cost cap.")

    price = compute_price_breakdown_from_cents(db, base_amount_cents * berths_reserved)
    if base_amount_cents <= 0 or price.psp_fee_cents < 0 or price.total_amount_cents > MAX_CENTS:
        raise OfferValidationError("Booking total exceeds the supported cents range.")
    if (
        expected_total_amount_cents is not None
        and price.total_amount_cents != expected_total_amount_cents
    ):
        raise BookingPeriodConflict("The checkout quote changed. Refresh the price and try again.")
    if leg is not None:
        leg.berths_left -= berths_reserved
    booking = Booking(
        id=booking_id,
        offer_id=offer_id,
        guest_name=guest_name,
        guest_user_id=guest_user_id,
        instant_book=instant_book,
        status=booking_status,
        start_date=start_date,
        end_date=end_date,
        voyage_leg_id=leg.id if leg else None,
        seats_reserved=berths_reserved if leg else None,
        access_token_hash=access_token_hash,
        simulation=simulation,
        contract_reference=contract,
        cost_share_days=days,
        cost_share_daily_cap_cents=daily_cap,
    )
    provider = simulated_payment_provider if simulation else payment_provider
    escrow = EscrowAuthorization(
        id=f"esc_{booking_id}",
        booking=booking,
        status=EscrowStatus.authorized,
        capture_trigger=capture_trigger,
        authorized_amount_cents=price.total_amount_cents,
        base_amount_cents=price.base_amount_cents,
        psp_fee_cents=price.psp_fee_cents,
        naviboat_fee_cents=price.naviboat_fee_cents,
        deposit_amount_cents=deposit,
        provider_reference=provider.process("authorize", booking_id, price.total_amount_cents),
        deposit_reference=provider.process("hold_deposit", booking_id, deposit)
        if deposit
        else None,
    )
    db.add(escrow)
    db.flush()
    return booking, escrow


def _principal(escrow: EscrowAuthorization) -> int:
    if escrow.base_amount_cents is None:
        return escrow.authorized_amount_cents
    return escrow.base_amount_cents


def _capture(db: Session, escrow: EscrowAuthorization, *, legacy_opening: bool = False) -> None:
    amount = escrow.authorized_amount_cents
    psp_fee = escrow.psp_fee_cents or 0
    platform_fee = escrow.naviboat_fee_cents or 0
    if not legacy_opening:
        _transition(escrow, EscrowStatus.captured)
        escrow.captured_at = utc_now()
    if amount:
        receipt = None if legacy_opening else payment_provider.process("capture", escrow.id, amount)
        post_entry(
            db,
            escrow.booking_id,
            "legacy_opening" if legacy_opening else "capture",
            Posting(Account.psp_clearing, debit=amount),
            Posting(Account.escrow_liability, credit=_principal(escrow)),
            Posting(Account.psp_fee_recovery, credit=psp_fee),
            Posting(Account.naviboat_fee_revenue, credit=platform_fee),
            provider_reference=receipt,
        )
    if psp_fee:
        post_entry(
            db,
            escrow.booking_id,
            "psp_fee",
            Posting(Account.psp_fee_expense, debit=psp_fee),
            Posting(Account.psp_clearing, credit=psp_fee),
        )


def _open_legacy_capture(db: Session, escrow: EscrowAuthorization) -> None:
    if escrow.base_amount_cents is None and not db.scalar(
        select(JournalEntry.id)
        .where(
            JournalEntry.booking_id == escrow.booking_id,
            JournalEntry.event.in_(
                ("capture", "legacy_opening"),
            ),
        )
        .limit(1)
    ):
        _capture(db, escrow, legacy_opening=True)


def _refund_guest(
    db: Session, escrow: EscrowAuthorization, refund: int, *, regularization: bool
) -> None:
    if not refund:
        return
    event = "regularize" if regularization else "refund"
    principal = _principal(escrow) - escrow.regularization_cents
    allocation = (
        (Posting(Account.escrow_liability, debit=refund),)
        if regularization
        else (
            Posting(
                Account.host_payable if escrow.payout_pending_at else Account.escrow_liability,
                debit=principal,
            ),
            Posting(Account.psp_fee_recovery, debit=escrow.psp_fee_cents or 0),
            Posting(Account.naviboat_fee_revenue, debit=escrow.naviboat_fee_cents or 0),
        )
    )
    post_entry(
        db,
        escrow.booking_id,
        event,
        *allocation,
        Posting(Account.guest_refund, credit=refund),
    )
    receipt = payment_provider.process(event, escrow.id, refund)
    post_entry(
        db,
        escrow.booking_id,
        "refund_settled",
        Posting(Account.guest_refund, debit=refund),
        Posting(Account.psp_clearing, credit=refund),
        provider_reference=receipt,
    )


def _queue_payout(db: Session, escrow: EscrowAuthorization) -> None:
    _open_legacy_capture(db, escrow)
    _transition(escrow, EscrowStatus.payout_pending)
    escrow.payout_pending_at = utc_now()
    net = _principal(escrow) - escrow.regularization_cents
    if net:
        post_entry(
            db,
            escrow.booking_id,
            "payout_pending",
            Posting(Account.escrow_liability, debit=net),
            Posting(Account.host_payable, credit=net),
        )


def _arrive(db: Session, offer: Offer, escrow: EscrowAuthorization) -> None:
    ledger = offer.cost_share_ledger
    if offer.legal_mode == LegalMode.commercial_charter or escrow.base_amount_cents is None:
        _queue_payout(db, escrow)
        return
    if ledger is None or ledger.settled_at is not None:
        raise EscrowTransitionError("Ship’s Cash Box is unavailable or has already closed.")
    participants = list(
        db.scalars(
            select(EscrowAuthorization)
            .join(EscrowAuthorization.booking)
            .where(
                Booking.offer_id == offer.id,
                Booking.status.not_in(INACTIVE_BOOKINGS),
                EscrowAuthorization.base_amount_cents.is_not(None),
            )
            .order_by(Booking.created_at, Booking.id)
            .with_for_update(of=EscrowAuthorization)
        )
    )
    if any(participant.status != EscrowStatus.captured for participant in participants):
        raise EscrowTransitionError(
            "Capture or cancel all current reservations before settling the cash box."
        )
    refunds = settle_cash_box(ledger, cash_box_items(db, offer.id), participants)
    for participant, refund in zip(participants, refunds, strict=True):
        _refund_guest(db, participant, refund, regularization=True)
        participant.regularization_cents = refund
        _queue_payout(db, participant)


def _release_deposit(escrow: EscrowAuthorization) -> None:
    if escrow.deposit_amount_cents and escrow.deposit_released_at is None:
        payment_provider.process("release_deposit", escrow.id, escrow.deposit_amount_cents)
        escrow.deposit_released_at = utc_now()


def _restore_berths(db: Session, booking: Booking) -> None:
    if booking.voyage_leg_id is not None and booking.seats_reserved is not None:
        leg = _lock_leg(db, booking.voyage_leg_id)
        if leg is None or leg.berths_left + booking.seats_reserved > leg.berths_total:
            raise EscrowTransitionError(
                "The reserved berths cannot be restored to their voyage leg."
            )
        leg.berths_left += booking.seats_reserved


def _cancel(db: Session, escrow: EscrowAuthorization) -> None:
    if escrow.status in UNFUNDED:
        _transition(escrow, EscrowStatus.voided)
        payment_provider.process("void", escrow.id, escrow.authorized_amount_cents)
        escrow.booking.status = BookingStatus.voided
    else:
        if escrow.booking.cost_share_days is not None and escrow.payout_pending_at:
            raise EscrowTransitionError("A settled Ship’s Cash Box cannot be cancelled.")
        _transition(escrow, EscrowStatus.refunded)
        _open_legacy_capture(db, escrow)
        _refund_guest(db, escrow, escrow.authorized_amount_cents, regularization=False)
        escrow.booking.status = BookingStatus.refunded
    _release_deposit(escrow)
    _restore_berths(db, escrow.booking)


def apply_escrow_event(
    db: Session,
    offer: Offer,
    escrow: EscrowAuthorization,
    event: EscrowEvent,
) -> None:
    if event in {EscrowEvent.cancel, EscrowEvent.weather_clause}:
        _cancel(db, escrow)
    elif event == EscrowEvent.dispute:
        _transition(escrow, EscrowStatus.disputed)
    elif event == EscrowEvent.release:
        if escrow.payout_pending_at is None:
            raise EscrowTransitionError("Escrow must be pending payout before release.")
        _transition(escrow, EscrowStatus.paid_out)
        amount = _principal(escrow) - escrow.regularization_cents
        if amount:
            reference = payment_provider.process("payout", escrow.id, amount)
            post_entry(
                db,
                escrow.booking_id,
                "payout",
                Posting(Account.host_payable, debit=amount),
                Posting(Account.psp_clearing, credit=amount),
                provider_reference=reference,
            )
        _release_deposit(escrow)
        escrow.released_at = utc_now()
        escrow.booking.status = BookingStatus.completed
    elif event == EscrowEvent.arrival and escrow.status == EscrowStatus.captured:
        _arrive(db, offer, escrow)
    else:
        if escrow.booking.status != BookingStatus.confirmed:
            raise EscrowTransitionError("Booking must be confirmed before capture.")
        trigger = (
            EscrowEvent.arrival
            if escrow.capture_trigger == CaptureTrigger.leg_arrival
            else EscrowEvent.departure
        )
        if event != trigger:
            raise EscrowTransitionError(f"Capture requires the {trigger.value} event.")
        if escrow.status == EscrowStatus.authorized:
            _transition(escrow, EscrowStatus.capture_scheduled)
            escrow.capture_scheduled_at = utc_now()
        else:
            _capture(db, escrow)
    db.flush()
