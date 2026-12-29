import logging
import secrets
import uuid
from datetime import UTC, date, datetime, timedelta
from typing import Annotated, Literal

from fastapi import APIRouter, HTTPException
from pydantic import AliasChoices, BaseModel, ConfigDict, Field, StringConstraints
from sqlalchemy import delete, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.api.deps import CurrentUser, DbSession, OptionalBearer, OptionalUser
from app.api.idempotency import (
    IDEMPOTENCY_WINDOW,
    BookingToken,
    IdempotentRequest,
    idempotent,
    token_hash,
)
from app.models.booking import Booking, EscrowAuthorization, ModeADemoReservation
from app.models.enums import BookingStatus, CaptureTrigger, LegalMode, OfferType, UserRole
from app.models.finance import CostShareItem, Invoice
from app.models.offer import Offer
from app.models.user import User
from app.schemas.common import BookingOut, EscrowOut, PriceBreakdownOut
from app.services.charter_contract import draft_contract
from app.services.escrow import (
    BerthCapacityError,
    BookingPeriodConflict,
    EscrowEvent,
    EscrowTransitionError,
    apply_escrow_event,
    create_booking_with_escrow,
)
from app.services.offers import may_manage_offer
from app.services.payments import simulated_payment_provider
from app.services.pricing import MAX_CENTS, compute_price_breakdown_from_cents, price_breakdown
from app.services.settlement import (
    add_cash_box_item,
    cash_box_items,
    generate_invoice,
    invoice_totals,
)
from app.services.validation import (
    OfferValidationError,
    assert_offer_itinerary,
    assert_offer_valid,
    commercial_evidence,
    instant_book_eligible,
)
from app.time_utils import utc_now

logger = logging.getLogger(__name__)
DEMO_RECEIPT_GRACE = timedelta(hours=24)
DEMO_PURGE_BATCH = 50
router = APIRouter(prefix="/bookings", tags=["bookings"])
ShortText = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=256)]


class CreateBookingIn(BaseModel):
    model_config = ConfigDict(extra="forbid")

    offer_id: str
    guest_name: str | None = Field(None, min_length=1, max_length=256)
    capture_trigger: CaptureTrigger = CaptureTrigger.leg_departure
    instant_book: bool = False
    simulation: bool = False
    seats_requested: int = Field(
        default=1,
        ge=1,
        le=2**31 - 1,
        strict=True,
        validation_alias=AliasChoices("seats_requested", "berths_reserved"),
    )
    expected_total_amount_cents: int | None = Field(None, gt=0, le=MAX_CENTS, strict=True)
    start_date: date | None = None
    end_date: date | None = None


class DemoBookingIn(BaseModel):
    model_config = ConfigDict(extra="forbid")

    offer_id: str
    legal_mode: LegalMode
    seats_requested: int = Field(ge=1, le=2**31 - 1, strict=True)
    expected_total_amount_cents: int = Field(gt=0, le=MAX_CENTS, strict=True)
    start_date: date | None = None
    end_date: date | None = None


class DemoBookingOut(BaseModel):
    booking_id: str
    offer_id: str
    legal_mode: LegalMode
    status: BookingStatus
    simulation: Literal[True] = True
    total_amount_cents: int


class CostShareItemIn(BaseModel):
    model_config = ConfigDict(extra="forbid")

    category: Literal["fuel", "provisions", "marina", "other_direct_cost"]
    description: ShortText
    amount_cents: int = Field(gt=0, le=MAX_CENTS, strict=True)
    receipt_reference: ShortText


class CostShareItemOut(CostShareItemIn):
    id: int


class CashBoxOut(BaseModel):
    items: list[CostShareItemOut]
    days: int
    daily_cap_per_person_cents: int
    people: int | None = None
    actual_cost_cents: int
    actual_daily_share_per_person_cents: int | None = None
    skipper_equal_share_cents: int | None = None
    skipper_contribution_cents: int | None = None
    guest_refund_cents: int
    settled_at: datetime | None = None


