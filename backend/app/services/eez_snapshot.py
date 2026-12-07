"""Simplified Marine Regions EEZs for the SQLite demo.

PostGIS is not available on the free Render service, and its free Postgres
expires before the end of judging. This module reads the committed derivative
of the public Blue Intelligence partner snapshot (285 zones) and answers two
questions with Shapely: which zones cover a harbor, and which geometries
belong in a map tile.

Polygons follow the coastline, so a port coordinate often sits a short distance
inland. ``HARBOR_M`` closes that gap. A point that already lies in one or more
zones does not also collect its neighbours.
"""

from __future__ import annotations

import json
import logging
import math
from dataclasses import dataclass
from functools import lru_cache
from pathlib import Path
from threading import Lock
from typing import Any

from app.services.vector_tiles import render_tile, to_mercator
from shapely import transform as shapely_transform
from shapely.geometry import MultiPolygon, Point, box, shape
from shapely.strtree import STRtree
from shapely.validation import make_valid

logger = logging.getLogger("naviboat.eez")

SOURCE_VERSION = "marine-regions-v12-4ecd3cde"
HARBOR_M = 8_000
SNAPSHOT_PATH = (
    Path(__file__).resolve().parent.parent
    / "data"
    / "blue_intelligence"
    / "eez_v12_simplified.geojson"
)
_LOCK = Lock()
_INDEX: _Index | None = None


@dataclass(frozen=True, eq=False)
class Zone:
    id: str
    source_id: str
    name: str
    sovereign: str | None
    jurisdiction: str | None
    geom: Any


@dataclass(frozen=True, eq=False)
class _Index:
    zones: tuple[Zone, ...]
    planar: Any
    tile_features: tuple[tuple[str, str, str, Any], ...]


def _text(value: object) -> str | None:
    if not isinstance(value, str):
        return None
    stripped = value.strip()
    return stripped or None


def _polygons(geom: Any) -> list[Any]:
    if geom is None or geom.is_empty:
        return []
    if geom.geom_type == "Polygon":
        return [geom]
    if geom.geom_type == "MultiPolygon":
        return [part for part in geom.geoms if not part.is_empty]
    if geom.geom_type == "GeometryCollection":
        polygons: list[Any] = []
        for part in geom.geoms:
            polygons.extend(_polygons(part))
        return polygons
    return []


def _prepare(geom: Any) -> Any | None:
    if not geom.is_valid:
        geom = make_valid(geom)
    polygons = _polygons(geom)
    if not polygons:
        return None
    if len(polygons) == 1:
        return polygons[0]
    return MultiPolygon(polygons)


def _load() -> _Index:
    collection = json.loads(SNAPSHOT_PATH.read_text(encoding="utf-8"))
    zones: list[Zone] = []
    tile_features: list[tuple[str, str, str, Any]] = []
    for feature in collection["features"]:
        props = feature.get("properties") or {}
        mrgid = props.get("mrgid")
        if not isinstance(mrgid, int):
            continue
        geom = _prepare(shape(feature["geometry"]))
        if geom is None:
            continue
        zone = Zone(
            id=f"eez-{mrgid}",
            source_id=str(mrgid),
            name=_text(props.get("geoname")) or _text(props.get("name")) or str(mrgid),
            sovereign=_text(props.get("sovereign")),
            jurisdiction=_text(props.get("pol_type")),
            geom=geom,
        )
        zones.append(zone)
        for part in _polygons(geom):
            tile_features.append((zone.id, zone.name, zone.source_id, to_mercator(part)))
    if len(zones) != 285:
        raise RuntimeError(f"EEZ snapshot has {len(zones)} zones, expected 285")
    ordered = tuple(zones)
    logger.info("loaded %s EEZ zones for the SQLite map", len(ordered))
    return _Index(
        zones=ordered,
        planar=STRtree([zone.geom for zone in ordered]),
        tile_features=tuple(tile_features),
    )


def load_snapshot() -> _Index:
    global _INDEX
    if _INDEX is not None:
        return _INDEX
    with _LOCK:
        if _INDEX is None:
            _INDEX = _load()
        return _INDEX


def _distance_m(geom: Any, longitude: float, latitude: float) -> float:
    scale_x = 111_320.0 * max(math.cos(math.radians(latitude)), 0.2)
    scale_y = 110_540.0

    def project(coords: Any) -> Any:
        moved = coords.copy()
        moved[:, 0] = (coords[:, 0] - longitude) * scale_x
        moved[:, 1] = (coords[:, 1] - latitude) * scale_y
        return moved

    return float(shapely_transform(geom, project).distance(Point(0.0, 0.0)))


def _search_boxes(longitude: float, latitude: float) -> list[Any]:
    # Wider than HARBOR_M so the index cannot miss a harbor that sits just inland.
    latitude_pad = 0.2
    cosine = max(math.cos(math.radians(min(abs(latitude), 89.0))), 0.02)
    longitude_pad = min(180.0, latitude_pad / cosine)
    west = longitude - longitude_pad
    east = longitude + longitude_pad
    south = latitude - latitude_pad
    north = latitude + latitude_pad
    if west >= -180 and east <= 180:
        return [box(west, south, east, north)]
    boxes = []
    if west < -180:
        boxes.append(box(west + 360, south, 180, north))
        boxes.append(box(-180, south, min(east, 180), north))
    else:
        boxes.append(box(max(west, -180), south, 180, north))
        boxes.append(box(-180, south, east - 360, north))
    return boxes


def eezs_at(longitude: float, latitude: float) -> list[Zone]:
    """Zones covering the point, or the nearest zone when a harbor lies just inland."""
    index = load_snapshot()
    point = Point(longitude, latitude)
    seen: set[int] = set()
    for area in _search_boxes(longitude, latitude):
        for raw_index in index.planar.query(area):
            seen.add(int(raw_index))

    covered: list[Zone] = []
    nearest: tuple[float, Zone] | None = None
    for position in seen:
        zone = index.zones[position]
        if zone.geom.covers(point):
            covered.append(zone)
            continue
        cosine = max(math.cos(math.radians(latitude)), 0.15)
        rough_km = zone.geom.distance(point) * 111.32 * cosine
        if rough_km > (HARBOR_M / 1000) + 2:
            continue
        meters = _distance_m(zone.geom, longitude, latitude)
        rank = (meters, zone.name, zone.id)
        if nearest is None or rank < (nearest[0], nearest[1].name, nearest[1].id):
            nearest = (meters, zone)
    if covered:
        return sorted(covered, key=lambda zone: (zone.name, zone.id))
    if nearest is not None and nearest[0] <= HARBOR_M:
        return [nearest[1]]
    return []


@lru_cache(maxsize=256)
def snapshot_tile(z: int, x: int, y: int) -> bytes:
    """Encode one EEZ tile from the simplified snapshot. Repeated views reuse the bytes."""
    index = load_snapshot()
    return render_tile("eezs", z, x, y, list(index.tile_features))
