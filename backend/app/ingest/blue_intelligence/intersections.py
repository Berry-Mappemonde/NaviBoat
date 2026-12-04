"""Precompute port_mpa and port_eez spatial associations."""

from __future__ import annotations

from typing import Any

from sqlalchemy import delete, func, select, text
from sqlalchemy.orm import Session

from app.models.geo import Eez, Mpa, PortEez, PortMpa
from app.models.port import Port
from app.time_utils import utc_now


def _is_postgresql(session: Session) -> bool:
    return session.bind is not None and session.bind.dialect.name == "postgresql"


def recompute_port_mpa(session: Session, *, dwithin_meters: float = 0.0) -> int:
    """Rebuild ``port_mpa`` rows. Returns number of links inserted."""
    session.execute(delete(PortMpa))
    now = utc_now()
    if _is_postgresql(session):
        predicate = (
            "ST_DWithin("
            "ST_SetSRID(ST_MakePoint(ports.longitude, ports.latitude), 4326)::geography,"
            "mpas.geom::geography,"
            f" {dwithin_meters})"
            if dwithin_meters > 0
            else "ST_Intersects("
            "ST_SetSRID(ST_MakePoint(ports.longitude, ports.latitude), 4326),"
            "mpas.geom)"
        )
        result = session.execute(
            text(
                f"""
                INSERT INTO port_mpa (port_id, mpa_id, computed_at)
                SELECT ports.id, mpas.id, :computed_at
                FROM ports
                JOIN mpas ON {predicate}
                ON CONFLICT (port_id, mpa_id) DO NOTHING
                """
            ),
            {"computed_at": now},
        )
        if result.rowcount and result.rowcount > 0:
            return int(result.rowcount)
        return int(session.scalar(select(func.count()).select_from(PortMpa)) or 0)

    return _recompute_port_mpa_sqlite(session, now)


def recompute_port_eez(session: Session) -> int:
    session.execute(delete(PortEez))
    now = utc_now()
    if _is_postgresql(session):
        result = session.execute(
            text(
                """
                INSERT INTO port_eez (port_id, eez_id, computed_at)
                SELECT ports.id, eezs.id, :computed_at
                FROM ports
                JOIN eezs ON ST_Intersects(
                    ST_SetSRID(ST_MakePoint(ports.longitude, ports.latitude), 4326),
                    eezs.geom
                )
                ON CONFLICT (port_id, eez_id) DO NOTHING
                """
            ),
            {"computed_at": now},
        )
        if result.rowcount and result.rowcount > 0:
            return int(result.rowcount)
        return int(session.scalar(select(func.count()).select_from(PortEez)) or 0)

    return _recompute_port_eez_sqlite(session, now)


def _recompute_port_mpa_sqlite(session: Session, computed_at) -> int:
    from shapely.geometry import Point, shape
    from shapely.wkt import loads as wkt_loads

    mpas = session.scalars(select(Mpa)).all()
    ports = session.scalars(select(Port)).all()
    poly_by_id: dict[str, Any] = {}
    for mpa in mpas:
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
