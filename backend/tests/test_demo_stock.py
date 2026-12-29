"""Only the assistant Mode A example has an independent simulation per confirmation."""

from concurrent.futures import ThreadPoolExecutor
from datetime import timedelta
from threading import Barrier
from uuid import uuid4

import pytest
from app.api import idempotency
from app.api.idempotency import RequestIdentity
from app.api.routes import bookings
from app.api.routes.bookings import DemoBookingIn, reserve_demo
from app.models.booking import Booking, EscrowAuthorization, ModeADemoReservation
from app.models.finance import CostShareItem, JournalEntry
from app.models.offer import Offer
from app.models.voyage import VoyageLeg
from app.seed.run_seed import seed_catalogue
from app.time_utils import utc_now
from sqlalchemy import func, select, text
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import Session

DEMO = "/api/bookings/demo"
MODE_A = "offer-leg-med-modea"
LEG = "leg-med-hop-01"


def quote(client, seats=1, offer_id=MODE_A):
    offer = client.get(f"/api/offers/{offer_id}").json()
    base = offer["checkout_base_amount_cents"] * seats
    price = client.get("/api/pricing/preview", params={"base_amount_cents": base}).json()
    return {
        "offer_id": offer_id,
        "legal_mode": offer["legal_mode"],
        "seats_requested": seats,
        "expected_total_amount_cents": price["total_amount_cents"],
    }


def confirm(client, body, key=None):
    return client.post(DEMO, headers={"Idempotency-Key": key or uuid4().hex}, json=body)


def count(db, table):
    return db.scalar(select(func.count()).select_from(table))


def test_demo_key_expires_after_24_hours_without_sliding_on_replay(client, db_session, monkeypatch):
    start = now = utc_now()
    monkeypatch.setattr(idempotency, "utc_now", lambda: now)
    monkeypatch.setattr(bookings, "utc_now", lambda: now)
    body = quote(client)
    first = confirm(client, body, "clock")
    assert first.status_code == 200

    now = start + timedelta(hours=24) - timedelta(seconds=1)
    assert confirm(client, body, "clock").json() == first.json()
    assert confirm(client, quote(client, 2), "clock").status_code == 409
    assert count(db_session, ModeADemoReservation) == 1

    now = start + timedelta(hours=24, seconds=1)
    second = confirm(client, body, "clock")
    assert second.status_code == 200
    assert second.json()["booking_id"] != first.json()["booking_id"]
    assert confirm(client, body, "clock").json() == second.json()
    assert count(db_session, ModeADemoReservation) == 2


def demo_receipt(receipt_id, created_at):
    return ModeADemoReservation(
        id=receipt_id,
        offer_id=MODE_A,
        seats=1,
        total_amount_cents=3936,
        simulated_reference=f"sim_authorize_{receipt_id}",
        created_at=created_at,
    )


def test_demo_purge_is_bounded_and_respects_grace_and_stock(client, db_session, monkeypatch):
    now = utc_now()
    monkeypatch.setattr(bookings, "utc_now", lambda: now)
    cutoff = now - timedelta(hours=48)
    db_session.add_all(
        demo_receipt(f"old-{i}", cutoff - timedelta(days=1))
        for i in range(bookings.DEMO_PURGE_BATCH)
    )
    db_session.add_all(
        [
            demo_receipt("next", cutoff - timedelta(seconds=1)),
            demo_receipt("boundary", cutoff),
            demo_receipt("grace", now - timedelta(hours=25)),
            demo_receipt("recent", now - timedelta(hours=23)),
        ]
    )
    db_session.commit()
    body = quote(client)
    first = confirm(client, body, "purge")
    assert first.status_code == 200
    assert confirm(client, body, "purge").json() == first.json()
    assert confirm(client, body | {"seats_requested": 4}).status_code == 409
    kept = {"boundary", "grace", "recent", first.json()["booking_id"]}
    assert set(db_session.scalars(select(ModeADemoReservation.id))) == kept | {"next"}

    second = confirm(client, body)
    assert second.status_code == 200
    assert set(db_session.scalars(select(ModeADemoReservation.id))) == kept | {
        second.json()["booking_id"]
    }
    assert db_session.get_one(VoyageLeg, LEG).berths_left == 3
    ledger = db_session.get_one(Offer, MODE_A).cost_share_ledger
    assert ledger.participant_count is None and ledger.settled_at is None
    for table in (Booking, EscrowAuthorization, CostShareItem, JournalEntry):
        assert count(db_session, table) == 0


def test_failed_purge_rolls_back_only_cleanup(client, db_session, monkeypatch, caplog):
    db_session.add(demo_receipt("expired", utc_now() - timedelta(days=3)))
    db_session.commit()
    purge = bookings._purge_expired_demo_receipts

    def fail_after_delete(db):
        purge(db)
        assert count(db, ModeADemoReservation) == 1
        raise SQLAlchemyError("simulated cleanup failure")

    monkeypatch.setattr(bookings, "_purge_expired_demo_receipts", fail_after_delete)
    body = quote(client)
    response = confirm(client, body, "cleanup-failure")
    assert response.status_code == 200
    assert confirm(client, body, "cleanup-failure").json() == response.json()
    assert caplog.text.count("Mode A demo receipt cleanup failed (SQLAlchemyError)") == 1
    assert set(db_session.scalars(select(ModeADemoReservation.id))) == {
        "expired",
        response.json()["booking_id"],
    }
    assert db_session.get_one(VoyageLeg, LEG).berths_left == 3
    assert count(db_session, CostShareItem) == count(db_session, JournalEntry) == 0


