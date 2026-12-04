from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, Response
from sqlalchemy import and_, or_, select

from app.api.deps import CurrentUser, DbSession, require_roles
from app.models.compliance import (
    CredentialGrant,
    InsurancePolicy,
    NauticalCV,
    SkipperCredential,
    Vessel,
)
from app.models.enums import UserRole
from app.models.user import User
from app.schemas.compliance import (
    CredentialGrantIn,
    CredentialGrantOut,
    CredentialIn,
    CredentialOut,
    InsuranceCreate,
    InsuranceIn,
    InsuranceOut,
    NauticalCVIn,
    NauticalCVOut,
    VesselIn,
    VesselOut,
)
from app.services.audit import append_audit_log
from app.services.compliance import active_record, archive_record, ensure_owner, update_record
from app.time_utils import utc_now

router = APIRouter(tags=["fleet and profile"])
FLEET_ROLES = (UserRole.captain, UserRole.owner, UserRole.admin)
FleetUser = Annotated[User, Depends(require_roles(*FLEET_ROLES))]


@router.get("/vessels", response_model=list[VesselOut])
def list_vessels(db: DbSession, user: FleetUser):
    return db.scalars(
        select(Vessel)
        .where(Vessel.owner_id == user.id, Vessel.archived_at.is_(None))
        .order_by(Vessel.name, Vessel.id)
    ).all()


@router.post("/vessels", response_model=VesselOut, status_code=201)
def create_vessel(body: VesselIn, db: DbSession, user: FleetUser):
    vessel = Vessel(
        owner_id=user.id, **body.model_dump(exclude={"metadata"}), vessel_metadata=body.metadata
    )
    db.add(vessel)
    db.commit()
    return vessel


def _vessel(db: DbSession, user: FleetUser, vessel_id: str, *, lock: bool = False) -> Vessel:
    vessel = active_record(db, Vessel, vessel_id, lock=lock)
    ensure_owner(vessel.owner_id, user.id)
    return vessel


@router.get("/vessels/{vessel_id}", response_model=VesselOut)
def read_vessel(vessel_id: str, db: DbSession, user: FleetUser):
    return _vessel(db, user, vessel_id)


@router.put("/vessels/{vessel_id}", response_model=VesselOut)
def replace_vessel(vessel_id: str, body: VesselIn, db: DbSession, user: FleetUser):
    vessel = _vessel(db, user, vessel_id, lock=True)
    update_record(
        vessel, {**body.model_dump(exclude={"metadata"}), "vessel_metadata": body.metadata}
    )
    db.commit()
    return vessel


@router.delete("/vessels/{vessel_id}", status_code=204)
def archive_vessel(vessel_id: str, db: DbSession, user: FleetUser):
    archive_record(_vessel(db, user, vessel_id, lock=True))
    db.commit()
    return Response(status_code=204)


@router.get("/skipper-credentials", response_model=list[CredentialOut])
def list_credentials(db: DbSession, user: FleetUser):
    return db.scalars(
        select(SkipperCredential)
        .where(SkipperCredential.user_id == user.id, SkipperCredential.archived_at.is_(None))
        .order_by(SkipperCredential.expires_at.desc(), SkipperCredential.id)
    ).all()


@router.post("/skipper-credentials", response_model=CredentialOut, status_code=201)
def create_credential(body: CredentialIn, db: DbSession, user: FleetUser):
    credential = SkipperCredential(user_id=user.id, **body.model_dump())
    db.add(credential)
    db.commit()
    return credential


def _credential(db: DbSession, user: FleetUser, credential_id: str, *, lock: bool = False):
    credential = active_record(db, SkipperCredential, credential_id, lock=lock)
    ensure_owner(credential.user_id, user.id)
    return credential


@router.get("/skipper-credentials/available", response_model=list[CredentialOut])
def available_credentials(db: DbSession, user: FleetUser):
    return db.scalars(
        select(SkipperCredential)
        .join(User, User.id == SkipperCredential.user_id)
        .outerjoin(
            CredentialGrant,
            and_(
                CredentialGrant.credential_id == SkipperCredential.id,
                CredentialGrant.publisher_id == user.id,
                CredentialGrant.revoked_at.is_(None),
            ),
        )
        .where(
            SkipperCredential.archived_at.is_(None),
            User.is_active.is_(True),
            or_(SkipperCredential.user_id == user.id, CredentialGrant.publisher_id.is_not(None)),
        )
        .order_by(SkipperCredential.expires_at.desc(), SkipperCredential.id)
    ).all()


@router.get(
    "/skipper-credentials/{credential_id}/publishers", response_model=list[CredentialGrantOut]
)
def list_credential_grants(credential_id: str, db: DbSession, user: FleetUser):
    _credential(db, user, credential_id)
    return [
        CredentialGrantOut(publisher_id=publisher_id, publisher_email=email, granted_at=granted_at)
        for publisher_id, email, granted_at in db.execute(
            select(CredentialGrant.publisher_id, User.email, CredentialGrant.granted_at)
            .join(User, User.id == CredentialGrant.publisher_id)
            .where(
                CredentialGrant.credential_id == credential_id, CredentialGrant.revoked_at.is_(None)
            )
            .order_by(User.email)
        )
    ]


