from datetime import datetime, timedelta

from sqlalchemy import BigInteger, Boolean, DateTime, ForeignKey, String, Text
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.database import Base
from app.models.enums import LegalMode, OfferType
from app.money import cents_to_eur
from app.time_utils import utc_now


class Offer(Base):
    """Unified Listing/Offer per ADR-001."""

    __tablename__ = "offers"

    id: Mapped[str] = mapped_column(String(64), primary_key=True)
    offer_type: Mapped[OfferType] = mapped_column(nullable=False, index=True)
    legal_mode: Mapped[LegalMode] = mapped_column(nullable=False, index=True)
    title: Mapped[str] = mapped_column(String(512), nullable=False)
    description: Mapped[str | None] = mapped_column(Text, nullable=True)

    origin_port_id: Mapped[str | None] = mapped_column(ForeignKey("ports.id"), nullable=True)
    dest_port_id: Mapped[str | None] = mapped_column(ForeignKey("ports.id"), nullable=True)
    voyage_id: Mapped[str | None] = mapped_column(ForeignKey("voyages.id"), nullable=True)
    voyage_leg_id: Mapped[str | None] = mapped_column(
        ForeignKey("voyage_legs.id"), nullable=True, unique=True
    )

    base_amount_cents: Mapped[int] = mapped_column(BigInteger, nullable=False)
    currency: Mapped[str] = mapped_column(String(3), default="EUR")

    owner_id: Mapped[str | None] = mapped_column(ForeignKey("users.id"), index=True)
    vessel_id: Mapped[str | None] = mapped_column(ForeignKey("vessels.id"))
    skipper_credential_id: Mapped[str | None] = mapped_column(ForeignKey("skipper_credentials.id"))
    insurance_policy_id: Mapped[str | None] = mapped_column(ForeignKey("insurance_policies.id"))
    published_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))

    # Mode A — co-navigation
    daily_cost_cap_per_person_cents: Mapped[int | None] = mapped_column(BigInteger, nullable=True)
    zero_profit_acknowledged: Mapped[bool] = mapped_column(Boolean, default=False)
    skipper_equal_share: Mapped[bool] = mapped_column(Boolean, default=False)
    commercial_invoice_requested: Mapped[bool] = mapped_column(Boolean, default=False)

    # Mode B — commercial
    nuc_flag: Mapped[bool | None] = mapped_column(Boolean, nullable=True)
    skipper_credential: Mapped[str | None] = mapped_column(String(128), nullable=True)
    passenger_liability_insurance_ref: Mapped[str | None] = mapped_column(
        String(256), nullable=True
    )
    deposit_amount_cents: Mapped[int | None] = mapped_column(BigInteger, nullable=True)

    is_active: Mapped[bool] = mapped_column(Boolean, default=True)
    # expedition: Berry enquiries on an illustrative planning route. example: labelled illustration.
    # publisher: an account created the row. The seed never rewrites these fields.
    catalog_kind: Mapped[str] = mapped_column(
        String(16), nullable=False, default="publisher", server_default="publisher"
    )
    price_on_request: Mapped[bool] = mapped_column(
        Boolean, nullable=False, default=False, server_default="false"
    )
    price_source: Mapped[str | None] = mapped_column(Text, nullable=True)
    stage_leg_id: Mapped[str | None] = mapped_column(
        ForeignKey("voyage_legs.id"), nullable=True, index=True
    )
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utc_now)

    voyage_leg: Mapped["VoyageLeg | None"] = relationship(
        back_populates="offer", foreign_keys=[voyage_leg_id]
    )
    stage_leg: Mapped["VoyageLeg | None"] = relationship(foreign_keys=[stage_leg_id], viewonly=True)
    cost_share_ledger: Mapped["CostShareLedger | None"] = relationship(
        back_populates="offer", uselist=False
    )
    bookings: Mapped[list["Booking"]] = relationship(back_populates="offer")

    @property
    def has_host(self) -> bool:
        return self.owner_id is not None

    @property
    def base_amount_eur(self) -> float:
        return cents_to_eur(self.base_amount_cents)

    @property
    def cost_share_days(self) -> int:
        leg = self.voyage_leg
        if leg is None or leg.departure_at is None or leg.arrival_eta is None:
            return 1
        duration = leg.arrival_eta - leg.departure_at
        return max(1, duration.days + int(duration > timedelta(days=duration.days)))

    @property
    def checkout_base_amount_cents(self) -> int:
        if self.price_on_request:
            return 0
        if (
            self.legal_mode == LegalMode.co_navigation
            and self.daily_cost_cap_per_person_cents is not None
        ):
            return min(
                self.base_amount_cents, self.daily_cost_cap_per_person_cents * self.cost_share_days
            )
        return self.base_amount_cents

    @property
    def daily_cost_cap_per_person_eur(self) -> float | None:
        if self.daily_cost_cap_per_person_cents is None:
            return None
        return cents_to_eur(self.daily_cost_cap_per_person_cents)

    @property
    def deposit_amount_eur(self) -> float | None:
        if self.deposit_amount_cents is None:
            return None
        return cents_to_eur(self.deposit_amount_cents)


class CostShareLedger(Base):
    """Mode A only — caisse de bord tracking."""

    __tablename__ = "cost_share_ledgers"

    id: Mapped[int] = mapped_column(primary_key=True, autoincrement=True)
    offer_id: Mapped[str] = mapped_column(ForeignKey("offers.id"), unique=True, nullable=False)
    daily_cap_per_person_cents: Mapped[int] = mapped_column(BigInteger, nullable=False)
    cap_respected: Mapped[bool] = mapped_column(Boolean, default=True)
    skipper_share_included: Mapped[bool] = mapped_column(Boolean, default=True)
    settled_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    participant_count: Mapped[int | None]
    actual_cost_cents: Mapped[int | None] = mapped_column(BigInteger)
    skipper_equal_share_cents: Mapped[int | None] = mapped_column(BigInteger)
    skipper_contribution_cents: Mapped[int | None] = mapped_column(BigInteger)
    items_json: Mapped[str | None] = mapped_column(Text, nullable=True)

    offer: Mapped["Offer"] = relationship(back_populates="cost_share_ledger")

    @property
    def daily_cap_per_person_eur(self) -> float:
        return cents_to_eur(self.daily_cap_per_person_cents)


from app.models.booking import Booking  # noqa: E402
from app.models.voyage import VoyageLeg  # noqa: E402
