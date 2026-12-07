from threading import Lock
from time import monotonic

from starlette.responses import JSONResponse
from starlette.types import ASGIApp, Receive, Scope, Send

from app.client_ip import client_address
from app.config import settings
from app.publisher_quota import quota_response

PUBLIC_READ_PREFIXES = (
    "/api/offers",
    "/api/ports",
    "/api/geo",
    "/api/voyages",
    "/api/pricing",
    "/api/expedition",
)
AGENT_PATHS = {"/api/agent/llm", "/api/agent/llm/chat/completions"}


class MinuteLimit:
    """Bound ingress before parsing bodies or opening a database session."""

    def __init__(self) -> None:
        self._lock = Lock()
        self._minute = -1
        self._total = 0
        self._clients: dict[str, int] = {}

    def claim(self, address: str, per_client: int, total: int) -> tuple[str, int] | None:
        with self._lock:
            minute, elapsed = divmod(int(monotonic()), 60)
            if minute != self._minute:
                self._minute = minute
                self._total = 0
                self._clients.clear()
            count = self._clients.get(address, 0)
            if count >= per_client:
                return "ip_minute", 60 - elapsed
            if self._total >= total:
                return "service_minute", 60 - elapsed
            self._clients[address] = count + 1
            self._total += 1
        return None


class RateLimitMiddleware:
    def __init__(self, app: ASGIApp) -> None:
        self.app = app
        self.public = MinuteLimit()
        self.tiles = MinuteLimit()
        self.agent = MinuteLimit()

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] == "http":
            path = scope["path"].rstrip("/")
            method = scope["method"]
            address = client_address(scope)
            limit = None
            if method == "POST" and path in AGENT_PATHS:
                limit = self.agent.claim(
                    address,
                    settings.agent_ingress_ip_minute_requests,
                    settings.agent_ingress_minute_requests,
                )
            elif method in {"GET", "HEAD"} and path.startswith("/api/geo/tiles/"):
                limit = self.tiles.claim(
                    address,
                    settings.map_tile_ip_minute_requests,
                    settings.map_tile_minute_requests,
                )
            elif method in {"GET", "HEAD"} and any(
                path == prefix or path.startswith(f"{prefix}/") for prefix in PUBLIC_READ_PREFIXES
            ):
                limit = self.public.claim(
                    address,
                    settings.public_read_ip_minute_requests,
                    settings.public_read_minute_requests,
                )
            if limit:
                bucket, retry = limit
                if path in AGENT_PATHS:
                    await quota_response(retry)(scope, receive, send)
                    return
                response = JSONResponse(
                    {
                        "error": {
                            "code": "quota_exceeded" if method == "POST" else "rate_limited",
                            "message": "Too many requests. Retry after the rate limit resets.",
                            "scope": bucket,
                            "retry_after_seconds": retry,
                        }
                    },
                    status_code=429,
                    headers={"Retry-After": str(retry), "Cache-Control": "no-store"},
                )
                await response(scope, receive, send)
                return
        await self.app(scope, receive, send)
