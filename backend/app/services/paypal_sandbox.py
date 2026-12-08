"""PayPal Orders for expedition gear donations. Sandbox only, never live."""

from __future__ import annotations

import os
from typing import Any
from urllib.parse import urlparse

import httpx

SANDBOX_HOST = "api-m.sandbox.paypal.com"
SANDBOX_BASE = f"https://{SANDBOX_HOST}"
_APPROVE_HOSTS = {"www.sandbox.paypal.com", "sandbox.paypal.com"}


class PaypalSandboxError(RuntimeError):
    """A sandbox call was refused or PayPal did not accept it. No live fallback."""

    def __init__(self, code: str) -> None:
        self.code = code
        super().__init__(code)


def paypal_sandbox_configured() -> bool:
    env = (os.environ.get("PAYPAL_ENV") or "sandbox").strip().lower()
    if env != "sandbox":
        return False
    return bool(os.environ.get("PAYPAL_CLIENT_ID", "").strip()) and bool(
        os.environ.get("PAYPAL_CLIENT_SECRET", "").strip()
    )


def assert_sandbox_url(url: str) -> None:
    parsed = urlparse(url)
    if parsed.scheme != "https" or parsed.hostname != SANDBOX_HOST:
        raise PaypalSandboxError("paypal_not_sandbox")


def _credentials() -> tuple[str, str]:
    env = (os.environ.get("PAYPAL_ENV") or "sandbox").strip().lower()
    if env != "sandbox":
        raise PaypalSandboxError("paypal_not_sandbox")
    client_id = os.environ.get("PAYPAL_CLIENT_ID", "").strip()
    secret = os.environ.get("PAYPAL_CLIENT_SECRET", "").strip()
    if not client_id or not secret:
        raise PaypalSandboxError("paypal_unconfigured")
    return client_id, secret


def _return_urls() -> tuple[str, str]:
    origin = (
        (os.environ.get("NAVIBOAT_PUBLIC_ORIGIN") or "http://127.0.0.1:5173").strip().rstrip("/")
    )
    return (
        f"{origin}/?view=equipment&gear=return",
        f"{origin}/?view=equipment&gear=cancel",
    )


def _approve_url(order: dict[str, Any]) -> str:
    links = order.get("links")
    if not isinstance(links, list):
        raise PaypalSandboxError("paypal_approve_missing")
    for link in links:
        if not isinstance(link, dict) or link.get("rel") != "approve":
            continue
        href = str(link.get("href") or "")
        parsed = urlparse(href)
        if parsed.scheme == "https" and parsed.hostname in _APPROVE_HOSTS:
            return href
    raise PaypalSandboxError("paypal_approve_missing")


async def _access_token(client: httpx.AsyncClient) -> str:
    client_id, secret = _credentials()
    url = f"{SANDBOX_BASE}/v1/oauth2/token"
    assert_sandbox_url(url)
    response = await client.post(
        url,
        data={"grant_type": "client_credentials"},
        auth=(client_id, secret),
        headers={"Accept": "application/json"},
    )
    if response.status_code != 200:
        raise PaypalSandboxError("paypal_auth_failed")
    token = (
        response.json().get("access_token")
        if response.headers.get("content-type", "").startswith("application/json")
        else None
    )
    if not isinstance(token, str) or not token:
        raise PaypalSandboxError("paypal_auth_failed")
    return token


async def create_sandbox_order(
    *,
    amount: str,
    currency: str,
    project_id: str,
    client: httpx.AsyncClient | None = None,
) -> dict[str, str]:
    """Open a sandbox order. The association does not buy the gear with it."""
    owns = client is None
    if owns:
        client = httpx.AsyncClient(timeout=20.0)
    assert client is not None
    try:
        token = await _access_token(client)
        url = f"{SANDBOX_BASE}/v2/checkout/orders"
        assert_sandbox_url(url)
        return_url, cancel_url = _return_urls()
        response = await client.post(
            url,
            headers={
                "Authorization": f"Bearer {token}",
                "Content-Type": "application/json",
                "Prefer": "return=representation",
            },
            json={
                "intent": "CAPTURE",
                "purchase_units": [
                    {
                        "custom_id": project_id[:127],
                        "description": "BI Escales in-kind gear donation (sandbox)",
                        "amount": {"currency_code": currency, "value": amount},
                    }
                ],
                "application_context": {
                    "return_url": return_url,
                    "cancel_url": cancel_url,
                    "shipping_preference": "NO_SHIPPING",
                    "user_action": "PAY_NOW",
                },
            },
        )
        if response.status_code not in {200, 201}:
            raise PaypalSandboxError("paypal_order_failed")
        body = response.json()
        order_id = str(body.get("id") or "")
        if not order_id:
            raise PaypalSandboxError("paypal_order_failed")
        return {
            "order_id": order_id,
            "approve_url": _approve_url(body),
            "status": str(body.get("status") or "CREATED"),
        }
    finally:
        if owns:
            await client.aclose()


def _capture_id(body: dict[str, Any]) -> str | None:
    units = body.get("purchase_units")
    if not isinstance(units, list):
        return None
    for unit in units:
        if not isinstance(unit, dict):
            continue
        payments = unit.get("payments")
        if not isinstance(payments, dict):
            continue
        captures = payments.get("captures")
        if not isinstance(captures, list):
            continue
        for capture in captures:
            if isinstance(capture, dict) and capture.get("id"):
                return str(capture["id"])
    return None


async def capture_sandbox_order(
    order_id: str,
    *,
    client: httpx.AsyncClient | None = None,
) -> dict[str, str]:
    owns = client is None
    if owns:
        client = httpx.AsyncClient(timeout=20.0)
    assert client is not None
    try:
        token = await _access_token(client)
        url = f"{SANDBOX_BASE}/v2/checkout/orders/{order_id}/capture"
        assert_sandbox_url(url)
        response = await client.post(
            url,
            headers={
                "Authorization": f"Bearer {token}",
                "Content-Type": "application/json",
                "Prefer": "return=representation",
            },
        )
        if response.status_code not in {200, 201}:
            raise PaypalSandboxError("paypal_capture_failed")
        body = response.json()
        if str(body.get("status") or "") != "COMPLETED":
            raise PaypalSandboxError("paypal_capture_failed")
        capture_id = _capture_id(body)
        if not capture_id:
            raise PaypalSandboxError("paypal_capture_failed")
        return {"order_id": order_id, "capture_id": capture_id, "status": "COMPLETED"}
    finally:
        if owns:
            await client.aclose()
