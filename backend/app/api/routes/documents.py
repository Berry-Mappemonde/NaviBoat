import hashlib
from typing import Annotated
from uuid import uuid4

from fastapi import APIRouter, HTTPException, Query, Request, Response
from sqlalchemy import select

from app.api.deps import CurrentUser, DbSession
from app.models.compliance import Document, DocumentStatus
from app.models.enums import UserRole
from app.models.user import User
from app.schemas.compliance import DocumentCreate, DocumentOut, DocumentUpdate, SignedTransfer
from app.services.compliance import EVIDENCE_TYPES, ensure_owner, evidence_target
from app.services.document_storage import MAX_DOCUMENT_BYTES, sign_transfer, verify_transfer
from app.time_utils import utc_now

router = APIRouter(prefix="/documents", tags=["documents"])
Signature = Annotated[str, Query(pattern=r"^[0-9a-f]{64}$")]
REVIEW_ROLES = (UserRole.ops_compliance, UserRole.admin)


def get_document(
    db: DbSession,
    document_id: str,
    user: User,
    *,
    reviewer_access: bool = False,
    lock: bool = False,
) -> Document:
    doc = db.get(Document, document_id, with_for_update=lock, populate_existing=lock)
    if doc is None or doc.withdrawn_at is not None:
        raise HTTPException(status_code=404, detail="Document not found")
    if doc.owner_user_id != user.id and not (reviewer_access and user.role in REVIEW_ROLES):
        raise HTTPException(status_code=404, detail="Document not found")
    return doc


def _require_unuploaded(doc: Document) -> None:
    if doc.status != DocumentStatus.pending or doc.uploaded_at is not None:
        raise HTTPException(status_code=409, detail="Uploaded or reviewed evidence is immutable")


@router.get("", response_model=list[DocumentOut])
def list_documents(db: DbSession, user: CurrentUser):
    return db.scalars(
        select(Document)
        .where(Document.owner_user_id == user.id, Document.withdrawn_at.is_(None))
        .order_by(Document.uploaded_at.desc().nulls_last(), Document.id)
    ).all()


@router.post("", response_model=DocumentOut, status_code=201)
def create_document(body: DocumentCreate, db: DbSession, user: CurrentUser):
    if EVIDENCE_TYPES[body.doc_kind] != body.entity_type:
        raise HTTPException(status_code=422, detail="Document kind does not match its target")
    target, owner_id = evidence_target(db, body.entity_type, body.entity_id, lock=True)
    ensure_owner(owner_id, user.id)
    document = Document(
        **body.model_dump(),
        owner_user_id=user.id,
        target_revision=target.revision,
        storage_key=f"compliance/{uuid4().hex}",
    )
    db.add(document)
    db.commit()
    return document


@router.get("/{document_id}", response_model=DocumentOut)
def read_document(document_id: str, db: DbSession, user: CurrentUser):
    return get_document(db, document_id, user, reviewer_access=True)


@router.patch("/{document_id}", response_model=DocumentOut)
def update_document(document_id: str, body: DocumentUpdate, db: DbSession, user: CurrentUser):
    doc = get_document(db, document_id, user, lock=True)
    _require_unuploaded(doc)
    doc.sha256 = body.sha256
    db.commit()
    return doc


@router.delete("/{document_id}", status_code=204)
def withdraw_document(document_id: str, db: DbSession, user: CurrentUser):
    doc = get_document(db, document_id, user, lock=True)
    if doc.status != DocumentStatus.pending:
        raise HTTPException(status_code=409, detail="Reviewed evidence is retained")
    doc.withdrawn_at = utc_now()
    db.commit()
    return Response(status_code=204)


@router.post("/{document_id}/upload-url", response_model=SignedTransfer)
def upload_url(document_id: str, db: DbSession, user: CurrentUser):
    doc = get_document(db, document_id, user)
    _require_unuploaded(doc)
    return sign_transfer(doc, user.id, "PUT")


@router.get("/{document_id}/download-url", response_model=SignedTransfer)
def download_url(document_id: str, db: DbSession, user: CurrentUser):
    doc = get_document(db, document_id, user, reviewer_access=True)
    if doc.uploaded_at is None:
        raise HTTPException(status_code=404, detail="Document has no uploaded content")
    return sign_transfer(doc, user.id, "GET")


@router.put("/{document_id}/content", status_code=204)
async def upload_content(
    document_id: str,
    request: Request,
    db: DbSession,
    user: CurrentUser,
    expires: int,
    signature: Signature,
):
    doc = get_document(db, document_id, user)
    verify_transfer(doc, user.id, "PUT", expires, signature)
    _require_unuploaded(doc)

    content = bytearray()
    async for chunk in request.stream():
        if len(content) + len(chunk) > MAX_DOCUMENT_BYTES:
            raise HTTPException(status_code=413, detail="Document exceeds 5 MiB")
        content.extend(chunk)
    if not content or hashlib.sha256(content).hexdigest() != doc.sha256:
        raise HTTPException(status_code=422, detail="Document SHA-256 does not match")

    doc = get_document(db, document_id, user, lock=True)
    verify_transfer(doc, user.id, "PUT", expires, signature)
    _require_unuploaded(doc)
    doc.content = bytes(content)
    doc.uploaded_at = utc_now()
    db.commit()
    return Response(status_code=204)


@router.get("/{document_id}/content")
def download_content(
    document_id: str, db: DbSession, user: CurrentUser, expires: int, signature: Signature
):
    doc = get_document(db, document_id, user, reviewer_access=True)
    verify_transfer(doc, user.id, "GET", expires, signature)
    if doc.content is None:
        raise HTTPException(status_code=404, detail="Document has no uploaded content")
    return Response(
        doc.content,
        media_type="application/octet-stream",
        headers={
            "Content-Disposition": f'attachment; filename="evidence-{doc.id}"',
            "Cache-Control": "private, no-store",
            "X-Content-Type-Options": "nosniff",
        },
    )
