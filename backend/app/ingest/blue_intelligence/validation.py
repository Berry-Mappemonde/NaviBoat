"""GeoJSON geometry validation for Blue Intelligence ingest."""

from __future__ import annotations

import json
from typing import Any

from app.ingest.blue_intelligence.config import MAX_LAT, MAX_LON, MIN_LAT, MIN_LON, SRID_WGS84


class GeometryValidationError(ValueError):
    """Raised when a feature geometry fails ingest validation."""


def _coords_in_bounds(coords: Any) -> bool:
    if isinstance(coords, (int, float)):
        return False
    if len(coords) >= 2 and all(isinstance(c, (int, float)) for c in coords[:2]):
        lon, lat = float(coords[0]), float(coords[1])
        return MIN_LON <= lon <= MAX_LON and MIN_LAT <= lat <= MAX_LAT
    return all(_coords_in_bounds(child) for child in coords)


def validate_geojson_root(payload: dict[str, Any]) -> None:
    if payload.get("type") != "FeatureCollection":
        raise GeometryValidationError("root must be a GeoJSON FeatureCollection")
    if payload.get("crs") is not None:
        props = payload["crs"].get("properties", {}) if isinstance(payload["crs"], dict) else {}
        if props.get("name") and "4326" not in str(props.get("name")):
            raise GeometryValidationError(f"unsupported CRS (expected EPSG:{SRID_WGS84})")


def validate_feature_geometry(geometry: dict[str, Any] | None) -> dict[str, Any]:
    if not geometry or geometry.get("type") is None:
        raise GeometryValidationError("missing geometry")
    gtype = geometry["type"]
    if gtype not in ("Point", "MultiPoint", "Polygon", "MultiPolygon"):
        raise GeometryValidationError(f"unsupported geometry type: {gtype}")
    coords = geometry.get("coordinates")
    if coords is None:
        raise GeometryValidationError("missing coordinates")
    if not _coords_in_bounds(coords):
        raise GeometryValidationError("coordinates outside WGS84 bounds")
    return geometry


def geometry_to_wkt(geometry: dict[str, Any]) -> str:
    """Minimal WKT serializer for test/SQLite fallback (Polygon/MultiPolygon/Point)."""
    try:
        from shapely.geometry import shape
        from shapely.validation import explain_validity
        from shapely.wkt import dumps as wkt_dumps

        geom = shape(geometry)
        if not geom.is_valid:
            raise GeometryValidationError(explain_validity(geom))
        return str(wkt_dumps(geom))
    except ImportError:
        return _geometry_to_wkt_pure(geometry)


def _geometry_to_wkt_pure(geometry: dict[str, Any]) -> str:
    gtype = geometry["type"]
    coords = geometry["coordinates"]

    def ring_wkt(ring: list[list[float]]) -> str:
        inner = ", ".join(f"{x} {y}" for x, y in ring)
        return f"({inner})"

    if gtype == "Point":
        x, y = coords
        return f"POINT ({x} {y})"
    if gtype == "Polygon":
        rings = ", ".join(ring_wkt(r) for r in coords)
        return f"POLYGON ({rings})"
    if gtype == "MultiPolygon":
        polys = []
        for poly in coords:
            rings = ", ".join(ring_wkt(r) for r in poly)
            polys.append(f"({rings})")
        return f"MULTIPOLYGON ({', '.join(polys)})"
    raise GeometryValidationError(f"cannot serialize geometry type {gtype}")


def feature_source_id(feature: dict[str, Any], fallback_index: int) -> str:
    props = feature.get("properties") or {}
    for key in ("source_id", "id", "ID", "OBJECTID"):
        if props.get(key) is not None:
            return str(props[key])
    if feature.get("id") is not None:
        return str(feature["id"])
    return f"feature-{fallback_index}"


def feature_name(feature: dict[str, Any], source_id: str) -> str:
    props = feature.get("properties") or {}
    for key in ("name", "NAME", "title"):
        if props.get(key):
            return str(props[key])[:512]
    return source_id[:512]


def properties_json(feature: dict[str, Any]) -> str | None:
    props = feature.get("properties")
    if not props:
        return None
    return json.dumps(props, sort_keys=True)
