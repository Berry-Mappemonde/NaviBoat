import json
from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy import select

from app.api.deps import DbSession, require_roles
from app.api.routes.documents import REVIEW_ROLES, get_document
from app.models.audit import AuditLog
from app.models.compliance import (
    Document,
    DocumentStatus,
    InsurancePolicy,
    SkipperCredential,
    Vessel,
)
from app.models.user import User
from app.schemas.compliance import (
    CredentialOut,
    DocumentOut,
    DocumentReview,
    InsuranceOut,
    NauticalCVOut,
    QueueDocumentOut,
    ReviewAuditOut,
    VesselOut,
)
from app.services.audit import append_audit_log
from app.services.compliance import EVIDENCE_TYPES, EvidenceTarget, apply_approval, evidence_target
from app.time_utils import utc_now

router = APIRouter(prefix="/compliance", tags=["compliance"])
Reviewer = Annotated[User, Depends(require_roles(*REVIEW_ROLES))]
REVIEW_ACTION = "compliance.document_reviewed"


def _subject(target: EvidenceTarget) -> VesselOut | CredentialOut | InsuranceOut | NauticalCVOut:
    if isinstance(target, Vessel):
        return VesselOut.model_validate(target)
    if isinstance(target, SkipperCredential):
        return CredentialOut.model_validate(target)
    if isinstance(target, InsurancePolicy):
        return InsuranceOut.model_validate(target)
    return NauticalCVOut.model_validate(target)


@router.get("/queue", response_model=list[QueueDocumentOut])
def queue(db: DbSession, user: Reviewer):
    documents = db.scalars(
        select(Document)
        .where(
            Document.status == DocumentStatus.pending,
            Document.uploaded_at.is_not(None),
            Document.withdrawn_at.is_(None),
            Document.owner_user_id != user.id,
        )
        .order_by(Document.uploaded_at, Document.id)
    )
    pending = []
    for doc in documents:
        try:
            target, owner_id = evidence_target(db, doc.entity_type, doc.entity_id)
        except HTTPException as exc:
            if exc.status_code != 404:
                raise
            subject = None
            stale = True
        else:
            subject = _subject(target)
            stale = target.revision != doc.target_revision or owner_id != doc.owner_user_id
        pending.append(
            QueueDocumentOut(
                **DocumentOut.model_validate(doc).model_dump(), subject=subject, stale=stale
            )
        )
    return pending


@router.get("/audit", response_model=list[ReviewAuditOut])
def review_history(db: DbSession, user: Reviewer, document_id: str | None = None):
    query = select(AuditLog).where(AuditLog.action == REVIEW_ACTION)
    if document_id is not None:
        query = query.where(AuditLog.entity_id == document_id)
    rows = db.scalars(query.order_by(AuditLog.sequence_no.desc()))
    result = []
    for entry in rows:
        payload = json.loads(entry.payload_json)["payload"]
        result.append(
            {
                "sequence_no": entry.sequence_no,
                "actor_id": entry.actor_id,
                "document_id": entry.entity_id,
                "created_at": entry.created_at,
                "status": payload["status"],
                "reason": payload["reason"],
            }
        )
    return result


@router.post("/{document_id}/review", response_model=DocumentOut)
def review(document_id: str, body: DocumentReview, db: DbSession, user: Reviewer):
    doc = get_document(db, document_id, user, reviewer_access=True, lock=True)
    if user.id == doc.owner_user_id:
        raise HTTPException(status_code=403, detail="A reviewer cannot review their own evidence")
    if doc.status != DocumentStatus.pending or doc.uploaded_at is None:
        raise HTTPException(status_code=409, detail="Review requires uploaded, pending evidence")
    if body.status == DocumentStatus.approved:
        try:
            target, owner_id = evidence_target(db, doc.entity_type, doc.entity_id, lock=True)
        except HTTPException as exc:
            if exc.status_code != 404:
                raise
            raise HTTPException(
                status_code=409, detail="Evidence target has been archived"
            ) from exc
        if (
            target.revision != doc.target_revision
            or owner_id != doc.owner_user_id
            or EVIDENCE_TYPES[doc.doc_kind] != doc.entity_type
        ):
            raise HTTPException(status_code=409, detail="Evidence no longer matches the record")
        apply_approval(target, doc.doc_kind, user.id)

    doc.status = body.status
    doc.rejection_reason = body.reason if body.status == DocumentStatus.rejected else None
    doc.reviewed_by = user.id
    doc.reviewed_at = utc_now()
    append_audit_log(
        db,
        action=REVIEW_ACTION,
        entity_type="document",
        entity_id=doc.id,
        actor_id=user.id,
        payload={
            "status": body.status.value,
            "reason": body.reason,
            "entity_type": doc.entity_type.value,
            "entity_id": doc.entity_id,
            "doc_kind": doc.doc_kind.value,
            "sha256": doc.sha256,
            "target_revision": doc.target_revision,
        },
    )
    db.commit()
    return doc
