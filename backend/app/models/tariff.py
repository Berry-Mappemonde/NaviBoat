from datetime import datetime

from sqlalchemy import Boolean, DateTime, Float, String
from sqlalchemy.orm import Mapped, mapped_column

from app.database import Base


class TariffConfig(Base):
    """Platform fee and PSP pass-through settings (no hard-coded fees in controllers)."""

    __tablename__ = "tariff_config"

    id: Mapped[int] = mapped_column(primary_key=True, autoincrement=True)
    naviboat_fee_amount: Mapped[float] = mapped_column(Float, default=0.01)
    naviboat_fee_currency: Mapped[str] = mapped_column(String(3), default="EUR")
    psp_fee_passthrough: Mapped[bool] = mapped_column(Boolean, default=True)
    psp_fee_percent: Mapped[float] = mapped_column(Float, default=0.029)
    psp_fee_fixed: Mapped[float] = mapped_column(Float, default=0.25)
    effective_from: Mapped[datetime] = mapped_column(DateTime, default=datetime.utcnow)
    effective_to: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)
