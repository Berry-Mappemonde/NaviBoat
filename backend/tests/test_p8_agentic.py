from concurrent.futures import ThreadPoolExecutor
from datetime import UTC, datetime

import httpx
import pytest
from app.api.routes import agent_llm
from app.config import settings
from app.models.offer import Offer
from app.services import escrow
from pydantic import SecretStr
from sqlalchemy.orm import Session

MESSAGES = {"model": "browser-model", "messages": [{"role": "user", "content": "Search offers"}]}


def test_publisher_fallback_and_refuses_visitor_authorization(client, monkeypatch):
    monkeypatch.delenv("OTARI_API_KEY", raising=False)
    monkeypatch.setattr(settings, "agent_provider_key", None)
    offline = client.post("/api/agent/llm", json={**MESSAGES, "stream": False})
    assert offline.status_code == 200
    content = offline.json()["choices"][0]["message"]["content"]
    assert offline.headers["x-nsdeploy-llm-route"] == "rules"
    assert "Deterministic rules mode" in content
    assert "Offline assistant" in content
    refused = client.post(
        "/api/agent/llm", json=MESSAGES, headers={"Authorization": "Bearer visitor"}
    )
    assert refused.status_code == 400
    assert refused.json()["error"]["code"] == "publisher_only"

    multimodal = client.post(
        "/api/agent/llm",
        json={
            **MESSAGES,
            "messages": [{"role": "user", "content": [{"type": "image_url"}]}],
        },
    )
    assert multimodal.status_code == 400
    assert multimodal.json()["error"]["code"] == "invalid_request"


@pytest.mark.parametrize(
    ("setting", "limit", "scope", "accepted"),
    [
        ("agent_ip_minute_requests", 1, "ip_minute", 1),
        ("agent_ip_day_requests", 1, "ip_daily", 1),
        ("agent_ip_day_tokens", 1, "ip_daily", 0),
        ("agent_day_requests", 1, "daily", 1),
        ("agent_day_tokens", 1, "daily", 0),
    ],
)
def test_publisher_rejects_requests_outside_quota(
    client, monkeypatch, setting, limit, scope, accepted
):
    monkeypatch.setattr(settings, setting, limit)
    for _ in range(accepted):
        assert client.post("/api/agent/llm", json=MESSAGES).status_code == 200
    response = client.post("/api/agent/llm", json=MESSAGES)
    assert response.status_code == 429
    assert response.headers["content-type"].startswith("text/plain")
    assert "add your own Otari key" in response.text
    assert int(response.headers["Retry-After"]) > 0


def test_quota_atomic_across_workers(db_session, monkeypatch):
    bind = db_session.get_bind()
    if bind.dialect.name != "postgresql":
        pytest.skip("Concurrent connections require the PostgreSQL test service")
    monkeypatch.setattr(settings, "agent_day_requests", 3)
    now = int(datetime.now(UTC).timestamp())

    def request(index):
        with Session(bind) as db:
            return agent_llm.reserve_quota(db, f"192.0.2.{index}", 1000, now)

    with ThreadPoolExecutor(max_workers=8) as pool:
        results = list(pool.map(request, range(1, 9)))
    assert results.count(None) == 3
    assert all(result[0] == "daily" for result in results if result is not None)


def test_provider_key_scoped_and_upstream_error_sanitized(client, monkeypatch):
    monkeypatch.delenv("OTARI_API_KEY", raising=False)
    key = "server-key-synthetic"
    monkeypatch.setattr(settings, "agent_provider_key", SecretStr(key))
    signature = httpx.AsyncClient
    received = []

    def provider(request):
        received.append(request)
        if len(received) == 1:
            return httpx.Response(
                200,
                json={
                    "choices": [{"message": {"content": "Provider ready"}, "finish_reason": "stop"}]
                },
            )
        return httpx.Response(503, text=f"Private upstream detail {key}")

    def fake_client(**kwargs):
        return signature(transport=httpx.MockTransport(provider), **kwargs)

    monkeypatch.setattr(agent_llm.httpx, "AsyncClient", fake_client)
    response = client.post("/api/agent/llm/chat/completions", json=MESSAGES)
    assert response.status_code == 200
    assert response.headers["content-type"].startswith("text/event-stream")
    assert "Provider ready" in response.text
    assert received[0].headers["Authorization"] == f"Bearer {key}"
    assert key.encode() not in received[0].content
    assert settings.agent_provider_model.encode() in received[0].content
    failure = client.post("/api/agent/llm", json=MESSAGES)
    assert failure.status_code == 502
    assert failure.json()["error"]["code"] == "upstream_unavailable"
    assert key not in failure.text


@pytest.mark.parametrize(
    "path",
    [
        "/agent-manifest.json",
        "/links.json",
        "/naviboat.network.json",
        "/naviboat.hocon",
        "/runtime/engine.js",
        "/site-actions.js",
        "/bridge/action-bridge.html",
    ],
)
def test_public_artifacts_cors(client, path):
    origin = {"Origin": "https://caller.example"}
    get = client.get(path, headers=origin)
    assert get.status_code == 200
    options = client.options(
        path,
        headers={
            **origin,
            "Access-Control-Request-Method": "GET",
            "Access-Control-Request-Headers": "content-type",
        },
    )
    assert options.status_code == 204
    header = "access-control-allow-origin"
    assert options.headers[header] == get.headers[header] == "*"
    assert "GET" in options.headers["access-control-allow-methods"]
    assert "access-control-allow-credentials" not in options.headers


def test_demo_booking_is_idempotent_and_mode_bound(client, db_session, monkeypatch):
    class UnexpectedPaymentProvider:
        def process(self, *args):
            pytest.fail("A demo booking attempted to use the regular provider.")

    monkeypatch.setattr(escrow, "payment_provider", UnexpectedPaymentProvider())
    offer = db_session.get(Offer, "offer-leg-med-modea")
    assert offer is not None
    price = client.get(
        "/api/pricing/preview", params={"base_amount_cents": offer.checkout_base_amount_cents}
    ).json()
    body = {
        "offer_id": offer.id,
        "legal_mode": "co_navigation",
        "seats_requested": 1,
        "expected_total_amount_cents": price["total_amount_cents"],
    }
    assert client.post("/api/bookings/demo", json=body).status_code == 422
    wrong = client.post(
        "/api/bookings/demo",
        json={**body, "legal_mode": "commercial_charter"},
        headers={"Idempotency-Key": "wrong-mode"},
    )
    assert wrong.status_code == 409
    stale = client.post(
        "/api/bookings/demo",
        json={**body, "expected_total_amount_cents": 1},
        headers={"Idempotency-Key": "wrong-quote"},
    )
    assert stale.status_code == 409
    headers = {"Idempotency-Key": "verified-demo"}
    first = client.post("/api/bookings/demo", json=body, headers=headers)
    assert first.status_code == 200
    assert first.json()["simulation"] is True
    assert first.json()["status"] == "confirmed"
    assert first.json()["total_amount_cents"] == price["total_amount_cents"]
    assert "booking_token" not in first.json()
    assert client.post("/api/bookings/demo", json=body, headers=headers).json() == first.json()