class InvoiceOut(BaseModel):
    net_amount_cents: int
    vat_amount_cents: int
    gross_amount_cents: int
    vat_rate_bps: int
    number: str | None = None
    issued_at: datetime | None = None


class BookingView(BaseModel):
    booking: BookingOut
    escrow: EscrowOut
    cash_box: CashBoxOut | None = None
    invoice: InvoiceOut | None = None


class CreateBookingOut(BookingView):
    pricing: PriceBreakdownOut
    booking_token: str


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
        raise HTTPException(409, exc.message) from exc


def _cash_item(item: CostShareItem) -> CostShareItemOut:
    return CostShareItemOut(
        id=item.id,
        category=item.category,
        description=item.description,
        amount_cents=item.amount_cents,
        receipt_reference=item.receipt.reference,
    )


def _invoice_view(escrow: EscrowAuthorization, invoice: Invoice | None) -> InvoiceOut:
    if invoice is None:
        return InvoiceOut(**invoice_totals(escrow.base_amount_cents or 0))
    line = invoice.lines[0]
    issued_at = invoice.issued_at
    # SQLite returns stored UTC timestamps without timezone metadata.
    if issued_at.tzinfo is None:
        issued_at = issued_at.replace(tzinfo=UTC)
    return InvoiceOut(
        net_amount_cents=line.net_amount_cents,
        vat_amount_cents=line.vat_amount_cents,
        gross_amount_cents=line.gross_amount_cents,
        vat_rate_bps=line.vat_rate_bps,
        number=invoice.number,
        issued_at=issued_at.astimezone(UTC),
    )


def _view(db: Session, booking: Booking, offer: Offer, escrow: EscrowAuthorization) -> BookingView:
    view = BookingView(
        booking=BookingOut.model_validate(booking), escrow=EscrowOut.model_validate(escrow)
    )
    ledger = offer.cost_share_ledger
    if ledger and booking.cost_share_days and booking.cost_share_daily_cap_cents is not None:
        items = [_cash_item(item) for item in cash_box_items(db, offer.id)]
        actual_cost = sum(item.amount_cents for item in items)
        view.cash_box = CashBoxOut(
            items=items,
            days=booking.cost_share_days,
            daily_cap_per_person_cents=booking.cost_share_daily_cap_cents,
            actual_cost_cents=actual_cost,
            people=ledger.participant_count,
            actual_daily_share_per_person_cents=(
                actual_cost // (ledger.participant_count * booking.cost_share_days)
                if ledger.participant_count
                else None
            ),
            skipper_equal_share_cents=ledger.skipper_equal_share_cents,
            skipper_contribution_cents=ledger.skipper_contribution_cents,
            guest_refund_cents=escrow.regularization_cents,
            settled_at=ledger.settled_at,
        )
    elif offer.legal_mode == LegalMode.commercial_charter and escrow.base_amount_cents is not None:
        view.invoice = _invoice_view(escrow, db.get(Invoice, booking.id))
    return view


def _booking_context(
    db: Session,
    booking_id: str,
    *,
    lock: bool,
) -> tuple[Booking, Offer, EscrowAuthorization]:
    # All financial mutations acquire the offer lock before booking, escrow, and leg locks.
    offer_query = select(Offer).where(
        Offer.id == select(Booking.offer_id).where(Booking.id == booking_id).scalar_subquery()
    )
    offer = db.scalar(
        offer_query.with_for_update(read=not lock).execution_options(populate_existing=True)
    )
    booking = db.get(Booking, booking_id, with_for_update=lock, populate_existing=lock)
    escrow_query = select(EscrowAuthorization).where(EscrowAuthorization.booking_id == booking_id)
    if lock:
        escrow_query = escrow_query.with_for_update().execution_options(populate_existing=True)
    escrow = db.scalar(escrow_query)
    if booking is None or offer is None or escrow is None:
        raise HTTPException(404, "Booking not found.")
    return booking, offer, escrow


