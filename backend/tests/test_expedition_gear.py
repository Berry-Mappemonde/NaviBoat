"""Channel3 expedition gear: real prices only, affiliate links, hidden gifts."""

from __future__ import annotations

import json
from pathlib import Path

import httpx
import pytest
from app.channel3_client import (
    Channel3GuardError,
    assert_not_boat_rental,
    product_to_gear_feature,
    search_gear_products,
)
from app.channel3_public import apply_buy_link_policy
from app.models.expedition_gear import ExpeditionGearPledge
from app.services.expedition_gear import (
    EXPEDITION_NEEDS,
    clear_gear_cache,
    load_expedition_gear,
)
from app.services.paypal_sandbox import (
    PaypalSandboxError,
    _approve_url,
    assert_sandbox_url,
    create_sandbox_order,
)
from sqlalchemy import select

JACKET = {
    "id": "PTXP8UG",
    "title": "Skagen Offshore jacket",
    "price_range": {"min": {"amount": 43000, "currency": "EUR"}},
    "variants": [
        {
            "title": "Skagen Offshore jacket",
            "price": {"amount": 43000, "currency": "EUR"},
            "url": "https://buy.trychannel3.com/expedition-jacket",
            "seller": {"name": "Helly Hansen", "domain": "hellyhansen.com"},
        }
    ],
}
SECRET = "ch3_test_secret_value"


def _feature(query: str = "Helly Hansen Skagen Offshore jacket") -> dict:
    feature = product_to_gear_feature(JACKET, query=query)
    assert feature is not None
    return feature


async def _search(queries: list[str], **_kwargs: object) -> list[dict]:
    query = queries[0]
    if "Skagen" not in query:
        return []
    return [_feature(query)]


@pytest.fixture(autouse=True)
def _clear_cache(monkeypatch: pytest.MonkeyPatch):
    monkeypatch.delenv("CHANNEL3_API_KEY", raising=False)
    clear_gear_cache()
    yield
    clear_gear_cache()


def test_channel3_modules_import():
    import app.channel3_catalog  # noqa: F401
    import app.channel3_client  # noqa: F401
    import app.channel3_funding  # noqa: F401
    import app.channel3_money  # noqa: F401
    import app.channel3_paypal  # noqa: F401
    import app.channel3_public  # noqa: F401
    import app.channel3_urls  # noqa: F401
    import app.channel3_wishlist_store  # noqa: F401
    import app.channel3_wishlists  # noqa: F401


def test_jacket_price_and_merchant_come_from_the_product_payload():
    props = _feature()["properties"]
    assert props["merchant"] == "Helly Hansen"
    assert props["merchant_domain"] == "hellyhansen.com"
    assert props["price_amount_minor"] == 43000
    assert props["price_currency"] == "EUR"
    assert props["channel3_price"] == "430.00"


def test_buy_link_stays_hidden_until_the_item_is_fully_funded():
    hidden = apply_buy_link_policy(
        {}, fully_funded=False, buy_url="https://merchant.example/jacket"
    )
    shown = apply_buy_link_policy({}, fully_funded=True, buy_url="https://merchant.example/jacket")
    assert "channel3_buy_url" not in hidden
    assert shown["channel3_buy_url"] == "https://merchant.example/jacket"
    assert "commission" in shown["channel3_buy_disclosure"].casefold()


@pytest.mark.parametrize(
    "query",
    ["bareboat charter", "boat rental in Lorient", "location de bateau", "louer un bateau"],
)
def test_boat_rental_is_refused(query: str):
    with pytest.raises(Channel3GuardError):
        assert_not_boat_rental(query)


def test_expedition_list_is_gear_not_boat_rental():
    assert EXPEDITION_NEEDS
    for spec in EXPEDITION_NEEDS:
        assert_not_boat_rental(spec["query"])


def test_marketplace_routes_do_not_call_channel3():
    root = Path(__file__).resolve().parents[1] / "app"
    allowed = {
        "channel3_catalog.py",
        "channel3_client.py",
        "channel3_funding.py",
        "channel3_money.py",
        "channel3_paypal.py",
        "channel3_public.py",
        "channel3_urls.py",
        "channel3_wishlist_store.py",
        "channel3_wishlists.py",
        "expedition_gear.py",
        "config.py",
    }
    for path in root.rglob("*.py"):
        if path.name in allowed or "escales" in path.parts:
            continue
        text = path.read_text(encoding="utf-8")
        assert "search_gear_products" not in text
        assert "channel3_client" not in text


def test_frontend_source_has_no_channel3_or_paypal_secret():
    root = Path(__file__).resolve().parents[2] / "frontend" / "src"
    for path in root.rglob("*"):
        if path.suffix not in {".ts", ".tsx", ".js", ".css", ".json"}:
            continue
        text = path.read_text(encoding="utf-8")
        assert "CHANNEL3_API_KEY" not in text
        assert "PAYPAL_CLIENT_SECRET" not in text
        assert SECRET not in text


