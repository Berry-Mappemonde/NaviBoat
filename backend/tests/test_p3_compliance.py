import hashlib
import os
from datetime import timedelta
from uuid import uuid4

import pytest
from app.auth.jwt import create_access_token
from app.models.enums import UserRole
from app.models.user import User
from app.services.audit import verify_audit_chain
from app.time_utils import utc_now
from fastapi.testclient import TestClient
from sqlalchemy import text
from sqlalchemy.exc import DBAPIError
from sqlalchemy.orm import Session

CONTENT = b"disposable test evidence"
TODAY = utc_now().date()
STARTED = (TODAY - timedelta(days=14)).isoformat()
EXPIRES = (TODAY + timedelta(days=180)).isoformat()
EXPIRED = (TODAY - timedelta(days=1)).isoformat()
NOT_STARTED = (TODAY + timedelta(days=1)).isoformat()
CHECKSUM = hashlib.sha256(CONTENT).hexdigest()
POSTGRES = os.environ.get("NAVIBOAT_DATABASE_URL", "").startswith("postgresql")


def _data(response, status=200):
    assert response.status_code == status, response.text
    return response.json()


@pytest.fixture
def users(db_session: Session):
    result = {}
    for name, role in (
        ("publisher", UserRole.owner),
        ("other", UserRole.captain),
        ("reviewer", UserRole.ops_compliance),
        ("admin", UserRole.admin),
        ("guest", UserRole.guest),
        ("finance", UserRole.finance),
    ):
        user = User(email=f"{name}@example.com", full_name=name, role=role)
        db_session.add(user)
        db_session.flush()
        token = create_access_token(subject=user.id, role=role.value, email=user.email)
        result[name] = {"Authorization": f"Bearer {token}"}
    db_session.commit()
    return result


def _vessel(client, headers, name="Tern"):
    body = {"name": name, "registration_number": "FR-123", "flag_state": "FR"}
    return _data(client.post("/api/vessels", headers=headers, json=body), 201)


def _upload(client, headers, kind, entity_id, doc_kind, content=CONTENT):
    doc = _data(
        client.post(
            "/api/documents",
            headers=headers,
            json={
                "entity_type": kind,
                "entity_id": entity_id,
                "doc_kind": doc_kind,
                "sha256": hashlib.sha256(content).hexdigest(),
            },
        ),
        201,
    )
    transfer = _data(client.post(f"/api/documents/{doc['id']}/upload-url", headers=headers))
    assert transfer["method"] == "PUT"
    assert client.put(transfer["url"], headers=headers, content=content).status_code == 204
    return doc


def _review(client, headers, doc, status="approved", reason="Compared against original"):
    return client.post(
        f"/api/compliance/{doc['id']}/review",
        headers=headers,
        json={"status": status, "reason": reason},
    )


def _proofs(client, users, *, expires=EXPIRES, valid_from=STARTED, coverage=True):
    owner = users["publisher"]
    vessel = _vessel(client, owner)
    credential = _data(
        client.post(
            "/api/skipper-credentials",
            headers=owner,
            json={
                "credential_type": "titre_etranger",
                "reference_number": "CAP-14",
                "issued_at": STARTED,
                "expires_at": expires,
            },
        ),
        201,
    )
    policy = _data(
        client.post(
            "/api/insurance-policies",
            headers=owner,
            json={
                "vessel_id": vessel["id"],
                "provider": "Mutual",
                "policy_number": "PN-51",
                "valid_from": valid_from,
                "valid_until": EXPIRES,
                "passenger_liability_covered": coverage,
            },
        ),
        201,
    )
    documents = [
        _upload(client, owner, "vessel", vessel["id"], "vessel_nuc"),
        _upload(client, owner, "skipper_credential", credential["id"], "skipper_license"),
        _upload(client, owner, "insurance_policy", policy["id"], "passenger_liability"),
    ]
    return vessel, credential, policy, documents


def _commercial(vessel=None, credential=None, policy=None, offer_type="cabin"):
    return {
        "offer_type": offer_type,
        "legal_mode": "commercial_charter",
        "title": "Atlantic commercial cabin",
        "base_amount_cents": 40000,
        "origin_port_id": "port-brest",
        "vessel_id": vessel["id"] if vessel else None,
        "skipper_credential_id": credential["id"] if credential else None,
        "insurance_policy_id": policy["id"] if policy else None,
    }


