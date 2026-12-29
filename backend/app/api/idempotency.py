import json
from collections.abc import Callable
from dataclasses import dataclass
from datetime import UTC, timedelta
from hashlib import sha256
from typing import Annotated, Any

from fastapi import Depends, Header, HTTPException, Request
from fastapi.encoders import jsonable_encoder
from fastapi.responses import JSONResponse
from pydantic import BaseModel
from sqlalchemy.dialects.postgresql import insert as postgres_insert
from sqlalchemy.dialects.sqlite import insert as sqlite_insert
from sqlalchemy.orm import Session

from app.models.finance import IdempotencyKey
from app.models.user import User
from app.time_utils import utc_now

BookingToken = Annotated[str | None, Header(alias="Booking-Token", max_length=128)]
IDEMPOTENCY_WINDOW = timedelta(hours=24)


def token_hash(token: str) -> str:
    return sha256(token.encode()).hexdigest()


@dataclass(frozen=True)
class RequestIdentity:
    key: str
    endpoint: str
    payload: Any
    token: str | None


async def identify_request(
    request: Request,
    key: Annotated[
        str, Header(alias="Idempotency-Key", min_length=1, max_length=128, pattern=r"^[!-~]+$")
    ],
    booking_token: BookingToken = None,
) -> RequestIdentity:
    raw = await request.body()
    try:
        payload = json.loads(raw) if raw else None
    except (ValueError, RecursionError) as exc:
        raise HTTPException(422, "Provide a valid JSON payload.") from exc
    return RequestIdentity(key, request.url.path, payload, booking_token)


IdempotentRequest = Annotated[RequestIdentity, Depends(identify_request)]


def idempotent(
    db: Session,
    request: RequestIdentity,
    user: User | None,
    action: Callable[[], BaseModel],
    *,
    status_code: int = 200,
) -> JSONResponse:
    identity = [
        request.endpoint,
        request.payload,
        user.id if user else None,
        token_hash(request.token) if request.token else None,
    ]
    try:
        canonical = json.dumps(identity, sort_keys=True, separators=(",", ":"), allow_nan=False)
    except (ValueError, RecursionError) as exc:
        raise HTTPException(422, "Provide a valid JSON payload.") from exc
    digest = token_hash(canonical)
    now = utc_now()
    expires_at = now + IDEMPOTENCY_WINDOW
    insert = postgres_insert if db.get_bind().dialect.name == "postgresql" else sqlite_insert
    claimed = db.execute(
        insert(IdempotencyKey)
        .values(
            key=request.key,
            endpoint=request.endpoint,
            request_hash=digest,
            status_code=0,
            response_json={},
            expires_at=expires_at,
        )
        .on_conflict_do_nothing(index_elements=["key"])
        .returning(IdempotencyKey.key)
    ).scalar_one_or_none()
    row = db.get(IdempotencyKey, request.key, with_for_update=True, populate_existing=True)
    if row is None:
        raise RuntimeError("Idempotency claim could not be read.")
    expires = row.expires_at
    if expires.tzinfo is None:
        expires = expires.replace(tzinfo=UTC)
    if claimed is None and expires > now:
        if row.request_hash != digest:
            raise HTTPException(409, "Idempotency-Key was already used for a different request.")
        return JSONResponse(row.response_json, status_code=row.status_code)

    try:
        with db.begin_nested():
            response = action().model_dump(mode="json")
    except HTTPException as exc:
        response = {"detail": jsonable_encoder(exc.detail)}
        status_code = exc.status_code

    row.endpoint = request.endpoint
    row.request_hash = digest
    row.expires_at = expires_at
    row.status_code = status_code
    row.response_json = response
    db.commit()
    return JSONResponse(response, status_code=status_code)
