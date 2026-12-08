from base64 import b64encode
from datetime import timedelta
from hashlib import sha256
from uuid import uuid4

import pytest
from app.auth.jwt import create_access_token
from app.models.enums import BookingStatus, UserRole
from app.models.offer import Offer
from app.models.trust import EmergencyAlert
from app.models.user import User
from app.models.voyage import VoyageLeg
from app.services.escrow import create_booking_with_escrow
from app.time_utils import utc_now


@pytest.fixture
def actors(db_session):
    actors = {}
    for name, role in (
        ("guest", UserRole.guest),
        ("host", UserRole.owner),
        ("other", UserRole.admin),
    ):
        user = User(email=f"p7-{name}@example.test", full_name=name, role=role)
        db_session.add(user)
        db_session.flush()
        token = create_access_token(subject=user.id, role=role.value, email=user.email)
        actors[name] = (user.id, {"Authorization": f"Bearer {token}"})
    db_session.commit()
    return actors


def _booking(db, actors, offer_id):
    offer = db.get_one(Offer, offer_id)
    offer.owner_id = actors["host"][0]
    db.flush()
    booking, escrow = create_booking_with_escrow(
        db,
        booking_id=f"p7_{uuid4().hex}",
        offer_id=offer.id,
        guest_name="Test guest",
        guest_user_id=actors["guest"][0],
        booking_status=BookingStatus.confirmed,
    )
    db.commit()
    return f"/api/bookings/{booking.id}", escrow.id, booking.voyage_leg_id


def _json(response, status=200):
    assert response.status_code == status, response.text
    return response.json()


def test_invalid_account_token_cannot_create_an_anonymous_booking(client):
    response = client.post(
        "/api/bookings",
        json={"offer_id": "offer-cabin-caribbean", "guest_name": "Test guest", "simulation": True},
        headers={"Authorization": "Bearer expired", "Idempotency-Key": uuid4().hex},
    )
    assert response.status_code == 401


def test_messages_are_private_and_route_replies_to_the_booked_counterpart(
    client, db_session, actors
):
    booking_path, _, _ = _booking(db_session, actors, "offer-cabin-caribbean")
    booking_id = booking_path.split("/")[-1]
    guest, host, other = (actors[key][1] for key in ("guest", "host", "other"))
    path = "/api/messages"
    payload = {"booking_id": booking_id, "body": "  Meet at the marina.  "}
    assert client.post(path, json=payload).status_code == 401
    assert client.post(path, json=payload, headers=other).status_code == 404
    assert (
        client.post(
            path, json={**payload, "recipient_user_id": actors["other"][0]}, headers=guest
        ).status_code
        == 422
    )
    first = _json(client.post(path, json=payload, headers=guest), 201)
    assert first["recipient_user_id"] == actors["host"][0]
    assert first["body"] == "Meet at the marina."
    thread = {"thread_id": first["thread_id"]}
    assert _json(client.get(path, params=thread, headers=other)) == []
    assert client.post(path, json={**thread, "body": "Spoof"}, headers=other).status_code == 404
    reply = _json(client.post(path, json={**thread, "body": "See you there."}, headers=host), 201)
    assert reply["recipient_user_id"] == actors["guest"][0]
    assert [message["id"] for message in _json(client.get(path, headers=guest))] == [reply["id"]]
    assert [
        message["id"]
        for message in _json(
            client.get(path, params={**thread, "before_id": reply["id"]}, headers=guest)
        )
    ] == [first["id"]]

    offer = {"offer_id": first["offer_id"]}
    enquiry = _json(client.post(path, json={**offer, "body": "Guest enquiry"}, headers=guest), 201)
    other_enquiry = _json(
        client.post(path, json={**offer, "body": "Another enquiry"}, headers=other), 201
    )
    assert (
        _json(client.get(path, params={"limit": 1}, headers=host))[0]["id"] == other_enquiry["id"]
    )
    booking = {"booking_id": booking_id}
    for account in (guest, host):
        assert [
            message["id"] for message in _json(client.get(path, params=booking, headers=account))
        ] == [reply["id"], first["id"]]
    assert _json(client.get(path, params=booking, headers=other)) == []
    assert [message["id"] for message in _json(client.get(path, params=offer, headers=guest))] == [
        enquiry["id"]
    ]
    assert _json(client.get(path, params=offer, headers=host)) == []
    assert client.get(path, params=offer | booking, headers=guest).status_code == 422


