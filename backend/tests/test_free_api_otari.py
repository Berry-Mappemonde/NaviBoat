import json
from pathlib import Path

import httpx
from app.api.routes import agent_llm
from app.config import Settings, settings
from app.main import app
from app.publisher_quota import QUOTA_MESSAGE
from fastapi.testclient import TestClient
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
    assert agent_llm.BILLED_BEYOND_WELCOME_USD == 0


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


def test_offline_partner_summary_uses_current_expedition_facts():
    message = agent_llm.ModelMessage(
        role="tool",
        name="website_get_voyage_summary",
        content=json.dumps({"result": {"officialTotalNm": 100, "officialDeparture": "2030-01-01"}}),
    )
    answer = agent_llm.offline_result(message)
    assert "illustrative planning route" in answer
    assert "17 stopovers over approximately 39,300 nautical miles" in answer
    assert "after a vessel is acquired" in answer
    assert "2030-01-01" not in answer


def _open_ingress(monkeypatch):
    monkeypatch.setattr(settings, "agent_ingress_ip_minute_requests", 10_000)
    monkeypatch.setattr(settings, "agent_ingress_minute_requests", 10_000)


def _assert_exposed_route_header(response):
    assert response.headers["access-control-allow-origin"] == STATIC_ORIGIN
    exposed = response.headers["access-control-expose-headers"].lower().split(",")
    assert {"x-request-id", "retry-after", "x-nsdeploy-llm-route"} <= {h.strip() for h in exposed}


def _assert_browser_route(response, route):
    _assert_exposed_route_header(response)
    assert response.headers["x-nsdeploy-llm-route"] == route


def test_keyless_request_stays_on_the_deterministic_fallback(client, monkeypatch):
    _open_ingress(monkeypatch)
    monkeypatch.delenv("OTARI_API_KEY", raising=False)
    monkeypatch.setattr(settings, "agent_provider_key", None)
    response = client.post(
        "/api/agent/llm", json={**MESSAGES, "stream": False}, headers={"Origin": STATIC_ORIGIN}
    )
    assert response.status_code == 200
    _assert_browser_route(response, "rules")
    content = response.json()["choices"][0]["message"]["content"]
    assert "Deterministic rules mode" in content
    assert "Mode règles déterministe" in content
    assert "0 $ facturé au-delà du crédit d'accueil" in content
    assert "Offline assistant" in content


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
    refused = client.post(
        "/api/agent/llm",
        json=MESSAGES,
        headers={"Authorization": visitor, "Origin": STATIC_ORIGIN},
    )
    assert refused.status_code == 400
    assert refused.json()["error"]["code"] == "publisher_only"
    _assert_exposed_route_header(refused)
    assert "x-nsdeploy-llm-route" not in refused.headers
    assert seen == []
    assert "visitor-secret" not in refused.text

    accepted = client.post(
        "/api/agent/llm/chat/completions",
        json={**MESSAGES, "stream": False},
        headers={"Origin": STATIC_ORIGIN},
    )
    assert accepted.status_code == 200
    _assert_browser_route(accepted, "welcome")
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
    monkeypatch.delenv("OTARI_API_KEY", raising=False)
    monkeypatch.setattr(settings, "agent_provider_key", None)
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
    _assert_exposed_route_header(invalid)
    assert "x-nsdeploy-llm-route" not in invalid.headers

    oversized = client.post(
        "/api/agent/llm",
        content=b"x" * (agent_llm.MAX_BODY_BYTES + 1),
        headers={"Origin": STATIC_ORIGIN},
    )
    assert oversized.status_code == 413
    _assert_exposed_route_header(oversized)
    assert "x-nsdeploy-llm-route" not in oversized.headers

    stream = client.post(
        "/api/agent/llm/chat/completions", json=MESSAGES, headers={"Origin": STATIC_ORIGIN}
    )
    assert stream.status_code == 200
    assert stream.headers["content-type"].startswith("text/event-stream")
    _assert_browser_route(stream, "rules")
    limited = client.post("/api/agent/llm", json=MESSAGES, headers={"Origin": STATIC_ORIGIN})
    assert limited.status_code == 429
    _assert_exposed_route_header(limited)
    assert "x-nsdeploy-llm-route" not in limited.headers
    assert limited.headers["content-type"].startswith("text/plain")
    assert limited.text == QUOTA_MESSAGE
    assert "add your own Otari key" in limited.text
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


