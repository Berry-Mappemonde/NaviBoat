from app.models.enums import CaptureTrigger, EscrowStatus
from app.services.escrow import (
    EscrowTransitionError,
    create_booking_with_escrow,
    on_leg_departure,
    release_after_payout_window,
)


def test_escrow_departure_capture_flow(db_session):
    booking, escrow = create_booking_with_escrow(
        db_session,
        booking_id="bkg_test1",
        offer_id="offer-berry-leg-01",
        guest_name="Alice",
        base_amount_eur=420.0,
        capture_trigger=CaptureTrigger.leg_departure,
    )
    assert escrow.status == EscrowStatus.authorized
    escrow = on_leg_departure(db_session, escrow.id)
    assert escrow.status == EscrowStatus.captured
    escrow = release_after_payout_window(db_session, escrow.id)
    assert escrow.status == EscrowStatus.released


def test_escrow_invalid_transition(db_session):
    booking, escrow = create_booking_with_escrow(
        db_session,
        booking_id="bkg_test2",
        offer_id="offer-berry-leg-02",
        guest_name="Bob",
        base_amount_eur=100,
    )
    try:
        release_after_payout_window(db_session, escrow.id)
        raise AssertionError("expected error")
    except EscrowTransitionError:
        pass
