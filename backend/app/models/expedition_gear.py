"""Sandbox pledges that fund one expedition gear item. Channel3 is never paid."""

from datetime import datetime

from sqlalchemy import BigInteger, CheckConstraint, DateTime, String
from sqlalchemy.orm import Mapped, mapped_column

from app.database import Base
from app.time_utils import utc_now


class ExpeditionGearPledge(Base):
    __tablename__ = "expedition_gear_pledges"
    __table_args__ = (
        CheckConstraint("amount_minor > 0", name="ck_expedition_gear_pledge_amount"),
        CheckConstraint(
            "status IN ('pending', 'captured')",
            name="ck_expedition_gear_pledge_status",
        ),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    project_id: Mapped[str] = mapped_column(String(128), index=True)
    currency: Mapped[str] = mapped_column(String(3))
    amount_minor: Mapped[int] = mapped_column(BigInteger)
    status: Mapped[str] = mapped_column(String(16), default="pending")
    paypal_order_id: Mapped[str | None] = mapped_column(String(64), unique=True)
    paypal_capture_id: Mapped[str | None] = mapped_column(String(64))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utc_now)
