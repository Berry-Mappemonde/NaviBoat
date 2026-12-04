from sqlalchemy import Float, String
from sqlalchemy.orm import Mapped, mapped_column

from app.database import Base


class Port(Base):
    """Marina/port reference (Blue Intelligence–compatible fields for MVP)."""

    __tablename__ = "ports"

    id: Mapped[str] = mapped_column(String(64), primary_key=True)
    name: Mapped[str] = mapped_column(String(256), nullable=False, index=True)
    source_id: Mapped[str | None] = mapped_column(String(128), unique=True, index=True)
    source_version: Mapped[str | None] = mapped_column(String(64))
    country_code: Mapped[str] = mapped_column(String(2), nullable=False)
    latitude: Mapped[float] = mapped_column(Float, nullable=False)
    longitude: Mapped[float] = mapped_column(Float, nullable=False)
    # PostgreSQL derives its indexed geometry from latitude and longitude.
    region: Mapped[str | None] = mapped_column(String(128), nullable=True)
    is_marina: Mapped[bool] = mapped_column(default=True)
