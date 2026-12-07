"""Integration tests for local auth and RBAC dependencies."""

from app.api.deps import require_roles
from app.auth.jwt import create_access_token, decode_access_token
from app.auth.passwords import hash_password, verify_password
from app.database import get_db
from app.models.enums import UserRole
from app.models.user import User
from fastapi import Depends, FastAPI
from fastapi.testclient import TestClient


def test_password_hash_roundtrip():
    digest = hash_password("correct-horse-battery-staple")
    assert verify_password("correct-horse-battery-staple", digest)
    assert not verify_password("wrong", digest)


def test_register_login_and_me(client):
    register = client.post(
        "/api/auth/register",
        json={
            "email": "sailor@example.com",
            "password": "longpassword1",
            "full_name": "Ada Sailor",
        },
    )
    assert register.status_code == 201
    token = register.json()["access_token"]

    me = client.get("/api/me", headers={"Authorization": f"Bearer {token}"})
    assert me.status_code == 200
    body = me.json()
    assert body["email"] == "sailor@example.com"
    assert body["role"] == "guest"

    login = client.post(
        "/api/auth/login",
        json={"email": "sailor@example.com", "password": "longpassword1"},
    )
    assert login.status_code == 200
    assert login.json()["token_type"] == "bearer"


def test_register_duplicate_email(client):
    payload = {
        "email": "dup@example.com",
        "password": "longpassword1",
        "full_name": "Dup",
    }
    assert client.post("/api/auth/register", json=payload).status_code == 201
    again = client.post("/api/auth/register", json=payload)
    assert again.status_code == 409


def test_me_requires_auth(client):
    r = client.get("/api/me")
    assert r.status_code == 401


def test_me_rejects_invalid_token(client):
    r = client.get("/api/me", headers={"Authorization": "Bearer not-a-real-token"})
    assert r.status_code == 401


def test_jwt_issue_and_decode():
    token = create_access_token(
        subject="user-1",
        role=UserRole.crew.value,
        email="crew@example.com",
        expires_minutes=5,
    )
    claims = decode_access_token(token)
    assert claims["sub"] == "user-1"
    assert claims["role"] == "crew"


def test_require_roles_allows_and_denies(db_session):
    admin_user = User(
        id="user-admin",
        email="admin@naviboat.test",
        full_name="Admin",
        password_hash=hash_password("adminpass1"),
        role=UserRole.admin,
    )
    guest_user = User(
        id="user-guest",
        email="guest@naviboat.test",
        full_name="Guest",
        password_hash=hash_password("guestpass1"),
        role=UserRole.guest,
    )
    db_session.add_all([admin_user, guest_user])
    db_session.commit()

    probe = FastAPI(telemetry={"tracing": False, "metrics": False, "logs": False})

    def _db_override():
        try:
            yield db_session
        finally:
            pass

    probe.dependency_overrides[get_db] = _db_override

    @probe.get("/probe-admin")
    def _probe_admin(user: User = Depends(require_roles(UserRole.admin))):
        return {"user_id": user.id}

    with TestClient(probe) as probe_client:
        admin_token = create_access_token(
            subject=admin_user.id,
            role=admin_user.role.value,
            email=admin_user.email,
        )
        guest_token = create_access_token(
            subject=guest_user.id,
            role=guest_user.role.value,
            email=guest_user.email,
        )
        ok = probe_client.get(
            "/probe-admin",
            headers={"Authorization": f"Bearer {admin_token}"},
        )
        assert ok.status_code == 200
        assert ok.json()["user_id"] == "user-admin"

        denied = probe_client.get(
            "/probe-admin",
            headers={"Authorization": f"Bearer {guest_token}"},
        )
        assert denied.status_code == 403


def test_admin_route_on_app(client, db_session):
    admin = User(
        id="admin-for-route",
        email="ops-admin@example.com",
        full_name="Ops",
        password_hash=hash_password("adminpass9"),
        role=UserRole.admin,
    )
    db_session.add(admin)
    db_session.commit()

    token = create_access_token(
        subject=admin.id,
        role=admin.role.value,
        email=admin.email,
    )
    assert (
        client.get(
            "/api/auth/admin/health",
            headers={"Authorization": f"Bearer {token}"},
        ).status_code
        == 200
    )

    register = client.post(
        "/api/auth/register",
        json={
            "email": "notadmin@example.com",
            "password": "longpassword2",
            "full_name": "Not Admin",
        },
    )
    guest_token = register.json()["access_token"]
    assert (
        client.get(
            "/api/auth/admin/health",
            headers={"Authorization": f"Bearer {guest_token}"},
        ).status_code
        == 403
    )


def test_public_booking_still_unauthenticated(client):
    """Existing booking flow remains public (no auth header)."""
    r = client.post(
        "/api/bookings",
        headers={"Idempotency-Key": "public-booking"},
        json={
            "offer_id": "offer-leg-med-modea",
            "guest_name": "Anonymous",
            "capture_trigger": "leg_departure",
        },
    )
    assert r.status_code == 200


def test_inactive_user_cannot_login(client, db_session):
    user = User(
        email="inactive@example.com",
        full_name="Inactive",
        password_hash=hash_password("longpassword3"),
        role=UserRole.guest,
        is_active=False,
    )
    db_session.add(user)
    db_session.commit()
    r = client.post(
        "/api/auth/login",
        json={"email": "inactive@example.com", "password": "longpassword3"},
    )
    assert r.status_code == 401