async def test_checkout_endpoint_and_boat_query_never_reach_channel3(
    monkeypatch: pytest.MonkeyPatch,
):
    def handler(_request: httpx.Request) -> httpx.Response:
        raise AssertionError("Channel3 was called")

    transport = httpx.MockTransport(handler)
    async with httpx.AsyncClient(transport=transport) as client:
        with pytest.raises(Channel3GuardError):
            await search_gear_products(["bareboat charter"], client=client)
    monkeypatch.setattr(
        "app.channel3_client.channel3_mcp_url",
        lambda: "https://ucp.trychannel3.com/checkout/orders",
    )
    with pytest.raises(Channel3GuardError):
        await search_gear_products(["offshore jacket"])


async def test_search_sends_the_key_only_as_a_header(monkeypatch: pytest.MonkeyPatch):
    monkeypatch.setenv("CHANNEL3_API_KEY", SECRET)
    seen: dict[str, object] = {}

    def handler(request: httpx.Request) -> httpx.Response:
        seen["header"] = request.headers.get("x-api-key")
        seen["tool"] = json.loads(request.content)["params"]["name"]
        catalog = json.loads(request.content)["params"]["arguments"]["catalog"]
        seen["placements"] = catalog.get("placements")
        assert request.url.host == "ucp.trychannel3.com"
        assert "checkout" not in request.url.path
        text = json.dumps({"products": [JACKET]})
        return httpx.Response(200, json={"result": {"content": [{"text": text}]}})

    transport = httpx.MockTransport(handler)
    async with httpx.AsyncClient(transport=transport) as client:
        features = await search_gear_products(
            ["Helly Hansen Skagen Offshore jacket"], client=client
        )
    assert seen["header"] == SECRET
    assert seen["tool"] == "search_catalog"
    assert seen["placements"] == ["affiliate"]
    assert SECRET not in json.dumps(features)
    assert features[0]["properties"]["merchant"] == "Helly Hansen"


async def test_anonymous_search_omits_the_key_header():
    def handler(request: httpx.Request) -> httpx.Response:
        assert "x-api-key" not in request.headers
        catalog = json.loads(request.content)["params"]["arguments"]["catalog"]
        assert "placements" not in catalog
        text = json.dumps({"products": []})
        return httpx.Response(200, json={"result": {"content": [{"text": text}]}})

    transport = httpx.MockTransport(handler)
    async with httpx.AsyncClient(transport=transport) as client:
        assert await search_gear_products(["offshore jacket"], client=client) == []


async def test_catalogue_without_a_price_does_not_invent_one(db_session):
    payload = await load_expedition_gear(db_session, search=_search)
    priced = [item for item in payload["items"] if item["price_amount_minor"] is not None]
    assert payload["degraded"] is True
    assert payload["degraded_code"] == "channel3_key_missing"
    assert payload["association_spends_via_channel3"] is False
    assert payload["affiliate_label"] == "lien affilié"
    assert len(priced) == 1
    jacket = priced[0]
    assert jacket["merchant"] == "Helly Hansen"
    assert jacket["price_amount_minor"] == 43000
    assert jacket["price_source"] == "channel3"
    assert jacket["affiliate"]["url"] == "https://buy.trychannel3.com/expedition-jacket"
    assert jacket["affiliate"]["attribution"] == "inactive"
    assert jacket["donation"]["buy_url"] is None
    assert jacket["donation"]["fully_funded"] is False
    for item in payload["items"]:
        if item is jacket:
            continue
        assert item["price_amount_minor"] is None
        assert item["merchant"] is None
        assert item["affiliate"]["url"] is None
        assert item["title"] is None
        assert "430" not in json.dumps(item)


async def test_donation_link_appears_only_at_one_hundred_percent(db_session):
    first = await load_expedition_gear(db_session, search=_search)
    jacket = next(item for item in first["items"] if item["price_amount_minor"])
    db_session.add(
        ExpeditionGearPledge(
            project_id=jacket["id"],
            currency="EUR",
            amount_minor=1000,
            status="captured",
            paypal_order_id="PARTIALORDER1234",
        )
    )
    db_session.commit()
    partial = await load_expedition_gear(db_session, search=_search)
    still = next(item for item in partial["items"] if item["id"] == jacket["id"])
    assert still["donation"]["buy_url"] is None
    assert still["donation"]["funded_amount_minor"] == 1000
    assert still["affiliate"]["url"]

    row = db_session.scalar(
        select(ExpeditionGearPledge).where(
            ExpeditionGearPledge.paypal_order_id == "PARTIALORDER1234"
        )
    )
    assert row is not None
    row.amount_minor = 43000
    db_session.commit()
    funded = await load_expedition_gear(db_session, search=_search)
    opened = next(item for item in funded["items"] if item["id"] == jacket["id"])
    assert opened["donation"]["fully_funded"] is True
    assert opened["donation"]["funded_pct"] == 100
    assert opened["donation"]["buy_url"] == jacket["affiliate"]["url"]


