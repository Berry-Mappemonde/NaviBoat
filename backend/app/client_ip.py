import os

from starlette.datastructures import Headers
from starlette.types import Scope


def client_address(scope: Scope) -> str:
    """Visitor address for quotas.

    Render's proxy is trusted only when ``FORWARDED_ALLOW_IPS`` says so. The nearest
    proxy appends the address it observed, so a client-supplied prefix is ignored.
    An untrusted peer keeps its own address and cannot choose a quota bucket.
    """
    client = scope.get("client")
    peer = client[0] if client else "unknown"
    trusted = {
        item.strip()
        for item in os.environ.get("FORWARDED_ALLOW_IPS", "").split(",")
        if item.strip()
    }
    if "*" not in trusted and peer not in trusted:
        return peer
    hops = [
        hop.strip()
        for hop in Headers(scope=scope).get("x-forwarded-for", "").split(",")
        if hop.strip()
    ]
    return hops[-1] if hops else peer
