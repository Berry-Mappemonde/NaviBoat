from datetime import date, datetime

from sqlalchemy import (
    BigInteger,
    Boolean,
    CheckConstraint,
    DateTime,
    ForeignKey,
    Index,
    Integer,
    String,
    false,
)
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.database import Base
from app.models.enums import BookingStatus, CaptureTrigger, EscrowStatus
from app.money import cents_to_eur
from app.time_utils import utc_now


class ModeADemoReservation(Base):
    """Confirmed assistant simulations, outside the passenger and escrow ledgers."""

    __tablename__ = "mode_a_demo_reservations"
    __table_args__ = (
        CheckConstraint("seats BETWEEN 1 AND 3", name="ck_mode_a_demo_seats"),
        CheckConstraint("total_amount_cents > 0", name="ck_mode_a_demo_total"),
    )

    id: Mapped[str] = mapped_column(String(64), primary_key=True)
    offer_id: Mapped[str] = mapped_column(ForeignKey("offers.id"))
    seats: Mapped[int] = mapped_column(Integer)
    total_amount_cents: Mapped[int] = mapped_column(BigInteger)
    simulated_reference: Mapped[str] = mapped_column(String(128))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utc_now)


demo_receipt_age_index = Index(
    "ix_mode_a_demo_reservations_created_at_id",
    ModeADemoReservation.created_at,
    ModeADemoReservation.id,
)


class Booking(Base):
    __tablename__ = "bookings"

    id: Mapped[str] = mapped_column(String(64), primary_key=True)
    offer_id: Mapped[str] = mapped_column(ForeignKey("offers.id"), nullable=False, index=True)
    guest_name: Mapped[str] = mapped_column(String(256), nullable=False)
    guest_user_id: Mapped[str | None] = mapped_column(ForeignKey("users.id"), index=True)
    instant_book: Mapped[bool] = mapped_column(Boolean, default=False, server_default=false())
    status: Mapped[BookingStatus] = mapped_column(default=BookingStatus.pending)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utc_now)

    start_date: Mapped[date | None]
    end_date: Mapped[date | None]
    voyage_leg_id: Mapped[str | None] = mapped_column(ForeignKey("voyage_legs.id"))
    seats_reserved: Mapped[int | None]
    access_token_hash: Mapped[str | None] = mapped_column(String(64))
    simulation: Mapped[bool] = mapped_column(Boolean, default=False, server_default=false())
    contract_reference: Mapped[str | None] = mapped_column(String(128))
    cost_share_days: Mapped[int | None]
    cost_share_daily_cap_cents: Mapped[int | None] = mapped_column(BigInteger)

    offer: Mapped["Offer"] = relationship(back_populates="bookings")
    escrow: Mapped["EscrowAuthorization | None"] = relationship(
        back_populates="booking", uselist=False
    )


class EscrowAuthorization(Base):
    """BI Escales–inspired: authorize at booking, capture on leg departure or arrival."""

    __tablename__ = "escrow_authorizations"

    id: Mapped[str] = mapped_column(String(64), primary_key=True)
    booking_id: Mapped[str] = mapped_column(ForeignKey("bookings.id"), unique=True, nullable=False)
    status: Mapped[EscrowStatus] = mapped_column(default=EscrowStatus.authorized)
    capture_trigger: Mapped[CaptureTrigger] = mapped_column(default=CaptureTrigger.leg_departure)
    authorized_amount_cents: Mapped[int] = mapped_column(BigInteger, nullable=False)
    base_amount_cents: Mapped[int | None] = mapped_column(BigInteger)
    psp_fee_cents: Mapped[int | None] = mapped_column(BigInteger)
    naviboat_fee_cents: Mapped[int | None] = mapped_column(BigInteger)
    deposit_amount_cents: Mapped[int | None] = mapped_column(BigInteger)
    provider_reference: Mapped[str | None] = mapped_column(String(128))
    deposit_reference: Mapped[str | None] = mapped_column(String(128))
    deposit_released_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    regularization_cents: Mapped[int] = mapped_column(BigInteger, default=0, server_default="0")
    capture_scheduled_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    payout_pending_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    captured_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    released_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)

    booking: Mapped["Booking"] = relationship(back_populates="escrow")

    @property
    def authorized_amount_eur(self) -> float:
        return cents_to_eur(self.authorized_amount_cents)


from app.models.offer import Offer  # noqa: E402
