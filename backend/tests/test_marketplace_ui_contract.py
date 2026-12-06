"""Contract the bilingual marketplace UI relies on for guest (tab) bookings."""

from app.models.offer import Offer


def _quote(client, base_cents: int) -> int:
    response = client.get("/api/pricing/preview", params={"base_amount_cents": base_cents})
    assert response.status_code == 200
    return response.json()["total_amount_cents"]


def _book_leg(client, db_session, offer_id: str, seats: int, key: str):
    offer = db_session.get(Offer, offer_id)
    assert offer is not None
    body = {
        "offer_id": offer_id,
        "guest_name": "Tab guest",
        "simulation": True,
        "seats_requested": seats,
        "expected_total_amount_cents": _quote(client, offer.checkout_base_amount_cents * seats),
    }
    return body, client.post("/api/bookings", json=body, headers={"Idempotency-Key": key})


def _berths_left(client, offer_id: str) -> int:
    offer = client.get(f"/api/offers/{offer_id}").json()
    voyage = client.get(f"/api/voyages/{offer['voyage_id']}").json()
    return next(leg for leg in voyage["legs"] if leg["offer_id"] == offer_id)["berths_left"]


def test_guest_reads_booking_with_its_token_only(client, db_session):
    _, created = _book_leg(client, db_session, "offer-leg-med-modea", 1, "ui-read")
    assert created.status_code == 200
    receipt = created.json()
    booking_id, token = receipt["booking"]["id"], receipt["booking_token"]

    read = client.get(f"/api/bookings/{booking_id}", headers={"Booking-Token": token})
    assert read.status_code == 200
    view = read.json()
    assert "booking_token" not in view
    assert view["booking"]["offer_id"] == "offer-leg-med-modea"
    assert view["booking"]["status"] == "confirmed"
    assert view["escrow"]["authorized_amount_cents"] == receipt["pricing"]["total_amount_cents"]
    assert view["cash_box"] is not None
    assert view["invoice"] is None
    assert view["escrow"]["deposit_amount_cents"] is None

    for headers in ({"Booking-Token": "wrong-token"}, {}):
        missing = client.get(f"/api/bookings/{booking_id}", headers=headers)
        assert missing.status_code == 404
    assert (
        client.get("/api/bookings/bkg_unknown", headers={"Booking-Token": token}).status_code == 404
    )


def test_guest_cancel_releases_berths(client, db_session):
    before = _berths_left(client, "offer-cabin-caribbean")
    _, created = _book_leg(client, db_session, "offer-cabin-caribbean", 2, "ui-cabin")
    assert created.status_code == 200
    receipt = created.json()
    assert receipt["escrow"]["deposit_amount_cents"] is not None
    assert _berths_left(client, "offer-cabin-caribbean") == before - 2

    escrow_id, token = receipt["escrow"]["id"], receipt["booking_token"]
    wrong = client.post(
        f"/api/bookings/escrow/{escrow_id}/cancel",
        headers={"Booking-Token": "wrong-token", "Idempotency-Key": "ui-cancel-wrong"},
    )
    assert wrong.status_code == 404
    cancelled = client.post(
        f"/api/bookings/escrow/{escrow_id}/cancel",
        headers={"Booking-Token": token, "Idempotency-Key": "ui-cancel"},
    )
    assert cancelled.status_code == 200
    assert cancelled.json()["status"] == "voided"
    assert _berths_left(client, "offer-cabin-caribbean") == before
    view = client.get(
        f"/api/bookings/{receipt['booking']['id']}", headers={"Booking-Token": token}
    ).json()
    assert view["escrow"]["status"] == "voided"


def test_guest_cancel_releases_rental_dates(client):
    offer = client.get("/api/offers/offer-bareboat-split").json()
    window = {"start_date": "2099-06-12", "end_date": "2099-06-14"}
    body = {
        "offer_id": offer["id"],
        "guest_name": "Tab guest",
        "simulation": True,
        "expected_total_amount_cents": _quote(client, offer["base_amount_cents"]),
        **window,
    }
    created = client.post("/api/bookings", json=body, headers={"Idempotency-Key": "ui-dates"})
    assert created.status_code == 200
    receipt = created.json()
    availability = f"/api/offers/{offer['id']}/availability"
    assert client.get(availability, params=window).json()["available"] is False

    conflict = client.post("/api/bookings", json=body, headers={"Idempotency-Key": "ui-dates-2"})
    assert conflict.status_code == 409
    assert isinstance(conflict.json()["detail"], str)

    cancelled = client.post(
        f"/api/bookings/escrow/{receipt['escrow']['id']}/cancel",
        headers={"Booking-Token": receipt["booking_token"], "Idempotency-Key": "ui-dates-cancel"},
    )
    assert cancelled.status_code == 200
    assert client.get(availability, params=window).json()["available"] is True


def test_booking_replay_with_the_same_key_creates_one_booking(client, db_session):
    before = _berths_left(client, "offer-leg-med-modea")
    body, first = _book_leg(client, db_session, "offer-leg-med-modea", 1, "ui-replay")
    assert first.status_code == 200
    replay = client.post("/api/bookings", json=body, headers={"Idempotency-Key": "ui-replay"})
    assert replay.status_code == 200
    assert replay.json() == first.json()
    assert _berths_left(client, "offer-leg-med-modea") == before - 1

    changed = client.post(
        "/api/bookings",
        json={**body, "guest_name": "Someone else"},
        headers={"Idempotency-Key": "ui-replay"},
    )
    assert changed.status_code == 409
    assert _berths_left(client, "offer-leg-med-modea") == before - 1

    escrow_id, token = first.json()["escrow"]["id"], first.json()["booking_token"]
    headers = {"Booking-Token": token, "Idempotency-Key": "ui-replay-departure"}
    step = client.post(f"/api/bookings/escrow/{escrow_id}/departure", headers=headers)
    assert step.status_code == 200
    again = client.post(f"/api/bookings/escrow/{escrow_id}/departure", headers=headers)
    assert again.json() == step.json()
    assert again.json()["status"] == "capture_scheduled"


def test_booking_without_idempotency_key_is_rejected(client, db_session):
    offer = db_session.get(Offer, "offer-leg-med-modea")
    assert offer is not None
    body = {
        "offer_id": offer.id,
        "guest_name": "Tab guest",
        "simulation": True,
        "seats_requested": 1,
        "expected_total_amount_cents": _quote(client, offer.checkout_base_amount_cents),
    }
    assert client.post("/api/bookings", json=body).status_code == 422


def test_demo_booking_rejects_a_mismatched_legal_mode(client, db_session):
    for offer_id, wrong_mode in (
        ("offer-leg-med-modea", "commercial_charter"),
        ("offer-cabin-caribbean", "co_navigation"),
    ):
        offer = db_session.get(Offer, offer_id)
        assert offer is not None
        response = client.post(
            "/api/bookings/demo",
            json={
                "offer_id": offer_id,
                "legal_mode": wrong_mode,
                "seats_requested": 1,
                "expected_total_amount_cents": _quote(client, offer.checkout_base_amount_cents),
            },
            headers={"Idempotency-Key": f"ui-demo-{offer_id}"},
        )
        assert response.status_code == 409
        assert response.json()["detail"] == "Select a NaviBoat demo offer in the quoted legal mode."