MODE_A = {
    "offer_type": "voyage_leg",
    "legal_mode": "co_navigation",
    "title": "Mode A leg",
    "voyage_id": "voyage-med-hop",
    "origin_port_id": "port-lorient",
    "dest_port_id": "port-cadiz",
    "base_amount_cents": 2000,
    "daily_cost_cap_per_person_cents": 2000,
    "skipper_equal_share": True,
    "zero_profit_acknowledged": True,
}


@pytest.mark.parametrize(
    "changes",
    [
        {"offer_type": "cabin"},
        {"daily_cost_cap_per_person_cents": 0},
        {"daily_cost_cap_per_person_cents": 1.5},
        {"daily_cost_cap_per_person_cents": 2**63},
        {"skipper_equal_share": False},
        {"zero_profit_acknowledged": False},
        {"deposit_amount_cents": 0},
        {"commercial_invoice_requested": True},
        {"base_amount_cents": 2001},
        {"voyage_leg_id": "leg-berry-01"},
    ],
)
def test_mode_a_invariants(client, users, changes):
    assert (
        client.post("/api/offers", json=MODE_A | changes, headers=users["publisher"]).status_code
        == 422
    )


def test_mode_a_publication_lifecycle(client, users, db_session):
    owner = users["publisher"]
    assert client.post("/api/offers", json=MODE_A).status_code == 401
    assert client.post("/api/offers", headers=users["guest"], json=MODE_A).status_code == 403
    draft = _data(client.post("/api/offers", headers=owner, json=MODE_A), 201)
    path = f"/api/offers/{draft['id']}"
    assert client.get(path).status_code == 404
    assert client.get(path, headers=users["other"]).status_code == 404
    assert client.post(f"{path}/publish", headers=users["other"]).status_code == 404
    first = _data(client.post(f"{path}/publish", headers=owner))
    assert first["is_active"] and first["published_at"]
    assert _data(client.post(f"{path}/publish", headers=owner)) == first
    assert _data(client.get(path)) == first
    inactive = _data(client.patch(path, headers=owner, json={"is_active": False}))
    assert not inactive["is_active"] and inactive["published_at"] == first["published_at"]
    assert (
        client.patch(path, headers=owner, json={"legal_mode": "commercial_charter"}).status_code
        == 409
    )
    assert client.get(path).status_code == 404
    assert verify_audit_chain(db_session) == []


@pytest.mark.skipif(not POSTGRES, reason="Requires the PostgreSQL publication trigger")
def test_trigger_cannot_clear_publication_then_change_mode(client, users, db_session):
    published = _data(
        client.post(
            "/api/offers",
            headers=users["publisher"],
            json=MODE_A | {"is_active": True},
        ),
        201,
    )
    parameters = {"id": published["id"]}
    db_session.execute(
        text("UPDATE offers SET is_active = false, published_at = NULL WHERE id = :id"), parameters
    )
    db_session.commit()
    assert db_session.scalar(text("SELECT published_at FROM offers WHERE id = :id"), parameters)
    with pytest.raises(DBAPIError, match="legal_mode is immutable"):
        db_session.execute(
            text("UPDATE offers SET legal_mode = 'commercial_charter' WHERE id = :id"), parameters
        )
    db_session.rollback()


def test_mode_b_cabin_requires_reviewed_evidence(client, users, db_session):
    owner = users["publisher"]
    reviewer = users["reviewer"]
    vessel, credential, policy, documents = _proofs(client, users)
    payload = _commercial(vessel, credential, policy)
    direct = client.post(
        "/api/offers",
        headers=owner,
        json=payload
        | {
            "is_active": True,
            "nuc_flag": True,
            "skipper_credential": "Capitaine 200",
            "passenger_liability_insurance_ref": "untrusted",
        },
    )
    assert direct.status_code == 422
    draft = _data(client.post("/api/offers", headers=owner, json=payload), 201)
    path = f"/api/offers/{draft['id']}"
    blocked = client.post(f"{path}/publish", headers=owner)
    assert blocked.status_code == 422
    assert "approved NUC" in blocked.json()["detail"]
    assert "skipper credential" in blocked.json()["detail"]
    assert "passenger liability" in blocked.json()["detail"]
    assert client.patch(path, headers=owner, json={"is_active": True}).status_code == 422
    assert client.get("/api/compliance/queue", headers=users["finance"]).status_code == 403
    assert len(_data(client.get("/api/compliance/queue", headers=reviewer))) == 3
    assert _review(client, reviewer, documents[0], reason="   ").status_code == 422
    assert _review(client, owner, documents[0]).status_code == 403
    for document in documents:
        _data(_review(client, reviewer, document))
    assert _review(client, reviewer, documents[0]).status_code == 409
    published = _data(client.post(f"{path}/publish", headers=owner))
    assert published["is_active"] and published["nuc_flag"]
    assert published["skipper_credential"] == "titre_etranger"
    history = _data(client.get("/api/compliance/audit", headers=users["admin"]))
    assert {row["document_id"] for row in history} == {doc["id"] for doc in documents}
    assert all(row["reason"] == "Compared against original" for row in history)
    assert verify_audit_chain(db_session) == []


