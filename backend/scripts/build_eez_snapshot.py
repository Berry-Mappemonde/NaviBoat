"""Build the simplified EEZ snapshot served when PostGIS is unavailable.

The input is the public file ``data/eez_v12.geojson`` from
https://github.com/Berry-Mappemonde/blue-intelligence-partner-api at commit
4ecd3cdeb8e07a34c864dc938e8b8dbe03bc1cc1 (sha256 below). That repository is
Apache-2.0. The geometries themselves are Flanders Marine Institute — Marine
Regions, Maritime Boundaries v12 (CC BY 4.0).

This script only reads a local ``--source`` file. It does not download, and it
does not write to the partner repository.

Example::

    python scripts/build_eez_snapshot.py --source /tmp/eez_v12.geojson
"""

from __future__ import annotations

import argparse
import hashlib
import json
import math
from pathlib import Path
from typing import Any

from shapely.geometry import MultiPolygon, Point, mapping, shape
from shapely.validation import make_valid

SOURCE_SHA256 = "37351ce0b1f852880bc2c86b546d03e6d81949991b791cc0ef1b7435004e78dd"
SIMPLIFY_DEGREES = 0.02
ROUND_DIGITS = 4
HARBOR_M = 8_000
OUTPUT = (
    Path(__file__).resolve().parent.parent
    / "app"
    / "data"
    / "blue_intelligence"
    / "eez_v12_simplified.geojson"
)

# Nearest zone of each seeded demo port on the unsimplified snapshot.
EXPECTED_PORTS = {
    ("port-lorient", 47.75, -3.37): "French Exclusive Economic Zone",
    ("port-cadiz", 36.53, -6.29): "Spanish Exclusive Economic Zone",
    ("port-las-palmas", 28.12, -15.43): "Spanish Exclusive Economic Zone (Canary Islands)",
    ("port-santa-cruz", 28.68, -17.76): "Spanish Exclusive Economic Zone (Canary Islands)",
    ("port-cape-town", -33.92, 18.42): "South African Exclusive Economic Zone",
    ("port-mauritius", -20.16, 57.50): "Mauritian Exclusive Economic Zone",
    ("port-fremantle", -32.06, 115.74): "Australian Exclusive Economic Zone",
    ("port-auckland", -36.84, 174.76): "New Zealand Exclusive Economic Zone",
    ("port-papeete", -17.53, -149.57): "French Exclusive Economic Zone (French Polynesia)",
    ("port-panama", 8.95, -79.56): "Panamanian Exclusive Economic Zone",
    ("port-miami", 25.77, -80.19): "United States Exclusive Economic Zone",
    ("port-brest", 48.38, -4.49): "French Exclusive Economic Zone",
    ("port-antigua", 17.12, -61.85): "Antiguan and Barbudan Exclusive Economic Zone",
    ("port-tahiti", -16.73, -151.44): "French Exclusive Economic Zone (French Polynesia)",
    ("port-sydney", -33.87, 151.21): "Australian Exclusive Economic Zone",
    ("port-singapore", 1.26, 103.84): "Singaporean Exclusive Economic Zone",
    ("port-mumbai", 18.94, 72.84): "Indian Exclusive Economic Zone",
    ("port-porto", 41.15, -8.61): "Portuguese Exclusive Economic Zone",
    ("port-split", 43.51, 16.44): "Croatian Exclusive Economic Zone",
    ("port-cannes", 43.5528, 7.0174): "French Exclusive Economic Zone",
    ("port-helsinki", 60.17, 24.96): "Finnish Exclusive Economic Zone",
}


def _polygonal(geom: Any) -> Any | None:
    if geom is None or geom.is_empty:
        return None
    if geom.geom_type == "Polygon":
        return geom
    if geom.geom_type == "MultiPolygon":
        parts = [part for part in geom.geoms if not part.is_empty]
        return MultiPolygon(parts) if parts else None
    if geom.geom_type == "GeometryCollection":
        parts = []
        for part in geom.geoms:
            piece = _polygonal(part)
            if piece is None:
                continue
            if piece.geom_type == "Polygon":
                parts.append(piece)
            else:
                parts.extend(piece.geoms)
        return MultiPolygon(parts) if parts else None
    return None


def _round_coordinates(value: Any, digits: int) -> Any:
    if isinstance(value, float):
        return round(value, digits)
    if isinstance(value, list):
        return [_round_coordinates(item, digits) for item in value]
    return value


def _valid_polygon(geom: Any) -> Any | None:
    piece = _polygonal(geom)
    if piece is None:
        return None
    if not piece.is_valid:
        piece = _polygonal(make_valid(piece))
    if piece is None or piece.is_empty:
        return None
    return piece