def _manage(offer: Offer, user: User | None) -> bool:
    return may_manage_offer(offer, user) or (user is not None and user.role == UserRole.finance)


def _guest_access(booking: Booking, user: User | None, token: str | None) -> bool:
    return (user is not None and booking.guest_user_id == user.id) or bool(
        token
        and booking.access_token_hash
        and secrets.compare_digest(booking.access_token_hash, token_hash(token))
    )


@router.post("", response_model=CreateBookingOut)
def create_booking(
    body: CreateBookingIn,
    user: OptionalUser,
    db: DbSession,
    request: IdempotentRequest,
    credentials: OptionalBearer = None,
):
    if credentials and user is None:
        raise HTTPException(401, "Sign in again to book with your NaviBoat account.")

    return idempotent(db, request, user, lambda: _create_booking(db, body, user))


def _lock_offer(db: Session, offer_id: str, demo_mode: LegalMode | None) -> Offer:
    offer = db.get(Offer, offer_id, with_for_update=True, populate_existing=True)
    if not offer or not offer.is_active:
        raise HTTPException(404, "Offer not found")
    if demo_mode is not None and (
        offer.owner_id is not None
        or offer.legal_mode != demo_mode
        or offer.catalog_kind != "example"
        or offer.price_on_request
    ):
        raise HTTPException(409, "Select a NaviBoat demo offer in the quoted legal mode.")
    return offer


def _reserve_mode_a_example(db: Session, body: DemoBookingIn) -> DemoBookingOut:
    """Give each approved assistant simulation its own example departure."""
    offer = _lock_offer(db, body.offer_id, LegalMode.co_navigation)
    if (
        offer.id != "offer-leg-med-modea"
        or offer.offer_type != OfferType.voyage_leg
        or offer.voyage_id != "voyage-med-hop"
        or offer.voyage_leg_id != "leg-med-hop-01"
    ):
        raise HTTPException(409, "Select the Mode A co-navigation example.")
    _assert_bookable(db, offer)
    if body.start_date is not None or body.end_date is not None:
        raise HTTPException(422, "Seat bookings use the published voyage leg dates.")

    # The example has four berths, including the skipper. Shared checkout can
    # exhaust its own seats or settle its cash box without affecting this run.
    leg = offer.voyage_leg
    if leg is None or body.seats_requested > min(3, leg.berths_total - 1):
        raise HTTPException(409, "The Mode A simulation allows up to three guest seats.")
    base = offer.checkout_base_amount_cents * body.seats_requested
    price = compute_price_breakdown_from_cents(db, base)
    if base <= 0 or price.psp_fee_cents < 0 or price.total_amount_cents > MAX_CENTS:
        raise HTTPException(422, "Invalid simulated booking total.")
    if body.expected_total_amount_cents != price.total_amount_cents:
        raise HTTPException(409, "The checkout quote changed. Refresh the price and try again.")

    booking_id = f"demo_{uuid.uuid4().hex}"
    db.add(
        ModeADemoReservation(
            id=booking_id,
            offer_id=offer.id,
            seats=body.seats_requested,
            total_amount_cents=price.total_amount_cents,
            simulated_reference=simulated_payment_provider.process(
                "authorize", booking_id, price.total_amount_cents
            ),
        )
    )
    return DemoBookingOut(
        booking_id=booking_id,
        offer_id=offer.id,
        legal_mode=offer.legal_mode,
        status=BookingStatus.confirmed,
        total_amount_cents=price.total_amount_cents,
    )


