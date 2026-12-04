"""OIDC JWKS (RS256) token verification hook for external identity providers."""

from __future__ import annotations

import time
from dataclasses import dataclass
from typing import Any

import httpx
import jwt
from jwt import PyJWKClient

from app.config import settings


@dataclass
class _JwksCache:
    client: PyJWKClient | None = None
    jwks_uri: str | None = None
    fetched_at: float = 0.0
    ttl_seconds: float = 3600.0


_cache = _JwksCache()


def _oidc_configured() -> bool:
    return bool(settings.oidc_issuer and settings.oidc_audience)


def _issuer_normalized() -> str:
    issuer = settings.oidc_issuer or ""
    return issuer.rstrip("/")


def _discovery_url() -> str:
    return f"{_issuer_normalized()}/.well-known/openid-configuration"


def _refresh_jwks_client() -> PyJWKClient | None:
    if not _oidc_configured():
        return None
    now = time.monotonic()
    if _cache.client is not None and (now - _cache.fetched_at) < _cache.ttl_seconds:
        return _cache.client
    try:
        with httpx.Client(timeout=10.0) as client:
            response = client.get(_discovery_url())
            response.raise_for_status()
            jwks_uri = response.json().get("jwks_uri")
        if not jwks_uri:
            return None
        _cache.client = PyJWKClient(jwks_uri)
        _cache.jwks_uri = jwks_uri
        _cache.fetched_at = now
        return _cache.client
    except (httpx.HTTPError, ValueError, KeyError):
        return None


def verify_oidc_jwt(token: str) -> dict[str, Any] | None:
    """Validate an RS256 access token against the configured OIDC issuer JWKS."""
    if not _oidc_configured():
        return None
    client = _refresh_jwks_client()
    if client is None:
        return None
    try:
        signing_key = client.get_signing_key_from_jwt(token)
        return jwt.decode(
            token,
            signing_key.key,
            algorithms=["RS256"],
            audience=settings.oidc_audience,
            issuer=_issuer_normalized(),
            options={"require": ["exp", "sub"]},
        )
    except jwt.PyJWTError:
        return None


def clear_jwks_cache() -> None:
    """Reset JWKS client cache (for tests)."""
    _cache.client = None
    _cache.jwks_uri = None
    _cache.fetched_at = 0.0
