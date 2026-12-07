"""Expedition gear from Channel3: affiliate self-purchase and in-kind gifts.

The association never spends money through Channel3. A donation is a PayPal
sandbox pledge toward one listed article. The article's buy link stays hidden
until captured sandbox funds cover its Channel3 price.
"""

from __future__ import annotations

import asyncio
import re
import time
from collections.abc import Awaitable, Callable
from typing import Any

import httpx
from app.channel3_client import (
    Channel3GuardError,
    assert_not_boat_rental,
    search_gear_products,
)
from app.channel3_funding import enrich_item_funding
from app.channel3_paypal import (
    major_string_to_minor,
    minor_to_major_display,
    normalize_project_pledge_amount,
)
from app.channel3_public import apply_buy_link_policy
from app.channel3_urls import normalize_channel3_product_url
from app.escales.config import channel3_api_key
from app.models.expedition_gear import ExpeditionGearPledge
from app.services.paypal_sandbox import (
    PaypalSandboxError,
    capture_sandbox_order,
    create_sandbox_order,
    paypal_sandbox_configured,
)
from sqlalchemy import select
from sqlalchemy.orm import Session

SearchFn = Callable[..., Awaitable[list[dict[str, Any]]]]

AFFILIATE_LABEL = "lien affilié"
_CACHE_SECONDS = 300.0

# Search phrases only. Prices and merchants come back from Channel3, or stay empty.
EXPEDITION_NEEDS: tuple[dict[str, Any], ...] = (
    {
        "query": "Helly Hansen Skagen Offshore jacket",
        "need": ("skagen", "offshore"),
        "merchant": "helly",
    },
    {
        "query": "Musto BR2 offshore sailing jacket",
        "need": ("offshore", "jacket"),
        "merchant": "musto",
    },
    {
        "query": "Dubarry Hobart sailing boot",
        "need": ("sailing", "boot"),
        "merchant": "dubarry",
    },
    {
        "query": "Helly Hansen Ocean Race dry bag",
        "need": ("dry", "bag"),
        "merchant": "helly",
    },
)

_cache: tuple[float, str, list[dict[str, Any] | None]] | None = None


def clear_gear_cache() -> None:
    global _cache
    _cache = None


def _norm(text: str) -> str:
    return re.sub(r"[^a-z0-9]+", " ", text.casefold())


def _is_boat_rental(text: str) -> bool:
    try:
        assert_not_boat_rental(text)
    except Channel3GuardError:
        return True
    return False


def _matches(spec: dict[str, Any], props: dict[str, Any]) -> bool:
    title = str(props.get("title") or "")
    merchant = str(props.get("merchant") or "")
    if _is_boat_rental(title) or _is_boat_rental(merchant):
        return False
    blob = _norm(f"{title} {merchant}")
    if str(spec["merchant"]) not in blob:
        return False
    return all(token in blob for token in spec["need"])


def _funded(db: Session, project_id: str, currency: str) -> tuple[int, int]:
    rows = list(
        db.scalars(
            select(ExpeditionGearPledge).where(
                ExpeditionGearPledge.project_id == project_id,
                ExpeditionGearPledge.currency == currency,
                ExpeditionGearPledge.status == "captured",
            )
        )
    )
    return sum(int(row.amount_minor) for row in rows), len(rows)


def _public_item(
    spec: dict[str, Any], feature: dict[str, Any] | None, db: Session
) -> dict[str, Any]:
    props = feature.get("properties") if isinstance(feature, dict) else None
    props = props if isinstance(props, dict) else {}
    minor = props.get("price_amount_minor")
    currency = str(props.get("price_currency") or "").upper() or None
    priced = isinstance(minor, int) and minor > 0 and bool(currency)
    raw_url = str(props.get("channel3_buy_url") or "") if priced else ""
    affiliate_url = normalize_channel3_product_url(raw_url) if priced else None
    project_id = str(props.get("id") or "") if priced else None
    funded_minor = 0
    donation_count = 0
    if priced and project_id and currency:
        funded_minor, donation_count = _funded(db, project_id, currency)
        enriched = enrich_item_funding(
            {
                "price_amount_minor": minor,
                "price_currency": currency,
                "catalog_default_target_amount_minor": minor,
            },
            {
                "currency": currency,
                "captured_eur": minor_to_major_display(funded_minor, currency),
                "amount_eur": minor_to_major_display(funded_minor, currency),
                "donation_count": donation_count,
            },
        )
        revealed = apply_buy_link_policy(
            {},
            fully_funded=bool(enriched.get("fully_funded")),
            buy_url=raw_url,
        )
        donation_url = revealed.get("channel3_buy_url")
        funded_pct = enriched.get("funded_pct")
        fully_funded = bool(enriched.get("fully_funded"))
        raw_target = enriched.get("target_amount_minor")
        if isinstance(raw_target, int) and not isinstance(raw_target, bool) and raw_target > 0:
            target_minor = raw_target
        elif isinstance(minor, int):
            target_minor = minor
        else:
            target_minor = 0
    else:
        donation_url = None
        funded_pct = None
        fully_funded = False
        target_minor = None
        minor = None
        currency = None
    keyed = bool(channel3_api_key())
    return {
        "id": project_id,
        "query": spec["query"],
        "title": props.get("title") if priced else None,
        "merchant": props.get("merchant") if priced else None,
        "merchant_domain": props.get("merchant_domain") if priced else None,
        "price_amount_minor": minor,
        "price_currency": currency,
        "price_source": "channel3" if priced else None,
        "affiliate": {
            "label": AFFILIATE_LABEL,
            "url": affiliate_url,
            "attribution": "active" if keyed and affiliate_url else "inactive",
        },
        "donation": {
            "target_amount_minor": target_minor,
            "funded_amount_minor": funded_minor if priced else 0,
            "funded_pct": funded_pct,
            "fully_funded": fully_funded,
            "donation_count": donation_count if priced else 0,
            "buy_url": donation_url,
            "buy_hidden": not bool(donation_url),
        },
    }


