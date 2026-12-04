from datetime import date, datetime
from enum import Enum
from typing import Any
from uuid import uuid4

from sqlalchemy import (
    JSON,
    BigInteger,
    Boolean,
    CheckConstraint,
    Date,
    DateTime,
    ForeignKey,
    String,
    Text,
)
from sqlalchemy.orm import Mapped, mapped_column

from app.database import Base


def new_id() -> str:
    return str(uuid4())


class CredentialType(str, Enum):
    capitaine_200 = "capitaine_200"
    bacpn = "bacpn"
    titre_etranger = "titre_etranger"


class EntityType(str, Enum):
    vessel = "vessel"
    skipper_credential = "skipper_credential"
    insurance_policy = "insurance_policy"
    nautical_cv = "nautical_cv"


class DocumentKind(str, Enum):
    vessel_nuc = "vessel_nuc"
    skipper_license = "skipper_license"
    passenger_liability = "passenger_liability"
    identity = "identity"
    nautical_cv = "nautical_cv"


class DocumentStatus(str, Enum):
    pending = "pending"
    approved = "approved"
    rejected = "rejected"


class ComplianceRecord:
    id: Mapped[str] = mapped_column(String(64), primary_key=True, default=new_id)
    revision: Mapped[int] = mapped_column(default=1, nullable=False)
    archived_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


class Vessel(ComplianceRecord, Base):
    __tablename__ = "vessels"

    owner_id: Mapped[str] = mapped_column(ForeignKey("users.id"), index=True)
    name: Mapped[str] = mapped_column(String(200))
    registration_number: Mapped[str] = mapped_column(String(128))
    flag_state: Mapped[str] = mapped_column(String(2))
    nuc_verified: Mapped[bool] = mapped_column(Boolean, default=False)
    nuc_verified_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    vessel_metadata: Mapped[dict[str, Any]] = mapped_column("metadata", JSON, default=dict)


class SkipperCredential(ComplianceRecord, Base):
    __tablename__ = "skipper_credentials"
    __table_args__ = (
        CheckConstraint(
            "credential_type IN ('capitaine_200', 'bacpn', 'titre_etranger')",
            name="ck_skipper_credential_type",
        ),
        CheckConstraint("expires_at > issued_at", name="ck_skipper_credential_period"),
    )

    user_id: Mapped[str] = mapped_column(ForeignKey("users.id"), index=True)
    credential_type: Mapped[CredentialType]
    reference_number: Mapped[str] = mapped_column(String(128))
    issued_at: Mapped[date] = mapped_column(Date)
    expires_at: Mapped[date] = mapped_column(Date)
    verified_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    verified_by: Mapped[str | None] = mapped_column(ForeignKey("users.id"))


class CredentialGrant(Base):
    __tablename__ = "skipper_credential_grants"

    credential_id: Mapped[str] = mapped_column(
        ForeignKey("skipper_credentials.id"), primary_key=True
    )
    publisher_id: Mapped[str] = mapped_column(ForeignKey("users.id"), primary_key=True, index=True)
    granted_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    revoked_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


class InsurancePolicy(ComplianceRecord, Base):
    __tablename__ = "insurance_policies"
    __table_args__ = (
        CheckConstraint("valid_until >= valid_from", name="ck_insurance_policy_period"),
    )

    vessel_id: Mapped[str] = mapped_column(ForeignKey("vessels.id"), index=True)
    provider: Mapped[str] = mapped_column(String(200))
    policy_number: Mapped[str] = mapped_column(String(256))
    passenger_liability_covered: Mapped[bool] = mapped_column(default=False)
    valid_from: Mapped[date] = mapped_column(Date)
    valid_until: Mapped[date] = mapped_column(Date)
    verified_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


class NauticalCV(ComplianceRecord, Base):
    __tablename__ = "nautical_cvs"
    __table_args__ = (CheckConstraint("miles_logged >= 0", name="ck_nautical_cv_miles"),)

    user_id: Mapped[str] = mapped_column(ForeignKey("users.id"), unique=True)
    summary: Mapped[str] = mapped_column(Text)
    miles_logged: Mapped[int] = mapped_column(BigInteger)
    id_verified_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    cv_verified_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


class Document(Base):
    __tablename__ = "documents"
    __table_args__ = (
        CheckConstraint("status IN ('pending', 'approved', 'rejected')", name="ck_document_status"),
        CheckConstraint(
            "status <> 'rejected' OR rejection_reason IS NOT NULL", name="ck_document_rejection"
        ),
    )

    id: Mapped[str] = mapped_column(String(64), primary_key=True, default=new_id)
    owner_user_id: Mapped[str] = mapped_column(ForeignKey("users.id"), index=True)
    entity_type: Mapped[EntityType]
    entity_id: Mapped[str] = mapped_column(String(64))
    doc_kind: Mapped[DocumentKind]
    target_revision: Mapped[int]
    storage_key: Mapped[str] = mapped_column(String(96), unique=True)
    sha256: Mapped[str] = mapped_column(String(64))
    status: Mapped[DocumentStatus] = mapped_column(default=DocumentStatus.pending, index=True)
    rejection_reason: Mapped[str | None] = mapped_column(Text)
    reviewed_by: Mapped[str | None] = mapped_column(ForeignKey("users.id"))
    reviewed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    uploaded_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    withdrawn_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    content: Mapped[bytes | None] = mapped_column(deferred=True)
