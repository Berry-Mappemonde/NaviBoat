"""Load the public Blue Intelligence catalogue when the database has no geo rows.

Production keeps offers in Postgres but never ran the manual ingest CLI. This
module downloads the read-only partner snapshot (or uses a local checkout) once,
imports marinas, ports of entry, EEZs and the committed public MPA layer
(94 ProtectedSeas Brittany contours and 50 UNESCO sites), then
rebuilds spatial links. It is idempotent when ingested marina and EEZ counts
are already present.
"""

from __future__ import annotations

import logging
import shutil
import tempfile
from pathlib import Path

import httpx
from sqlalchemy import func, select

from app.config import settings
from app.database import SessionLocal
from app.ingest.blue_intelligence.loader import upsert_mpa_geojson
from app.ingest.blue_intelligence.pipeline import IngestPaths, run_ingest
from app.models.geo import Eez, Mpa
from app.models.port import Port

logger = logging.getLogger(__name__)

PARTNER_OWNER = "Berry-Mappemonde"
PARTNER_REPO = "blue-intelligence-partner-api"
DEFAULT_PARTNER_COMMIT = "4ecd3cdeb8e07a34c864dc938e8b8dbe03bc1cc1"
MPA_SNAPSHOT = Path(__file__).resolve().parents[2] / "data" / "mpa" / "areas.geojson"
MPA_SOURCE_VERSION = "mpa-public-2026-12-07"
PARTNER_LAYERS = ("marinas.geojson", "ports_of_entry.geojson", "eez_v12.geojson")


def _partner_data_dir() -> Path:
    configured = settings.blue_intelligence_partner_snapshot
    if configured:
        root = Path(configured).expanduser()
        data = root / "data" if root.is_dir() and (root / "data").is_dir() else root
        if not all((data / name).is_file() for name in PARTNER_LAYERS):
            raise FileNotFoundError(f"Incomplete Blue Intelligence snapshot under {data}")
        return data

    commit = settings.blue_intelligence_partner_commit or DEFAULT_PARTNER_COMMIT
    staging = Path(tempfile.mkdtemp(prefix="naviboat-bi-"))
    base = f"https://raw.githubusercontent.com/{PARTNER_OWNER}/{PARTNER_REPO}/{commit}/data"
    with httpx.Client(timeout=120.0, follow_redirects=True) as client:
        for name in PARTNER_LAYERS:
            response = client.get(f"{base}/{name}")
            response.raise_for_status()
            (staging / name).write_bytes(response.content)
    return staging


def _needs_partner_ingest(session) -> bool:
    marina_count = session.scalar(
        select(func.count())
        .select_from(Port)
        .where(Port.is_marina.is_(True), Port.source_id.is_not(None))
    )
    eez_count = session.scalar(select(func.count()).select_from(Eez))
    return not marina_count or not eez_count


def _needs_mpa_ingest(session) -> bool:
    public_mpas = session.scalar(
        select(func.count()).select_from(Mpa).where(Mpa.is_public.is_(True))
    )
    return not public_mpas


def ensure_geo_catalog() -> None:
    """Import partner marinas, POE, EEZs and the public MPA layer when counts are zero."""
    if settings.environment == "test":
        return
    session = SessionLocal()
    staging: Path | None = None
    try:
        needs_partner = _needs_partner_ingest(session)
        needs_mpa = _needs_mpa_ingest(session)
        if not needs_partner and not needs_mpa:
            return

        source_version = settings.blue_intelligence_partner_commit or DEFAULT_PARTNER_COMMIT

        if needs_partner:
            data_dir = _partner_data_dir()
            if not settings.blue_intelligence_partner_snapshot:
                staging = data_dir
            result = run_ingest(
                session,
                IngestPaths(
                    marinas=data_dir / "marinas.geojson",
                    ports_of_entry=data_dir / "ports_of_entry.geojson",
                    eezs=data_dir / "eez_v12.geojson",
                ),
                source_version=source_version,
                strict=False,
                sample=True,
                recompute_links=True,
            )
            logger.info(
                "Blue Intelligence ingest: marinas=%s eezs=%s port_eez=%s",
                result.marina_count,
                result.eez_count,
                result.port_eez_links,
            )

        if needs_mpa and MPA_SNAPSHOT.is_file():
            upsert_mpa_geojson(
                session,
                MPA_SNAPSHOT,
                source_version=MPA_SOURCE_VERSION,
                strict_mode=False,
            )
            session.commit()
            logger.info("Public MPA ingest from %s", MPA_SNAPSHOT.name)
    except Exception:
        session.rollback()
        logger.exception("Geo catalogue bootstrap failed; map counts may stay at zero")
    finally:
        session.close()
        if staging is not None:
            shutil.rmtree(staging, ignore_errors=True)
