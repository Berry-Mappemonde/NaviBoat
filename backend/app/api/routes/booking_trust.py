from base64 import b64decode
from binascii import Error as Base64Error
from datetime import UTC, datetime
from typing import Annotated, Literal
from uuid import uuid4

from fastapi import APIRouter, HTTPException, Response
from pydantic import BaseModel, ConfigDict, Field, StringConstraints
from sqlalchemy import or_, select

from app.api.deps import CurrentUser, DbSession, OptionalUser
from app.api.idempotency import BookingToken
from app.api.routes.bookings import _booking_context, _guest_access
from app.models.booking import Booking, EscrowAuthorization
from app.models.enums import BookingStatus, EscrowStatus, LegalMode, UserRole
from app.models.offer import Offer
from app.models.trust import CheckEvent, CheckEventPhoto, Contract, Review
from app.models.user import User
from app.models.voyage import VoyageLeg
from app.schemas.common import EscrowOut
from app.services.charter_contract import draft_contract
from app.services.document_storage import MAX_DOCUMENT_BYTES
from app.services.escrow import (
    ALLOWED_TRANSITIONS,
    INACTIVE_BOOKINGS,
    EscrowEvent,
    EscrowTransitionError,
    apply_escrow_event,
)
from app.time_utils import utc_now

router = APIRouter(prefix="/bookings", tags=["booking trust"])
ParticipantRole = Literal["guest", "skipper_owner"]
WeatherType = Literal["bms", "named_storm", "government_warning"]
EvidenceRef = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=512)]
Note = Annotated[str, StringConstraints(strip_whitespace=True, max_length=2000)]
PhotoType = Literal["image/jpeg", "image/png", "image/webp"]
MAX_PHOTO_BYTES = MAX_DOCUMENT_BYTES // 5


class StrictInput(BaseModel):
    model_config = ConfigDict(extra="forbid")


class ReviewIn(StrictInput):
    rating: int = Field(ge=1, le=5, strict=True)
    comment: Note | None = None


class ReviewOut(ReviewIn):
    model_config = ConfigDict(from_attributes=True)

    reviewer_user_id: str
    reviewee_user_id: str
    role: ParticipantRole
    created_at: datetime


class Checklist(StrictInput):
    hull_and_deck: bool
    safety_equipment: bool
    cabin_and_gear: bool


