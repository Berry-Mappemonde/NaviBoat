"""CLI: ``python -m app.ingest.blue_intelligence.cli``."""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

from app.database import SessionLocal
from app.ingest.blue_intelligence.pipeline import IngestPaths, run_ingest


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description="Blue Intelligence geospatial ingest")
    parser.add_argument("--source-version", required=True, help="Dataset version tag")
    parser.add_argument("--partner-snapshot", type=Path, help="Local partner repository root")
    parser.add_argument("--marinas", type=Path, help="Marinas GeoJSON path")
    parser.add_argument("--mpas", type=Path, help="Bundled synthetic MPA fixture path")
    parser.add_argument("--eezs", type=Path, help="EEZ GeoJSON path")
    parser.add_argument(
        "--strict",
        action="store_true",
        help="Enforce Berry-Mappemonde reference catalog row counts",
    )
    parser.add_argument(
        "--no-recompute-links",
        action="store_true",
        help="Skip port_mpa / port_eez precomputation",
    )
    return parser


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    if args.partner_snapshot:
        if any([args.marinas, args.mpas, args.eezs]):
            print("--partner-snapshot cannot be combined with individual files", file=sys.stderr)
            return 2
        data = args.partner_snapshot / "data"
        paths = IngestPaths(
            marinas=data / "marinas.geojson",
            ports_of_entry=data / "ports_of_entry.geojson",
            eezs=data / "eez_v12.geojson",
        )
    elif any([args.marinas, args.mpas, args.eezs]):
        paths = IngestPaths(marinas=args.marinas, mpas=args.mpas, eezs=args.eezs)
    else:
        print("Provide --partner-snapshot or at least one layer file", file=sys.stderr)
        return 2

    session = SessionLocal()
    try:
        result = run_ingest(
            session,
            paths,
            source_version=args.source_version,
            strict=args.strict,
            sample=not args.strict,
            recompute_links=not args.no_recompute_links,
        )
    finally:
        session.close()

    print(
        "Ingest complete: "
        f"marinas={result.marina_count}, mpas={result.mpa_count}, eezs={result.eez_count}, "
        f"port_mpa={result.port_mpa_links}, port_eez={result.port_eez_links}"
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
