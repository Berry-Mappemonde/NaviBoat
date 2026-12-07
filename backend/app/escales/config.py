"""Channel3 switches. The API key is read here and never returned to clients."""

from __future__ import annotations

import os

_TRUTHY = {"1", "true", "yes", "on"}
_FALSY = {"0", "false", "no", "off"}
_DEFAULT_MCP_URL = "https://ucp.trychannel3.com/mcp"


def channel3_enabled() -> bool:
    """Live catalog search stays on unless it is explicitly switched off.

    An empty ``ESCALES_CHANNEL3_ENABLED`` still searches. Anonymous Channel3
    answers without a key; ``CHANNEL3_API_KEY`` only unlocks attributed links.
    """
    raw = os.environ.get("ESCALES_CHANNEL3_ENABLED", "").strip().lower()
    return raw not in _FALSY


def wishlists_enabled() -> bool:
    return os.environ.get("ESCALES_WISHLISTS_ENABLED", "").strip().lower() in _TRUTHY


def channel3_api_key() -> str:
    return (os.environ.get("CHANNEL3_API_KEY") or "").strip()


def channel3_mcp_url() -> str:
    raw = (os.environ.get("CHANNEL3_MCP_URL") or _DEFAULT_MCP_URL).strip()
    return raw or _DEFAULT_MCP_URL
