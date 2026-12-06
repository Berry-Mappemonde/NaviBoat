import json
from pathlib import Path

import httpx
from app.api.routes import agent_llm
from app.config import Settings, settings
from app.publisher_quota import QUOTA_MESSAGE
from pydantic import SecretStr

MESSAGES = {"model": "browser-model", "messages": [{"role": "user", "content": "Search offers"}]}
STATIC_ORIGIN = "https://naviboat.onrender.com"
MANIFEST = Path(__file__).resolve().parents[2] / "frontend" / "public" / "agent-manifest.json"


def _clear_provider_env(monkeypatch):
    for name in (
        "OTARI_API_KEY",
        "NAVIBOAT_AGENT_PROVIDER_KEY",
        "NAVIBOAT_AGENT_PROVIDER_URL",
        "NAVIBOAT_AGENT_PROVIDER_MODEL",
        "NAVIBOAT_CORS_ORIGINS",
        "NAVIBOAT_ENVIRONMENT",
        "NAVIBOAT_JWT_SECRET",
    ):
        monkeypatch.delenv(name, raising=False)


def test_eu_otari_and_static_origin_are_defaults(monkeypatch):
    _clear_provider_env(monkeypatch)
    fresh = Settings(_env_file=None)
    assert fresh.agent_provider_url == "https://eu.api.otari.ai/api/v1"
    assert fresh.agent_provider_model == "alibaba/qwen3.8-flash"
    assert STATIC_ORIGIN in fresh.cors_origins_list
    assert fresh.agent_ip_minute_requests == 20
    assert fresh.agent_ip_day_requests == 150
    assert fresh.agent_day_requests == 1000


def test_provider_chat_url_accepts_base_or_full_path(monkeypatch):
    monkeypatch.setattr(settings, "agent_provider_url", "https://eu.api.otari.ai/api/v1/")
    assert agent_llm.provider_chat_url() == "https://eu.api.otari.ai/api/v1/chat/completions"
    monkeypatch.setattr(
        settings, "agent_provider_url", "https://eu.api.otari.ai/api/v1/chat/completions"
    )
    assert agent_llm.provider_chat_url() == "https://eu.api.otari.ai/api/v1/chat/completions"


def test_published_manifest_keeps_byok_on_hosted_otari():
    router = json.loads(MANIFEST.read_text())["llm_router"]
    assert router["base_url"] == "https://naviboat-api.onrender.com/api/agent/llm"
    assert router["byok_router"] == "https://api.otari.ai/api/v1"
    assert router["base_url"] != router["byok_router"]
    assert router["publisher_funded"] is True
    assert router["mock"] is False
    assert router["model"] == "alibaba/qwen3.8-flash"
    assert "otk_" not in MANIFEST.read_text()


def _open_ingress(monkeypatch):
    monkeypatch.setattr(settings, "agent_ingress_ip_minute_requests", 10_000)
    monkeypatch.setattr(settings, "agent_ingress_minute_requests", 10_000)


def test_keyless_request_stays_on_the_deterministic_fallback(client, monkeypatch):
    _open_ingress(monkeypatch)
    monkeypatch.delenv("OTARI_API_KEY", raising=False)
    monkeypatch.setattr(settings, "agent_provider_key", None)
    response = client.post(
        "/api/agent/llm", json={**MESSAGES, "stream": False}, headers={"Origin": STATIC_ORIGIN}
    )
    assert response.status_code == 200
    assert response.headers["x-nsdeploy-llm-route"] == "mock"
    assert response.headers["access-control-allow-origin"] == STATIC_ORIGIN
    assert "Offline assistant" in response.json()["choices"][0]["message"]["content"]


def test_browser_authorization_is_not_forwarded(client, monkeypatch):
    _open_ingress(monkeypatch)
    monkeypatch.setenv("OTARI_API_KEY", "synthetic-otari-key")
    monkeypatch.setattr(settings, "agent_provider_key", SecretStr("fallback-provider-key"))
    monkeypatch.setattr(settings, "agent_provider_url", "https://eu.api.otari.ai/api/v1")
    monkeypatch.setattr(settings, "agent_provider_model", "alibaba/qwen3.8-flash")
    seen = []
    signature = httpx.AsyncClient

    def provider(request):
        seen.append(request)
        return httpx.Response(
            200,
            json={"choices": [{"message": {"content": "Provider ready"}, "finish_reason": "stop"}]},
        )

    def fake_client(**kwargs):
        return signature(transport=httpx.MockTransport(provider), **kwargs)

    monkeypatch.setattr(agent_llm.httpx, "AsyncClient", fake_client)
    visitor = "Bearer visitor-secret"
    refused = client.post("/api/agent/llm", json=MESSAGES, headers={"Authorization": visitor})
    assert refused.status_code == 400
    assert refused.json()["error"]["code"] == "publisher_only"
    assert seen == []
    assert "visitor-secret" not in refused.text

    accepted = client.post("/api/agent/llm/chat/completions", json={**MESSAGES, "stream": False})
    assert accepted.status_code == 200
    assert "Provider ready" in accepted.text
    upstream = seen[0]
    assert upstream.headers["authorization"] == "Bearer synthetic-otari-key"
    assert "visitor-secret" not in upstream.headers.get("authorization", "")
    assert "fallback-provider-key" not in upstream.headers.get("authorization", "")
    body = json.loads(upstream.content)
    assert str(upstream.url) == "https://eu.api.otari.ai/api/v1/chat/completions"
    assert body["model"] == "alibaba/qwen3.8-flash"
    assert body["model"] != MESSAGES["model"]
    assert body["max_tokens"] == agent_llm.MAX_OUTPUT_TOKENS
    assert body["max_tokens"] <= 768


