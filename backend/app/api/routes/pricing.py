from fastapi import APIRouter, Depends, Query
from sqlalchemy.orm import Session

from app.database import get_db
from app.schemas.common import PriceBreakdownOut
from app.services.pricing import compute_price_breakdown

router = APIRouter(prefix="/pricing", tags=["pricing"])


@router.get("/preview", response_model=PriceBreakdownOut)
def pricing_preview(
    db: Session = Depends(get_db),
    base_amount_eur: float = Query(..., gt=0),
):
    bd = compute_price_breakdown(db, base_amount_eur)
    d = bd.as_dict()
    return PriceBreakdownOut(**d)