def test_demo_purge_skips_locked_receipts(db_session):
    engine = db_session.get_bind()
    if engine.dialect.name != "postgresql":
        pytest.skip("PostgreSQL row locking required")
    expired = utc_now() - timedelta(days=3)
    db_session.add_all([demo_receipt("locked", expired), demo_receipt("available", expired)])
    db_session.commit()

    with Session(engine) as other:
        other.get_one(ModeADemoReservation, "locked", with_for_update=True)
        with db_session.begin():
            db_session.execute(text("SET LOCAL lock_timeout = '1s'"))
            bookings._purge_expired_demo_receipts(db_session)
        assert list(db_session.scalars(select(ModeADemoReservation.id))) == ["locked"]


def test_video_and_jury_receipts_are_isolated_and_survive_reseed(client, db_session):
    video = quote(client)
    first = confirm(client, video, "video")
    assert first.status_code == 200
    assert first.json()["simulation"] and first.json()["status"] == "confirmed"
    assert "booking_token" not in first.json()
    for seats in (1, 2, 3, 1):
        receipt = confirm(client, quote(client, seats)).json()
        assert receipt["booking_id"] != first.json()["booking_id"]
        stored = db_session.get_one(ModeADemoReservation, receipt["booking_id"])
        assert stored.simulated_reference.startswith("sim_authorize_")
        assert stored.seats == seats and stored.total_amount_cents == receipt["total_amount_cents"]

    db_session.close()
    seed_catalogue(db_session)
    assert confirm(client, video, "video").json() == first.json()
    assert confirm(client, quote(client, 2), "video").status_code == 409
    assert count(db_session, ModeADemoReservation) == 5
    assert db_session.get_one(VoyageLeg, LEG).berths_left == 3
    assert len(client.get("/api/offers").json()) == 38
    for table in (Booking, EscrowAuthorization, CostShareItem, JournalEntry):
        assert count(db_session, table) == 0


def test_shared_checkout_can_fill_and_settle_independently(client, db_session):
    assert confirm(client, quote(client, 3)).status_code == 200
    booking = client.post(
        "/api/bookings",
        json={"offer_id": MODE_A, "guest_name": "Guest", "simulation": True, "seats_requested": 3},
        headers={"Idempotency-Key": "checkout"},
    ).json()
    assert db_session.get_one(VoyageLeg, LEG).berths_left == 0
    assert confirm(client, quote(client)).status_code == 200
    for event in ("departure", "departure", "arrival"):
        response = client.post(
            f"/api/bookings/escrow/{booking['escrow']['id']}/{event}",
            headers={"Idempotency-Key": uuid4().hex, "Booking-Token": booking["booking_token"]},
        )
        assert response.status_code == 200, response.text
    assert confirm(client, quote(client)).status_code == 200
    ledger = db_session.get_one(Offer, MODE_A).cost_share_ledger
    assert ledger.settled_at and ledger.participant_count == 4  # skipper + three checkout guests
    assert db_session.get_one(VoyageLeg, LEG).berths_left == 0
    assert count(db_session, Booking) == count(db_session, EscrowAuthorization) == 1


def test_rejected_requests_leave_no_simulation_or_booking(client, db_session):
    one = quote(client)
    for body in (
        quote(client, 4),
        one | {"seats_requested": 0},
        one | {"expected_total_amount_cents": 1},
        one | {"start_date": "2030-01-01"},
        one | {"legal_mode": "commercial_charter"},
        one | {"offer_id": "offer-berry-leg-01"},
        one | {"offer_id": "offer-berry-cabin-01", "legal_mode": "commercial_charter"},
    ):
        assert confirm(client, body).status_code in {409, 422}
    offer = db_session.get_one(Offer, MODE_A)
    offer.catalog_kind = "publisher"
    db_session.commit()
    assert confirm(client, one).status_code == 409
    offer.is_active = False
    db_session.commit()
    assert confirm(client, one).status_code == 404
    assert count(db_session, ModeADemoReservation) == count(db_session, Booking) == 0
    assert db_session.get_one(VoyageLeg, LEG).berths_left == 3


def test_mode_b_remains_a_charter_with_its_own_inventory(client, db_session):
    body = quote(client, offer_id="offer-leg-atlantic-modeb")
    offer = db_session.get_one(Offer, body["offer_id"])
    before = offer.voyage_leg.berths_left
    receipt = confirm(client, body).json()
    assert receipt["simulation"] and receipt["legal_mode"] == "commercial_charter"
    booking = db_session.get_one(Booking, receipt["booking_id"])
    assert booking.contract_reference and booking.escrow.deposit_amount_cents
    assert offer.voyage_leg.berths_left == before - 1
    assert count(db_session, ModeADemoReservation) == 0
    assert db_session.get_one(VoyageLeg, LEG).berths_left == 3


def test_concurrent_assistant_retries_share_one_receipt(client, db_session):
    engine = db_session.get_bind()
    if engine.dialect.name != "postgresql":
        pytest.skip("Independent PostgreSQL transactions required")
    payload = quote(client, 3)
    identity = RequestIdentity("concurrent-demo", DEMO, payload, None)
    gate = Barrier(4)

    def book(index):
        with Session(engine) as db:
            gate.wait(timeout=10)
            request = identity if index < 2 else RequestIdentity(str(index), DEMO, payload, None)
            return reserve_demo(DemoBookingIn.model_validate(payload), db, request)

    with ThreadPoolExecutor(max_workers=4) as pool:
        results = list(pool.map(book, range(4)))
    assert all(response.status_code == 200 for response in results)
    assert results[0].body == results[1].body
    assert len({response.body for response in results}) == 3
    assert count(db_session, ModeADemoReservation) == 3
    assert db_session.get_one(VoyageLeg, LEG).berths_left == 3
    assert count(db_session, Booking) == 0
