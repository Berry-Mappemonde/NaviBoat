from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.database import get_db
from app.models.enums import LegalMode, OfferType
from app.models.offer import Offer
from app.schemas.common import OfferCreate, OfferOut, OfferUpdate
from app.services.offers import LegalModeImmutableError, create_offer, update_offer
from app.services.validation import OfferValidationError, validate_offer_compliance

router = APIRouter(prefix="/offers", tags=["offers"])


@router.get("", response_model=list[OfferOut])
def list_offers(
    db: Session = Depends(get_db),
    offer_type: OfferType | None = None,
    legal_mode: LegalMode | None = None,
    active_only: bool = True,
):
    q = db.query(Offer)
    if active_only:
        q = q.filter(Offer.is_active.is_(True))
    if offer_type:
        q = q.filter(Offer.offer_type == offer_type)
    if legal_mode:
        q = q.filter(Offer.legal_mode == legal_mode)
    return q.order_by(Offer.title).all()


@router.post("", response_model=OfferOut, status_code=status.HTTP_201_CREATED)
def post_offer(body: OfferCreate, db: Session = Depends(get_db)):
    try:
        return create_offer(db, body.model_dump())
    except OfferValidationError as exc:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail=exc.message,
        ) from exc
    except IntegrityError as exc:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail="Offer violates database compliance constraints.",
        ) from exc


@router.patch("/{offer_id}", response_model=OfferOut)
def patch_offer(offer_id: str, body: OfferUpdate, db: Session = Depends(get_db)):
    patch = body.model_dump(exclude_unset=True)
    if not patch:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail="No fields to update",
        )

    try:
        return update_offer(db, offer_id, patch)
    except KeyError:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Offer not found",
        ) from None
    except LegalModeImmutableError as exc:
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail=str(exc)) from exc
    except OfferValidationError as exc:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail=exc.message,
        ) from exc
    except IntegrityError as exc:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="Update rejected by database constraints.",
        ) from exc


@router.get("/{offer_id}", response_model=OfferOut)
def get_offer(offer_id: str, db: Session = Depends(get_db)):
    offer = db.query(Offer).filter(Offer.id == offer_id).first()
    if not offer:
        raise HTTPException(status_code=404, detail="Offer not found")
    return offer


@router.get("/{offer_id}/compliance")
def offer_compliance(offer_id: str, db: Session = Depends(get_db)):
    offer = db.query(Offer).filter(Offer.id == offer_id).first()
    if not offer:
        raise HTTPException(status_code=404, detail="Offer not found")
    errors = validate_offer_compliance(offer)
    return {"valid": len(errors) == 0, "errors": errors}
