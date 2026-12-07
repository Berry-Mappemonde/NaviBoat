from concurrent.futures import ThreadPoolExecutor
from datetime import UTC, date, datetime, timedelta
from threading import Barrier
from uuid import uuid4

import pytest
from app.api.idempotency import RequestIdentity
from app.api.routes.bookings import CreateBookingIn, create_booking
from app.auth.jwt import create_access_token
from app.models.booking import Booking
from app.models.enums import BookingStatus, CaptureTrigger, EscrowStatus, UserRole
from app.models.finance import Account, Invoice, JournalEntry, JournalLine
from app.models.offer import Offer
from app.models.user import User
from app.models.voyage import VoyageLeg
from app.services.escrow import (
    BerthCapacityError,
    EscrowEvent,
    EscrowTransitionError,
    apply_escrow_event,
    create_booking_with_escrow,
)
from app.services.ledger import Posting, post_entry
from app.services.pricing import MAX_CENTS, compute_price_breakdown_from_cents
from hypothesis import HealthCheck, given, settings
from hypothesis import strategies as st
from sqlalchemy import func, insert, select, text
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session, selectinload

PROPERTY_CHECKS = settings(
    max_examples=40, deadline=None, suppress_health_check=[HealthCheck.function_scoped_fixture]
)
CHARTER = "offer-bareboat-split"
CABIN = "offer-cabin-caribbean"
MODE_A = "offer-leg-med-modea"
START = date(2031, 5, 1)


@PROPERTY_CHECKS
@given(base=st.integers(min_value=1, max_value=MAX_CENTS))
def test_launch_pricing_cents(db_session, base):
    quote = compute_price_breakdown_from_cents(db_session, base)
    assert quote.total_amount_cents == base + quote.psp_fee_cents + 1
    assert quote.naviboat_fee_cents == 1
    assert isinstance(quote.total_amount_cents, int)


def _event_model(status, event, trigger, pending):
    """Independent expectations for commercial bookings with either capture trigger."""
    if event == "cancel" or event == "weather_clause":
        if status in ("authorized", "capture_scheduled"):
            return "voided"
        if status in ("captured", "payout_pending", "disputed"):
            return "refunded"
    if event == "dispute" and status in ("captured", "payout_pending"):
        return "disputed"
    if event == "release" and pending and status in ("payout_pending", "disputed"):
        return "paid_out"
    if event == "arrival" and status == "captured":
        return "payout_pending"
    if event == trigger and status == "authorized":
        return "capture_scheduled"
    if event == trigger and status == "capture_scheduled":
        return "captured"
    return None


