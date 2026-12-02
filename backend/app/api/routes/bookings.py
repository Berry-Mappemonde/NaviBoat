import uuid

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from app.database import get_db
from app.models.enums import CaptureTrigger
from app.models.offer import Offer
from app.schemas.common import BookingOut, EscrowOut, PriceBreakdownOut
from app.services.escrow import (
    BerthCapacityError,
    EscrowTransitionError,
    create_booking_with_escrow,
    on_leg_arrival,
    on_leg_departure,
    release_after_payout_window,
)
from app.services.pricing import compute_price_breakdown
from app.services.validation import assert_offer_valid

router = APIRouter(prefix="/bookings", tags=["bookings"])


class CreateBookingIn(BaseModel):
    offer_id: str
    guest_name: str = Field(..., min_length=1)
    capture_trigger: CaptureTrigger = CaptureTrigger.leg_departure
    berths_reserved: int = Field(default=1, ge=1)


class CreateBookingOut(BaseModel):
    booking: BookingOut
    escrow: EscrowOut
    pricing: PriceBreakdownOut


@router.post("", response_model=CreateBookingOut)
def create_booking(body: CreateBookingIn, db: Session = Depends(get_db)):
    offer = db.query(Offer).filter(Offer.id == body.offer_id).first()
    if not offer:
        raise HTTPException(status_code=404, detail="Offer not found")
    try:
        assert_offer_valid(offer)
    except Exception as e:
        raise HTTPException(status_code=400, detail=str(e)) from e

    booking_id = f"bkg_{uuid.uuid4().hex[:12]}"
    try:
        booking, escrow = create_booking_with_escrow(
            db,
            booking_id=booking_id,
            offer_id=offer.id,
            guest_name=body.guest_name,
            base_amount_eur=offer.base_amount_eur,
            capture_trigger=body.capture_trigger,
            berths_reserved=body.berths_reserved,
        )
    except BerthCapacityError as e:
        raise HTTPException(status_code=409, detail=e.message) from e
    bd = compute_price_breakdown(db, offer.base_amount_eur)
    return CreateBookingOut(
        booking=BookingOut.model_validate(booking),
        escrow=EscrowOut(
            id=escrow.id,
            booking_id=escrow.booking_id,
            status=escrow.status.value,
            capture_trigger=escrow.capture_trigger.value,
            authorized_amount_eur=escrow.authorized_amount_eur,
        ),
        pricing=PriceBreakdownOut(**bd.as_dict()),
    )


@router.post("/escrow/{escrow_id}/departure", response_model=EscrowOut)
def capture_on_departure(escrow_id: str, db: Session = Depends(get_db)):
    try:
        escrow = on_leg_departure(db, escrow_id)
    except EscrowTransitionError as e:
        raise HTTPException(status_code=400, detail=e.message) from e
    return EscrowOut(
        id=escrow.id,
        booking_id=escrow.booking_id,
        status=escrow.status.value,
        capture_trigger=escrow.capture_trigger.value,
        authorized_amount_eur=escrow.authorized_amount_eur,
        captured_at=escrow.captured_at.isoformat() if escrow.captured_at else None,
    )


@router.post("/escrow/{escrow_id}/arrival", response_model=EscrowOut)
def capture_on_arrival(escrow_id: str, db: Session = Depends(get_db)):
    try:
        escrow = on_leg_arrival(db, escrow_id)
    except EscrowTransitionError as e:
        raise HTTPException(status_code=400, detail=e.message) from e
    return EscrowOut(
        id=escrow.id,
        booking_id=escrow.booking_id,
        status=escrow.status.value,
        capture_trigger=escrow.capture_trigger.value,
        authorized_amount_eur=escrow.authorized_amount_eur,
        captured_at=escrow.captured_at.isoformat() if escrow.captured_at else None,
    )


@router.post("/escrow/{escrow_id}/release", response_model=EscrowOut)
def release_escrow(escrow_id: str, db: Session = Depends(get_db)):
    try:
        escrow = release_after_payout_window(db, escrow_id)
    except EscrowTransitionError as e:
        raise HTTPException(status_code=400, detail=e.message) from e
    return EscrowOut(
        id=escrow.id,
        booking_id=escrow.booking_id,
        status=escrow.status.value,
        capture_trigger=escrow.capture_trigger.value,
        authorized_amount_eur=escrow.authorized_amount_eur,
        captured_at=escrow.captured_at.isoformat() if escrow.captured_at else None,
        released_at=escrow.released_at.isoformat() if escrow.released_at else None,
    )
