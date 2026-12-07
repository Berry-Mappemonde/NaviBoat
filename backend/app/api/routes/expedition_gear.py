"""Public expedition gear. Channel3 is read-only; PayPal stays on the sandbox."""

from __future__ import annotations

import re

from fastapi import APIRouter, Depends, HTTPException, Response
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from app.database import get_db
from app.services.expedition_gear import (
    PaypalSandboxError,
    capture_sandbox_donation,
    load_expedition_gear,
    start_sandbox_donation,
)

router = APIRouter(tags=["expedition-gear"])

_PROJECT_ID = re.compile(r"^gear-c3-[a-z0-9-]{1,96}$")
_ORDER_ID = re.compile(r"^[A-Za-z0-9]{8,40}$")


class DonationIn(BaseModel):
    amount: str = Field(min_length=1, max_length=16)


def _no_store(response: Response) -> None:
    response.headers["Cache-Control"] = "no-store"


@router.get("/expedition/gear")
async def get_expedition_gear(response: Response, db: Session = Depends(get_db)):
    _no_store(response)
    return await load_expedition_gear(db)


@router.post("/expedition/gear/{project_id}/donations")
async def post_gear_donation(
    project_id: str,
    body: DonationIn,
    response: Response,
    db: Session = Depends(get_db),
):
    _no_store(response)
    if not _PROJECT_ID.fullmatch(project_id):
        raise HTTPException(status_code=404, detail="gear_not_found")
    try:
        return await start_sandbox_donation(db, project_id, body.amount)
    except LookupError as exc:
        raise HTTPException(status_code=404, detail="gear_not_found") from exc
    except ValueError as exc:
        code = str(exc)
        if code not in {"item_already_funded", "amount_above_remaining"}:
            code = "invalid_amount"
        raise HTTPException(status_code=422, detail=code) from exc
    except PaypalSandboxError as exc:
        raise HTTPException(status_code=503, detail="paypal_sandbox_unavailable") from exc


@router.post("/expedition/gear/donations/{order_id}/capture")
async def post_gear_donation_capture(
    order_id: str,
    response: Response,
    db: Session = Depends(get_db),
):
    _no_store(response)
    if not _ORDER_ID.fullmatch(order_id):
        raise HTTPException(status_code=404, detail="donation_not_found")
    try:
        return await capture_sandbox_donation(db, order_id)
    except LookupError as exc:
        raise HTTPException(status_code=404, detail="donation_not_found") from exc
    except PaypalSandboxError as exc:
        raise HTTPException(status_code=503, detail="paypal_sandbox_unavailable") from exc
