import uuid

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from app.api.deps import CurrentUser, OptionalUser
from app.database import get_db
from app.models.booking import Booking
from app.models.enums import BookingStatus, CaptureTrigger, LegalMode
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
from app.services.offers import may_manage_offer
from app.services.pricing import compute_price_breakdown_from_cents
from app.services.validation import (
    OfferValidationError,
    assert_offer_itinerary,
    assert_offer_valid,
    commercial_evidence,
    instant_book_eligible,
)

router = APIRouter(prefix="/bookings", tags=["bookings"])


class CreateBookingIn(BaseModel):
    offer_id: str
    guest_name: str | None = Field(None, min_length=1, max_length=256)
    capture_trigger: CaptureTrigger = CaptureTrigger.leg_departure
    instant_book: bool = False
    berths_reserved: int = Field(default=1, ge=1)


class CreateBookingOut(BaseModel):
    booking: BookingOut
    escrow: EscrowOut
    pricing: PriceBreakdownOut


@router.post("", response_model=CreateBookingOut)
def create_booking(body: CreateBookingIn, user: OptionalUser, db: Session = Depends(get_db)):
    offer = db.get(Offer, body.offer_id, with_for_update=True)
    if not offer or not offer.is_active:
        raise HTTPException(status_code=404, detail="Offer not found")
    if body.instant_book:
        if user is None:
            raise HTTPException(status_code=401, detail="Sign in to use Instant Book")
        if not instant_book_eligible(db, user):
            raise HTTPException(
                status_code=403,
                detail="Instant Book requires verified identity and a verified nautical CV",
            )
    guest_name = (
        user.full_name
        if body.instant_book and user is not None
        else (body.guest_name or "").strip()
    )
    if not guest_name:
        raise HTTPException(status_code=422, detail="Guest name is required for a booking request")
    _assert_bookable(db, offer)

    booking_id = f"bkg_{uuid.uuid4().hex[:12]}"
    try:
        booking, escrow = create_booking_with_escrow(
            db,
            booking_id=booking_id,
            offer_id=offer.id,
            guest_name=guest_name,
            guest_user_id=user.id if user is not None else None,
            instant_book=body.instant_book,
            base_amount_cents=offer.base_amount_cents,
            booking_status=BookingStatus.confirmed if body.instant_book else BookingStatus.pending,
            capture_trigger=body.capture_trigger,
            berths_reserved=body.berths_reserved,
        )
    except BerthCapacityError as e:
        raise HTTPException(status_code=409, detail=e.message) from e
    except OfferValidationError as e:
        raise HTTPException(status_code=422, detail=e.message) from e
    bd = compute_price_breakdown_from_cents(db, offer.base_amount_cents)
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


def _assert_bookable(db: Session, offer: Offer) -> None:
    try:
        assert_offer_valid(offer)
        if offer.owner_id is not None:
            assert_offer_itinerary(db, offer)
            if offer.legal_mode == LegalMode.commercial_charter:
                errors, *_ = commercial_evidence(db, offer, lock=True)
                if errors:
                    raise OfferValidationError(" ".join(errors))
    except OfferValidationError as exc:
        raise HTTPException(status_code=409, detail=exc.message) from exc


@router.post("/{booking_id}/confirm", response_model=BookingOut)
def confirm_booking(booking_id: str, user: CurrentUser, db: Session = Depends(get_db)):
    booking = db.get(Booking, booking_id, with_for_update=True)
    if booking is None:
        raise HTTPException(status_code=404, detail="Booking not found")
    offer = db.get(Offer, booking.offer_id, with_for_update=True)
    if offer is None or not may_manage_offer(offer, user):
        raise HTTPException(status_code=404, detail="Booking not found")
    if booking.status == BookingStatus.confirmed:
        return booking
    if booking.status != BookingStatus.pending or not offer.is_active:
        raise HTTPException(status_code=409, detail="Booking request cannot be confirmed")
    _assert_bookable(db, offer)
    booking.status = BookingStatus.confirmed
    db.commit()
    return booking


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
