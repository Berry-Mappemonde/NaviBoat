"""Clip polygonal areas to an XYZ tile and encode them as Mapbox Vector Tiles.

Web Mercator math matches the Leaflet canvas that draws ``/api/geo/tiles``.
The 64-pixel buffer is the same margin PostGIS uses for ``ST_AsMVTGeom``, so
strokes are not cut off on the edge shared by two tiles.
"""

from __future__ import annotations

import math
from typing import Any

import numpy as np
from app.models.geo import Eez, Mpa
from app.services.mvt import EXTENT, encode_mvt
from shapely import transform as shapely_transform
from shapely.errors import ShapelyError
from shapely.geometry import box
from shapely.wkt import loads as wkt_loads
from sqlalchemy import select
from sqlalchemy.orm import Session

EARTH_HALF = math.pi * 6378137.0
MAX_LATITUDE = 85.0511287798066
BUFFER_PIXELS = 64
TileFeature = tuple[Any, ...]


def tile_frame(z: int, x: int, y: int) -> tuple[float, float, float]:
    """Return the tile's top-left corner and width in EPSG:3857 metres."""
    span = 2 * EARTH_HALF / (2**z)
    origin_x = -EARTH_HALF + x * span
    origin_y = EARTH_HALF - y * span
    return origin_x, origin_y, span


def to_mercator(geom: Any) -> Any:
    """Project a WGS84 geometry to EPSG:3857. Latitude is clamped to the projection."""

    def project(coords: Any) -> Any:
        latitude = np.clip(coords[:, 1], -MAX_LATITUDE, MAX_LATITUDE)
        radians = np.radians(latitude)
        return np.column_stack(
            (
                coords[:, 0] * (EARTH_HALF / 180.0),
                np.log(np.tan(radians * 0.5 + math.pi / 4.0)) * (EARTH_HALF / math.pi),
            )
        )

    return shapely_transform(geom, project)


def _polygons(geom: Any) -> list[Any]:
    kind = geom.geom_type
    if kind == "Polygon":
        return [] if geom.is_empty else [geom]
    if kind == "MultiPolygon":
        return [part for part in geom.geoms if not part.is_empty]
    if kind == "GeometryCollection":
        polygons: list[Any] = []
        for part in geom.geoms:
            polygons.extend(_polygons(part))
        return polygons
    return []


def _pixel_rings(
    polygon: Any, origin_x: float, origin_y: float, span: float
) -> list[list[tuple[int, int]]]:
    rings: list[list[tuple[int, int]]] = []
    sequences = [polygon.exterior.coords, *[ring.coords for ring in polygon.interiors]]
    for sequence in sequences:
        points: list[tuple[int, int]] = []
        for coord in sequence:
            pixel_x = int(round((float(coord[0]) - origin_x) / span * EXTENT))
            pixel_y = int(round((origin_y - float(coord[1])) / span * EXTENT))
            if not points or points[-1] != (pixel_x, pixel_y):
                points.append((pixel_x, pixel_y))
        if len(points) >= 2 and points[0] == points[-1]:
            points.pop()
        if len(points) >= 3:
            rings.append(points)
    return rings


def render_tile(layer: str, z: int, x: int, y: int, features: list[TileFeature]) -> bytes:
    """Clip 3857 features to one tile. An empty result is an empty tile, not an error."""
    if not features:
        return b""
    origin_x, origin_y, span = tile_frame(z, x, y)
    pad = span * (BUFFER_PIXELS / EXTENT)
    clip = box(origin_x - pad, origin_y - span - pad, origin_x + span + pad, origin_y + pad)
    clip_min_x, clip_min_y, clip_max_x, clip_max_y = clip.bounds
    encoded: list[tuple[str, str, str, list[list[tuple[int, int]]], str]] = []
    for feature in features:
        feature_id, name, source_id, geom = feature[:4]
        origin = feature[4] if len(feature) > 4 else ""
        if geom is None or geom.is_empty:
            continue
        min_x, min_y, max_x, max_y = geom.bounds
        if max_x < clip_min_x or min_x > clip_max_x or max_y < clip_min_y or min_y > clip_max_y:
            continue
        try:
            clipped = geom.intersection(clip)
        except ShapelyError:
            continue
        try:
            simplified = clipped.simplify(span / EXTENT, preserve_topology=True)
        except ShapelyError:
            simplified = clipped
        polygons = _polygons(simplified) or _polygons(clipped)
        rings: list[list[tuple[int, int]]] = []
        for polygon in polygons:
            rings.extend(_pixel_rings(polygon, origin_x, origin_y, span))
        if rings:
            encoded.append((feature_id, name, source_id, rings, str(origin or "")))
    encoded.sort(key=lambda item: item[0])
    return encode_mvt(layer, encoded)


def _load_wkt(value: Any) -> Any | None:
    text = value if isinstance(value, str) else str(value or "")
    if not text or text.upper() == "NONE":
        return None
    try:
        geom = wkt_loads(text)
    except (ShapelyError, ValueError, TypeError):
        return None
    if geom.is_empty or geom.geom_type not in {"Polygon", "MultiPolygon", "GeometryCollection"}:
        return None
    return geom


def sqlite_layer_tile(db: Session, layer: str, z: int, x: int, y: int) -> bytes:
    """Render one SQLite tile from ingested rows, or from the EEZ snapshot when none exist."""
    if layer == "eezs" and db.scalar(select(Eez.id).limit(1)) is None:
        from app.services.eez_snapshot import snapshot_tile

        return snapshot_tile(z, x, y)
    if (
        layer == "mpas"
        and db.scalar(select(Mpa.id).where(Mpa.is_public.is_(True)).limit(1)) is None
    ):
        from app.services.mpa_snapshot import snapshot_tile as mpa_tile

        return mpa_tile(z, x, y)

    features: list[TileFeature] = []
    rows: list[Eez | Mpa]
    if layer == "mpas":
        from app.services.mpa_snapshot import protectedseas_redistribution_enabled

        rows = [
            row
            for row in db.scalars(select(Mpa).where(Mpa.is_public.is_(True)))
            if protectedseas_redistribution_enabled() or row.source != "protectedseas"
        ]
    else:
        rows = list(db.scalars(select(Eez)))
    for row in rows:
        geom = _load_wkt(row.geom)
        if geom is None:
            continue
        origin = row.source if isinstance(row, Mpa) else ""
        features.append((row.id, row.name, row.source_id, to_mercator(geom), origin))
    return render_tile(layer, z, x, y, features)
