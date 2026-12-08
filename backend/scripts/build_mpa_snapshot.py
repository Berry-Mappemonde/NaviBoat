"""Build the SQLite MPA snapshot from local ProtectedSeas and UNESCO files.

Reads files already downloaded by a paced Navigator client and the Marine
Regions WFS. It does not call the network and it does not write to the partner
repository.

Example::

    python scripts/build_mpa_snapshot.py
"""

from __future__ import annotations

import argparse
import json
from pathlib import Path
from typing import Any

from shapely.geometry import MultiPolygon, mapping, shape
from shapely.ops import unary_union
from shapely.validation import make_valid

RETRIEVED_ON = "2026-12-07"
NAVIGATOR_VERSION = "navigator-v2-2026-12-07"
UNESCO_VERSION = "unesco-marine-v02-10.14284/592"
OUTPUT = Path(__file__).resolve().parent.parent / "app" / "data" / "mpa"
PROBE = Path("/tmp/mpa-probe")

NATURA_LICENCE = (
    "Not integrated. On 7 December 2026 the EEA Natura 2000 dataset pages "
    "(datahub, sdi.eea.europa.eu, marine.discomap.eea.europa.eu) answered "
    "HTTP 503, “Temporary disruption to European Environment Agency online "
    "services”. EUR-Lex returned an AWS WAF challenge instead of the directive "
    "text. The EEA legal notice (https://www.eea.europa.eu/en/legal-notice, "
    "modified 2026-07-02) publishes EEA-owned website content under CC BY 4.0 "
    "unless a dataset states other conditions, and it excludes third-party "
    "copyright. That notice does not identify a redistribution licence for the "
    "marine Natura 2000 geometries, so they are not included."
)


def _polygonal(geom: Any) -> Any | None:
    if geom is None or geom.is_empty:
        return None
    if not geom.is_valid:
        geom = make_valid(geom)
    if geom.geom_type == "Polygon":
        return geom
    if geom.geom_type == "MultiPolygon":
        parts = [part for part in geom.geoms if not part.is_empty]
        return MultiPolygon(parts) if parts else None
    if geom.geom_type == "GeometryCollection":
        parts = []
        for piece in geom.geoms:
            polygon = _polygonal(piece)
            if polygon is None:
                continue
            parts.extend(polygon.geoms if polygon.geom_type == "MultiPolygon" else [polygon])
        return MultiPolygon(parts) if parts else None
    return None


def _tolerance(geom: Any) -> float:
    min_x, min_y, max_x, max_y = geom.bounds
    span = max(max_x - min_x, max_y - min_y)
    if span > 20:
        return 0.08
    if span > 5:
        return 0.03
    if span > 1:
        return 0.01
    return 0.002


def _simplify(geom: Any) -> Any | None:
    polygon = _polygonal(geom)
    if polygon is None:
        return None
    simplified = _polygonal(polygon.simplify(_tolerance(polygon), preserve_topology=True))
    return simplified or polygon


def _round(geom: Any, digits: int = 5) -> Any:
    from shapely import transform

    def move(coords: Any) -> Any:
        moved = coords.copy()
        moved[:, 0] = coords[:, 0].round(digits)
        moved[:, 1] = coords[:, 1].round(digits)
        return moved

    return _polygonal(transform(geom, move)) or geom


def _feature(props: dict[str, Any], geom: Any) -> dict[str, Any]:
    return {
        "type": "Feature",
        "properties": props,
        "geometry": mapping(_round(geom)),
    }


def _protectedseas(boundaries: Path, metadata_path: Path) -> list[dict[str, Any]]:
    rows = json.loads(metadata_path.read_text(encoding="utf-8"))
    by_id = {row["ps_id"]: row for row in rows}
    features: list[dict[str, Any]] = []
    for path in sorted(boundaries.glob("*.json")):
        payload = json.loads(path.read_text(encoding="utf-8"))
        ps_id = payload.get("ps_id") or path.stem
        if ps_id == "AIFRA646":
            raise SystemExit("refusing to keep a retained contour")
        meta = by_id.get(ps_id)
        if meta is None:
            raise SystemExit(f"missing metadata for {ps_id}")
        source = payload.get("boundary_source") or meta.get("boundary_source") or ""
        if source in {"MarViva", "WDPA", "Convention on Biological Diversity"}:
            raise SystemExit(f"{ps_id} contour is retained and must not be stored")
        geometry = payload.get("site_boundary")
        if not isinstance(geometry, dict):
            raise SystemExit(f"{ps_id} has no contour")
        geom = _simplify(shape(geometry))
        if geom is None:
            raise SystemExit(f"{ps_id} simplified to nothing")
        features.append(
            _feature(
                {
                    "id": f"ps-{ps_id}",
                    "source": "protectedseas",
                    "source_id": ps_id,
                    "name": meta["site_name"],
                    "source_version": NAVIGATOR_VERSION,
                    "contour_withheld": False,
                    "country": meta.get("country"),
                    "state": meta.get("state"),
                    "designation": meta.get("designation"),
                    "boundary_source": source,
                    "last_update": meta.get("last_update"),
                    "attribution": "ProtectedSeas Navigator",
                    "attribution_url": "https://navigatormap.org",
                },
                geom,
            )
        )
    return features