@pytest.mark.parametrize(
    ("options", "error"),
    [
        ({"expires": EXPIRED}, "skipper credential"),
        ({"valid_from": NOT_STARTED}, "passenger liability"),
        ({"coverage": False}, "passenger liability"),
    ],
)
def test_commercial_expiry_and_coverage(client, users, options, error):
    vessel, credential, policy, documents = _proofs(client, users, **options)
    for document in documents:
        _data(_review(client, users["reviewer"], document))
    response = client.post(
        "/api/offers",
        headers=users["publisher"],
        json=_commercial(vessel, credential, policy) | {"is_active": True},
    )
    assert response.status_code == 422
    assert error in response.json()["detail"]


def test_mode_b_bareboat_and_wrong_vessel_policy(client, users):
    owner = users["publisher"]
    vessel, _, policy, documents = _proofs(client, users)
    for doc in (documents[0], documents[2]):
        _data(_review(client, users["reviewer"], doc))
    published = _data(
        client.post(
            "/api/offers",
            headers=owner,
            json=(_commercial(vessel, policy=policy, offer_type="bareboat") | {"is_active": True}),
        ),
        201,
    )
    assert published["is_active"]
    second = _vessel(client, owner, "Second vessel")
    proof = _upload(client, owner, "vessel", second["id"], "vessel_nuc")
    _data(_review(client, users["reviewer"], proof))
    response = client.post(
        "/api/offers",
        headers=owner,
        json=(_commercial(second, policy=policy, offer_type="bareboat") | {"is_active": True}),
    )
    assert response.status_code == 422
    assert "insurance for this vessel" in response.json()["detail"]


def test_documents_scope_transfer_and_stale_review(client: TestClient, users):
    owner, reviewer, other = (users[key] for key in ("publisher", "reviewer", "other"))
    vessel = _vessel(client, owner)
    vessel_path = f"/api/vessels/{vessel['id']}"
    assert client.get(vessel_path, headers=other).status_code == 404
    assert (
        client.post(
            "/api/documents",
            headers=other,
            json={
                "entity_type": "vessel",
                "entity_id": vessel["id"],
                "doc_kind": "vessel_nuc",
                "sha256": CHECKSUM,
            },
        ).status_code
        == 404
    )
    doc = _upload(client, owner, "vessel", vessel["id"], "vessel_nuc")
    doc_path = f"/api/documents/{doc['id']}"
    assert client.get(doc_path, headers=other).status_code == 404
    assert client.patch(doc_path, headers=owner, json={"sha256": "a" * 64}).status_code == 409
    download = _data(client.get(f"{doc_path}/download-url", headers=reviewer))
    assert client.get(download["url"], headers=owner).status_code == 403
    assert client.get(download["url"], headers=other).status_code == 404
    download_content = client.get(download["url"], headers=reviewer)
    assert download_content.content == CONTENT
    assert "attachment" in download_content.headers["content-disposition"]
    _data(
        client.put(
            vessel_path,
            headers=owner,
            json={
                "name": "Tern",
                "registration_number": "changed",
                "flag_state": "FR",
            },
        )
    )
    assert _data(client.get("/api/compliance/queue", headers=reviewer))[0]["stale"]
    assert _review(client, reviewer, doc).status_code == 409
    rejected = _data(_review(client, reviewer, doc, "rejected", "Registration changed"))
    assert rejected["rejection_reason"] == "Registration changed"
    assert client.delete(doc_path, headers=owner).status_code == 409


