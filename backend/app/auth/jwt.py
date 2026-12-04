from datetime import UTC, datetime, timedelta
from typing import Any
from uuid import uuid4

import jwt
from jwt import InvalidTokenError

from app.auth.oidc import verify_oidc_jwt
from app.config import settings


def create_access_token(
    *,
    subject: str,
    role: str,
    email: str,
    expires_minutes: int | None = None,
) -> str:
    now = datetime.now(UTC)
    default_ttl = settings.jwt_access_token_expire_minutes
    ttl = expires_minutes if expires_minutes is not None else default_ttl
    payload = {
        "sub": subject,
        "email": email,
        "role": role,
        "iat": now,
        "exp": now + timedelta(minutes=ttl),
        "jti": str(uuid4()),
        "iss": "naviboat-local",
    }
    return jwt.encode(
        payload, settings.jwt_secret.get_secret_value(), algorithm=settings.jwt_algorithm
    )


def decode_access_token(token: str) -> dict[str, Any]:
    """Verify local HS256 tokens; fall back to OIDC RS256 when configured."""
    try:
        header = jwt.get_unverified_header(token)
    except InvalidTokenError as exc:
        raise InvalidTokenError("Invalid token header") from exc

    algorithm = header.get("alg")
    if algorithm == settings.jwt_algorithm:
        try:
            return jwt.decode(
                token,
                settings.jwt_secret.get_secret_value(),
                algorithms=[settings.jwt_algorithm],
                options={"require": ["exp", "sub"]},
            )
        except InvalidTokenError:
            pass

    if algorithm == "RS256" and settings.oidc_issuer:
        claims = verify_oidc_jwt(token)
        if claims is not None:
            return claims

    raise InvalidTokenError("Token signature or claims invalid")
