"""Published MPA snapshot for the SQLite map.

PostGIS still draws rows from ``mpas``. When that table has no public row, the
free SQLite demo reads this snapshot instead. The committed snapshot is the
50 UNESCO marine World Heritage sites. ProtectedSeas geometries and attribute
caches are not in the repository. They are served only when
``PROTECTEDSEAS_PUBLIC_REDISTRIBUTION`` is true, for private internal use.
"""

from __future__ import annotations

import json
import os
from dataclasses import dataclass
from functools import lru_cache
from pathlib import Path
from threading import Lock
from typing import Any

from app.services.vector_tiles import render_tile, to_mercator
from shapely.geometry import MultiPolygon, Point, shape
from shapely.strtree import STRtree
from shapely.validation import make_valid

DATA_DIR = Path(__file__).resolve().parent.parent / "data" / "mpa"
AREAS_PATH = DATA_DIR / "areas.geojson"
WITHHELD_PATH = DATA_DIR / "withheld.json"
MANIFEST_PATH = DATA_DIR / "manifest.json"
_TRUE = {"1", "true", "yes", "on"}
HARBOR_M = 8_000
_LOCK = Lock()
_INDEX: _Index | None = None

_REGION_ALIASES = {
    "brittany": "bretagne",
    "bretagne": "bretagne",
    "normandy": "normandie",
    "normandie": "normandie",
    "nouvelle aquitaine": "nouvelle-aquitaine",
    "nouvelle-aquitaine": "nouvelle-aquitaine",
}


@dataclass(frozen=True, eq=False)
class MpaArea:
    id: str
    source_id: str
    name: str
    source: str
    source_version: str
    country: str | None
    state: str | None
    designation: str | None
    contour_withheld: bool
    geom: Any | None


@dataclass(frozen=True, eq=False)
class MpaCatalog:
    protectedseas: int
    protectedseas_without_contour: int
    unesco: int
    natura2000: int
    natura2000_integrated: bool
    natura2000_licence: str


@dataclass(frozen=True, eq=False)
class _Index:
    areas: tuple[MpaArea, ...]
    withheld: tuple[MpaArea, ...]
    planar: Any
    tile_features: tuple[tuple[str, str, str, Any, str], ...]
    catalog: MpaCatalog


def protectedseas_redistribution_enabled() -> bool:
    """True only when an operator opts into private internal redistribution."""
    raw = os.environ.get("PROTECTEDSEAS_PUBLIC_REDISTRIBUTION", "false")
    return raw.strip().lower() in _TRUE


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


def _prepare(geometry: dict[str, Any] | None) -> Any | None:
    if not geometry:
        return None
    geom = shape(geometry)
    if not geom.is_valid:
        geom = make_valid(geom)
    polygons = _polygons(geom)
    if not polygons:
        return None
    if len(polygons) == 1:
        return polygons[0]
    return MultiPolygon(polygons)


def _area(props: dict[str, Any], geometry: dict[str, Any] | None) -> MpaArea | None:
    source_id = _text(props.get("source_id"))
    name = _text(props.get("name"))
    source = _text(props.get("source"))
    if not source_id or not name or source not in {"protectedseas", "unesco"}:
        return None
    withheld = bool(props.get("contour_withheld"))
    geom = None if withheld else _prepare(geometry)
    if geom is None and not withheld:
        return None
    return MpaArea(
        id=_text(props.get("id")) or f"{source}-{source_id}",
        source_id=source_id,
        name=name,
        source=source,
        source_version=_text(props.get("source_version")) or source,
        country=_text(props.get("country")),
        state=_text(props.get("state")),
        designation=_text(props.get("designation")),
        contour_withheld=withheld,
        geom=geom,
    )


def _section(payload: dict[str, Any], key: str) -> dict[str, Any]:
    value = payload.get(key)
    return value if isinstance(value, dict) else {}


def _catalog(payload: dict[str, Any]) -> MpaCatalog:
    protected = _section(payload, "protectedseas")
    unesco = _section(payload, "unesco")
    natura = _section(payload, "natura2000")
    published = protectedseas_redistribution_enabled()
    return MpaCatalog(
        protectedseas=int(protected.get("areas") or 0) if published else 0,
        protectedseas_without_contour=(
            int(protected.get("without_contour") or 0) if published else 0
        ),
        unesco=int(unesco.get("areas") or 0),
        natura2000=int(natura.get("areas") or 0),
        natura2000_integrated=bool(natura.get("integrated")),
        natura2000_licence=_text(natura.get("licence")) or "",
    )