def _purge_expired_demo_receipts(db: Session) -> None:
    cutoff = utc_now() - IDEMPOTENCY_WINDOW - DEMO_RECEIPT_GRACE
    receipt = ModeADemoReservation
    ids = db.scalars(
        select(receipt.id)
        .where(receipt.created_at < cutoff)
        .order_by(receipt.created_at, receipt.id)
        .limit(DEMO_PURGE_BATCH)
        .with_for_update(skip_locked=True)
    ).all()
    if ids:
        db.execute(
            delete(receipt)
            .where(receipt.id.in_(ids), receipt.created_at < cutoff)
            .execution_options(synchronize_session=False)
        )


@router.post("/demo", response_model=DemoBookingOut)
def reserve_demo(body: DemoBookingIn, db: DbSession, request: IdempotentRequest):
    created_mode_a = False

    def create() -> DemoBookingOut:
        nonlocal created_mode_a
        if body.legal_mode == LegalMode.co_navigation:
            receipt = _reserve_mode_a_example(db, body)
            created_mode_a = True
            return receipt
        booking = _create_booking(
            db,
            CreateBookingIn(
                guest_name="NaviBoat demo guest",
                simulation=True,
                **body.model_dump(exclude={"legal_mode"}),
            ),
            None,
            demo_mode=body.legal_mode,
        )
        return DemoBookingOut(
            booking_id=booking.booking.id,
            offer_id=body.offer_id,
            legal_mode=body.legal_mode,
            status=BookingStatus(booking.booking.status),
            total_amount_cents=booking.pricing.total_amount_cents,
        )

    response = idempotent(db, request, None, create)
    if created_mode_a:
        # The receipt and replay response are committed and the offer lock is released.
        try:
            with db.begin():
                _purge_expired_demo_receipts(db)
        except Exception as exc:
            logger.warning("Mode A demo receipt cleanup failed (%s)", type(exc).__name__)
    return response


def _create_booking(
    db: Session, body: CreateBookingIn, user: User | None, *, demo_mode: LegalMode | None = None
) -> CreateBookingOut:
    offer = _lock_offer(db, body.offer_id, demo_mode)
    if body.instant_book:
        if user is None:
            raise HTTPException(401, "Sign in to use Instant Book")
        if not instant_book_eligible(db, user):
            raise HTTPException(
                403, "Instant Book requires verified identity and a verified nautical CV"
            )
    guest_name = (
        user.full_name
        if body.instant_book and user is not None
        else (body.guest_name or "").strip()
    )
    if not guest_name:
        raise HTTPException(422, "Guest name is required for a booking request")
    _assert_bookable(db, offer)

    booking_token = secrets.token_urlsafe(32)
    demo = body.simulation and offer.owner_id is None
    try:
        booking, escrow = create_booking_with_escrow(
            db,
            booking_id=f"bkg_{uuid.uuid4().hex}",
            offer_id=offer.id,
            guest_name=guest_name,
            guest_user_id=user.id if user is not None else None,
            instant_book=body.instant_book,
            simulation=demo,
            booking_status=BookingStatus.confirmed
            if demo or body.instant_book
            else BookingStatus.pending,
            capture_trigger=body.capture_trigger,
            berths_reserved=body.seats_requested,
            start_date=body.start_date,
            end_date=body.end_date,
            access_token_hash=token_hash(booking_token),
            expected_total_amount_cents=body.expected_total_amount_cents,
        )
    except (BerthCapacityError, BookingPeriodConflict) as exc:
        raise HTTPException(409, str(exc)) from exc
    except OfferValidationError as exc:
        raise HTTPException(422, exc.message) from exc
    except IntegrityError as exc:
        if getattr(exc.orig, "sqlstate", None) == "23P01":
            raise HTTPException(409, "The selected dates are already reserved.") from exc
        raise
    if offer.legal_mode == LegalMode.commercial_charter:
        db.add(draft_contract(booking, offer, escrow))
    assert escrow.base_amount_cents is not None
    assert escrow.psp_fee_cents is not None and escrow.naviboat_fee_cents is not None
    pricing = price_breakdown(
        escrow.base_amount_cents,
        escrow.psp_fee_cents,
        escrow.naviboat_fee_cents,
    )
    return CreateBookingOut(
        **_view(db, booking, offer, escrow).model_dump(),
        pricing=PriceBreakdownOut(**pricing.as_dict()),
        booking_token=booking_token,
    )