def test_document_rejects_mismatched_bytes_and_preserves_retry(client, users):
    owner = users["publisher"]
    vessel = _vessel(client, owner)
    doc = _data(
        client.post(
            "/api/documents",
            headers=owner,
            json={
                "entity_type": "vessel",
                "entity_id": vessel["id"],
                "doc_kind": "vessel_nuc",
                "sha256": CHECKSUM,
            },
        ),
        201,
    )
    link = _data(client.post(f"/api/documents/{doc['id']}/upload-url", headers=owner))["url"]
    assert client.put(link, headers=owner, content=b"wrong").status_code == 422
    assert client.put(link, headers=owner, content=CONTENT).status_code == 204
    assert client.put(link, headers=owner, content=CONTENT).status_code == 409


def _booking_post(client, path="/api/bookings", *, headers=None, **kwargs):
    return client.post(path, headers={**(headers or {}), "Idempotency-Key": uuid4().hex}, **kwargs)


def test_instant_book_requires_both_verifications(client, users):
    guest = users["guest"]
    request = {"offer_id": "offer-leg-med-modea", "guest_name": "Display name"}
    anonymous = _data(_booking_post(client, json=request))
    assert anonymous["booking"]["status"] == "pending"
    escrow_id = anonymous["escrow"]["id"]
    assert (
        _booking_post(
            client,
            f"/api/bookings/escrow/{escrow_id}/departure",
            headers=users["admin"],
        ).status_code
        == 400
    )
    confirmed = _data(
        _booking_post(
            client,
            f"/api/bookings/{anonymous['booking']['id']}/confirm",
            headers=users["admin"],
        )
    )
    assert confirmed["status"] == "confirmed"
    instant = request | {"instant_book": True}
    assert _booking_post(client, json=instant).status_code == 401
    assert _booking_post(client, headers=guest, json=instant).status_code == 403
    cv = _data(
        client.put(
            "/api/nautical-cvs/me",
            headers=guest,
            json={
                "summary": "Coastal and offshore",
                "miles_logged": 200,
            },
        )
    )
    doc = _upload(client, guest, "nautical_cv", cv["id"], "identity")
    _data(_review(client, users["reviewer"], doc))
    assert _booking_post(client, headers=guest, json=instant).status_code == 403
    doc = _upload(client, guest, "nautical_cv", cv["id"], "nautical_cv")
    _data(_review(client, users["reviewer"], doc))
    result = _data(_booking_post(client, headers=guest, json=instant))
    assert result["booking"]["status"] == "confirmed"
    assert result["booking"]["guest_name"] == "guest"
    _data(
        client.put(
            "/api/nautical-cvs/me",
            headers=guest,
            json={
                "summary": "New sailing history",
                "miles_logged": 400,
            },
        )
    )
    assert _booking_post(client, headers=guest, json=instant).status_code == 403


def test_shipowner_can_publish_with_a_designated_skipper(client, users, db_session):
    owner, skipper, reviewer = (users[key] for key in ("publisher", "other", "reviewer"))
    vessel, _, policy, documents = _proofs(client, users)
    credential = _data(
        client.post(
            "/api/skipper-credentials",
            headers=skipper,
            json={
                "credential_type": "bacpn",
                "reference_number": "BACPN-2",
                "issued_at": STARTED,
                "expires_at": EXPIRES,
            },
        ),
        201,
    )
    proof = _upload(client, skipper, "skipper_credential", credential["id"], "skipper_license")
    for doc in (documents[0], documents[2], proof):
        _data(_review(client, reviewer, doc))
    payload = _commercial(vessel, credential, policy) | {"is_active": True}
    assert client.post("/api/offers", headers=owner, json=payload).status_code == 422
    path = f"/api/skipper-credentials/{credential['id']}/publishers"
    assert (
        client.put(
            path, headers=owner, json={"publisher_email": "publisher@example.com"}
        ).status_code
        == 404
    )
    grant = _data(
        client.put(path, headers=skipper, json={"publisher_email": "publisher@example.com"})
    )
    assert any(
        row["id"] == credential["id"]
        for row in _data(client.get("/api/skipper-credentials/available", headers=owner))
    )
    published = _data(client.post("/api/offers", headers=owner, json=payload), 201)
    assert published["skipper_credential"] == "bacpn"
    assert client.delete(f"{path}/{grant['publisher_id']}", headers=skipper).status_code == 204
    assert client.post("/api/offers", headers=owner, json=payload).status_code == 422
    assert (
        _booking_post(
            client,
            json={
                "offer_id": published["id"],
                "guest_name": "Visitor",
            },
        ).status_code
        == 409
    )
    assert verify_audit_chain(db_session) == []