def _load() -> _Index:
    collection = json.loads(AREAS_PATH.read_text(encoding="utf-8"))
    manifest = json.loads(MANIFEST_PATH.read_text(encoding="utf-8"))
    publish_protectedseas = protectedseas_redistribution_enabled()
    withheld_rows = (
        json.loads(WITHHELD_PATH.read_text(encoding="utf-8"))
        if publish_protectedseas and WITHHELD_PATH.exists()
        else []
    )
    drawn: list[MpaArea] = []
    tile_features: list[tuple[str, str, str, Any, str]] = []
    for feature in collection.get("features") or []:
        if not isinstance(feature, dict):
            continue
        props = feature.get("properties") or {}
        geometry = feature.get("geometry")
        area = _area(props, geometry if isinstance(geometry, dict) else None)
        if area is None or area.geom is None:
            continue
        if area.source == "protectedseas" and not publish_protectedseas:
            continue
        drawn.append(area)
        for part in _polygons(area.geom):
            tile_features.append(
                (area.id, area.name, area.source_id, to_mercator(part), area.source)
            )
    withheld: list[MpaArea] = []
    for row in withheld_rows:
        if not isinstance(row, dict):
            continue
        area = _area({**row, "contour_withheld": True, "source": "protectedseas"}, None)
        if area is not None and area.contour_withheld:
            withheld.append(area)
    ordered = tuple(drawn)
    return _Index(
        areas=ordered,
        withheld=tuple(withheld),
        planar=STRtree([area.geom for area in ordered]) if ordered else None,
        tile_features=tuple(tile_features),
        catalog=_catalog(manifest),
    )


def load_snapshot() -> _Index:
    global _INDEX
    if _INDEX is not None:
        return _INDEX
    with _LOCK:
        if _INDEX is None:
            _INDEX = _load()
        return _INDEX


def catalog() -> MpaCatalog:
    return load_snapshot().catalog


def _norm(value: str | None) -> str:
    if not value:
        return ""
    text = value.strip().lower().replace("\u2019", "'")
    return _REGION_ALIASES.get(text, text)


def _state_matches(state: str | None, region: str | None) -> bool:
    wanted = _norm(region)
    if not wanted or not state:
        return False
    parts = [_norm(part) for part in state.split(";")]
    return wanted in parts


def _distance_m(geom: Any, longitude: float, latitude: float) -> float:
    import math

    from shapely import transform as shapely_transform

    scale_x = 111_320.0 * max(math.cos(math.radians(latitude)), 0.2)
    scale_y = 110_540.0

    def project(coords: Any) -> Any:
        moved = coords.copy()
        moved[:, 0] = (coords[:, 0] - longitude) * scale_x
        moved[:, 1] = (coords[:, 1] - latitude) * scale_y
        return moved

    return float(shapely_transform(geom, project).distance(Point(0.0, 0.0)))


def mpas_at(longitude: float, latitude: float, *, region: str | None = None) -> list[MpaArea]:
    """Areas covering the harbor, or those within 8 km when the quay is inland."""
    index = load_snapshot()
    point = Point(longitude, latitude)
    covered: list[MpaArea] = []
    nearby: list[tuple[float, MpaArea]] = []
    if index.areas:
        for position in index.planar.query(point.buffer(0.2)):
            area = index.areas[int(position)]
            if area.geom is None:
                continue
            if area.geom.intersects(point):
                covered.append(area)
                continue
            meters = _distance_m(area.geom, longitude, latitude)
            if meters <= HARBOR_M:
                nearby.append((meters, area))
    chosen = covered or [area for _, area in nearby]
    # No contour is invented for a retained site. A short state match is the
    # only way those attributes can sit next to a harbor.
    withheld_hits = [area for area in index.withheld if _state_matches(area.state, region)]
    if len(withheld_hits) <= 15:
        chosen.extend(withheld_hits)
    unique: dict[str, MpaArea] = {}
    for area in chosen:
        unique.setdefault(area.id, area)
    return sorted(unique.values(), key=lambda area: (area.name, area.id))


@lru_cache(maxsize=256)
def snapshot_tile(z: int, x: int, y: int) -> bytes:
    index = load_snapshot()
    return render_tile("mpas", z, x, y, list(index.tile_features))