def test_http_gear_keeps_the_donation_link_hidden(client, monkeypatch: pytest.MonkeyPatch):
    monkeypatch.setattr("app.services.expedition_gear.search_gear_products", _search)
    response = client.get("/api/expedition/gear")
    assert response.status_code == 200
    assert response.headers["cache-control"] == "no-store"
    body = response.json()
    assert SECRET not in response.text
    jacket = next(item for item in body["items"] if item["merchant"] == "Helly Hansen")
    assert jacket["donation"]["buy_hidden"] is True
    assert jacket["affiliate"]["label"] == "lien affilié"


def test_sandbox_donation_records_an_approve_link(client, monkeypatch: pytest.MonkeyPatch):
    monkeypatch.setattr("app.services.expedition_gear.search_gear_products", _search)

    async def fake_order(**_kwargs: object) -> dict[str, str]:
        return {
            "order_id": "SANDBOXORDER1234",
            "approve_url": "https://www.sandbox.paypal.com/checkoutnow?token=SANDBOXORDER1234",
            "status": "CREATED",
        }

    monkeypatch.setattr("app.services.expedition_gear.create_sandbox_order", fake_order)
    listed = client.get("/api/expedition/gear").json()
    jacket = next(item for item in listed["items"] if item["price_amount_minor"])
    created = client.post(
        f"/api/expedition/gear/{jacket['id']}/donations",
        json={"amount": "10.00"},
    )
    assert created.status_code == 200
    assert created.json()["sandbox"] is True
    assert created.json()["approve_url"].startswith("https://www.sandbox.paypal.com/")
    assert "api-m.paypal.com" not in created.text


def test_live_paypal_env_is_refused(client, monkeypatch: pytest.MonkeyPatch):
    monkeypatch.setattr("app.services.expedition_gear.search_gear_products", _search)
    monkeypatch.setenv("PAYPAL_ENV", "live")
    listed = client.get("/api/expedition/gear").json()
    jacket = next(item for item in listed["items"] if item["price_amount_minor"])
    refused = client.post(
        f"/api/expedition/gear/{jacket['id']}/donations",
        json={"amount": "10.00"},
    )
    assert refused.status_code == 503
    assert refused.json()["detail"] == "paypal_sandbox_unavailable"
    assert "PAYPAL_CLIENT" not in refused.text


def test_oversize_donation_is_rejected(client, monkeypatch: pytest.MonkeyPatch):
    monkeypatch.setattr("app.services.expedition_gear.search_gear_products", _search)
    listed = client.get("/api/expedition/gear").json()
    jacket = next(item for item in listed["items"] if item["price_amount_minor"])
    response = client.post(
        f"/api/expedition/gear/{jacket['id']}/donations",
        json={"amount": "9999.00"},
    )
    assert response.status_code == 422
    assert response.json()["detail"] == "amount_above_remaining"


async def test_paypal_client_stays_on_the_sandbox(monkeypatch: pytest.MonkeyPatch):
    monkeypatch.setenv("PAYPAL_ENV", "sandbox")
    monkeypatch.setenv("PAYPAL_CLIENT_ID", "sandbox-client")
    monkeypatch.setenv("PAYPAL_CLIENT_SECRET", "sandbox-secret")
    hosts: list[str] = []

    def handler(request: httpx.Request) -> httpx.Response:
        hosts.append(request.url.host)
        if request.url.path.endswith("/oauth2/token"):
            return httpx.Response(
                200, json={"access_token": "sandbox-token", "token_type": "Bearer"}
            )
        if request.url.path == "/v2/checkout/orders":
            return httpx.Response(
                201,
                json={
                    "id": "ORDER123456789",
                    "status": "CREATED",
                    "links": [
                        {
                            "rel": "approve",
                            "href": "https://www.sandbox.paypal.com/checkoutnow?token=ORDER123456789",
                        }
                    ],
                },
            )
        return httpx.Response(404)

    transport = httpx.MockTransport(handler)
    async with httpx.AsyncClient(transport=transport) as http:
        order = await create_sandbox_order(
            amount="10.00",
            currency="EUR",
            project_id="gear-c3-example",
            client=http,
        )
    assert hosts == ["api-m.sandbox.paypal.com", "api-m.sandbox.paypal.com"]
    assert order["order_id"] == "ORDER123456789"
    with pytest.raises(PaypalSandboxError):
        assert_sandbox_url("https://api-m.paypal.com/v2/checkout/orders")
    with pytest.raises(PaypalSandboxError):
        _approve_url({"links": [{"rel": "approve", "href": "https://www.paypal.com/checkoutnow"}]})


async def test_live_paypal_env_does_not_call_paypal(monkeypatch: pytest.MonkeyPatch):
    monkeypatch.setenv("PAYPAL_ENV", "live")
    monkeypatch.setenv("PAYPAL_CLIENT_ID", "live-client")
    monkeypatch.setenv("PAYPAL_CLIENT_SECRET", "live-secret")

    def handler(_request: httpx.Request) -> httpx.Response:
        raise AssertionError("live PayPal was called")

    transport = httpx.MockTransport(handler)
    async with httpx.AsyncClient(transport=transport) as http:
        with pytest.raises(PaypalSandboxError) as caught:
            await create_sandbox_order(
                amount="10.00",
                currency="EUR",
                project_id="gear-c3-example",
                client=http,
            )
    assert caught.value.code == "paypal_not_sandbox"
