from datetime import date, datetime
from typing import Annotated, Any, Literal, Self

from app.models.compliance import CredentialType, DocumentKind, DocumentStatus, EntityType
from pydantic import BaseModel, ConfigDict, EmailStr, Field, StringConstraints, model_validator

ShortText = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=128)]
Name = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=200)]
Description = Annotated[
    str, StringConstraints(strip_whitespace=True, min_length=1, max_length=4000)
]
Checksum = Annotated[str, StringConstraints(pattern=r"^[0-9a-f]{64}$")]


class ComplianceInput(BaseModel):
    model_config = ConfigDict(extra="forbid")


class VesselIn(ComplianceInput):
    name: Name
    registration_number: ShortText
    flag_state: Annotated[str, StringConstraints(pattern=r"^[A-Z]{2}$")]
    metadata: dict[str, Any] = Field(default_factory=dict)


class VesselOut(VesselIn):
    model_config = ConfigDict(from_attributes=True)

    id: str
    owner_id: str
    nuc_verified: bool
    nuc_verified_at: datetime | None
    metadata: dict[str, Any] = Field(validation_alias="vessel_metadata")


class CredentialIn(ComplianceInput):
    credential_type: CredentialType
    reference_number: ShortText
    issued_at: date
    expires_at: date

    @model_validator(mode="after")
    def check_period(self) -> Self:
        if self.expires_at <= self.issued_at:
            raise ValueError("Expiry must be after the issue date")
        return self


class CredentialOut(CredentialIn):
    model_config = ConfigDict(from_attributes=True)

    id: str
    user_id: str
    verified_at: datetime | None
    verified_by: str | None


class CredentialGrantIn(ComplianceInput):
    publisher_email: EmailStr


class CredentialGrantOut(BaseModel):
    publisher_id: str
    publisher_email: str
    granted_at: datetime


class InsuranceIn(ComplianceInput):
    provider: Name
    policy_number: Annotated[
        str, StringConstraints(strip_whitespace=True, min_length=1, max_length=256)
    ]
    passenger_liability_covered: bool
    valid_from: date
    valid_until: date

    @model_validator(mode="after")
    def check_period(self) -> Self:
        if self.valid_until < self.valid_from:
            raise ValueError("Coverage end must be on or after the start date")
        return self


class InsuranceCreate(InsuranceIn):
    vessel_id: ShortText


class InsuranceOut(InsuranceCreate):
    model_config = ConfigDict(from_attributes=True)

    id: str
    verified_at: datetime | None


class NauticalCVIn(ComplianceInput):
    summary: Description
    miles_logged: Annotated[int, Field(strict=True, ge=0, le=2**63 - 1)]


class NauticalCVOut(NauticalCVIn):
    model_config = ConfigDict(from_attributes=True)

    id: str
    user_id: str
    id_verified_at: datetime | None
    cv_verified_at: datetime | None


class DocumentCreate(ComplianceInput):
    entity_type: EntityType
    entity_id: ShortText
    doc_kind: DocumentKind
    sha256: Checksum


class DocumentUpdate(ComplianceInput):
    sha256: Checksum


class DocumentOut(DocumentCreate):
    model_config = ConfigDict(from_attributes=True)

    id: str
    owner_user_id: str
    storage_key: str
    status: DocumentStatus
    rejection_reason: str | None
    reviewed_by: str | None
    reviewed_at: datetime | None
    uploaded_at: datetime | None


class SignedTransfer(BaseModel):
    url: str
    method: Literal["GET", "PUT"]
    expires_at: datetime


class DocumentReview(ComplianceInput):
    status: Literal[DocumentStatus.approved, DocumentStatus.rejected]
    reason: Description


class ReviewAuditOut(BaseModel):
    document_id: str
    sequence_no: int
    actor_id: str | None
    created_at: datetime
    status: DocumentStatus
    reason: str


class QueueDocumentOut(DocumentOut):
    subject: VesselOut | CredentialOut | InsuranceOut | NauticalCVOut | None
    stale: bool