@router.get("/{booking_id}", response_model=BookingView)
def get_booking(
    booking_id: str, user: OptionalUser, db: DbSession, booking_token: BookingToken = None
):
    booking, offer, escrow = _booking_context(db, booking_id, lock=False)
    if not (_manage(offer, user) or _guest_access(booking, user, booking_token)):
        raise HTTPException(404, "Booking not found.")
    return _view(db, booking, offer, escrow)


@router.post("/{booking_id}/confirm", response_model=BookingOut)
def confirm_booking(booking_id: str, user: CurrentUser, db: DbSession, request: IdempotentRequest):
    def confirm() -> BookingOut:
        booking, offer, _ = _booking_context(db, booking_id, lock=True)
        if not may_manage_offer(offer, user):
            raise HTTPException(404, "Booking not found")
        if booking.status != BookingStatus.confirmed:
            if booking.status != BookingStatus.pending or not offer.is_active:
                raise HTTPException(409, "Booking request cannot be confirmed")
            _assert_bookable(db, offer)
            booking.status = BookingStatus.confirmed
        return BookingOut.model_validate(booking)

    return idempotent(db, request, user, confirm)


@router.post("/escrow/{escrow_id}/{event}", response_model=EscrowOut)
def escrow_event(
    escrow_id: str,
    event: EscrowEvent,
    user: OptionalUser,
    db: DbSession,
    request: IdempotentRequest,
):
    def progress() -> EscrowOut:
        booking_id = db.scalar(
            select(EscrowAuthorization.booking_id).where(EscrowAuthorization.id == escrow_id)
        )
        if booking_id is None:
            raise HTTPException(404, "Escrow not found.")
        booking, offer, escrow = _booking_context(db, booking_id, lock=True)
        guest = _guest_access(booking, user, request.token)
        if not (
            _manage(offer, user)
            or (
                guest and (booking.simulation or event in {EscrowEvent.cancel, EscrowEvent.dispute})
            )
        ):
            raise HTTPException(404, "Escrow not found.")
        if event == EscrowEvent.weather_clause:
            raise HTTPException(422, "Record a weather notice using the booking weather clause.")
        try:
            apply_escrow_event(db, offer, escrow, event)
        except EscrowTransitionError as exc:
            raise HTTPException(400, str(exc)) from exc
        return EscrowOut.model_validate(escrow)

    return idempotent(db, request, user, progress)


@router.post("/{booking_id}/cash-box/items", response_model=CostShareItemOut, status_code=201)
def post_cash_box_item(
    booking_id: str,
    body: CostShareItemIn,
    user: CurrentUser,
    db: DbSession,
    request: IdempotentRequest,
):
    def add() -> CostShareItemOut:
        _, offer, _ = _booking_context(db, booking_id, lock=True)
        if not _manage(offer, user):
            raise HTTPException(404, "Booking not found.")
        try:
            return _cash_item(add_cash_box_item(db, offer, **body.model_dump()))
        except OfferValidationError as exc:
            raise HTTPException(409, exc.message) from exc

    return idempotent(db, request, user, add, status_code=201)


@router.post("/{booking_id}/invoice", response_model=InvoiceOut)
def post_invoice(booking_id: str, user: OptionalUser, db: DbSession, request: IdempotentRequest):
    def issue() -> InvoiceOut:
        booking, offer, escrow = _booking_context(db, booking_id, lock=True)
        if not (_manage(offer, user) or _guest_access(booking, user, request.token)):
            raise HTTPException(404, "Booking not found.")
        try:
            return _invoice_view(escrow, generate_invoice(db, escrow, offer))
        except OfferValidationError as exc:
            raise HTTPException(409, exc.message) from exc

    return idempotent(db, request, user, issue)
