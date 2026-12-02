from datetime import datetime

from sqlalchemy import Boolean, Float, ForeignKey, String, Text
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.database import Base
from app.models.enums import LegalMode, OfferType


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

    base_amount_eur: Mapped[float] = mapped_column(Float, nullable=False)
    currency: Mapped[str] = mapped_column(String(3), default="EUR")

    # Mode A — co-navigation
    daily_cost_cap_per_person_eur: Mapped[float | None] = mapped_column(Float, nullable=True)
    zero_profit_acknowledged: Mapped[bool] = mapped_column(Boolean, default=False)
    skipper_equal_share: Mapped[bool] = mapped_column(Boolean, default=False)

    # Mode B — commercial
    nuc_flag: Mapped[bool | None] = mapped_column(Boolean, nullable=True)
    skipper_credential: Mapped[str | None] = mapped_column(String(128), nullable=True)
    passenger_liability_insurance_ref: Mapped[str | None] = mapped_column(
        String(256), nullable=True
    )
    deposit_amount_eur: Mapped[float | None] = mapped_column(Float, nullable=True)

    is_active: Mapped[bool] = mapped_column(Boolean, default=True)
    created_at: Mapped[datetime] = mapped_column(default=datetime.utcnow)

    voyage_leg: Mapped["VoyageLeg | None"] = relationship(back_populates="offer")
    cost_share_ledger: Mapped["CostShareLedger | None"] = relationship(
        back_populates="offer", uselist=False
    )
    bookings: Mapped[list["Booking"]] = relationship(back_populates="offer")


class CostShareLedger(Base):
    """Mode A only — caisse de bord tracking."""

    __tablename__ = "cost_share_ledgers"

    id: Mapped[int] = mapped_column(primary_key=True, autoincrement=True)
    offer_id: Mapped[str] = mapped_column(ForeignKey("offers.id"), unique=True, nullable=False)
    daily_cap_per_person_eur: Mapped[float] = mapped_column(Float, nullable=False)
    cap_respected: Mapped[bool] = mapped_column(Boolean, default=True)
    skipper_share_included: Mapped[bool] = mapped_column(Boolean, default=True)
    items_json: Mapped[str | None] = mapped_column(Text, nullable=True)

    offer: Mapped["Offer"] = relationship(back_populates="cost_share_ledger")


from app.models.booking import Booking  # noqa: E402
from app.models.voyage import VoyageLeg  # noqa: E402
