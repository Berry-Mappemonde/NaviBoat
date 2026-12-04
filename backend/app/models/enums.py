import enum


class OfferType(str, enum.Enum):
    bareboat = "bareboat"
    skippered_charter = "skippered_charter"
    cabin = "cabin"
    voyage_leg = "voyage_leg"


class LegalMode(str, enum.Enum):
    co_navigation = "co_navigation"  # Mode A — cost_share in ADR naming
    commercial_charter = "commercial_charter"  # Mode B

    @property
    def adr_alias(self) -> str:
        if self == LegalMode.co_navigation:
            return "cost_share"
        return "commercial"


class BookingStatus(str, enum.Enum):
    pending = "pending"
    confirmed = "confirmed"
    cancelled = "cancelled"
    completed = "completed"
    voided = "voided"
    refunded = "refunded"


class EscrowStatus(str, enum.Enum):
    authorized = "authorized"
    capture_scheduled = "capture_scheduled"
    captured = "captured"
    payout_pending = "payout_pending"
    paid_out = "paid_out"
    voided = "voided"
    disputed = "disputed"
    refunded = "refunded"


class CaptureTrigger(str, enum.Enum):
    leg_departure = "leg_departure"
    leg_arrival = "leg_arrival"
    checkin = "checkin"


class UserRole(str, enum.Enum):
    guest = "guest"
    crew = "crew"
    captain = "captain"
    owner = "owner"
    ops_compliance = "ops_compliance"
    finance = "finance"
    admin = "admin"
