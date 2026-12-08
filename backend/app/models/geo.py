"""Blue Intelligence geospatial reference tables (MPAs, EEZs, ingest tracking)."""

from __future__ import annotations

from datetime import datetime
from typing import TYPE_CHECKING, Any

from sqlalchemy import (
    BigInteger,
    DateTime,
    ForeignKey,
    Integer,
    String,
    Text,
    UniqueConstraint,
    false,
)
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.database import Base
from app.models.geo_types import WktGeometry
from app.time_utils import utc_now


class Mpa(Base):
    """Marine protected area polygon from Blue Intelligence."""

    __tablename__ = "mpas"

    id: Mapped[str] = mapped_column(String(64), primary_key=True)
    source_id: Mapped[str] = mapped_column(String(128), nullable=False, unique=True)
    name: Mapped[str] = mapped_column(String(512), nullable=False)
    source_version: Mapped[str] = mapped_column(String(64), nullable=False)
    # Null when the publisher retains the contour. Attributes stay on the row.
    geom: Mapped[Any | None] = mapped_column(WktGeometry("MULTIPOLYGON", srid=4326), nullable=True)
    properties_json: Mapped[str | None] = mapped_column(Text, nullable=True)
    source: Mapped[str] = mapped_column(
        String(32), nullable=False, default="blue-intelligence", server_default="blue-intelligence"
    )
    contour_withheld: Mapped[bool] = mapped_column(default=False, server_default=false())

    is_public: Mapped[bool] = mapped_column(default=False, server_default=false())

    port_links: Mapped[list[PortMpa]] = relationship(back_populates="mpa")


class Eez(Base):
    """Exclusive economic zone polygon from Blue Intelligence."""

    __tablename__ = "eezs"

    id: Mapped[str] = mapped_column(String(64), primary_key=True)
    source_id: Mapped[str] = mapped_column(String(128), nullable=False, unique=True)
    name: Mapped[str] = mapped_column(String(512), nullable=False)
    source_version: Mapped[str] = mapped_column(String(64), nullable=False)
    geom: Mapped[Any] = mapped_column(WktGeometry("MULTIPOLYGON", srid=4326), nullable=False)
    properties_json: Mapped[str | None] = mapped_column(Text, nullable=True)

    port_links: Mapped[list[PortEez]] = relationship(back_populates="eez")


class PortMpa(Base):
    """Precomputed port–MPA spatial association."""

    __tablename__ = "port_mpa"
    __table_args__ = (UniqueConstraint("port_id", "mpa_id", name="uq_port_mpa"),)

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    port_id: Mapped[str] = mapped_column(String(64), ForeignKey("ports.id"), nullable=False)
    mpa_id: Mapped[str] = mapped_column(String(64), ForeignKey("mpas.id"), nullable=False)
    computed_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)

    port: Mapped[Port] = relationship()  # type: ignore[name-defined]
    mpa: Mapped[Mpa] = relationship(back_populates="port_links")


class PortEez(Base):
    """Precomputed port–EEZ spatial association."""

    __tablename__ = "port_eez"
    __table_args__ = (UniqueConstraint("port_id", "eez_id", name="uq_port_eez"),)

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    port_id: Mapped[str] = mapped_column(String(64), ForeignKey("ports.id"), nullable=False)
    eez_id: Mapped[str] = mapped_column(String(64), ForeignKey("eezs.id"), nullable=False)
    computed_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)

    port: Mapped[Port] = relationship()  # type: ignore[name-defined]
    eez: Mapped[Eez] = relationship(back_populates="port_links")


class GeoIngestRun(Base):
    """Audit row for one Blue Intelligence ingest execution."""

    __tablename__ = "geo_ingest_runs"

    id: Mapped[str] = mapped_column(String(64), primary_key=True)
    source_version: Mapped[str] = mapped_column(String(64), nullable=False)
    entity_kind: Mapped[str] = mapped_column(String(32), nullable=False)
    record_count: Mapped[int] = mapped_column(BigInteger, nullable=False)
    checksum_sha256: Mapped[str] = mapped_column(String(64), nullable=False)
    ingested_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, default=utc_now
    )
    strict_mode: Mapped[bool] = mapped_column(default=False)
    is_public: Mapped[bool] = mapped_column(default=False, server_default=false())


if TYPE_CHECKING:
    from app.models.port import Port