def test_reviews_require_completion_and_photos_are_private(client, db_session, actors):
    booking, _, leg_id = _booking(db_session, actors, "offer-leg-med-modea")
    guest, host, other = (actors[key][1] for key in ("guest", "host", "other"))
    leg = db_session.get_one(VoyageLeg, leg_id)
    leg.arrival_eta = (utc_now() + timedelta(days=5)).replace(tzinfo=None)
    db_session.commit()
    assert client.get(f"{booking}/trust", headers=other).status_code == 404
    assert client.post(f"{booking}/reviews", json={"rating": 5}, headers=guest).status_code == 409
    assert (
        client.post(
            f"{booking}/contract/sign", json={"contract_sha256": "a" * 64}, headers=guest
        ).status_code
        == 409
    )

    image = b"\x89PNG\r\n\x1a\nfixture"
    report = {
        "photos": [{"media_type": "image/png", "content_base64": b64encode(image).decode()}],
        "checklist_json": {
            "hull_and_deck": True,
            "safety_equipment": True,
            "cabin_and_gear": False,
        },
    }
    assert (
        client.post(
            f"{booking}/check-events", json={**report, "phase": "check_out"}, headers=guest
        ).status_code
        == 409
    )
    check = _json(
        client.post(f"{booking}/check-events", json={**report, "phase": "check_in"}, headers=guest),
        201,
    )
    photo = f"{booking}/check-photos/{check['photo_ids'][0]}"
    assert client.get(photo, headers=host).content == image
    assert client.get(photo, headers=other).status_code == 404
    assert client.get(photo).status_code == 401

    leg.arrival_eta = (utc_now() - timedelta(days=1)).replace(tzinfo=None)
    db_session.commit()
    assert client.post(f"{booking}/reviews", json={"rating": 6}, headers=guest).status_code == 422
    assert (
        _json(client.post(f"{booking}/reviews", json={"rating": 5}, headers=guest), 201)["role"]
        == "guest"
    )
    assert client.post(f"{booking}/reviews", json={"rating": 3}, headers=guest).status_code == 409
    assert (
        _json(client.post(f"{booking}/reviews", json={"rating": 4}, headers=host), 201)["role"]
        == "skipper_owner"
    )


def test_legacy_contract_signatures_and_weather_replay(client, db_session, actors):
    booking, escrow, leg_id = _booking(db_session, actors, "offer-cabin-caribbean")
    guest, host, other = (actors[key][1] for key in ("guest", "host", "other"))
    contract = _json(client.get(f"{booking}/trust", headers=guest))["contract"]
    digest = contract["contract_sha256"]
    assert digest == sha256(contract["terms_text"].encode()).hexdigest()
    path = f"{booking}/contract/sign"
    assert client.post(path, json={"contract_sha256": digest}, headers=other).status_code == 404
    assert client.post(path, json={"contract_sha256": "a" * 64}, headers=guest).status_code == 409
    original = _json(client.post(path, json={"contract_sha256": digest}, headers=guest))
    assert original["signed_by_guest_at"] and not original["signed_by_host_at"]
    dual = _json(client.post(path, json={"contract_sha256": digest}, headers=host))
    assert (
        dual["signed_by_host_at"] and dual["signed_by_guest_at"] == original["signed_by_guest_at"]
    )
    assert _json(client.post(path, json={"contract_sha256": digest}, headers=guest)) == dual

    assert (
        client.post(
            f"/api/bookings/escrow/{escrow}/weather_clause",
            headers={**host, "Idempotency-Key": uuid4().hex},
        ).status_code
        == 422
    )
    path = f"{booking}/weather-clause"
    weather = {"weather_trigger_type": "named_storm", "notice_reference": "NHC example 1"}
    assert client.post(path, json=weather, headers=guest).status_code == 404
    assert (
        client.post(path, json={**weather, "notice_reference": " "}, headers=host).status_code
        == 422
    )
    result = _json(client.post(path, json=weather, headers=host))
    assert result["contract"]["weather_clause_triggered"]
    assert result["contract"]["weather_trigger_type"] == "named_storm"
    assert result["escrow"]["status"] == "voided"
    assert result["escrow"]["deposit_released_at"]
    assert _json(client.post(path, json=weather, headers=host)) == result
    assert (
        client.post(
            path, json={**weather, "notice_reference": "Different"}, headers=host
        ).status_code
        == 409
    )
    assert db_session.get_one(VoyageLeg, leg_id).berths_left == 2


def test_voyage_tracking_and_demo_beacon(client, db_session, actors):
    guest = actors["guest"][1]
    showcase = _json(client.get("/api/voyages/showcase/berry-mappemonde"))
    url = f"/api/voyages/{showcase['id']}"
    tracking = _json(client.get(f"{url}/tracking", params={"leg_index": 0}))
    assert tracking["source"] == "naviguide"
    assert [tracking["position"]["lon"], tracking["position"]["lat"]] in showcase["legs"][0][
        "route"
    ]["coordinates"]
    assert client.post(f"{url}/emergency", json={"leg_index": 0}).status_code == 401
    assert (
        client.post(
            f"{url}/emergency", json={"leg_index": 0, "demo_mode": False}, headers=guest
        ).status_code
        == 422
    )
    response = _json(client.post(f"{url}/emergency", json={"leg_index": 0}, headers=guest), 201)
    alert = db_session.get_one(EmergencyAlert, response["id"])
    assert alert.demo_mode and alert.contacts_notified_json == []
    assert alert.triggered_by == actors["guest"][0]
    unavailable = _json(client.get("/api/voyages/voyage-caribbean-cabin/tracking"))
    assert unavailable["status"] == "unavailable" and unavailable["position"] is None
