import os

import pytest
from app.auth.jwt import create_access_token
from app.models.audit import AuditLog
from app.models.enums import LegalMode, OfferType, UserRole
from app.models.offer import Offer
from app.models.user import User
from app.money import eur_to_cents
from app.services.audit import append_audit_log, verify_audit_chain
from app.services.offers import LegalModeImmutableError, assert_legal_mode_mutable
from fastapi.testclient import TestClient
from sqlalchemy import text
from sqlalchemy.exc import DBAPIError, IntegrityError
from sqlalchemy.orm import Session

POSTGRES = os.environ.get("NAVIBOAT_DATABASE_URL", "").startswith("postgresql")


@pytest.fixture
def publisher_headers(db_session: Session):
    user = User(email="publisher@example.com", full_name="Publisher", role=UserRole.admin)
    db_session.add(user)
    db_session.commit()
    token = create_access_token(subject=user.id, role=user.role.value, email=user.email)
    return {"Authorization": f"Bearer {token}"}


def test_create_mode_a_voyage_leg(client: TestClient, publisher_headers):
    payload = {
        "id": "offer-test-mode-a",
        "offer_type": "voyage_leg",
        "legal_mode": "co_navigation",
        "title": "Test co-navigation leg",
        "voyage_id": "voyage-med-hop",
        "origin_port_id": "port-lorient",
        "dest_port_id": "port-cadiz",
        "base_amount_eur": 40.0,
        "daily_cost_cap_per_person_eur": 40.0,
        "zero_profit_acknowledged": True,
        "skipper_equal_share": True,
    }
    response = client.post("/api/offers", json=payload, headers=publisher_headers)
    assert response.status_code == 201
    body = response.json()
    assert body["id"] == payload["id"]
    assert body["legal_mode"] == "co_navigation"
    assert body["daily_cost_cap_per_person_eur"] == 40.0


def test_create_mode_b_cabin_draft(client: TestClient, publisher_headers):
    payload = {
        "id": "offer-test-mode-b-cabin",
        "offer_type": "cabin",
        "legal_mode": "commercial_charter",
        "title": "Cabin charter test",
        "base_amount_eur": 890.0,
        "nuc_flag": True,
        "passenger_liability_insurance_ref": "RC-TEST-001",
    }
    response = client.post("/api/offers", json=payload, headers=publisher_headers)
    assert response.status_code == 201
    assert response.json()["offer_type"] == "cabin"
    assert response.json()["is_active"] is False


def test_reject_non_compliant_mode_a_via_api(client: TestClient, publisher_headers):
    payload = {
        "id": "offer-bad-mode-a",
        "offer_type": "voyage_leg",
        "legal_mode": "co_navigation",
        "title": "Invalid Mode A",
        "voyage_id": "voyage-med-hop",
        "origin_port_id": "port-lorient",
        "dest_port_id": "port-cadiz",
        "base_amount_eur": 50.0,
        "zero_profit_acknowledged": True,
        "skipper_equal_share": True,
    }
    response = client.post("/api/offers", json=payload, headers=publisher_headers)
    assert response.status_code == 422


def test_reject_non_compliant_mode_b_via_api(client: TestClient, publisher_headers):
    payload = {
        "id": "offer-bad-mode-b",
        "offer_type": "bareboat",
        "legal_mode": "commercial_charter",
        "title": "Missing NUC",
        "base_amount_eur": 1000.0,
        "passenger_liability_insurance_ref": "RC-X",
        "is_active": True,
    }
    response = client.post("/api/offers", json=payload, headers=publisher_headers)
    assert response.status_code == 422


def test_patch_rejects_legal_mode_change_when_published(client: TestClient, publisher_headers):
    offer = client.get("/api/offers/offer-leg-med-modea").json()
    assert offer["is_active"] is True
    response = client.patch(
        f"/api/offers/{offer['id']}",
        json={"legal_mode": "commercial_charter"},
        headers=publisher_headers,
    )
    assert response.status_code == 409


def test_patch_allowed_title_update_and_audit(
    client: TestClient, db_session: Session, publisher_headers
):
    offer_id = "offer-leg-med-modea"
    response = client.patch(
        f"/api/offers/{offer_id}",
        json={"title": "Updated co-nav title"},
        headers=publisher_headers,
    )
    assert response.status_code == 200
    assert response.json()["title"] == "Updated co-nav title"
    actions = db_session.query(AuditLog.action).filter(AuditLog.entity_id == offer_id).all()
    assert ("offer.updated",) in actions


