import json
from uuid import UUID

import pytest
from app import rate_limit
from app.config import DEV_JWT_SECRET, Settings, settings
from app.observability import JsonFormatter, logger
from pydantic import ValidationError


def test_production_secret_and_demo_seed(monkeypatch):
    monkeypatch.delenv("NAVIBOAT_JWT_SECRET", raising=False)
    with pytest.raises(ValidationError, match="NAVIBOAT_JWT_SECRET") as invalid:
        Settings(_env_file=None, environment="production")
    assert DEV_JWT_SECRET not in str(invalid.value)
    monkeypatch.setenv("NAVIBOAT_JWT_SECRET", "short")
    with pytest.raises(ValidationError, match="NAVIBOAT_JWT_SECRET"):
        Settings(_env_file=None, environment="production")
    monkeypatch.setenv("NAVIBOAT_JWT_SECRET", "synthetic-secret-for-production-test-only")
    production = Settings(_env_file=None, environment="production")
    assert not production.seed_demo_on_startup
    assert Settings(
        _env_file=None, environment="production", demo_seed_enabled=True
    ).seed_demo_on_startup


def test_health_cors_headers_and_log_correlation(client, caplog):
    logger.addHandler(caplog.handler)
    try:
        origin = "https://external.example"
        response = client.get(
            "/api/health?ignored=private-test-value",
            headers={"Origin": origin, "X-Request-ID": "ignore-supplied-id"},
        )
        preflight = client.options(
            "/api/health",
            headers={"Origin": origin, "Access-Control-Request-Method": "GET"},
        )
    finally:
        logger.removeHandler(caplog.handler)
    assert response.status_code == 200
    assert preflight.status_code == 204
    for result in (response, preflight):
        headers = result.headers
        assert headers["access-control-allow-origin"] == "*"
        assert "access-control-allow-credentials" not in headers
        assert headers["x-content-type-options"] == "nosniff"
        assert headers["referrer-policy"] == "strict-origin-when-cross-origin"
        assert "payment=()" in headers["permissions-policy"]
        assert "default-src 'none'" in headers["content-security-policy"]
        assert UUID(hex=headers["x-request-id"]).version == 4
    assert response.headers["x-request-id"] != preflight.headers["x-request-id"]
    request = next(
        record
        for record in caplog.records
        if record.name == logger.name and record.request_fields["status"] == 200
    )
    line = JsonFormatter().format(request)
    entry = json.loads(line)
    assert entry["route"] == "/api/health"
    assert entry["request_id"] == response.headers["x-request-id"]
    assert entry["duration_ms"] >= 0
    assert "private-test-value" not in line


def test_public_reads_and_invalid_agent_attempts_have_separate_limits(client, monkeypatch):
    ticks = (int(rate_limit.monotonic()) // 60 + 1) * 60 + 4
    monkeypatch.setattr(rate_limit, "monotonic", lambda: ticks)
    monkeypatch.setattr(settings, "public_read_ip_minute_requests", 1)
    monkeypatch.setattr(settings, "map_tile_ip_minute_requests", 1)
    monkeypatch.setattr(settings, "agent_ingress_ip_minute_requests", 1)
    assert client.get("/api/offers").status_code == 200
    response = client.get(
        "/api/ports", headers={"Origin": "http://localhost:5173", "X-Forwarded-For": "192.0.2.2"}
    )
    assert response.status_code == 429
    assert response.headers["Retry-After"] == "56"
    assert response.headers["Access-Control-Allow-Origin"] == "http://localhost:5173"
    assert response.json()["error"]["code"] == "rate_limited"
    # Rejected tile coordinates still count against the tile budget only.
    assert client.get("/api/geo/tiles/eezs/19/0/0.mvt").status_code == 422
    assert client.get("/api/geo/tiles/eezs/19/0/0.mvt").status_code == 429
    assert client.get("/api/health").status_code == 200

    assert client.post("/api/agent/llm", json={}).status_code == 400
    limited = client.post("/api/agent/llm/chat/completions", json={})
    assert limited.status_code == 429
    assert limited.headers["content-type"].startswith("text/plain")
    assert "add your own Otari key" in limited.text
    ticks += 56
    assert client.get("/api/offers").status_code == 200
    assert client.post("/api/agent/llm", json={}).status_code == 400
