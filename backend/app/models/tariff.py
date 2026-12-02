from datetime import datetime

from sqlalchemy import BigInteger, Boolean, DateTime, Float, String
from sqlalchemy.orm import Mapped, mapped_column

from app.database import Base
from app.money import cents_to_eur
from app.time_utils import utc_now


class TariffConfig(Base):
    """Platform fee and PSP pass-through settings (no hard-coded fees in controllers)."""

    __tablename__ = "tariff_config"

    id: Mapped[int] = mapped_column(primary_key=True, autoincrement=True)
    naviboat_fee_cents: Mapped[int] = mapped_column(BigInteger, default=1)
    naviboat_fee_currency: Mapped[str] = mapped_column(String(3), default="EUR")
    psp_fee_passthrough: Mapped[bool] = mapped_column(Boolean, default=True)
    psp_fee_percent: Mapped[float] = mapped_column(Float, default=0.029)
    psp_fee_fixed_cents: Mapped[int] = mapped_column(BigInteger, default=25)
    effective_from: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utc_now)
    effective_to: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)

    @property
    def naviboat_fee_amount(self) -> float:
        return cents_to_eur(self.naviboat_fee_cents)

    @property
    def psp_fee_fixed(self) -> float:
        return cents_to_eur(self.psp_fee_fixed_cents)
