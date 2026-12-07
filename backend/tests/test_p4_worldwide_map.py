from __future__ import annotations

import math
import os
from pathlib import Path
from time import perf_counter

import pytest
from app.api.routes.geo import router
from app.database import engine_connect_args, get_db
from app.ingest.blue_intelligence.loader import upsert_eez_geojson, upsert_mpa_geojson
from app.ingest.blue_intelligence.pipeline import IngestPaths, run_ingest
from app.ingest.blue_intelligence.validation import GeometryValidationError
from app.models.geo import Eez, Mpa, PortEez, PortMpa
from app.models.port import Port
from fastapi import FastAPI
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, func, select
from sqlalchemy.orm import Session

FIXTURES = Path(__file__).resolve().parent / "fixtures"


def test_antimeridian_and_cluster_totals(client, db_session):
    for port_id, lon, lat in [
        ("west", 179.75, 10.0),
        ("east", -179.75, 10.0),
        ("east-nearby", -179.70, 10.01),
        ("outside", 0.0, 10.0),
        ("outside-latitude", 179.75, 40.0),
    ]:
        db_session.add(
            Port(id=port_id, longitude=lon, latitude=lat, name=port_id, country_code="XX")
        )
    db_session.commit()

    west_east = {"bbox": "179,9,-179,11"}
    points = client.get("/api/geo/ports", params={**west_east, "zoom": 8})
    assert points.status_code == 200
    assert [port["id"] for port in points.json()["ports"]] == ["east", "east-nearby", "west"]
    assert points.json()["clusters"] == []
    clusters = client.get("/api/geo/ports", params={**west_east, "zoom": 3})
    assert clusters.status_code == 200
    payload = clusters.json()
    assert payload["ports"] == []
    assert sorted(cluster["count"] for cluster in payload["clusters"]) == [1, 2]
    assert all(abs(cluster["longitude"]) > 179 for cluster in payload["clusters"])
    assert len(clusters.content) < 200_000


@pytest.mark.parametrize(
    "bbox",
    ["", "0,0,1", "nan,0,1,1", "0,0,inf,1", "0,0,181,1", "0,-91,1,1", "0,3,1,2", "180,0,-180,1"],
)
def test_invalid_bbox(client, bbox):
    assert client.get("/api/geo/ports", params={"bbox": bbox, "zoom": 7}).status_code == 422


def seed_context(db_session):
    paths = IngestPaths(
        marinas=FIXTURES / "bi_sample_marina.geojson",
        mpas=FIXTURES / "bi_sample_mpa.geojson",
        eezs=FIXTURES / "bi_sample_eez.geojson",
    )
    first = run_ingest(db_session, paths, source_version="test-fixture")
    link_ids = {
        model: db_session.scalars(select(model.id).order_by(model.id)).all()
        for model in (PortMpa, PortEez)
    }
    second = run_ingest(db_session, paths, source_version="test-fixture")
    assert first == second
    if db_session.get_bind().dialect.name == "postgresql":
        for model, ids in link_ids.items():
            assert db_session.scalars(select(model.id).order_by(model.id)).all() == ids

    eez = db_session.scalar(select(Eez))
    assert eez is not None
    eez.properties_json = '{"sovereign":"Fixture state","pol_type":"200NM","private":"omitted"}'
    linked_port = db_session.scalar(select(PortMpa.port_id))
    assert linked_port is not None
    db_session.add(
        Mpa(
            id="unapproved-area",
            source_id="unapproved-area",
            name="Unapproved area",
            source_version="old-import",
            geom="MULTIPOLYGON (((7 43, 7.05 43, 7.05 43.05, 7 43)))",
        )
    )
    db_session.flush()
    first_link = db_session.scalar(select(PortMpa).where(PortMpa.port_id == linked_port))
    assert first_link is not None
    db_session.add(
        PortMpa(port_id=linked_port, mpa_id="unapproved-area", computed_at=first_link.computed_at)
    )
    db_session.commit()
    return linked_port


