from collections.abc import Awaitable, Callable
from pathlib import Path

from fastapi import Request
from fastapi.responses import Response
from fastapi.staticfiles import StaticFiles
from starlette.exceptions import HTTPException

PUBLIC_FILES = {
    "/agent-manifest.json",
    "/links.json",
    "/naviboat.hocon",
    "/naviboat.network.json",
    "/site-actions.js",
    "/agent-runtime.js",
    "/agent-mcp.json",
    "/.well-known/nsdeploy.json",
    "/.well-known/nsdeploy-agent.json",
}
PUBLIC_PREFIXES = ("/runtime/", "/bridge/")
public = StaticFiles(
    directory=Path(__file__).resolve().parents[2] / "frontend" / "public", check_dir=False
)


async def serve_agent_artifacts(
    request: Request, call_next: Callable[[Request], Awaitable[Response]]
) -> Response:
    path = request.url.path
    if path not in PUBLIC_FILES and not path.startswith(PUBLIC_PREFIXES):
        return await call_next(request)
    if request.method == "OPTIONS":
        response = Response(status_code=204)
    elif request.method in {"GET", "HEAD"}:
        try:
            if not public.directory or not Path(public.directory).is_dir():
                raise HTTPException(404)
            response = await public.get_response(path.lstrip("/"), request.scope)
        except HTTPException as error:
            response = Response(status_code=error.status_code)
    else:
        response = Response(status_code=405)
    response.headers["Access-Control-Allow-Origin"] = "*"
    response.headers["Access-Control-Allow-Methods"] = "GET, HEAD, OPTIONS"
    response.headers["Access-Control-Allow-Headers"] = "*"
    return response