class PhotoIn(StrictInput):
    media_type: PhotoType
    content_base64: str = Field(min_length=4, max_length=4 * ((MAX_PHOTO_BYTES + 2) // 3))


class CheckEventIn(StrictInput):
    phase: Literal["check_in", "check_out"]
    photo_refs_json: list[EvidenceRef] = Field(default_factory=list, max_length=3)
    photos: list[PhotoIn] = Field(default_factory=list, max_length=3)
    checklist_json: Checklist
    notes: Note | None = None


class CheckEventOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    phase: Literal["check_in", "check_out"]
    photo_refs_json: list[str]
    photo_ids: list[str] = Field(default_factory=list)
    checklist_json: Checklist
    notes: str | None
    recorded_by: str
    recorded_at: datetime


class SignIn(StrictInput):
    contract_sha256: str = Field(pattern=r"^[0-9a-f]{64}$")


class WeatherIn(StrictInput):
    weather_trigger_type: WeatherType
    notice_reference: EvidenceRef


class ContractOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    booking_id: str
    legal_mode: Literal["commercial_charter"]
    contract_sha256: str
    terms_text: str
    signed_by_guest_at: datetime | None
    signed_by_host_at: datetime | None
    weather_clause_triggered: bool
    weather_trigger_type: WeatherType | None
    weather_notice_reference: str | None


class WeatherOut(BaseModel):
    contract: ContractOut
    escrow: EscrowOut


class TrustOut(BaseModel):
    actor_user_id: str
    role: ParticipantRole
    has_counterpart: bool
    check_in_available: bool
    check_out_available: bool
    review_available: bool
    can_sign: bool
    can_record_weather: bool
    check_events: list[CheckEventOut]
    reviews: list[ReviewOut]
    contract: ContractOut | None


class ParticipantBooking(BaseModel):
    id: str
    offer_id: str
    offer_title: str
    legal_mode: LegalMode
    role: ParticipantRole
    status: BookingStatus


def _role(booking: Booking, offer: Offer, user: User) -> ParticipantRole:
    if user.id == booking.guest_user_id:
        return "guest"
    if user.id == offer.owner_id:
        return "skipper_owner"
    raise HTTPException(404, "Booking not found.")


def _counterpart(booking: Booking, offer: Offer, user: User, role: ParticipantRole) -> str | None:
    counterpart = offer.owner_id if role == "guest" else booking.guest_user_id
    return counterpart if counterpart != user.id else None


def _active(booking: Booking) -> bool:
    return booking.status in {BookingStatus.confirmed, BookingStatus.completed}


def _completed(db: DbSession, booking: Booking, escrow: EscrowAuthorization) -> bool:
    if not _active(booking):
        return False
    if booking.status == BookingStatus.completed or escrow.status in {
        EscrowStatus.captured,
        EscrowStatus.payout_pending,
        EscrowStatus.paid_out,
    }:
        return True
    now = utc_now()
    if booking.end_date is not None:
        return booking.end_date <= now.date()
    leg = db.get(VoyageLeg, booking.voyage_leg_id) if booking.voyage_leg_id else None
    if leg is None or leg.arrival_eta is None:
        return False
    eta = leg.arrival_eta
    return (eta if eta.tzinfo else eta.replace(tzinfo=UTC)) <= now


def _commercial(offer: Offer) -> None:
    if offer.legal_mode != LegalMode.commercial_charter:
        raise HTTPException(
            409, "Contracts and the weather clause are available for Mode B bookings."
        )


def _contract(
    db: DbSession, booking: Booking, offer: Offer, escrow: EscrowAuthorization
) -> Contract:
    return db.get(Contract, booking.id) or draft_contract(booking, offer, escrow)


def _weather_actor(booking: Booking, offer: Offer, user: User) -> bool:
    return (
        offer.owner_id == user.id
        or user.role in {UserRole.admin, UserRole.finance}
        or (booking.simulation and offer.owner_id is None and booking.guest_user_id == user.id)
    )


def _event_out(event: CheckEvent, photo_ids: list[str]) -> CheckEventOut:
    return CheckEventOut.model_validate(event).model_copy(update={"photo_ids": photo_ids})


@router.get("", response_model=list[ParticipantBooking])
def participant_bookings(db: DbSession, user: CurrentUser):
    results = db.execute(
        select(Booking, Offer)
        .join(Offer, Booking.offer_id == Offer.id)
        .where(or_(Booking.guest_user_id == user.id, Offer.owner_id == user.id))
        .order_by(Booking.created_at.desc(), Booking.id.desc())
    )
    return [
        ParticipantBooking(
            id=booking.id,
            offer_id=offer.id,
            offer_title=offer.title,
            legal_mode=offer.legal_mode,
            role=_role(booking, offer, user),
            status=booking.status,
        )
        for booking, offer in results
    ]


@router.get("/{booking_id}/trust", response_model=TrustOut)
def booking_trust(booking_id: str, db: DbSession, user: CurrentUser):
    booking, offer, escrow = _booking_context(db, booking_id, lock=False)
    role = _role(booking, offer, user)
    counterpart = _counterpart(booking, offer, user, role)
    contract = (
        _contract(db, booking, offer, escrow)
        if offer.legal_mode == LegalMode.commercial_charter
        else None
    )
    checks = db.scalars(
        select(CheckEvent)
        .where(CheckEvent.booking_id == booking_id)
        .order_by(CheckEvent.recorded_at, CheckEvent.id)
    ).all()
    photos: dict[int, list[str]] = {}
    for event_id, photo_id in db.execute(
        select(CheckEventPhoto.check_event_id, CheckEventPhoto.id)
        .join(CheckEvent, CheckEvent.id == CheckEventPhoto.check_event_id)
        .where(CheckEvent.booking_id == booking_id)
        .order_by(CheckEventPhoto.id)
    ):
        photos.setdefault(event_id, []).append(photo_id)
    reviews = db.scalars(
        select(Review).where(Review.booking_id == booking_id).order_by(Review.id)
    ).all()
    own_phases = {event.phase for event in checks if event.recorded_by == user.id}
    signed = (
        (contract.signed_by_guest_at if role == "guest" else contract.signed_by_host_at)
        if contract
        else None
    )
    return TrustOut(
        actor_user_id=user.id,
        role=role,
        has_counterpart=counterpart is not None,
        check_in_available=_active(booking) and "check_in" not in own_phases,
        check_out_available=_active(booking)
        and "check_in" in own_phases
        and "check_out" not in own_phases,
        review_available=(
            counterpart is not None
            and _completed(db, booking, escrow)
            and all(review.reviewer_user_id != user.id for review in reviews)
        ),
        can_sign=bool(contract and booking.status not in INACTIVE_BOOKINGS and not signed),
        can_record_weather=bool(
            contract
            and not contract.weather_clause_triggered
            and _weather_actor(booking, offer, user)
            and ALLOWED_TRANSITIONS[escrow.status] & {EscrowStatus.voided, EscrowStatus.refunded}
        ),
        check_events=[_event_out(event, photos.get(event.id, [])) for event in checks],
        reviews=[ReviewOut.model_validate(review) for review in reviews],
        contract=ContractOut.model_validate(contract) if contract else None,
    )


@router.post("/{booking_id}/reviews", response_model=ReviewOut, status_code=201)
def post_review(booking_id: str, body: ReviewIn, db: DbSession, user: CurrentUser):
    booking, offer, escrow = _booking_context(db, booking_id, lock=True)
    role = _role(booking, offer, user)
    counterpart = _counterpart(booking, offer, user, role)
    if counterpart is None or not _completed(db, booking, escrow):
        raise HTTPException(409, "Reviews require a completed booking with a guest and a host.")
    if db.scalar(
        select(Review.id).where(Review.booking_id == booking_id, Review.reviewer_user_id == user.id)
    ):
        raise HTTPException(409, "You have already reviewed this booking.")
    review = Review(
        booking_id=booking_id,
        reviewer_user_id=user.id,
        reviewee_user_id=counterpart,
        role=role,
        **body.model_dump(),
    )
    db.add(review)
    db.commit()
    return review


def _photo_content(photo: PhotoIn) -> bytes:
    try:
        content = b64decode(photo.content_base64, validate=True)
    except (Base64Error, ValueError) as exc:
        raise HTTPException(422, "Invalid photo encoding.") from exc
    signatures = {
        "image/jpeg": content.startswith(b"\xff\xd8\xff"),
        "image/png": content.startswith(b"\x89PNG\r\n\x1a\n"),
        "image/webp": content.startswith(b"RIFF") and content[8:12] == b"WEBP",
    }
    if not signatures[photo.media_type] or len(content) > MAX_PHOTO_BYTES:
        raise HTTPException(422, "Use a JPEG, PNG, or WebP photo up to 1 MiB.")
    return content


@router.post("/{booking_id}/check-events", response_model=CheckEventOut, status_code=201)
def post_check_event(booking_id: str, body: CheckEventIn, db: DbSession, user: CurrentUser):
    booking, offer, _ = _booking_context(db, booking_id, lock=True)
    _role(booking, offer, user)
    if not _active(booking):
        raise HTTPException(409, "Check events require a confirmed or completed booking.")
    phases = set(
        db.scalars(
            select(CheckEvent.phase).where(
                CheckEvent.booking_id == booking_id,
                CheckEvent.recorded_by == user.id,
            )
        )
    )
    if body.phase in phases:
        raise HTTPException(409, "You have already recorded this phase.")
    if body.phase == "check_out" and "check_in" not in phases:
        raise HTTPException(409, "Record check-in before checking out.")
    if not 1 <= len(body.photos) + len(body.photo_refs_json) <= 3:
        raise HTTPException(422, "Supply one to three photos or evidence references.")
    photos = [
        CheckEventPhoto(id=uuid4().hex, media_type=photo.media_type, content=_photo_content(photo))
        for photo in body.photos
    ]
    event = CheckEvent(
        booking_id=booking_id,
        phase=body.phase,
        photo_refs_json=[*body.photo_refs_json, *(f"photo:{photo.id}" for photo in photos)],
        checklist_json=body.checklist_json.model_dump(),
        notes=body.notes,
        recorded_by=user.id,
    )
    db.add(event)
    db.flush()
    for photo in photos:
        photo.check_event_id = event.id
    db.add_all(photos)
    db.commit()
    return _event_out(event, [photo.id for photo in photos])


@router.get("/{booking_id}/check-photos/{photo_id}")
def read_check_photo(booking_id: str, photo_id: str, db: DbSession, user: CurrentUser):
    booking, offer, _ = _booking_context(db, booking_id, lock=False)
    _role(booking, offer, user)
    photo = db.scalar(
        select(CheckEventPhoto)
        .join(CheckEvent, CheckEvent.id == CheckEventPhoto.check_event_id)
        .where(CheckEvent.booking_id == booking_id, CheckEventPhoto.id == photo_id)
    )
    if photo is None:
        raise HTTPException(404, "Photo not found.")
    return Response(
        photo.content,
        media_type=photo.media_type,
        headers={
            "Cache-Control": "private, no-store",
            "X-Content-Type-Options": "nosniff",
        },
    )


@router.get("/{booking_id}/contract", response_model=ContractOut)
def read_contract(
    booking_id: str, db: DbSession, user: OptionalUser, booking_token: BookingToken = None
):
    booking, offer, escrow = _booking_context(db, booking_id, lock=False)
    if not (_guest_access(booking, user, booking_token) or (user and offer.owner_id == user.id)):
        raise HTTPException(404, "Booking not found.")
    _commercial(offer)
    return _contract(db, booking, offer, escrow)


@router.post("/{booking_id}/contract/sign", response_model=ContractOut)
def sign_contract(booking_id: str, body: SignIn, db: DbSession, user: CurrentUser):
    booking, offer, escrow = _booking_context(db, booking_id, lock=True)
    role = _role(booking, offer, user)
    _commercial(offer)
    contract = _contract(db, booking, offer, escrow)
    if body.contract_sha256 != contract.contract_sha256:
        raise HTTPException(409, "The contract changed. Refresh and review the current terms.")
    field = "signed_by_guest_at" if role == "guest" else "signed_by_host_at"
    if getattr(contract, field) is None:
        if booking.status in INACTIVE_BOOKINGS:
            raise HTTPException(409, "This booking is closed.")
        setattr(contract, field, utc_now())
        db.add(contract)
        db.commit()
    return contract


@router.post("/{booking_id}/weather-clause", response_model=WeatherOut)
def record_weather(booking_id: str, body: WeatherIn, db: DbSession, user: CurrentUser):
    booking, offer, escrow = _booking_context(db, booking_id, lock=True)
    if not _weather_actor(booking, offer, user):
        raise HTTPException(404, "Weather clause not available.")
    _commercial(offer)
    contract = _contract(db, booking, offer, escrow)
    if contract.weather_clause_triggered:
        if (contract.weather_trigger_type, contract.weather_notice_reference) != (
            body.weather_trigger_type,
            body.notice_reference,
        ):
            raise HTTPException(409, "A weather notice is already recorded for this booking.")
    else:
        try:
            apply_escrow_event(db, offer, escrow, EscrowEvent.weather_clause)
        except EscrowTransitionError as exc:
            db.rollback()
            raise HTTPException(409, str(exc)) from exc
        contract.weather_clause_triggered = True
        contract.weather_trigger_type = body.weather_trigger_type
        contract.weather_notice_reference = body.notice_reference
        db.add(contract)
        db.commit()
    return WeatherOut(
        contract=ContractOut.model_validate(contract),
        escrow=EscrowOut.model_validate(escrow),
    )