def test_port_context_and_mpa_allowlist(client, db_session, tmp_path):
    bad_file = tmp_path / "mpa.geojson"
    bad_file.write_bytes((FIXTURES / "bi_sample_mpa.geojson").read_bytes() + b" ")
    with pytest.raises(
        GeometryValidationError, match="Unapproved Blue Intelligence input for mpas"
    ):
        upsert_mpa_geojson(db_session, bad_file, source_version="test")
    with pytest.raises(
        GeometryValidationError, match="Unapproved Blue Intelligence input for eezs"
    ):
        upsert_eez_geojson(db_session, FIXTURES / "bi_sample_mpa.geojson", source_version="test")
    assert db_session.scalar(select(func.count()).select_from(Mpa)) == 0

    port_id = seed_context(db_session)
    response = client.get(f"/api/geo/ports/{port_id}/context")
    assert response.status_code == 200
    data = response.json()
    assert data["port"]["id"] == port_id
    assert data["mpas"][0]["name"].startswith("Sample MPA")
    assert len(data["mpas"]) == 1
    assert [(zone["sovereignty"], zone["jurisdiction"]) for zone in data["eezs"]] == [
        ("Fixture state", "200NM")
    ]
    # Ingested rows stay authoritative: Lorient is outside the fixture, so the
    # SQLite snapshot must not fill the gap.
    assert client.get("/api/geo/ports/port-lorient/context").json()["eezs"] == []
    assert "omitted" not in response.text
    assert client.get("/api/geo/ports/missing/context").status_code == 404
    counts = client.get("/api/ports/catalog/stats").json()
    assert counts["ingested_counts"] == {"marinas": 1, "mpas": 2, "eezs": 1}
    assert counts["reference_catalog"] == {"marinas": 31780, "mpas": 4195, "eezs": 285}


@pytest.mark.parametrize("layer, name", [("mpas", b"Sample MPA Alpha"), ("eezs", b"Sample EEZ")])
def test_nonempty_mvt_and_cache(client, db_session, layer, name):
    seed_context(db_session)
    z = 9
    x = int((7 + 180) / 360 * 2**z)
    y = int((1 - math.asinh(math.tan(math.radians(43))) / math.pi) / 2 * 2**z)
    url = f"/api/geo/tiles/{layer}/{z}/{x}/{y}.mvt"
    response = client.get(url)
    assert response.status_code == 200
    assert response.headers["content-type"] == "application/vnd.mapbox-vector-tile"
    assert response.headers["cache-control"] == "public, max-age=300"
    assert layer.encode() in response.content
    assert name in response.content
    assert b"Unapproved" not in response.content
    assert client.get(url, headers={"If-None-Match": response.headers["etag"]}).status_code == 304
    assert client.get(f"/api/geo/tiles/{layer}/4/0/0.mvt").content == b""


@pytest.mark.parametrize("path", ["other/0/0/0", "eezs/19/0/0", "eezs/2/4/0", "mpas/2/0/-1"])
def test_invalid_xyz(client, path):
    assert client.get(f"/api/geo/tiles/{path}.mvt").status_code == 422


def test_worldwide_port_viewport_p95():
    url = os.environ.get("NAVIBOAT_P4_CATALOG_URL")
    if not url:
        pytest.skip("Set NAVIBOAT_P4_CATALOG_URL to a migrated, imported PostGIS catalog")

    engine = create_engine(url, connect_args=engine_connect_args(url))

    def catalog_db():
        with Session(engine) as session:
            yield session

    app = FastAPI(telemetry={"tracing": False, "metrics": False, "logs": False})
    app.include_router(router, prefix="/api")
    app.dependency_overrides[get_db] = catalog_db
    views = [
        ("-180,-90,180,90", 2),
        ("-180,-90,180,90", 7),
        ("170,-60,-165,65", 5),
        ("-5,42,12,54", 8),
        ("-5,47,-2,49", 10),
    ]
    try:
        with Session(engine) as db:
            count = db.scalar(select(func.count()).select_from(Port))
            assert count is not None and count >= 31_780
        with TestClient(app) as client:
            payload_sizes = []

            def read(view, after=None):
                bbox, zoom = view
                params = {"bbox": bbox, "zoom": zoom}
                if after:
                    params["after"] = after
                start = perf_counter()
                response = client.get("/api/geo/ports", params=params)
                elapsed = (perf_counter() - start) * 1000
                assert response.status_code == 200
                payload_sizes.append(len(response.content))
                assert payload_sizes[-1] < 200_000
                return response.json(), elapsed

            world, _ = read(views[0])
            assert sum(row["count"] for row in world["clusters"]) == count
            dense, _ = read(views[3])
            assert dense["next_cursor"]
            following, _ = read(views[3], after=dense["next_cursor"])
            assert following["ports"][0]["id"] > dense["ports"][-1]["id"]
            for view in views:
                read(view)
            times = sorted(read(view)[1] for _ in range(12) for view in views)
            p95 = times[math.ceil(len(times) * 0.95) - 1]
            print(
                f"Viewport API: n={len(times)} p95={p95:.2f} ms, "
                f"max={times[-1]:.2f} ms, largest payload={max(payload_sizes)} bytes"
            )
            assert p95 < 150
    finally:
        engine.dispose()
