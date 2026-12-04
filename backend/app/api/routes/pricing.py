from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy.orm import Session

from app.database import get_db
from app.schemas.common import PriceBreakdownOut
from app.services.pricing import (
    MAX_CENTS,
    compute_price_breakdown,
    compute_price_breakdown_from_cents,
)

router = APIRouter(prefix="/pricing", tags=["pricing"])


@router.get("/preview", response_model=PriceBreakdownOut)
def pricing_preview(
    db: Session = Depends(get_db),
    base_amount_eur: float | None = Query(None, gt=0, allow_inf_nan=False),
    base_amount_cents: int | None = Query(None, gt=0, le=MAX_CENTS),
):
    if base_amount_cents is not None and base_amount_eur is None:
        breakdown = compute_price_breakdown_from_cents(db, base_amount_cents)
    elif base_amount_eur is not None and base_amount_cents is None:
        breakdown = compute_price_breakdown(db, base_amount_eur)
    else:
        raise HTTPException(422, "Provide exactly one of base_amount_cents or base_amount_eur.")
    if breakdown.total_amount_cents > MAX_CENTS or breakdown.psp_fee_cents < 0:
        raise HTTPException(422, "Price exceeds the supported cents range.")
    return PriceBreakdownOut(**breakdown.as_dict())
