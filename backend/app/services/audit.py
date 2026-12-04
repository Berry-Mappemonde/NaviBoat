"""Append-only audit log with SHA-256 hash chaining."""

from __future__ import annotations

import hashlib
import json
import uuid
from typing import Any

from app.models.audit import AuditLog
from app.time_utils import utc_now
from sqlalchemy import func, select, text
from sqlalchemy.orm import Session

GENESIS_PREV_HASH = "0" * 64


def _canonical_json(data: dict[str, Any]) -> str:
    return json.dumps(data, sort_keys=True, separators=(",", ":"), ensure_ascii=False)


def compute_entry_hash(prev_hash: str, payload_json: str) -> str:
    material = f"{prev_hash}{payload_json}".encode()
    return hashlib.sha256(material).hexdigest()


def _next_sequence_no(db: Session) -> int:
    current = db.scalar(select(func.max(AuditLog.sequence_no)))
    return 1 if current is None else int(current) + 1


def append_audit_log(
    db: Session,
    *,
    action: str,
    entity_type: str,
    entity_id: str,
    payload: dict[str, Any],
    actor_id: str | None = None,
) -> AuditLog:
    """Insert the next audit_log row and extend the hash chain."""
    if db.get_bind().dialect.name == "postgresql":
        # Serialize allocation of the sequence number and its predecessor hash.
        db.execute(text("SELECT pg_advisory_xact_lock(782021391)"))
    sequence_no = _next_sequence_no(db)
    prev_row = (
        db.query(AuditLog).filter(AuditLog.sequence_no == sequence_no - 1).first()
        if sequence_no > 1
        else None
    )
    prev_hash = GENESIS_PREV_HASH if prev_row is None else prev_row.entry_hash

    envelope = {
        "action": action,
        "actor_id": actor_id,
        "entity_type": entity_type,
        "entity_id": entity_id,
        "payload": payload,
        "sequence_no": sequence_no,
    }
    payload_json = _canonical_json(envelope)
    entry_hash = compute_entry_hash(prev_hash, payload_json)

    entry = AuditLog(
        id=f"audit-{uuid.uuid4().hex[:16]}",
        sequence_no=sequence_no,
        actor_id=actor_id,
        action=action,
        entity_type=entity_type,
        entity_id=entity_id,
        payload_json=payload_json,
        prev_hash=prev_hash,
        entry_hash=entry_hash,
        created_at=utc_now(),
    )
    db.add(entry)
    db.flush()
    return entry


def verify_audit_chain(db: Session) -> list[str]:
    """Return a list of integrity errors; empty means the chain is valid."""
    rows = db.query(AuditLog).order_by(AuditLog.sequence_no).all()
    errors: list[str] = []
    expected_prev = GENESIS_PREV_HASH
    for row in rows:
        if row.prev_hash != expected_prev:
            errors.append(
                f"sequence {row.sequence_no}: prev_hash mismatch "
                f"(expected {expected_prev}, got {row.prev_hash})"
            )
        expected_entry = compute_entry_hash(row.prev_hash, row.payload_json)
        if row.entry_hash != expected_entry:
            errors.append(f"sequence {row.sequence_no}: entry_hash mismatch")
        expected_prev = row.entry_hash
    return errors
