import pytest
from app.models.enums import CaptureTrigger, EscrowStatus
from app.models.offer import Offer
from app.services.escrow import (
    EscrowEvent,
    EscrowTransitionError,
    apply_escrow_event,
    create_booking_with_escrow,
)


def test_escrow_departure_capture_flow(db_session):
    booking, escrow = create_booking_with_escrow(
        db_session,
        booking_id="bkg_test1",
        offer_id="offer-leg-med-modea",
        guest_name="Alice",
        capture_trigger=CaptureTrigger.leg_departure,
    )
    offer = db_session.get_one(Offer, booking.offer_id)
    assert escrow.status == EscrowStatus.authorized
    for event, status in (
        (EscrowEvent.departure, EscrowStatus.capture_scheduled),
        (EscrowEvent.departure, EscrowStatus.captured),
        (EscrowEvent.arrival, EscrowStatus.payout_pending),
        (EscrowEvent.release, EscrowStatus.paid_out),
    ):
        apply_escrow_event(db_session, offer, escrow, event)
        assert escrow.status == status
    db_session.commit()


def test_escrow_invalid_transition(db_session):
    booking, escrow = create_booking_with_escrow(
        db_session,
        booking_id="bkg_test2",
        offer_id="offer-leg-med-modea",
        guest_name="Bob",
    )
    with pytest.raises(EscrowTransitionError):
        apply_escrow_event(
            db_session, db_session.get_one(Offer, booking.offer_id), escrow, EscrowEvent.release
        )
    assert escrow.status == EscrowStatus.authorized