def test_only_zero_price_models_count_as_free_quota():
    free = {
        "id": "quota/free-model",
        "pricing": {"input_price_per_million": 0, "output_price_per_million": 0},
    }
    priced = {
        "id": "paid/model",
        "pricing": {"input_price_per_million": 0, "output_price_per_million": 0.2},
    }
    tiered = {
        "id": "quota/tiered",
        "pricing": {
            "input_price_per_million": 0,
            "output_price_per_million": 0,
            "pricing_tiers": [{"output_price_per_million": 1}],
        },
    }
    assert agent_llm.model_is_free_quota(free) is True
    assert agent_llm.model_is_free_quota(priced) is False
    assert agent_llm.model_is_free_quota(tiered) is False
    assert agent_llm.model_is_free_quota({"id": "unpriced"}) is False


def _install_provider(monkeypatch, handler):
    signature = httpx.AsyncClient
    monkeypatch.setattr(
        agent_llm.httpx,
        "AsyncClient",
        lambda **kwargs: signature(transport=httpx.MockTransport(handler), **kwargs),
    )


def test_exhausted_welcome_credit_falls_back_to_a_free_model(client, monkeypatch):
    _open_ingress(monkeypatch)
    monkeypatch.delenv("NAVIBOAT_AGENT_FREE_MODELS", raising=False)
    monkeypatch.setenv("OTARI_API_KEY", "synthetic-otari-key")
    monkeypatch.setattr(settings, "agent_provider_key", SecretStr("fallback-provider-key"))
    monkeypatch.setattr(settings, "agent_provider_url", "https://eu.api.otari.ai/api/v1")
    seen = []

    def provider(request):
        seen.append(request)
        if request.method == "GET":
            return httpx.Response(
                200,
                json={
                    "data": [
                        {
                            "id": "paid/model",
                            "pricing": {
                                "input_price_per_million": 1,
                                "output_price_per_million": 2,
                            },
                        },
                        {
                            "id": "quota/free-model",
                            "pricing": {
                                "input_price_per_million": 0,
                                "output_price_per_million": 0,
                            },
                        },
                    ]
                },
            )
        body = json.loads(request.content)
        if body["model"] == "alibaba/qwen3.8-flash":
            return httpx.Response(
                402,
                headers={"Otari-Error-Code": "insufficient_funds"},
                json={
                    "error": {
                        "code": "insufficient_funds",
                        "message": "Add funds",
                        "billing_url": "https://otari.ai/billing",
                    }
                },
            )
        return httpx.Response(
            200,
            json={
                "choices": [{"message": {"content": "Free quota ready"}, "finish_reason": "stop"}]
            },
        )

    _install_provider(monkeypatch, provider)
    refused = client.post(
        "/api/agent/llm", json=MESSAGES, headers={"Authorization": "Bearer visitor-secret"}
    )
    assert refused.status_code == 400
    assert seen == []
    assert "visitor-secret" not in refused.text

    accepted = client.post(
        "/api/agent/llm", json={**MESSAGES, "stream": False}, headers={"Origin": STATIC_ORIGIN}
    )
    assert accepted.status_code == 200
    _assert_browser_route(accepted, "free")
    assert accepted.json()["model"] == "quota/free-model"
    assert accepted.json()["choices"][0]["message"]["content"] == "Free quota ready"
    assert "billing_url" not in accepted.text
    assert "visitor-secret" not in accepted.text
    assert "synthetic-otari-key" not in accepted.text
    urls = [str(request.url) for request in seen]
    assert urls == [
        "https://eu.api.otari.ai/api/v1/chat/completions",
        "https://eu.api.otari.ai/api/v1/models",
        "https://eu.api.otari.ai/api/v1/chat/completions",
    ]
    assert all(request.headers["authorization"] == "Bearer synthetic-otari-key" for request in seen)
    assert json.loads(seen[2].content)["model"] == "quota/free-model"
    assert "billing" not in urls[1]

    seen.clear()
    again = client.post("/api/agent/llm", json={**MESSAGES, "stream": False})
    assert again.headers["x-nsdeploy-llm-route"] == "free"
    assert [json.loads(request.content)["model"] for request in seen] == ["quota/free-model"]
    assert agent_llm.welcome_credit_closed() is True


