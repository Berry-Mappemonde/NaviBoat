from collections.abc import Sequence

from app.models.booking import EscrowAuthorization
from app.models.enums import EscrowStatus, LegalMode
from app.models.finance import CostShareItem, Invoice, InvoiceLine, Receipt
from app.models.offer import CostShareLedger, Offer
from app.services.pricing import MAX_CENTS, round_ratio
from app.services.validation import OfferValidationError
from app.time_utils import utc_now
from sqlalchemy import select
from sqlalchemy.orm import Session, selectinload

DEMO_VAT_RATE_BPS = 2000


def cash_box_items(db: Session, offer_id: str) -> list[CostShareItem]:
    return list(
        db.scalars(
            select(CostShareItem)
            .where(CostShareItem.offer_id == offer_id)
            .options(selectinload(CostShareItem.receipt))
            .order_by(CostShareItem.id)
        )
    )


def add_cash_box_item(
    db: Session,
    offer: Offer,
    *,
    category: str,
    description: str,
    amount_cents: int,
    receipt_reference: str,
) -> CostShareItem:
    if offer.legal_mode != LegalMode.co_navigation or offer.cost_share_ledger is None:
        raise OfferValidationError("Ship’s Cash Box is available for Mode A only.")
    if offer.cost_share_ledger.settled_at:
        raise OfferValidationError("Ship’s Cash Box has already been settled.")
    total = sum(item.amount_cents for item in cash_box_items(db, offer.id))
    if total + amount_cents > MAX_CENTS:
        raise OfferValidationError("Ship’s Cash Box total exceeds the supported cents range.")
    item = CostShareItem(
        offer_id=offer.id,
        category=category,
        description=description,
        amount_cents=amount_cents,
        receipt=Receipt(reference=receipt_reference),
    )
    db.add(item)
    db.flush()
    return item


def settle_cash_box(
    ledger: CostShareLedger, items: Sequence[CostShareItem], escrows: Sequence[EscrowAuthorization]
) -> list[int]:
    """Assign remainder cents in order, starting with the skipper."""
    participant_count = 1 + sum(escrow.booking.seats_reserved or 1 for escrow in escrows)
    actual_cost = sum(item.amount_cents for item in items)
    share, remainder = divmod(actual_cost, participant_count)
    skipper_share = share + int(remainder > 0)
    remaining_extra_cents = max(0, remainder - 1)
    total_guests = 0
    refunds: list[int] = []
    for escrow in escrows:
        booking = escrow.booking
        seats = booking.seats_reserved or 1
        days = booking.cost_share_days or 1
        cap = (booking.cost_share_daily_cap_cents or ledger.daily_cap_per_person_cents) * days
        extras = min(seats, remaining_extra_cents)
        remaining_extra_cents -= extras
        actual_guest_cost = min(cap, share) * seats + extras * int(share < cap)
        prepaid = escrow.base_amount_cents or 0
        contribution = min(prepaid, actual_guest_cost)
        total_guests += contribution
        refunds.append(prepaid - contribution)
    ledger.actual_cost_cents = actual_cost
    ledger.participant_count = participant_count
    ledger.skipper_equal_share_cents = skipper_share
    ledger.skipper_contribution_cents = actual_cost - total_guests
    ledger.cap_respected = True
    ledger.skipper_share_included = True
    ledger.settled_at = utc_now()
    return refunds


def invoice_totals(gross_amount_cents: int) -> dict[str, int]:
    vat = round_ratio(gross_amount_cents * DEMO_VAT_RATE_BPS, 10_000 + DEMO_VAT_RATE_BPS)
    return {
        "gross_amount_cents": gross_amount_cents,
        "net_amount_cents": gross_amount_cents - vat,
        "vat_amount_cents": vat,
        "vat_rate_bps": DEMO_VAT_RATE_BPS,
    }


def generate_invoice(db: Session, escrow: EscrowAuthorization, offer: Offer) -> Invoice:
    if offer.legal_mode != LegalMode.commercial_charter:
        raise OfferValidationError("Mode A forbids commercial invoices.")
    invoice = db.get(Invoice, escrow.booking_id)
    if invoice is not None:
        return invoice
    if escrow.base_amount_cents is None or escrow.status != EscrowStatus.paid_out:
        raise OfferValidationError("A paid-out commercial booking is required to issue an invoice.")
    invoice = Invoice(
        booking_id=escrow.booking_id,
        number=f"SIM-{escrow.booking_id}",
        lines=[
            InvoiceLine(
                description="Charter or seat fare (VAT included)",
                **invoice_totals(escrow.base_amount_cents),
            )
        ],
    )
    db.add(invoice)
    db.flush()
    return invoice
