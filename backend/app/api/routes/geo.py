"""Viewport reads and public geospatial context."""

from __future__ import annotations

import hashlib
import json
from collections import defaultdict
from dataclasses import dataclass
from math import floor, isfinite
from typing import Annotated, Literal

from fastapi import APIRouter, Depends, Header, HTTPException, Query, Response
from sqlalchemy import and_, or_, select, text
from sqlalchemy.orm import Session

from app.database import get_db
from app.models.geo import Eez, Mpa, PortEez, PortMpa
from app.models.port import Port
from app.schemas.common import PortOut
from app.schemas.geo import (
    AreaContext,
    MpaCatalog,
    PortCluster,
    PortContext,
    ViewportPort,
    ViewportPorts,
)
from app.services.eez_snapshot import SOURCE_VERSION, Zone, eezs_at
from app.services.mpa_snapshot import MpaArea, mpas_at, protectedseas_redistribution_enabled
from app.services.mpa_snapshot import catalog as mpa_catalog
from app.services.vector_tiles import sqlite_layer_tile

router = APIRouter(prefix="/geo", tags=["geo"])
PAGE_SIZE = 500
PAYLOAD_LIMIT = 200_000
MVT_MEDIA_TYPE = "application/vnd.mapbox-vector-tile"


@dataclass(frozen=True)
class Viewport:
    west: float
    south: float
    east: float
    north: float

    @classmethod
    def parse(cls, bbox: str) -> Viewport:
        try:
            west, south, east, north = map(float, bbox.split(","))
        except ValueError as exc:
            raise HTTPException(422, "bbox must be minLon,minLat,maxLon,maxLat") from exc
        if (
            not all(map(isfinite, (west, south, east, north)))
            or not (-180 <= west <= 180 and -180 <= east <= 180)
            or not -90 <= south < north <= 90
            or west == east
            or (west == 180 and east == -180)
        ):
            raise HTTPException(422, "bbox must have valid WGS84 bounds and nonzero area")
        return cls(west, south, east, north)

    @property
    def wraps(self) -> bool:
        return self.west > self.east

    def grid_size(self, zoom: int) -> float:
        width = self.east - self.west + (360 if self.wraps else 0)
        # Bound the number of cells even if a client requests the whole world at zoom 7.
        return max(90.0 / (1 << zoom), width / 32, (self.north - self.south) / 32)


def _postgres_viewport(
    db: Session, bounds: Viewport, zoom: int, after: str | None
) -> ViewportPorts:
    if bounds.wraps:
        predicate = """(geom && ST_MakeEnvelope(:west, :south, 180, :north, 4326)
                      OR geom && ST_MakeEnvelope(-180, :south, :east, :north, 4326))"""
    else:
        predicate = "geom && ST_MakeEnvelope(:west, :south, :east, :north, 4326)"
    params = {
        "west": bounds.west,
        "south": bounds.south,
        "east": bounds.east,
        "north": bounds.north,
    }
    if zoom < 8:
        rows = db.execute(
            text(f"""
                SELECT round(avg(latitude)::numeric, 6) AS latitude,
                       round(avg(longitude)::numeric, 6) AS longitude, count(*) AS count
                FROM ports WHERE {predicate}
                GROUP BY ST_SnapToGrid(geom, :step), CASE WHEN :wraps THEN longitude < 0 END
                ORDER BY longitude, latitude
            """),
            {**params, "step": bounds.grid_size(zoom), "wraps": bounds.wraps},
        ).mappings()
        return ViewportPorts(clusters=[PortCluster.model_validate(row) for row in rows])

    cursor_predicate = "AND id > :after" if after else ""
    rows = db.execute(
        text(f"""
            SELECT id, name, latitude, longitude
            FROM ports WHERE {predicate} {cursor_predicate}
            ORDER BY id LIMIT :limit
        """),
        {**params, "after": after, "limit": PAGE_SIZE + 1},
    ).mappings()
    return _port_page([ViewportPort.model_validate(row) for row in rows])


