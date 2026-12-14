"""Precompute port_mpa and port_eez spatial associations."""

from __future__ import annotations

from typing import Any

from sqlalchemy import delete, select, text
from sqlalchemy.orm import Session

from app.models.geo import Eez, Mpa, PortEez, PortMpa
from app.models.port import Port
from app.time_utils import utc_now


def _is_postgresql(session: Session) -> bool:
    return session.bind is not None and session.bind.dialect.name == "postgresql"


def _sync_postgis_links(session: Session, *, layer: str, distance: float = 0) -> int:
    # The only callers select the known MPA and EEZ tables.
    is_mpa = layer == "mpa"
    public_filter = "WHERE areas.is_public" if is_mpa else ""
    predicate = "ST_Intersects(ports.geom, pieces.geom)"
    if distance > 0:
        predicate = "ST_DWithin(ports.geom::geography, pieces.geom::geography, :distance)"
    result = session.execute(
        text(f"""
            WITH pieces AS MATERIALIZED (
                SELECT areas.id, ST_Subdivide(polygon.geom, 256) AS geom
                FROM {layer}s AS areas
                CROSS JOIN LATERAL ST_Dump(areas.geom) AS polygon
                {public_filter}
            ), matched AS MATERIALIZED (
                SELECT DISTINCT nearby.id AS port_id, pieces.id AS area_id
                FROM pieces CROSS JOIN LATERAL (
                    SELECT ports.id FROM ports WHERE {predicate} OFFSET 0
                ) AS nearby
            ), removed AS (
                DELETE FROM port_{layer} AS links
                WHERE NOT EXISTS (
                    SELECT 1 FROM matched
                    WHERE matched.port_id = links.port_id AND matched.area_id = links.{layer}_id
                )
            ), added AS (
                INSERT INTO port_{layer} (port_id, {layer}_id, computed_at)
                SELECT port_id, area_id, :computed_at FROM matched
                ON CONFLICT (port_id, {layer}_id) DO NOTHING
            )
            SELECT count(*) FROM matched
        """),
        {"computed_at": utc_now(), "distance": distance},
    )
    return int(result.scalar_one())


def recompute_port_mpa(session: Session, *, dwithin_meters: float = 0.0) -> int:
    if _is_postgresql(session):
        return _sync_postgis_links(session, layer="mpa", distance=dwithin_meters)
    session.execute(delete(PortMpa))
    return _recompute_port_mpa_sqlite(session, utc_now())


def recompute_port_eez(session: Session) -> int:
    if _is_postgresql(session):
        return _sync_postgis_links(session, layer="eez")
    session.execute(delete(PortEez))
    return _recompute_port_eez_sqlite(session, utc_now())


def _recompute_port_mpa_sqlite(session: Session, computed_at) -> int:
    from shapely.geometry import Point, shape
    from shapely.wkt import loads as wkt_loads

    mpas = session.scalars(select(Mpa).where(Mpa.is_public.is_(True))).all()
    ports = session.scalars(select(Port)).all()
    poly_by_id: dict[str, Any] = {}
    for mpa in mpas:
        if mpa.geom is None:
            continue
        wkt = mpa.geom if isinstance(mpa.geom, str) else str(mpa.geom)
        if wkt.upper().startswith(("POLYGON", "MULTI")):
            poly_by_id[mpa.id] = wkt_loads(wkt)
        else:
            poly_by_id[mpa.id] = shape({"type": "MultiPolygon", "coordinates": []})

    inserted = 0
    for port in ports:
        point = Point(port.longitude, port.latitude)
        for mpa_id, poly in poly_by_id.items():
            if _point_intersects(point, poly):
                session.add(PortMpa(port_id=port.id, mpa_id=mpa_id, computed_at=computed_at))
                inserted += 1
    session.flush()
    return inserted


def _recompute_port_eez_sqlite(session: Session, computed_at) -> int:
    from shapely.geometry import Point
    from shapely.wkt import loads as wkt_loads

    eezs = session.scalars(select(Eez)).all()
    ports = session.scalars(select(Port)).all()
    poly_by_id: dict[str, Any] = {}
    for eez in eezs:
        wkt = eez.geom if isinstance(eez.geom, str) else str(eez.geom)
        poly_by_id[eez.id] = wkt_loads(wkt)

    inserted = 0
    for port in ports:
        point = Point(port.longitude, port.latitude)
        for eez_id, poly in poly_by_id.items():
            if _point_intersects(point, poly):
                session.add(PortEez(port_id=port.id, eez_id=eez_id, computed_at=computed_at))
                inserted += 1
    session.flush()
    return inserted


def _point_intersects(point, geom) -> bool:
    if geom.is_empty:
        return False
    return bool(geom.contains(point) or geom.touches(point) or geom.covers(point))
