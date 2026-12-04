from starlette.datastructures import MutableHeaders
from starlette.requests import Request
from starlette.responses import JSONResponse, Response
from starlette.types import ASGIApp, Message, Receive, Scope, Send

from app.observability import request_log, request_timer

HEALTH_PATH = "/api/health"
HEALTH_CORS = {
    "Access-Control-Allow-Origin": "*",
    "Access-Control-Allow-Methods": "GET, HEAD, OPTIONS",
    "Access-Control-Allow-Headers": "*",
}
DENY_CSP = "default-src 'none'; base-uri 'none'; frame-ancestors 'none'; form-action 'none'"
BRIDGE_CSP = (
    "default-src 'none'; script-src 'self'; connect-src 'self'; "
    "base-uri 'none'; form-action 'none'; frame-ancestors http: https:"
)
WORKER_CSP = "default-src 'none'; script-src blob:; connect-src 'none'; worker-src 'none'"
DOCS_CSP = (
    "default-src 'none'; base-uri 'none'; frame-ancestors 'none'; "
    "script-src 'self' https://cdn.jsdelivr.net 'unsafe-inline'; "
    "style-src https://cdn.jsdelivr.net 'unsafe-inline'; "
    "img-src 'self' data: https://fastapi.tiangolo.com; font-src data: https://fonts.gstatic.com; "
    "connect-src 'self'; form-action 'self'"
)


def security_headers(path: str, request_id: str) -> dict[str, str]:
    csp = DENY_CSP
    if path == "/bridge/action-bridge.html":
        csp = BRIDGE_CSP
    elif path == "/runtime/sandbox-worker.js":
        csp = WORKER_CSP
    elif path in {"/docs", "/docs/oauth2-redirect", "/redoc"}:
        csp = DOCS_CSP
    return {
        "X-Request-ID": request_id,
        "X-Content-Type-Options": "nosniff",
        "Referrer-Policy": "strict-origin-when-cross-origin",
        "Permissions-Policy": "camera=(), microphone=(), geolocation=(), payment=(), usb=()",
        "Content-Security-Policy": csp,
    }


async def unexpected_error(request: Request, error: Exception) -> Response:
    # FastAPI sends its catch-all response outside the user middleware stack.
    headers = security_headers(request.url.path, request.state.request_id)
    return JSONResponse(
        {"detail": "Internal Server Error"}, 500, {"Cache-Control": "no-store", **headers}
    )


class RequestMiddleware:
    def __init__(self, app: ASGIApp) -> None:
        self.app = app

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] != "http":
            await self.app(scope, receive, send)
            return

        request_id, started = request_timer()
        scope.setdefault("state", {})["request_id"] = request_id
        path = scope["path"]
        status = 500
        health = path.rstrip("/") == HEALTH_PATH

        async def send_with_headers(message: Message) -> None:
            nonlocal status
            if message["type"] == "http.response.start":
                status = message["status"]
                headers = MutableHeaders(scope=message)
                headers.update(security_headers(path, request_id))
                if health:
                    headers.update(HEALTH_CORS)
                    if "access-control-allow-credentials" in headers:
                        del headers["access-control-allow-credentials"]
            await send(message)

        try:
            if health and scope["method"] == "OPTIONS":
                await Response(status_code=204)(scope, receive, send_with_headers)
            else:
                await self.app(scope, receive, send_with_headers)
        finally:
            request_log(scope, request_id, status, started)