def _sqlite_viewport(db: Session, bounds: Viewport, zoom: int, after: str | None) -> ViewportPorts:
    west = Port.longitude >= bounds.west
    east = Port.longitude <= bounds.east
    statement = select(Port.id, Port.name, Port.latitude, Port.longitude).where(
        Port.latitude.between(bounds.south, bounds.north),
        or_(west, east) if bounds.wraps else and_(west, east),
    )
    if zoom >= 8:
        if after:
            statement = statement.where(Port.id > after)
        rows = db.execute(statement.order_by(Port.id).limit(PAGE_SIZE + 1)).mappings()
        return _port_page([ViewportPort.model_validate(row) for row in rows])

    step = bounds.grid_size(zoom)
    cells: dict[tuple[int, int, bool], list[tuple[float, float]]] = defaultdict(list)
    for _, _, lat, lon in db.execute(statement):
        cell = (floor(lon / step + 0.5), floor(lat / step + 0.5), bounds.wraps and lon < 0)
        cells[cell].append((lat, lon))
    return ViewportPorts(
        clusters=[
            PortCluster(
                latitude=round(sum(lat for lat, _ in positions) / len(positions), 6),
                longitude=round(sum(lon for _, lon in positions) / len(positions), 6),
                count=len(positions),
            )
            for _, positions in sorted(cells.items())
        ]
    )


def _port_page(rows: list[ViewportPort]) -> ViewportPorts:
    ports: list[ViewportPort] = []
    byte_count = 512  # Envelope, cursor and separators.
    for port in rows[:PAGE_SIZE]:
        byte_count += len(port.model_dump_json().encode()) + 1
        if byte_count >= PAYLOAD_LIMIT:
            break
        ports.append(port)
    return ViewportPorts(ports=ports, next_cursor=ports[-1].id if len(rows) > len(ports) else None)


@router.get("/ports", response_model=ViewportPorts)
def viewport_ports(
    bbox: Annotated[str, Query(max_length=200)],
    zoom: Annotated[int, Query(ge=0, le=22)],
    after: Annotated[str | None, Query(min_length=1, max_length=64)] = None,
    db: Session = Depends(get_db),
) -> Response:
    bounds = Viewport.parse(bbox)
    if zoom < 8 and after is not None:
        raise HTTPException(422, "after is supported at zoom 8 and higher")
    query = _postgres_viewport if db.get_bind().dialect.name == "postgresql" else _sqlite_viewport
    page = query(db, bounds, zoom, after)
    return Response(page.model_dump_json(), media_type="application/json")


def _area_context(area: Mpa | Eez) -> AreaContext:
    sovereignty = jurisdiction = None
    if isinstance(area, Eez):
        try:
            props = json.loads(area.properties_json or "{}")
        except ValueError:
            props = {}
        if isinstance(props, dict):
            sovereignty = props.get("sovereign")
            jurisdiction = props.get("pol_type")
    return AreaContext(
        id=area.id,
        name=area.name,
        source_id=area.source_id,
        source_version=area.source_version,
        sovereignty=sovereignty if isinstance(sovereignty, str) else None,
        jurisdiction=jurisdiction if isinstance(jurisdiction, str) else None,
        source=area.source if isinstance(area, Mpa) else None,
        contour_withheld=area.contour_withheld if isinstance(area, Mpa) else False,
    )


def _mpa_area(area: MpaArea) -> AreaContext:
    return AreaContext(
        id=area.id,
        name=area.name,
        source_id=area.source_id,
        source_version=area.source_version,
        sovereignty=area.country,
        jurisdiction=area.designation,
        source=area.source,
        contour_withheld=area.contour_withheld,
    )


def _catalog_out() -> MpaCatalog:
    counts = mpa_catalog()
    return MpaCatalog(
        protectedseas=counts.protectedseas,
        protectedseas_without_contour=counts.protectedseas_without_contour,
        unesco=counts.unesco,
        natura2000=counts.natura2000,
    )


def _snapshot_area(zone: Zone) -> AreaContext:
    return AreaContext(
        id=zone.id,
        name=zone.name,
        source_id=zone.source_id,
        source_version=SOURCE_VERSION,
        sovereignty=zone.sovereign,
        jurisdiction=zone.jurisdiction,
    )


