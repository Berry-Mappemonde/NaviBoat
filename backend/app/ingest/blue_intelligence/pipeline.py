"""Orchestrates Blue Intelligence GeoJSON ingest and spatial link rebuild."""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path

from sqlalchemy import func, select, text
from sqlalchemy.orm import Session

from app.ingest.blue_intelligence.config import EntityKind, expectations_for_mode
from app.ingest.blue_intelligence.intersections import recompute_port_eez, recompute_port_mpa
from app.ingest.blue_intelligence.loader import (
    upsert_eez_geojson,
    upsert_marina_geojson,
    upsert_mpa_geojson,
    upsert_port_geojson,
)
from app.models.geo import Eez, Mpa
from app.models.port import Port


class IngestCountMismatchError(RuntimeError):
    """Raised when strict-mode row counts do not match the reference catalog."""


@dataclass
class IngestPaths:
    marinas: Path | None = None
    ports_of_entry: Path | None = None
    mpas: Path | None = None
    eezs: Path | None = None


@dataclass
class IngestResult:
    marina_count: int
    mpa_count: int
    eez_count: int
    port_mpa_links: int
    port_eez_links: int


def _assert_strict_counts(session: Session, expectations) -> None:
    marina_q = (
        select(func.count())
        .select_from(Port)
        .where(Port.is_marina.is_(True), Port.source_id.is_not(None))
    )
    marina_count = session.scalar(marina_q)
    mpa_count = session.scalar(select(func.count()).select_from(Mpa).where(Mpa.is_public.is_(True)))
    eez_count = session.scalar(select(func.count()).select_from(Eez))
    errors: list[str] = []
    if marina_count != expectations.marinas:
        errors.append(f"marinas: expected {expectations.marinas}, got {marina_count}")
    if mpa_count != expectations.mpas:
        errors.append(f"mpas: expected {expectations.mpas}, got {mpa_count}")
    if eez_count != expectations.eezs:
        errors.append(f"eezs: expected {expectations.eezs}, got {eez_count}")
    if errors:
        raise IngestCountMismatchError("; ".join(errors))


def run_ingest(
    session: Session,
    paths: IngestPaths,
    *,
    source_version: str,
    strict: bool = False,
    sample: bool = True,
    recompute_links: bool = True,
) -> IngestResult:
    """Load GeoJSON layers, optionally enforce reference counts, rebuild spatial links."""
    expectations = expectations_for_mode(strict=strict, sample=sample)

    port_mpa_links = 0
    port_eez_links = 0
    try:
        if session.get_bind().dialect.name == "postgresql":
            session.execute(text("SELECT pg_advisory_xact_lock(964201488)"))
        if paths.mpas:
            upsert_mpa_geojson(
                session, paths.mpas, source_version=source_version, strict_mode=strict
            )
        if paths.eezs:
            upsert_eez_geojson(
                session, paths.eezs, source_version=source_version, strict_mode=strict
            )
        if paths.marinas:
            upsert_marina_geojson(
                session, paths.marinas, source_version=source_version, strict_mode=strict
            )
        if paths.ports_of_entry:
            upsert_port_geojson(
                session,
                paths.ports_of_entry,
                source_version=source_version,
                entity_kind=EntityKind.PORTS_OF_ENTRY,
                strict_mode=strict,
            )
        if expectations:
            _assert_strict_counts(session, expectations)
        if recompute_links:
            port_mpa_links = recompute_port_mpa(session)
            port_eez_links = recompute_port_eez(session)
        session.commit()
    except Exception:
        session.rollback()
        raise

    marina_q = (
        select(func.count())
        .select_from(Port)
        .where(Port.is_marina.is_(True), Port.source_id.is_not(None))
    )
    marina_count = session.scalar(marina_q) or 0
    mpa_count = (
        session.scalar(select(func.count()).select_from(Mpa).where(Mpa.is_public.is_(True))) or 0
    )
    eez_count = session.scalar(select(func.count()).select_from(Eez)) or 0

    return IngestResult(
        marina_count=marina_count,
        mpa_count=mpa_count,
        eez_count=eez_count,
        port_mpa_links=port_mpa_links,
        port_eez_links=port_eez_links,
    )