async def _live_matches(search: SearchFn, *, use_cache: bool) -> list[dict[str, Any] | None]:
    global _cache
    mode = "keyed" if channel3_api_key() else "anonymous"
    now = time.monotonic()
    if use_cache and _cache and _cache[1] == mode and now - _cache[0] < _CACHE_SECONDS:
        return _cache[2]

    async def one(spec: dict[str, Any]) -> dict[str, Any] | None:
        try:
            assert_not_boat_rental(spec["query"])
            features = await search([spec["query"]], limit_per_query=8)
        except (httpx.HTTPError, Channel3GuardError):
            return None
        for feature in features:
            if not isinstance(feature, dict):
                continue
            props = feature.get("properties")
            if not isinstance(props, dict):
                continue
            price = props.get("price_amount_minor")
            if isinstance(price, int) and price > 0 and _matches(spec, props):
                return feature
        return None

    matches = list(await asyncio.gather(*(one(spec) for spec in EXPEDITION_NEEDS)))
    if use_cache:
        _cache = (now, mode, matches)
    return matches


async def load_expedition_gear(db: Session, *, search: SearchFn | None = None) -> dict[str, Any]:
    for spec in EXPEDITION_NEEDS:
        assert_not_boat_rental(spec["query"])
    matches = await _live_matches(search or search_gear_products, use_cache=search is None)
    items = [
        _public_item(spec, feature, db)
        for spec, feature in zip(EXPEDITION_NEEDS, matches, strict=True)
    ]
    any_price = any(item["price_amount_minor"] for item in items)
    if not any_price:
        degraded_code: str | None = "channel3_no_price"
    elif not channel3_api_key():
        degraded_code = "channel3_key_missing"
    else:
        degraded_code = None
    return {
        "title": "Équipement de l'expédition",
        "degraded": degraded_code is not None,
        "degraded_code": degraded_code,
        "channel3_configured": bool(channel3_api_key()),
        "affiliate_label": AFFILIATE_LABEL,
        "association_spends_via_channel3": False,
        "paypal_sandbox": paypal_sandbox_configured(),
        "items": items,
    }


def _require_priced_item(payload: dict[str, Any], project_id: str) -> dict[str, Any]:
    items = payload.get("items")
    if isinstance(items, list):
        for item in items:
            if not isinstance(item, dict):
                continue
            priced = item.get("id") == project_id and item.get("price_amount_minor")
            if priced and item.get("price_currency"):
                return item
    raise LookupError(project_id)


async def start_sandbox_donation(
    db: Session,
    project_id: str,
    amount: str,
    *,
    search: SearchFn | None = None,
    paypal_client: httpx.AsyncClient | None = None,
) -> dict[str, Any]:
    payload = await load_expedition_gear(db, search=search)
    try:
        item = _require_priced_item(payload, project_id)
    except LookupError as exc:
        raise LookupError(project_id) from exc
    currency = str(item["price_currency"])
    try:
        normalized = normalize_project_pledge_amount(amount, currency)
    except ValueError as exc:
        raise ValueError(str(exc)) from exc
    amount_minor = major_string_to_minor(normalized, currency)
    funded_minor, _count = _funded(db, project_id, currency)
    target = int(item["donation"]["target_amount_minor"] or item["price_amount_minor"])
    if funded_minor >= target:
        raise ValueError("item_already_funded")
    if amount_minor > target - funded_minor:
        raise ValueError("amount_above_remaining")
    order = await create_sandbox_order(
        amount=normalized,
        currency=currency,
        project_id=project_id,
        client=paypal_client,
    )
    pledge = ExpeditionGearPledge(
        project_id=project_id,
        currency=currency,
        amount_minor=amount_minor,
        status="pending",
        paypal_order_id=order["order_id"],
    )
    db.add(pledge)
    db.commit()
    return {
        "sandbox": True,
        "order_id": order["order_id"],
        "approve_url": order["approve_url"],
        "amount": normalized,
        "currency": currency,
        "project_id": project_id,
    }


async def capture_sandbox_donation(
    db: Session,
    order_id: str,
    *,
    search: SearchFn | None = None,
    paypal_client: httpx.AsyncClient | None = None,
) -> dict[str, Any]:
    pledge = db.scalar(
        select(ExpeditionGearPledge).where(ExpeditionGearPledge.paypal_order_id == order_id)
    )
    if pledge is None:
        raise LookupError(order_id)
    if pledge.status != "captured":
        captured = await capture_sandbox_order(order_id, client=paypal_client)
        pledge.status = "captured"
        pledge.paypal_capture_id = captured["capture_id"]
        db.commit()
    return await load_expedition_gear(db, search=search)


__all__ = [
    "PaypalSandboxError",
    "capture_sandbox_donation",
    "clear_gear_cache",
    "load_expedition_gear",
    "start_sandbox_donation",
]