def _mvt_response(tile: bytes, if_none_match: str | None) -> Response:
    etag = f'"{hashlib.sha256(tile).hexdigest()}"'
    headers = {"ETag": etag, "Cache-Control": "public, max-age=300"}
    if if_none_match and any(
        value.strip().removeprefix("W/") in (etag, "*") for value in if_none_match.split(",")
    ):
        return Response(status_code=304, headers=headers)
    return Response(tile, media_type=MVT_MEDIA_TYPE, headers=headers)


@router.get("/ports/{port_id:path}/context", response_model=PortContext)
def port_context(port_id: str, db: Session = Depends(get_db)) -> PortContext:
    port = db.get(Port, port_id)
    if port is None:
        raise HTTPException(404, "Port not found")
    public_mpas = db.scalar(select(Mpa.id).where(Mpa.is_public.is_(True)).limit(1))
    if db.get_bind().dialect.name != "postgresql" and public_mpas is None:
        mpa_context = [
            _mpa_area(area) for area in mpas_at(port.longitude, port.latitude, region=port.region)
        ]
    else:
        mpas = db.scalars(
            select(Mpa)
            .join(PortMpa)
            .where(PortMpa.port_id == port_id, Mpa.is_public.is_(True))
            .order_by(Mpa.name, Mpa.id)
        )
        mpa_context = [
            _area_context(area)
            for area in mpas
            if protectedseas_redistribution_enabled() or area.source != "protectedseas"
        ]
    # Ingested rows keep the tested catalogue. The free SQLite demo has none,
    # so the harbor is matched against the simplified Marine Regions snapshot.
    if db.get_bind().dialect.name != "postgresql" and db.scalar(select(Eez.id).limit(1)) is None:
        eez_context = [_snapshot_area(zone) for zone in eezs_at(port.longitude, port.latitude)]
    else:
        eez_rows = db.scalars(
            select(Eez).join(PortEez).where(PortEez.port_id == port_id).order_by(Eez.name, Eez.id)
        )
        eez_context = [_area_context(area) for area in eez_rows]
    return PortContext(
        port=PortOut.model_validate(port),
        mpas=mpa_context,
        eezs=eez_context,
        mpa_catalog=_catalog_out(),
    )


@router.get("/tiles/{layer}/{z}/{x}/{y}.mvt", response_class=Response)
def vector_tile(
    layer: Literal["mpas", "eezs"],
    z: int,
    x: int,
    y: int,
    if_none_match: Annotated[str | None, Header()] = None,
    db: Session = Depends(get_db),
) -> Response:
    if not 0 <= z <= 18 or not (0 <= x < 2**z and 0 <= y < 2**z):
        raise HTTPException(422, "Tile coordinates outside zoom or XYZ bounds")
    if db.get_bind().dialect.name != "postgresql":
        return _mvt_response(sqlite_layer_tile(db, layer, z, x, y), if_none_match)

    if layer == "eezs" and db.scalar(select(Eez.id).limit(1)) is None:
        from app.services.eez_snapshot import snapshot_tile

        return _mvt_response(snapshot_tile(z, x, y), if_none_match)

    public_filter = "AND areas.is_public AND areas.geom IS NOT NULL" if layer == "mpas" else ""
    if layer == "mpas" and not protectedseas_redistribution_enabled():
        public_filter += " AND COALESCE(areas.source, '') <> 'protectedseas'"
    columns = "areas.id, areas.name, areas.source_id"
    if layer == "mpas":
        columns += ", areas.source"
    data = db.execute(
        text(f"""
            WITH bounds AS (
                SELECT ST_TileEnvelope(:z, :x, :y) AS tile,
                       ST_Transform(ST_Intersection(
                           ST_TileEnvelope(:z, :x, :y, margin => 0.015625),
                           ST_TileEnvelope(0, 0, 0)
                       ), 4326) AS search
            ), encoded AS MATERIALIZED (
                SELECT {columns},
                       ST_AsMVTGeom(ST_Transform(areas.geom, 3857), bounds.tile, 4096, 64) AS geom
                FROM {layer} AS areas CROSS JOIN bounds
                WHERE areas.geom && bounds.search {public_filter}
            )
            SELECT ST_AsMVT(encoded, :layer, 4096, 'geom' ORDER BY id)
            FROM encoded WHERE geom IS NOT NULL
        """),
        {"layer": layer, "z": z, "x": x, "y": y},
    ).scalar_one()
    return _mvt_response(bytes(data or b""), if_none_match)