def test_free_quota_exhausted_shows_the_rules_mode(client, monkeypatch):
    _open_ingress(monkeypatch)
    monkeypatch.setenv("OTARI_API_KEY", "synthetic-otari-key")
    monkeypatch.setenv("NAVIBOAT_AGENT_FREE_MODELS", "quota/free-model")
    monkeypatch.setattr(settings, "agent_provider_url", "https://eu.api.otari.ai/api/v1")
    seen = []

    def provider(request):
        seen.append(json.loads(request.content)["model"])
        body = json.loads(request.content)
        if body["model"] == "alibaba/qwen3.8-flash":
            return httpx.Response(402, json={"error": {"code": "insufficient_funds"}})
        return httpx.Response(429, json={"error": {"code": "upstream_rate_limited"}})

    _install_provider(monkeypatch, provider)
    response = client.post("/api/agent/llm", json={**MESSAGES, "stream": False})
    assert response.status_code == 200
    assert response.headers["x-nsdeploy-llm-route"] == "rules"
    assert response.json()["model"] == "naviboat-rules"
    content = response.json()["choices"][0]["message"]["content"]
    assert "Deterministic rules mode" in content
    assert "Mode règles déterministe" in content
    assert "Offline assistant" in content
    assert "synthetic-otari-key" not in response.text
    assert seen == ["alibaba/qwen3.8-flash", "quota/free-model"]

    seen.clear()
    follow = client.post(
        "/api/agent/llm/chat/completions", json=MESSAGES, headers={"Origin": STATIC_ORIGIN}
    )
    _assert_browser_route(follow, "rules")
    assert seen == ["quota/free-model"]


def test_provider_outage_does_not_close_the_welcome_credit(client, monkeypatch):
    _open_ingress(monkeypatch)
    monkeypatch.setenv("OTARI_API_KEY", "synthetic-otari-key")
    monkeypatch.setenv("NAVIBOAT_AGENT_FREE_MODELS", "quota/free-model")
    seen = []

    def provider(request):
        seen.append(json.loads(request.content)["model"])
        return httpx.Response(503, text="upstream detail synthetic-otari-key")

    _install_provider(monkeypatch, provider)
    response = client.post("/api/agent/llm", json=MESSAGES, headers={"Origin": STATIC_ORIGIN})
    assert response.status_code == 502
    _assert_exposed_route_header(response)
    assert "x-nsdeploy-llm-route" not in response.headers
    assert response.json()["error"]["code"] == "upstream_unavailable"
    assert "synthetic-otari-key" not in response.text
    assert seen == ["alibaba/qwen3.8-flash"]
    assert agent_llm.welcome_credit_closed() is False


def test_unexpected_error_stays_outside_cors_and_announces_no_mode(client, monkeypatch):
    # FastAPI's catch-all unexpected_error handler runs outside the user middleware
    # stack, including CORSMiddleware. This test records that real 500 behaviour:
    # status 500, no X-Nsdeploy-LLM-Route value, and no CORS exposure headers.
    _open_ingress(monkeypatch)
    monkeypatch.delenv("OTARI_API_KEY", raising=False)
    monkeypatch.setattr(settings, "agent_provider_key", None)

    def boom(*_args, **_kwargs):
        raise RuntimeError("synthetic unexpected failure")

    monkeypatch.setattr(agent_llm, "rules_choice", boom)
    # The shared fixture re-raises server exceptions; observe the handler response.
    with TestClient(app, raise_server_exceptions=False) as observer:
        response = observer.post(
            "/api/agent/llm",
            json={**MESSAGES, "stream": False},
            headers={"Origin": STATIC_ORIGIN},
        )
    assert response.status_code == 500
    assert response.json() == {"detail": "Internal Server Error"}
    assert "synthetic unexpected failure" not in response.text
    assert "x-nsdeploy-llm-route" not in response.headers
    # The handler sits outside the CORS stack, so the 500 response does not
    # announce Access-Control-Allow-Origin or Access-Control-Expose-Headers.
    assert "access-control-allow-origin" not in response.headers
    assert "access-control-expose-headers" not in response.headers
    assert response.headers["cache-control"] == "no-store"
    assert response.headers["x-request-id"]