def test_fallback_alias_is_used_when_otari_env_is_empty(client, monkeypatch):
    _open_ingress(monkeypatch)
    monkeypatch.setenv("OTARI_API_KEY", "   ")
    monkeypatch.setattr(settings, "agent_provider_key", SecretStr("alias-provider-key"))
    monkeypatch.setattr(settings, "agent_provider_url", "https://eu.api.otari.ai/api/v1")
    seen = []
    signature = httpx.AsyncClient

    def provider(request):
        seen.append(request)
        return httpx.Response(
            200,
            json={"choices": [{"message": {"content": "Alias ready"}, "finish_reason": "stop"}]},
        )

    monkeypatch.setattr(
        agent_llm.httpx,
        "AsyncClient",
        lambda **kwargs: signature(transport=httpx.MockTransport(provider), **kwargs),
    )
    response = client.post("/api/agent/llm", json={**MESSAGES, "stream": False})
    assert response.status_code == 200
    assert seen[0].headers["authorization"] == "Bearer alias-provider-key"


def test_static_origin_preflight_and_error_cors(client, monkeypatch):
    _open_ingress(monkeypatch)
    monkeypatch.setattr(settings, "agent_ip_minute_requests", 1)
    preflight = client.options(
        "/api/agent/llm/chat/completions",
        headers={
            "Origin": STATIC_ORIGIN,
            "Access-Control-Request-Method": "POST",
            "Access-Control-Request-Headers": "content-type",
        },
    )
    assert preflight.status_code == 200
    assert preflight.headers["access-control-allow-origin"] == STATIC_ORIGIN
    assert "POST" in preflight.headers["access-control-allow-methods"]
    assert "content-type" in preflight.headers["access-control-allow-headers"].lower()

    catalogue = client.get("/api/offers", headers={"Origin": STATIC_ORIGIN})
    assert catalogue.status_code == 200
    assert catalogue.headers["access-control-allow-origin"] == STATIC_ORIGIN

    invalid = client.post("/api/agent/llm", content=b"not-json", headers={"Origin": STATIC_ORIGIN})
    assert invalid.status_code == 400
    assert invalid.headers["access-control-allow-origin"] == STATIC_ORIGIN

    assert (
        client.post("/api/agent/llm", json=MESSAGES, headers={"Origin": STATIC_ORIGIN}).status_code
        == 200
    )
    limited = client.post("/api/agent/llm", json=MESSAGES, headers={"Origin": STATIC_ORIGIN})
    assert limited.status_code == 429
    assert limited.headers["content-type"].startswith("text/plain")
    assert limited.text == QUOTA_MESSAGE
    assert "add your own Otari key" in limited.text
    assert limited.headers["access-control-allow-origin"] == STATIC_ORIGIN
    assert int(limited.headers["retry-after"]) > 0


def test_render_forwarded_client_ip_splits_quota(client, monkeypatch):
    _open_ingress(monkeypatch)
    monkeypatch.setenv("FORWARDED_ALLOW_IPS", "*")
    monkeypatch.setattr(settings, "agent_ip_minute_requests", 1)
    first = {"X-Forwarded-For": "192.0.2.8, 198.51.100.10"}
    assert client.post("/api/agent/llm", json=MESSAGES, headers=first).status_code == 200
    limited = client.post("/api/agent/llm", json=MESSAGES, headers=first)
    assert limited.status_code == 429
    assert limited.text == QUOTA_MESSAGE
    other = {"X-Forwarded-For": "192.0.2.8, 198.51.100.11"}
    assert client.post("/api/agent/llm", json=MESSAGES, headers=other).status_code == 200


def test_untrusted_forwarded_for_does_not_choose_the_quota_bucket(client, monkeypatch):
    _open_ingress(monkeypatch)
    monkeypatch.delenv("FORWARDED_ALLOW_IPS", raising=False)
    monkeypatch.setattr(settings, "agent_ip_minute_requests", 1)
    assert (
        client.post(
            "/api/agent/llm", json=MESSAGES, headers={"X-Forwarded-For": "198.51.100.10"}
        ).status_code
        == 200
    )
    assert (
        client.post(
            "/api/agent/llm", json=MESSAGES, headers={"X-Forwarded-For": "198.51.100.11"}
        ).status_code
        == 429
    )
