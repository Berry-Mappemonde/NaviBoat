from datetime import date, datetime
from typing import Any

from geoalchemy2 import Geography
from sqlalchemy import JSON, Boolean, Date, DateTime, Float, ForeignKey, Integer, String, Text
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.database import Base
from app.time_utils import utc_now


class Voyage(Base):
    __tablename__ = "voyages"

    id: Mapped[str] = mapped_column(String(64), primary_key=True)
    title: Mapped[str] = mapped_column(String(512), nullable=False)
    showcase_flag: Mapped[bool] = mapped_column(Boolean, default=False)
    total_distance_nm: Mapped[float | None] = mapped_column(Float, nullable=True)
    departure_date: Mapped[date | None] = mapped_column(Date, nullable=True)
    crew_size: Mapped[int | None] = mapped_column(Integer, nullable=True)
    planned_route_note: Mapped[str | None] = mapped_column(Text, nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utc_now)

    naviguide_state: Mapped[dict[str, Any] | None] = mapped_column(JSON(none_as_null=True))

    legs: Mapped[list["VoyageLeg"]] = relationship(
        back_populates="voyage", order_by="VoyageLeg.leg_index"
    )


class VoyageLeg(Base):
    __tablename__ = "voyage_legs"

    id: Mapped[str] = mapped_column(String(64), primary_key=True)
    voyage_id: Mapped[str] = mapped_column(ForeignKey("voyages.id"), nullable=False, index=True)
    leg_index: Mapped[int] = mapped_column(Integer, nullable=False)
    origin_port_id: Mapped[str] = mapped_column(ForeignKey("ports.id"), nullable=False)
    dest_port_id: Mapped[str] = mapped_column(ForeignKey("ports.id"), nullable=False)
    departure_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)
    arrival_eta: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)
    distance_nm: Mapped[float | None] = mapped_column(Float, nullable=True)
    berths_total: Mapped[int] = mapped_column(Integer, default=1)
    berths_left: Mapped[int] = mapped_column(Integer, default=1)

    route: Mapped[Any | None] = mapped_column(
        Geography("LINESTRING", srid=4326, spatial_index=False).with_variant(Text(), "sqlite")
    )
    weather_window_json: Mapped[dict | list | str | None] = mapped_column(JSON(none_as_null=True))
    formalities_json: Mapped[dict | list | str | None] = mapped_column(JSON(none_as_null=True))
    mpa_eez_alerts_json: Mapped[dict[str, Any] | None] = mapped_column(JSON(none_as_null=True))
    source_distance_nm: Mapped[int | None] = mapped_column(Integer)

    voyage: Mapped["Voyage"] = relationship(back_populates="legs")
    offer: Mapped["Offer | None"] = relationship(
        back_populates="voyage_leg",
        foreign_keys="Offer.voyage_leg_id",
        uselist=False,
    )
    stage_offers: Mapped[list["Offer"]] = relationship(
        foreign_keys="Offer.stage_leg_id",
        viewonly=True,
    )


# Import after class definitions for relationship typing
from app.models.offer import Offer  # noqa: E402
