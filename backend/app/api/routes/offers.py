from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy.orm import Session

from app.database import get_db
from app.models.enums import LegalMode, OfferType
from app.models.offer import Offer
from app.schemas.common import OfferOut
from app.services.validation import validate_offer_compliance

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