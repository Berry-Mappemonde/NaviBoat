"""Signed transfer metadata backed by private PostgreSQL blobs."""

import hashlib
import hmac
from datetime import timedelta
from typing import Literal
from urllib.parse import urlencode

from app.config import settings
from app.models.compliance import Document
from app.schemas.compliance import SignedTransfer
from app.time_utils import utc_now
from fastapi import HTTPException

MAX_DOCUMENT_BYTES = 5 * 1024 * 1024
TRANSFER_TTL = timedelta(minutes=5)
TransferMethod = Literal["GET", "PUT"]


def _signature(document: Document, actor_id: str, method: TransferMethod, expires: int) -> str:
    message = (
        f"document-transfer:v1:{document.storage_key}:{document.sha256}:"
        f"{actor_id}:{method}:{expires}"
    )
    return hmac.new(
        settings.jwt_secret.get_secret_value().encode(), message.encode(), hashlib.sha256
    ).hexdigest()


def sign_transfer(document: Document, actor_id: str, method: TransferMethod) -> SignedTransfer:
    expires_at = (utc_now() + TRANSFER_TTL).replace(microsecond=0)
    expires = int(expires_at.timestamp())
    query = urlencode(
        {"expires": expires, "signature": _signature(document, actor_id, method, expires)}
    )
    return SignedTransfer(
        url=f"/api/documents/{document.id}/content?{query}",
        method=method,
        expires_at=expires_at,
    )


def verify_transfer(
    document: Document, actor_id: str, method: TransferMethod, expires: int, signature: str
) -> None:
    if expires <= int(utc_now().timestamp()) or not hmac.compare_digest(
        _signature(document, actor_id, method, expires), signature
    ):
        raise HTTPException(status_code=403, detail="Transfer link is invalid or expired")