def test_audit_chain_integrity_after_create(
    client: TestClient, db_session: Session, publisher_headers
):
    response = client.post(
        "/api/offers",
        headers=publisher_headers,
        json={
            "id": "offer-audit-chain",
            "offer_type": "cabin",
            "legal_mode": "commercial_charter",
            "title": "Audit chain",
            "base_amount_eur": 200.0,
            "nuc_flag": True,
            "passenger_liability_insurance_ref": "RC-AUDIT",
        },
    )
    assert response.status_code == 201
    errors = verify_audit_chain(db_session)
    assert errors == []


def test_legal_mode_mutable_when_inactive(db_session: Session):
    offer = Offer(
        id="draft-offer",
        offer_type=OfferType.cabin,
        legal_mode=LegalMode.commercial_charter,
        title="draft",
        base_amount_cents=eur_to_cents(100),
        nuc_flag=True,
        passenger_liability_insurance_ref="RC-1",
        is_active=False,
    )
    db_session.add(offer)
    db_session.commit()
    assert_legal_mode_mutable(offer, LegalMode.commercial_charter)
    assert_legal_mode_mutable(offer, LegalMode.co_navigation)  # inactive: allowed at service layer


def test_legal_mode_immutable_service_layer(db_session: Session):
    offer = db_session.query(Offer).filter(Offer.id == "offer-leg-med-modea").one()
    with pytest.raises(LegalModeImmutableError):
        assert_legal_mode_mutable(offer, LegalMode.commercial_charter)


@pytest.mark.skipif(not POSTGRES, reason="PostgreSQL CHECK constraints require Alembic migration")
def test_db_rejects_mode_a_without_cap(db_session: Session):
    ck_count = db_session.execute(
        text(
            """
            SELECT COUNT(*)
            FROM pg_constraint c
            JOIN pg_class t ON c.conrelid = t.oid
            WHERE t.relname = 'offers' AND c.conname = 'ck_mode_a'
            """
        )
    ).scalar_one()
    assert ck_count == 1, "ck_mode_a missing — apply Alembic migration c3a1f7e92d10"

    db_session.add(
        Offer(
            id="pg-bad-mode-a",
            offer_type=OfferType.voyage_leg,
            legal_mode=LegalMode.co_navigation,
            title="bad",
            base_amount_cents=100,
            daily_cost_cap_per_person_cents=0,
            voyage_id="voyage-med-hop",
            origin_port_id="port-lorient",
            dest_port_id="port-cadiz",
            zero_profit_acknowledged=True,
            skipper_equal_share=True,
        )
    )
    with pytest.raises(IntegrityError):
        db_session.flush()
    db_session.rollback()


@pytest.mark.skipif(not POSTGRES, reason="PostgreSQL CHECK constraints require Alembic migration")
def test_db_rejects_bareboat_mode_a(db_session: Session):
    db_session.add(
        Offer(
            id="pg-bad-bareboat",
            offer_type=OfferType.bareboat,
            legal_mode=LegalMode.co_navigation,
            title="bad",
            base_amount_cents=100,
        )
    )
    with pytest.raises(IntegrityError):
        db_session.flush()


@pytest.mark.skipif(not POSTGRES, reason="audit_log immutability trigger is PostgreSQL-only")
def test_audit_log_append_only_on_postgresql(db_session: Session):
    append_audit_log(
        db_session,
        action="test.event",
        entity_type="test",
        entity_id="x",
        payload={"k": "v"},
    )
    db_session.commit()
    with pytest.raises(DBAPIError):
        db_session.execute(text("UPDATE audit_log SET action = 'tampered' WHERE entity_id = 'x'"))
        db_session.commit()
    db_session.rollback()


@pytest.mark.skipif(not POSTGRES, reason="legal_mode trigger is PostgreSQL-only")
def test_db_legal_mode_immutable_when_active(db_session: Session):
    offer = db_session.query(Offer).filter(Offer.id == "offer-leg-med-modea").one()
    with pytest.raises(DBAPIError):
        db_session.execute(
            text(
                "UPDATE offers SET legal_mode = 'commercial_charter' WHERE id = :id",
            ),
            {"id": offer.id},
        )
        db_session.commit()
    db_session.rollback()
