"""Blue Intelligence geospatial ingest tests (SQLite and optional PostGIS)."""

from __future__ import annotations

from pathlib import Path

import pytest
from app.ingest.blue_intelligence.loader import upsert_eez_geojson, upsert_mpa_geojson
from app.ingest.blue_intelligence.pipeline import IngestCountMismatchError, IngestPaths, run_ingest
from app.ingest.blue_intelligence.validation import (
    GeometryValidationError,
    validate_feature_geometry,
)
from app.models.geo import Eez, Mpa, PortEez, PortMpa
from sqlalchemy import func, select

FIXTURES = Path(__file__).resolve().parent / "fixtures"


def test_invalid_geometry_rejected():
    with pytest.raises(GeometryValidationError):
        validate_feature_geometry(
            {"type": "Point", "coordinates": [200.0, 0.0]},
        )


def test_idempotent_mpa_reingest(db_session):
    path = FIXTURES / "bi_sample_mpa.geojson"
    upsert_mpa_geojson(db_session, path, source_version="v1", strict_mode=False)
    db_session.commit()
    first = db_session.scalar(select(func.count()).select_from(Mpa))
    upsert_mpa_geojson(db_session, path, source_version="v2", strict_mode=False)
    db_session.commit()
    second = db_session.scalar(select(func.count()).select_from(Mpa))
    assert first == 2
    assert second == 2
    rows = db_session.scalars(select(Mpa)).all()
    assert all(row.source_version == "v2" for row in rows)


def test_port_spatial_links(db_session):
    paths = IngestPaths(
        mpas=FIXTURES / "bi_sample_mpa.geojson",
        eezs=FIXTURES / "bi_sample_eez.geojson",
        marinas=FIXTURES / "bi_sample_marina.geojson",
    )
    result = run_ingest(
        db_session,
        paths,
        source_version="test-fixture",
        strict=False,
        sample=True,
        recompute_links=True,
    )
    assert result.mpa_count == 2
    assert result.eez_count == 1
    assert result.port_mpa_links >= 1
    assert result.port_eez_links >= 1
    assert db_session.scalar(select(func.count()).select_from(PortMpa)) >= 1
    assert db_session.scalar(select(func.count()).select_from(PortEez)) >= 1


def test_strict_count_guard_fails_on_fixture(db_session):
    paths = IngestPaths(mpas=FIXTURES / "bi_sample_mpa.geojson")
    with pytest.raises(IngestCountMismatchError):
        run_ingest(
            db_session,
            paths,
            source_version="strict-fail",
            strict=True,
            sample=False,
            recompute_links=False,
        )


def test_catalog_stats_live_counts(client, db_session):
    paths = IngestPaths(
        mpas=FIXTURES / "bi_sample_mpa.geojson",
        eezs=FIXTURES / "bi_sample_eez.geojson",
    )
    run_ingest(
        db_session,
        paths,
        source_version="stats-test",
        strict=False,
        sample=True,
        recompute_links=False,
    )
    r = client.get("/api/ports/catalog/stats")
    assert r.status_code == 200
    body = r.json()
    assert body["marinas_reference_count"] == 31780
    assert body["ingested_counts"]["mpas"] == 2
    assert body["ingested_counts"]["eezs"] == 1
    assert body["reference_catalog"]["mpas"] == 4195
    assert len(body["last_geo_ingest_runs"]) >= 1


def test_eez_idempotent(db_session):
    path = FIXTURES / "bi_sample_eez.geojson"
    upsert_eez_geojson(db_session, path, source_version="v1", strict_mode=False)
    db_session.commit()
    upsert_eez_geojson(db_session, path, source_version="v2", strict_mode=False)
    db_session.commit()
    assert db_session.scalar(select(func.count()).select_from(Eez)) == 1
    row = db_session.scalar(select(Eez))
    assert row is not None
    assert row.source_version == "v2"