def _unesco(path: Path) -> list[dict[str, Any]]:
    collection = json.loads(path.read_text(encoding="utf-8"))
    grouped: dict[str, list[Any]] = {}
    props_by_id: dict[str, dict[str, Any]] = {}
    for feature in collection["features"]:
        props = feature["properties"]
        if str(props.get("buffer")).lower() == "true":
            continue
        refid = str(props["refid"])
        geom = _polygonal(shape(feature["geometry"]))
        if geom is None:
            continue
        grouped.setdefault(refid, []).append(geom)
        props_by_id[refid] = props
    features: list[dict[str, Any]] = []
    for refid, parts in sorted(grouped.items()):
        merged = _simplify(unary_union(parts))
        if merged is None:
            raise SystemExit(f"UNESCO {refid} simplified to nothing")
        props = props_by_id[refid]
        features.append(
            _feature(
                {
                    "id": f"unesco-{refid}",
                    "source": "unesco",
                    "source_id": refid,
                    "name": props["full_name"],
                    "source_version": UNESCO_VERSION,
                    "contour_withheld": False,
                    "country": props.get("country"),
                    "state": None,
                    "designation": "UNESCO World Heritage Marine Site",
                    "boundary_source": "Flanders Marine Institute (VLIZ) / Marine Regions",
                    "last_update": "2023-01-01",
                    "attribution": (
                        "UNESCO (2023). Boundaries of UNESCO World Heritage Marine "
                        "Sites (v02). CC BY 4.0."
                    ),
                    "attribution_url": "https://doi.org/10.14284/592",
                },
                merged,
            )
        )
    return features


def _withheld(path: Path) -> list[dict[str, Any]]:
    rows = json.loads(path.read_text(encoding="utf-8"))
    compact = []
    for row in rows:
        compact.append(
            {
                "id": f"ps-{row['ps_id']}",
                "source_id": row["ps_id"],
                "name": row["site_name"],
                "source": "protectedseas",
                "source_version": NAVIGATOR_VERSION,
                "country": row.get("country"),
                "state": row.get("state"),
                "designation": row.get("designation"),
                "boundary_source": row.get("boundary_source"),
                "last_update": row.get("last_update"),
                "last_boundary_update": row.get("last_boundary_update"),
                "status": row.get("status") or "active",
                "contour_withheld": True,
                "site_major_version": row.get("site_major_version"),
                "site_minor_version": row.get("site_minor_version"),
            }
        )
    return compact


def build(boundaries: Path, metadata: Path, unesco: Path, withheld: Path, counts: Path) -> None:
    drawn = _protectedseas(boundaries, metadata) + _unesco(unesco)
    attributes = _withheld(withheld)
    census = json.loads(counts.read_text(encoding="utf-8"))
    protected_total = int(census["total_areas"])
    without = sum(
        int(census["counts"][key])
        for key in ("WDPA", "MarViva", "Convention on Biological Diversity")
    )
    if without != len(attributes):
        raise SystemExit(f"withheld count {len(attributes)} != census {without}")
    OUTPUT.mkdir(parents=True, exist_ok=True)
    collection = {"type": "FeatureCollection", "features": drawn}
    (OUTPUT / "areas.geojson").write_text(
        json.dumps(collection, ensure_ascii=False, separators=(",", ":")),
        encoding="utf-8",
    )
    (OUTPUT / "withheld.json").write_text(
        json.dumps(attributes, ensure_ascii=False, separators=(",", ":")),
        encoding="utf-8",
    )
    manifest = {
        "retrieved_on": RETRIEVED_ON,
        "changed_since_next": RETRIEVED_ON,
        "protectedseas": {
            "areas": protected_total,
            "drawn": sum(
                1 for feature in drawn if feature["properties"]["source"] == "protectedseas"
            ),
            "without_contour": without,
            "scope": (
                "Brittany conservation contours whose bounding box is inside "
                "(-5.6, 46.9, -1.0, 49.0), plus every Navigator site whose "
                "boundary source is retained (attributes only)."
            ),
            "attribution": "ProtectedSeas Navigator",
            "attribution_url": "https://navigatormap.org",
            "use": (
                "Non-commercial. Alex Driedger, Lead GIS Analyst, agreed by email "
                "on 21 August 2026 to read the public Navigator API. That agreement "
                "covers NaviBoat, Blue Intelligence and NAVIGUIDE. Brittany contours "
                "with contour_withheld false are on the public map. Retained contours "
                "stay attributes only. The published API text is CC BY 4.0."
            ),
        },
        "unesco": {
            "areas": sum(1 for feature in drawn if feature["properties"]["source"] == "unesco"),
            "attribution": "UNESCO World Heritage Marine Sites (v02, 2023)",
            "attribution_url": "https://doi.org/10.14284/592",
            "licence": "CC BY 4.0",
            "publisher": "Flanders Marine Institute (VLIZ) / Marine Regions",
        },
        "natura2000": {
            "areas": 0,
            "integrated": False,
            "licence": NATURA_LICENCE,
        },
    }
    (OUTPUT / "manifest.json").write_text(
        json.dumps(manifest, ensure_ascii=False, indent=2) + "\n",
        encoding="utf-8",
    )
    print(
        f"drew {manifest['protectedseas']['drawn']} ProtectedSeas and "
        f"{manifest['unesco']['areas']} UNESCO; {without} contours retained"
    )


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--boundaries", type=Path, default=PROBE / "boundaries")
    parser.add_argument("--metadata", type=Path, default=PROBE / "fr-atlantic-compact.json")
    parser.add_argument("--unesco", type=Path, default=PROBE / "unesco-wfs.json")
    parser.add_argument("--withheld", type=Path, default=PROBE / "withheld-sites.json")
    parser.add_argument("--counts", type=Path, default=PROBE / "catalog-counts.json")
    args = parser.parse_args()
    build(args.boundaries, args.metadata, args.unesco, args.withheld, args.counts)


if __name__ == "__main__":
    main()