def _simplify_feature(feature: dict[str, Any]) -> dict[str, Any] | None:
    props = feature.get("properties") or {}
    mrgid = props.get("mrgid")
    if not isinstance(mrgid, int):
        return None
    geom = _valid_polygon(shape(feature["geometry"]))
    if geom is None:
        return None
    simplified = _valid_polygon(geom.simplify(SIMPLIFY_DEGREES, preserve_topology=False))
    if simplified is None:
        simplified = geom
    payload = mapping(simplified)
    payload["coordinates"] = _round_coordinates(payload["coordinates"], ROUND_DIGITS)
    simplified = _valid_polygon(shape(payload))
    if simplified is None:
        return None
    name = props.get("geoname") or props.get("name") or str(mrgid)
    return {
        "type": "Feature",
        "properties": {
            "mrgid": mrgid,
            "geoname": str(name),
            "sovereign": props.get("sovereign"),
            "pol_type": props.get("pol_type"),
        },
        "geometry": mapping(simplified),
    }


def _distance_m(geom: Any, lon: float, lat: float) -> float:
    cos = max(math.cos(math.radians(lat)), 0.2)
    return float(geom.distance(Point(lon, lat)) * 111_320.0 * cos)


def _max_ring_span(geom: Any) -> float:
    """Largest longitude span of one ring. Parts may sit on both sides of the antimeridian."""
    spans: list[float] = []

    def visit(piece: Any) -> None:
        if piece.geom_type == "Polygon":
            sequences = [piece.exterior, *piece.interiors]
            for ring in sequences:
                longitudes = [float(coord[0]) for coord in ring.coords]
                if longitudes:
                    spans.append(max(longitudes) - min(longitudes))
        elif piece.geom_type in {"MultiPolygon", "GeometryCollection"}:
            for child in piece.geoms:
                visit(child)

    visit(geom)
    return max(spans, default=0.0)


def _check_ports(features: list[dict[str, Any]]) -> None:
    geoms = []
    names = []
    for feature in features:
        geoms.append(shape(feature["geometry"]))
        names.append(feature["properties"]["geoname"])
    for (port_id, lat, lon), expected in EXPECTED_PORTS.items():
        point = Point(lon, lat)
        best: tuple[float, str] | None = None
        covered: list[str] = []
        for geom, name in zip(geoms, names, strict=True):
            if geom.covers(point):
                covered.append(name)
                continue
            meters = _distance_m(geom, lon, lat)
            if best is None or meters < best[0]:
                best = (meters, name)
        if covered:
            found = sorted(set(covered))
        elif best is not None and best[0] <= HARBOR_M:
            found = [best[1]]
        else:
            found = []
        if found != [expected]:
            raise SystemExit(f"{port_id} expected {[expected]} but got {found} (nearest {best})")
    inland_best = min(_distance_m(geom, 2.4, 46.6) for geom in geoms)
    if inland_best <= HARBOR_M:
        raise SystemExit(f"central France is only {inland_best:.0f} m from an EEZ")


def build(source: Path, output: Path) -> None:
    raw = source.read_bytes()
    digest = hashlib.sha256(raw).hexdigest()
    if digest != SOURCE_SHA256:
        raise SystemExit(f"unexpected source sha256 {digest}")
    collection = json.loads(raw)
    features = []
    for feature in collection["features"]:
        simplified = _simplify_feature(feature)
        if simplified is None:
            raise SystemExit(f"dropped a zone: {feature.get('properties')}")
        features.append(simplified)
    features.sort(key=lambda feature: feature["properties"]["mrgid"])
    if len(features) != 285:
        raise SystemExit(f"expected 285 zones, got {len(features)}")
    _check_ports(features)
    for feature in features:
        span = _max_ring_span(shape(feature["geometry"]))
        if span > 180:
            name = feature["properties"]["geoname"]
            raise SystemExit(f"{name} has a ring spanning {span:.1f} degrees")
    document = {
        "type": "FeatureCollection",
        "attribution": collection.get("attribution"),
        "snapshot": (
            "https://github.com/Berry-Mappemonde/blue-intelligence-partner-api"
            "@4ecd3cdeb8e07a34c864dc938e8b8dbe03bc1cc1"
        ),
        "simplification_degrees": SIMPLIFY_DEGREES,
        "features": features,
    }
    output.parent.mkdir(parents=True, exist_ok=True)
    lines = [
        "{",
        '  "type": "FeatureCollection",',
        f'  "attribution": {json.dumps(document["attribution"], ensure_ascii=False)},',
        f'  "snapshot": {json.dumps(document["snapshot"])},',
        f'  "simplification_degrees": {SIMPLIFY_DEGREES},',
        '  "features": [',
    ]
    for index, feature in enumerate(features):
        comma = "," if index < len(features) - 1 else ""
        lines.append(
            "    " + json.dumps(feature, ensure_ascii=False, separators=(",", ":")) + comma
        )
    lines.extend(["  ]", "}", ""])
    payload = "\n".join(lines).encode()
    output.write_bytes(payload)
    print(
        f"wrote {output} bytes={len(payload)} sha256={hashlib.sha256(payload).hexdigest()} "
        f"zones={len(features)}"
    )


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--source", type=Path, required=True)
    parser.add_argument("--output", type=Path, default=OUTPUT)
    args = parser.parse_args()
    build(args.source, args.output)


if __name__ == "__main__":
    main()
