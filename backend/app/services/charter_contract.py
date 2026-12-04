from hashlib import sha256

from app.models.booking import Booking, EscrowAuthorization
from app.models.enums import LegalMode
from app.models.offer import Offer
from app.models.trust import Contract


def draft_contract(booking: Booking, offer: Offer, escrow: EscrowAuthorization) -> Contract:
    currency = offer.currency
    itinerary = (
        f"Charter dates: {booking.start_date} to {booking.end_date}"
        if booking.start_date and booking.end_date
        else f"Voyage leg: {booking.voyage_leg_id or 'not recorded'}"
    )
    terms = "\n".join(
        [
            "NaviBoat Mode B charter agreement (version 1)",
            f"Booking: {booking.id}",
            f"Offer: {offer.title} ({offer.id})",
            f"Guest: {booking.guest_name} ({booking.guest_user_id or 'no account on record'})",
            f"Host account: {offer.owner_id or 'no account on record'}",
            itinerary,
            f"Berths reserved: {booking.seats_reserved or 'whole boat or not recorded'}",
            f"Authorized total: {escrow.authorized_amount_cents} {currency} minor units",
            f"Separate deposit hold: {escrow.deposit_amount_cents or 0} {currency} minor units",
            "Weather clause: a BMS, named storm, or government warning affecting this itinerary "
            "can void an uncaptured authorization or refund eligible captured funds and release "
            "the deposit hold.",
            "Payments and deposit holds use NaviBoat’s simulated escrow.",
        ]
    )
    return Contract(
        booking_id=booking.id,
        legal_mode=LegalMode.commercial_charter.value,
        contract_sha256=sha256(terms.encode("utf-8")).hexdigest(),
        terms_text=terms,
        weather_clause_triggered=False,
    )
