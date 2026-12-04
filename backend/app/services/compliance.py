from typing import Any, TypeVar

from app.models.compliance import (
    ComplianceRecord,
    DocumentKind,
    EntityType,
    InsurancePolicy,
    NauticalCV,
    SkipperCredential,
    Vessel,
)
from app.time_utils import utc_now
from fastapi import HTTPException
from sqlalchemy.orm import Session

Record = TypeVar("Record", bound=ComplianceRecord)
EvidenceTarget = Vessel | SkipperCredential | InsurancePolicy | NauticalCV

EVIDENCE_TYPES = {
    DocumentKind.vessel_nuc: EntityType.vessel,
    DocumentKind.skipper_license: EntityType.skipper_credential,
    DocumentKind.passenger_liability: EntityType.insurance_policy,
    DocumentKind.identity: EntityType.nautical_cv,
    DocumentKind.nautical_cv: EntityType.nautical_cv,
}


def active_record(
    db: Session, model: type[Record], record_id: str, *, lock: bool = False
) -> Record:
    record = db.get(model, record_id, with_for_update=lock, populate_existing=lock)
    if record is None or record.archived_at is not None:
        raise HTTPException(status_code=404, detail="Compliance record not found")
    return record


def ensure_owner(owner_id: str, actor_id: str) -> None:
    if owner_id != actor_id:
        raise HTTPException(status_code=404, detail="Compliance record not found")


def update_record(record: EvidenceTarget, fields: dict[str, Any]) -> None:
    changes = {field: value for field, value in fields.items() if getattr(record, field) != value}
    if not changes:
        return
    for field, value in changes.items():
        setattr(record, field, value)
    record.revision += 1
    if isinstance(record, Vessel):
        record.nuc_verified = False
        record.nuc_verified_at = None
    elif isinstance(record, SkipperCredential):
        record.verified_at = None
        record.verified_by = None
    elif isinstance(record, InsurancePolicy):
        record.verified_at = None
    else:
        record.cv_verified_at = None


def archive_record(record: EvidenceTarget) -> None:
    record.archived_at = utc_now()
    record.revision += 1
    if isinstance(record, NauticalCV):
        record.id_verified_at = None
        record.cv_verified_at = None


def evidence_target(
    db: Session, kind: EntityType, entity_id: str, *, lock: bool = False
) -> tuple[EvidenceTarget, str]:
    if kind == EntityType.vessel:
        vessel = active_record(db, Vessel, entity_id, lock=lock)
        return vessel, vessel.owner_id
    if kind == EntityType.skipper_credential:
        credential = active_record(db, SkipperCredential, entity_id, lock=lock)
        return credential, credential.user_id
    if kind == EntityType.insurance_policy:
        policy = active_record(db, InsurancePolicy, entity_id, lock=lock)
        vessel = active_record(db, Vessel, policy.vessel_id)
        return policy, vessel.owner_id
    cv = active_record(db, NauticalCV, entity_id, lock=lock)
    return cv, cv.user_id


def apply_approval(target: EvidenceTarget, kind: DocumentKind, reviewer_id: str) -> None:
    now = utc_now()
    if isinstance(target, Vessel):
        target.nuc_verified = True
        target.nuc_verified_at = now
    elif isinstance(target, SkipperCredential):
        target.verified_at = now
        target.verified_by = reviewer_id
    elif isinstance(target, InsurancePolicy):
        target.verified_at = now
    elif kind == DocumentKind.identity:
        target.id_verified_at = now
    else:
        target.cv_verified_at = now
