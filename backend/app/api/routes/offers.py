from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy import or_, select
from sqlalchemy.exc import IntegrityError

from app.api.deps import DbSession, OptionalUser, require_roles
from app.models.enums import LegalMode, OfferType, UserRole
from app.models.offer import Offer
from app.models.user import User
from app.schemas.common import OfferCreate, OfferDetailOut, OfferOut, OfferUpdate
from app.services.offers import (
    LegalModeImmutableError,
    create_offer,
    may_manage_offer,
    publish_offer,
    update_offer,
)
from app.services.validation import (
    OfferValidationError,
    commercial_evidence,
    validate_offer_compliance,
)

router = APIRouter(prefix="/offers", tags=["offers"])
Publisher = Annotated[
    User, Depends(require_roles(UserRole.captain, UserRole.owner, UserRole.admin))
]


@router.get("", response_model=list[OfferOut])
def list_offers(
    db: DbSession,
    user: OptionalUser,
    offer_type: OfferType | None = None,
    legal_mode: LegalMode | None = None,
    active_only: bool = True,
):
    query = select(Offer)
    if active_only or user is None:
        query = query.where(Offer.is_active.is_(True))
    elif user.role != UserRole.admin:
        query = query.where(or_(Offer.is_active.is_(True), Offer.owner_id == user.id))
    if offer_type:
        query = query.where(Offer.offer_type == offer_type)
    if legal_mode:
        query = query.where(Offer.legal_mode == legal_mode)
    return db.scalars(query.order_by(Offer.title)).all()


@router.get("/mine", response_model=list[OfferOut])
def my_offers(db: DbSession, user: Publisher):
    return db.scalars(
        select(Offer).where(Offer.owner_id == user.id).order_by(Offer.created_at.desc())
    ).all()


@router.post("", response_model=OfferDetailOut, status_code=status.HTTP_201_CREATED)
def post_offer(body: OfferCreate, db: DbSession, user: Publisher):
    try:
        return create_offer(db, {**body.model_dump(exclude_unset=True), "id": body.id}, actor=user)
    except OfferValidationError as exc:
        raise HTTPException(status_code=422, detail=exc.message) from exc
    except IntegrityError as exc:
        raise HTTPException(status_code=422, detail="Offer violates database constraints.") from exc


@router.patch("/{offer_id}", response_model=OfferDetailOut)
def patch_offer(offer_id: str, body: OfferUpdate, db: DbSession, user: Publisher):
    patch = body.model_dump(exclude_unset=True)
    if not patch:
        raise HTTPException(status_code=422, detail="No fields to update")
    try:
        return update_offer(db, offer_id, patch, actor=user)
    except KeyError:
        raise HTTPException(status_code=404, detail="Offer not found") from None
    except LegalModeImmutableError as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from exc
    except OfferValidationError as exc:
        raise HTTPException(status_code=422, detail=exc.message) from exc
    except IntegrityError as exc:
        raise HTTPException(
            status_code=409, detail="Update rejected by database constraints."
        ) from exc


@router.post("/{offer_id}/publish", response_model=OfferDetailOut)
def publish(offer_id: str, db: DbSession, user: Publisher):
    try:
        return publish_offer(db, offer_id, actor=user)
    except KeyError:
        raise HTTPException(status_code=404, detail="Offer not found") from None
    except OfferValidationError as exc:
        raise HTTPException(status_code=422, detail=exc.message) from exc
    except IntegrityError as exc:
        raise HTTPException(
            status_code=409, detail="Publication rejected by database constraints."
        ) from exc


def _visible_offer(db: DbSession, user: OptionalUser, offer_id: str) -> Offer:
    offer = db.get(Offer, offer_id)
    if offer is None or not (offer.is_active or may_manage_offer(offer, user)):
        raise HTTPException(status_code=404, detail="Offer not found")
    return offer


@router.get("/{offer_id}", response_model=OfferDetailOut)
def get_offer(offer_id: str, db: DbSession, user: OptionalUser):
    return _visible_offer(db, user, offer_id)


@router.get("/{offer_id}/compliance")
def offer_compliance(offer_id: str, db: DbSession, user: OptionalUser):
    offer = _visible_offer(db, user, offer_id)
    documentary = offer.legal_mode == LegalMode.commercial_charter and offer.owner_id is not None
    errors = validate_offer_compliance(offer, require_declarations=not documentary)
    if documentary:
        errors.extend(commercial_evidence(db, offer)[0])
    return {"valid": not errors, "errors": errors}