@router.put("/skipper-credentials/{credential_id}/publishers", response_model=CredentialGrantOut)
def grant_credential(credential_id: str, body: CredentialGrantIn, db: DbSession, user: FleetUser):
    _credential(db, user, credential_id, lock=True)
    publisher = db.scalar(
        select(User).where(
            User.email == body.publisher_email.lower(),
            User.is_active.is_(True),
            User.role.in_(FLEET_ROLES),
        )
    )
    if publisher is None or publisher.id == user.id:
        raise HTTPException(status_code=422, detail="Provide another active publisher's email")
    grant = db.get(CredentialGrant, (credential_id, publisher.id))
    if grant is None or grant.revoked_at is not None:
        if grant is None:
            grant = CredentialGrant(credential_id=credential_id, publisher_id=publisher.id)
            db.add(grant)
        grant.granted_at = utc_now()
        grant.revoked_at = None
        append_audit_log(
            db,
            action="compliance.credential_shared",
            entity_type="skipper_credential",
            entity_id=credential_id,
            actor_id=user.id,
            payload={"publisher_id": publisher.id},
        )
        db.commit()
    return CredentialGrantOut(
        publisher_id=publisher.id, publisher_email=publisher.email, granted_at=grant.granted_at
    )


@router.delete("/skipper-credentials/{credential_id}/publishers/{publisher_id}", status_code=204)
def revoke_credential_grant(credential_id: str, publisher_id: str, db: DbSession, user: FleetUser):
    _credential(db, user, credential_id, lock=True)
    grant = db.get(CredentialGrant, (credential_id, publisher_id))
    if grant is not None and grant.revoked_at is None:
        grant.revoked_at = utc_now()
        append_audit_log(
            db,
            action="compliance.credential_access_revoked",
            entity_type="skipper_credential",
            entity_id=credential_id,
            actor_id=user.id,
            payload={"publisher_id": publisher_id},
        )
        db.commit()
    return Response(status_code=204)


@router.get("/skipper-credentials/{credential_id}", response_model=CredentialOut)
def read_credential(credential_id: str, db: DbSession, user: FleetUser):
    return _credential(db, user, credential_id)


@router.put("/skipper-credentials/{credential_id}", response_model=CredentialOut)
def replace_credential(credential_id: str, body: CredentialIn, db: DbSession, user: FleetUser):
    credential = _credential(db, user, credential_id, lock=True)
    update_record(credential, body.model_dump())
    db.commit()
    return credential


@router.delete("/skipper-credentials/{credential_id}", status_code=204)
def archive_credential(credential_id: str, db: DbSession, user: FleetUser):
    archive_record(_credential(db, user, credential_id, lock=True))
    db.commit()
    return Response(status_code=204)


@router.get("/insurance-policies", response_model=list[InsuranceOut])
def list_insurance(db: DbSession, user: FleetUser):
    return db.scalars(
        select(InsurancePolicy)
        .join(Vessel)
        .where(
            Vessel.owner_id == user.id,
            Vessel.archived_at.is_(None),
            InsurancePolicy.archived_at.is_(None),
        )
        .order_by(InsurancePolicy.valid_until.desc(), InsurancePolicy.id)
    ).all()


@router.post("/insurance-policies", response_model=InsuranceOut, status_code=201)
def create_insurance(body: InsuranceCreate, db: DbSession, user: FleetUser):
    _vessel(db, user, body.vessel_id, lock=True)
    policy = InsurancePolicy(**body.model_dump())
    db.add(policy)
    db.commit()
    return policy


def _policy(db: DbSession, user: FleetUser, policy_id: str, *, lock: bool = False):
    policy = active_record(db, InsurancePolicy, policy_id)
    _vessel(db, user, policy.vessel_id, lock=lock)
    return active_record(db, InsurancePolicy, policy_id, lock=lock) if lock else policy


@router.get("/insurance-policies/{policy_id}", response_model=InsuranceOut)
def read_insurance(policy_id: str, db: DbSession, user: FleetUser):
    return _policy(db, user, policy_id)


@router.put("/insurance-policies/{policy_id}", response_model=InsuranceOut)
def replace_insurance(policy_id: str, body: InsuranceIn, db: DbSession, user: FleetUser):
    policy = _policy(db, user, policy_id, lock=True)
    update_record(policy, body.model_dump())
    db.commit()
    return policy


@router.delete("/insurance-policies/{policy_id}", status_code=204)
def archive_insurance(policy_id: str, db: DbSession, user: FleetUser):
    archive_record(_policy(db, user, policy_id, lock=True))
    db.commit()
    return Response(status_code=204)


def _cv(db: DbSession, user: CurrentUser, *, lock: bool = False) -> NauticalCV | None:
    query = select(NauticalCV).where(NauticalCV.user_id == user.id)
    return db.scalar(query.with_for_update() if lock else query)


@router.get("/nautical-cvs/me", response_model=NauticalCVOut | None)
def read_cv(db: DbSession, user: CurrentUser):
    cv = _cv(db, user)
    return cv if cv and cv.archived_at is None else None


@router.put("/nautical-cvs/me", response_model=NauticalCVOut)
def save_cv(body: NauticalCVIn, db: DbSession, user: CurrentUser):
    # Lock the user to serialize creation of their one CV, including when no CV row exists yet.
    db.get(User, user.id, with_for_update=True)
    cv = _cv(db, user, lock=True)
    if cv is None:
        cv = NauticalCV(user_id=user.id, **body.model_dump())
        db.add(cv)
    else:
        update_record(cv, body.model_dump())
        cv.archived_at = None
    db.commit()
    return cv


@router.delete("/nautical-cvs/me", status_code=204)
def archive_cv(db: DbSession, user: CurrentUser):
    cv = _cv(db, user, lock=True)
    if cv is None or cv.archived_at is not None:
        raise HTTPException(status_code=404, detail="Nautical CV not found")
    archive_record(cv)
    db.commit()
    return Response(status_code=204)
