"""Startup geo catalogue bootstrap."""

from __future__ import annotations

from pathlib import Path

import pytest
from app.ingest.blue_intelligence.bootstrap import ensure_geo_catalog
from app.models.geo import Eez, Mpa
from app.models.port import Port
from sqlalchemy import func, select

PARTNER = Path("/tmp/blue-intelligence-partner-api")
UNESCO = Path(__file__).resolve().parents[1] / "app" / "data" / "mpa" / "areas.geojson"


@pytest.mark.skipif(not PARTNER.is_dir(), reason="partner checkout required")
def test_bootstrap_imports_partner_counts(db_session, monkeypatch):
    from app.config import settings

    monkeypatch.setattr(settings, "environment", "production")
    monkeypatch.setattr(settings, "blue_intelligence_partner_snapshot", str(PARTNER))
    monkeypatch.setattr(
        "app.ingest.blue_intelligence.bootstrap.SessionLocal",
        lambda: db_session,
    )
    monkeypatch.setattr(db_session, "close", lambda: None)
    ensure_geo_catalog()

    marinas = db_session.scalar(
        select(func.count())
        .select_from(Port)
        .where(Port.is_marina.is_(True), Port.source_id.is_not(None))
    )
    eezs = db_session.scalar(select(func.count()).select_from(Eez))
    mpas = db_session.scalar(select(func.count()).select_from(Mpa).where(Mpa.is_public.is_(True)))
    assert marinas == 31_780
    assert eezs == 285
    assert mpas == 50
    assert UNESCO.is_file()