@PROPERTY_CHECKS
@given(
    events=st.lists(st.sampled_from(list(EscrowEvent)), min_size=1, max_size=22),
    amount=st.integers(min_value=1, max_value=MAX_CENTS // 2),
    capture_trigger=st.sampled_from(list(CaptureTrigger)),
    walk_valid=st.booleans(),
)
def test_ledger_balance_and_legal_transitions(
    db_session, events, amount, capture_trigger, walk_valid
):
    example = db_session.begin_nested()
    try:
        booking, escrow = create_booking_with_escrow(
            db_session,
            f"bkg_{uuid4().hex}",
            CHARTER,
            "Guest",
            base_amount_cents=amount,
            start_date=START,
            end_date=START + timedelta(days=3),
            capture_trigger=capture_trigger,
        )
        trigger = "arrival" if capture_trigger == CaptureTrigger.leg_arrival else "departure"
        if walk_valid:
            # Guarantee funded paths are exercised as well as arbitrary event prefixes.
            capture = EscrowEvent(trigger)
            events = [capture, capture, EscrowEvent.arrival, *events]
        offer = db_session.get_one(Offer, CHARTER)
        status, payout_queued = "authorized", False
        for event in events:
            expected = _event_model(status, event.value, trigger, payout_queued)
            if expected is None:
                with pytest.raises(EscrowTransitionError):
                    apply_escrow_event(db_session, offer, escrow, event)
                assert escrow.status.value == status
                continue
            apply_escrow_event(db_session, offer, escrow, event)
            assert escrow.status.value == expected
            payout_queued |= expected == "payout_pending"
            status = expected

        entries = db_session.scalars(
            select(JournalEntry)
            .where(JournalEntry.booking_id == booking.id)
            .options(selectinload(JournalEntry.lines))
        ).all()
        balances = dict.fromkeys(Account, 0)
        for entry in entries:
            debits = sum(line.debit_cents for line in entry.lines)
            credits = sum(line.credit_cents for line in entry.lines)
            assert debits == credits > 0
            for line in entry.lines:
                assert min(line.debit_cents, line.credit_cents) == 0
                balances[line.account] += line.debit_cents - line.credit_cents
        assert sum(balances.values()) == 0
        assert balances[Account.guest_refund] == 0
        if escrow.status in (EscrowStatus.paid_out, EscrowStatus.voided, EscrowStatus.refunded):
            assert balances[Account.escrow_liability] == balances[Account.host_payable] == 0
        if escrow.status == EscrowStatus.paid_out:
            assert balances[Account.psp_clearing] == 1
        if escrow.status == EscrowStatus.refunded:
            assert balances[Account.psp_clearing] == -escrow.psp_fee_cents
        if db_session.get_bind().dialect.name == "postgresql":
            db_session.execute(text("SET CONSTRAINTS ALL IMMEDIATE"))
    finally:
        example.rollback()


@pytest.mark.parametrize("offer_id", [CHARTER, "offer-skippered-cannes"])
@PROPERTY_CHECKS
@given(duration=st.integers(1, 90), offset=st.integers(0, 100))
def test_postgres_excludes_overlapping_charter_periods(db_session, offer_id, duration, offset):
    if db_session.get_bind().dialect.name != "postgresql":
        pytest.skip("PostgreSQL GiST exclusion constraint")
    outer = db_session.begin_nested()
    try:
        end = START + timedelta(days=duration)

        def reserve(start, finish):
            booking_id = uuid4().hex
            db_session.execute(
                insert(Booking).values(
                    id=booking_id,
                    offer_id=offer_id,
                    guest_name="Guest",
                    status=BookingStatus.confirmed,
                    start_date=start,
                    end_date=finish,
                )
            )
            return booking_id

        original = reserve(START, end)
        beginning = START + timedelta(days=offset)
        if beginning < end:
            with pytest.raises(IntegrityError) as error, db_session.begin_nested():
                reserve(beginning, beginning + timedelta(days=1))
            assert error.value.orig.sqlstate == "23P01"
        else:
            reserve(beginning, beginning + timedelta(days=1))
        if beginning != end:
            reserve(end, end + timedelta(days=1))
        db_session.get_one(Booking, original).status = BookingStatus.voided
        db_session.flush()
        reserve(START, end)
    finally:
        outer.rollback()


@pytest.mark.parametrize("offer_id", [CABIN, "offer-leg-atlantic-modeb"])
@settings(
    max_examples=15, deadline=None, suppress_health_check=[HealthCheck.function_scoped_fixture]
)
@given(requested=st.tuples(st.integers(1, 3), st.integers(1, 3)))
def test_atomic_berth_decrements_and_restoration(db_session, offer_id, requested):
    engine = db_session.get_bind()
    if engine.dialect.name != "postgresql":
        pytest.skip("PostgreSQL row locking")
    leg_id = db_session.get_one(Offer, offer_id).voyage_leg_id
    initial = db_session.get_one(VoyageLeg, leg_id).berths_left
    db_session.rollback()
    gate = Barrier(2)

    def reserve(seats):
        with Session(engine) as db:
            gate.wait(timeout=10)
            try:
                booking, escrow = create_booking_with_escrow(
                    db, uuid4().hex, offer_id, "Guest", berths_reserved=seats
                )
            except BerthCapacityError:
                db.rollback()
                return None
            result = (booking.id, escrow.id, seats)
            db.commit()
            return result

    with ThreadPoolExecutor(max_workers=2) as pool:
        reservations = [result for result in pool.map(reserve, requested) if result is not None]
    reserved = sum(seats for _, _, seats in reservations)
    assert 0 <= reserved <= initial
    if sum(requested) <= initial:
        assert len(reservations) == 2
    else:
        assert len(reservations) <= 1
    if min(requested) <= initial:
        assert reservations
    assert db_session.get_one(VoyageLeg, leg_id).berths_left == initial - reserved
    offer = db_session.get(Offer, offer_id, with_for_update=True)
    for booking_id, _, _ in reservations:
        escrow = db_session.get_one(Booking, booking_id).escrow
        apply_escrow_event(db_session, offer, escrow, EscrowEvent.cancel)
        with pytest.raises(EscrowTransitionError):
            apply_escrow_event(db_session, offer, escrow, EscrowEvent.cancel)
    db_session.commit()
    assert db_session.get_one(VoyageLeg, leg_id).berths_left == initial


def _post(client, path, *, key=None, token=None, headers=None, **kwargs):
    headers = {**(headers or {}), "Idempotency-Key": key or uuid4().hex}
    if token:
        headers["Booking-Token"] = token
    return client.post(path, headers=headers, **kwargs)


def _demo(client, offer=MODE_A, **kwargs):
    body = {"offer_id": offer, "guest_name": "Guest", "simulation": True, **kwargs}
    response = _post(client, "/api/bookings", json=body)
    assert response.status_code == 200, response.text
    return response.json()


def _progress(client, demo, event):
    return _post(
        client,
        f"/api/bookings/escrow/{demo['escrow']['id']}/{event}",
        token=demo["booking_token"],
    )


def test_replay_does_not_rebook_or_reauthorize(client, db_session):
    body = {"offer_id": CABIN, "guest_name": "Guest", "seats_requested": 2, "simulation": True}
    route = "/api/bookings"
    assert client.post(route, json=body).status_code == 422
    key = uuid4().hex
    first = _post(client, route, key=key, json=body)
    second = _post(client, route, key=key, json=dict(reversed(list(body.items()))))
    assert first.status_code == second.status_code == 200
    assert first.content == second.content
    assert _post(client, route, key=key, json=body | {"seats_requested": 1}).status_code == 409
    assert db_session.get_one(VoyageLeg, "leg-caribbean-cabin-01").berths_left == 0
    assert db_session.scalar(select(func.count()).select_from(Booking)) == 1

    demo = first.json()
    event = f"/api/bookings/escrow/{demo['escrow']['id']}/departure"
    assert _post(client, event, key=key, token=demo["booking_token"]).status_code == 409
    assert client.post(event, headers={"Booking-Token": demo["booking_token"]}).status_code == 422
    assert _post(client, event).status_code == 404
    key = uuid4().hex
    scheduled = _post(client, event, key=key, token=demo["booking_token"])
    replayed = _post(client, event, key=key, token=demo["booking_token"])
    assert scheduled.content == replayed.content
    assert replayed.json()["status"] == "capture_scheduled"
    assert db_session.scalar(select(func.count()).select_from(JournalEntry)) == 0


def test_concurrent_idempotency_claims_create_one_booking(db_session):
    engine = db_session.get_bind()
    if engine.dialect.name != "postgresql":
        pytest.skip("Concurrent PostgreSQL idempotency claims")
    payload = {"offer_id": CABIN, "guest_name": "Guest", "seats_requested": 2, "simulation": True}
    identity = RequestIdentity(uuid4().hex, "/api/bookings", payload, None)
    gate = Barrier(2)

    def book():
        with Session(engine) as db:
            gate.wait(timeout=10)
            return create_booking(CreateBookingIn.model_validate(payload), None, db, identity)

    with ThreadPoolExecutor(max_workers=2) as pool:
        one, two = [future.result(timeout=15) for future in (pool.submit(book), pool.submit(book))]
    assert one.status_code == two.status_code == 200
    assert one.body == two.body
    assert db_session.scalar(select(func.count()).select_from(Booking)) == 1
    assert db_session.get_one(VoyageLeg, "leg-caribbean-cabin-01").berths_left == 0


def test_mode_a_cash_box_regularizes_multiple_guest_bookings(client, db_session):
    user = User(email="manager@example.com", role=UserRole.admin, full_name="Manager")
    db_session.add(user)
    db_session.commit()
    jwt = create_access_token(subject=user.id, role=user.role.value, email=user.email)
    admin = {"Authorization": f"Bearer {jwt}"}

    first = _demo(client)
    second = _demo(client, seats_requested=2)
    booking_url = f"/api/bookings/{first['booking']['id']}"
    receipt = _post(
        client,
        booking_url + "/cash-box/items",
        headers=admin,
        json={
            "category": "fuel",
            "description": "Fuel",
            "amount_cents": 1001,
            "receipt_reference": "F-1",
        },
    )
    assert receipt.status_code == 201, receipt.text
    assert first["escrow"]["deposit_amount_cents"] is None
    assert first["pricing"]["base_amount_cents"] == 3800
    assert _post(client, booking_url + "/invoice", token=first["booking_token"]).status_code == 409
    for demo in (first, second):
        assert _progress(client, demo, "departure").json()["status"] == "capture_scheduled"
        assert _progress(client, demo, "departure").json()["status"] == "captured"
    assert _progress(client, first, "arrival").json()["status"] == "payout_pending"

    def details(demo):
        return client.get(
            f"/api/bookings/{demo['booking']['id']}",
            headers={
                "Booking-Token": demo["booking_token"],
            },
        ).json()

    for demo, contribution in ((first, 250), (second, 500)):
        view = details(demo)
        assert view["escrow"]["status"] == "payout_pending"
        cash = view["cash_box"]
        assert cash["people"] == 4
        assert cash["skipper_contribution_cents"] == cash["skipper_equal_share_cents"] == 251
        assert cash["guest_refund_cents"] == demo["pricing"]["base_amount_cents"] - contribution
        assert _progress(client, demo, "release").json()["status"] == "paid_out"

    assert (
        db_session.scalar(
            select(func.count())
            .select_from(JournalLine)
            .where(
                JournalLine.account == Account.guest_refund,
                JournalLine.credit_cents > 0,
            )
        )
        == 2
    )


def test_commercial_deposit_and_vat_invoice(client):
    demo = _demo(client, CHARTER, start_date="2031-02-01", end_date="2031-02-02")
    assert demo["booking"]["contract_reference"].startswith("SIM-CONTRACT-")
    assert demo["cash_box"] is None
    assert demo["escrow"]["deposit_amount_cents"] == 250000
    assert demo["escrow"]["deposit_released_at"] is None
    path = f"/api/bookings/{demo['booking']['id']}/invoice"
    assert _post(client, path, token=demo["booking_token"]).status_code == 409
    for event in ("departure", "departure", "arrival", "release"):
        response = _progress(client, demo, event)
        assert response.status_code == 200, response.text
    assert response.json()["deposit_released_at"]
    key = uuid4().hex
    issued = _post(client, path, key=key, token=demo["booking_token"])
    assert issued.status_code == 200
    invoice = issued.json()
    assert invoice["number"].startswith("SIM-")
    assert invoice["issued_at"].endswith("Z")
    assert issued.content == _post(client, path, key=key, token=demo["booking_token"]).content
    assert invoice == _post(client, path, token=demo["booking_token"]).json()
    booking = client.get(
        path.removesuffix("/invoice"), headers={"Booking-Token": demo["booking_token"]}
    )
    assert booking.status_code == 200
    assert booking.json()["invoice"] == invoice
    assert invoice["gross_amount_cents"] == demo["pricing"]["base_amount_cents"]
    assert (
        invoice["net_amount_cents"] + invoice["vat_amount_cents"] == invoice["gross_amount_cents"]
    )


def test_postgres_deferred_journal_constraint_and_invoice_guard(db_session, client):
    if db_session.get_bind().dialect.name != "postgresql":
        pytest.skip("PostgreSQL constraint triggers")
    demo = _demo(client)
    booking_id = demo["booking"]["id"]
    with pytest.raises(ValueError, match="must balance"):
        post_entry(db_session, booking_id, "invalid", Posting(Account.psp_clearing, debit=1))
    with pytest.raises(IntegrityError, match="Unbalanced or empty"), db_session.begin_nested():
        db_session.add(
            JournalEntry(
                booking_id=booking_id,
                event="invalid",
                lines=[JournalLine(account=Account.psp_clearing, debit_cents=1, credit_cents=0)],
            )
        )
        db_session.flush()
        db_session.execute(text("SET CONSTRAINTS ALL IMMEDIATE"))
    with pytest.raises(IntegrityError, match="Unbalanced or empty"), db_session.begin_nested():
        db_session.add(JournalEntry(booking_id=booking_id, event="empty"))
        db_session.flush()
        db_session.execute(text("SET CONSTRAINTS ALL IMMEDIATE"))
    with pytest.raises(IntegrityError, match="Mode B"), db_session.begin_nested():
        db_session.add(
            Invoice(booking_id=booking_id, number="SQL-BYPASS", issued_at=datetime.now(UTC))
        )
        db_session.flush()

    with pytest.raises(IntegrityError, match="Mode B"), db_session.begin_nested():
        db_session.execute(
            text("UPDATE escrow_authorizations SET deposit_amount_cents=100 WHERE booking_id=:id"),
            {"id": booking_id},
        )
