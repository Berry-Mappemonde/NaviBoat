"""GeoJSON loading and idempotent upsert."""

from __future__ import annotations

import hashlib
import json
import uuid
from pathlib import Path
from typing import Any, Literal

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.ingest.blue_intelligence.config import EntityKind
from app.ingest.blue_intelligence.validation import (
    GeometryValidationError,
    feature_name,
    feature_source_id,
    geometry_to_wkt,
    properties_json,
    validate_feature_geometry,
    validate_geojson_root,
)
from app.models.geo import Eez, GeoIngestRun, Mpa
from app.models.port import Port
from app.time_utils import utc_now

LayerKind = Literal["marinas", "mpas", "eezs"]


def load_geojson(path: Path) -> dict[str, Any]:
    raw = path.read_text(encoding="utf-8")
    payload = json.loads(raw)
    if not isinstance(payload, dict):
        raise GeometryValidationError("GeoJSON root must be an object")
    validate_geojson_root(payload)
    return payload


def _checksum(features: list[dict[str, Any]]) -> str:
    normalized = json.dumps(features, sort_keys=True, separators=(",", ":"))
    return hashlib.sha256(normalized.encode("utf-8")).hexdigest()


def _record_run(
    session: Session,
    *,
    source_version: str,
    entity_kind: EntityKind,
    count: int,
    checksum: str,
    strict_mode: bool,
) -> GeoIngestRun:
    run = GeoIngestRun(
        id=f"ingest-{uuid.uuid4().hex[:16]}",
        source_version=source_version,
        entity_kind=entity_kind.value,
        record_count=count,
        checksum_sha256=checksum,
        ingested_at=utc_now(),
        strict_mode=strict_mode,
    )
    session.add(run)
    return run


def upsert_mpa_geojson(
    session: Session,
    path: Path,
    *,
    source_version: str,
    strict_mode: bool = False,
) -> GeoIngestRun:
    payload = load_geojson(path)
    features = payload.get("features") or []
    if not isinstance(features, list):
        raise GeometryValidationError("features must be a list")

    seen_source_ids: set[str] = set()
    valid_features: list[dict[str, Any]] = []

    for idx, feature in enumerate(features):
        if not isinstance(feature, dict):
            raise GeometryValidationError(f"feature at index {idx} is not an object")
        source_id = feature_source_id(feature, idx)
        if source_id in seen_source_ids:
            continue
        seen_source_ids.add(source_id)
        geom = validate_feature_geometry(feature.get("geometry"))
        feature = {**feature, "geometry": geom}
        valid_features.append(feature)

    checksum = _checksum(valid_features)
    for idx, feature in enumerate(valid_features):
        source_id = feature_source_id(feature, idx)
        wkt = geometry_to_wkt(feature["geometry"])
        name = feature_name(feature, source_id)
        existing = session.scalar(select(Mpa).where(Mpa.source_id == source_id))
        if existing:
            existing.name = name
            existing.source_version = source_version
            existing.geom = wkt
            existing.properties_json = properties_json(feature)
        else:
            session.add(
                Mpa(
                    id=f"mpa-{source_id}"[:64],
                    source_id=source_id,
                    name=name,
                    source_version=source_version,
                    geom=wkt,
                    properties_json=properties_json(feature),
                )
            )

    session.flush()
    return _record_run(
        session,
        source_version=source_version,
        entity_kind=EntityKind.MPAS,
        count=len(valid_features),
        checksum=checksum,
        strict_mode=strict_mode,
    )


def upsert_eez_geojson(
    session: Session,
    path: Path,
    *,
    source_version: str,
    strict_mode: bool = False,
) -> GeoIngestRun:
    payload = load_geojson(path)
    features = payload.get("features") or []
    if not isinstance(features, list):
        raise GeometryValidationError("features must be a list")

    seen_source_ids: set[str] = set()
    valid_features: list[dict[str, Any]] = []

    for idx, feature in enumerate(features):
        if not isinstance(feature, dict):
            raise GeometryValidationError(f"feature at index {idx} is not an object")
        source_id = feature_source_id(feature, idx)
        if source_id in seen_source_ids:
            continue
        seen_source_ids.add(source_id)
        geom = validate_feature_geometry(feature.get("geometry"))
        feature = {**feature, "geometry": geom}
        valid_features.append(feature)

    checksum = _checksum(valid_features)
    for idx, feature in enumerate(valid_features):
        source_id = feature_source_id(feature, idx)
        wkt = geometry_to_wkt(feature["geometry"])
        name = feature_name(feature, source_id)
        existing = session.scalar(select(Eez).where(Eez.source_id == source_id))
        if existing:
            existing.name = name
            existing.source_version = source_version
            existing.geom = wkt
            existing.properties_json = properties_json(feature)
        else:
            session.add(
                Eez(
                    id=f"eez-{source_id}"[:64],
                    source_id=source_id,
                    name=name,
                    source_version=source_version,
                    geom=wkt,
                    properties_json=properties_json(feature),
                )
            )

    session.flush()
    return _record_run(
        session,
        source_version=source_version,
        entity_kind=EntityKind.EEZS,
        count=len(valid_features),
        checksum=checksum,
        strict_mode=strict_mode,
    )


def upsert_marina_geojson(
    session: Session,
    path: Path,
    *,
    source_version: str,
    strict_mode: bool = False,
) -> GeoIngestRun:
    payload = load_geojson(path)
    features = payload.get("features") or []
    if not isinstance(features, list):
        raise GeometryValidationError("features must be a list")

    seen_source_ids: set[str] = set()
    valid_features: list[dict[str, Any]] = []

    for idx, feature in enumerate(features):
        if not isinstance(feature, dict):
            raise GeometryValidationError(f"feature at index {idx} is not an object")
        source_id = feature_source_id(feature, idx)
        if source_id in seen_source_ids:
            continue
        seen_source_ids.add(source_id)
        geom = validate_feature_geometry(feature.get("geometry"))
        if geom.get("type") != "Point":
            raise GeometryValidationError("marina geometry must be Point")
        feature = {**feature, "geometry": geom}
        valid_features.append(feature)

    checksum = _checksum(valid_features)
    for idx, feature in enumerate(valid_features):
        source_id = feature_source_id(feature, idx)
        props = feature.get("properties") or {}
        lon, lat = feature["geometry"]["coordinates"]
        name = feature_name(feature, source_id)
        country = str(props.get("country_code") or props.get("ISO_SOV1") or "XX")[:2]
        port_id = f"port-{source_id}"[:64]
        existing = session.get(Port, port_id)
        if existing:
            existing.name = name
            existing.country_code = country
            existing.latitude = float(lat)
            existing.longitude = float(lon)
            existing.is_marina = True
        else:
            session.add(
                Port(
                    id=port_id,
                    name=name,
                    country_code=country,
                    latitude=float(lat),
                    longitude=float(lon),
                    region=props.get("region"),
                    is_marina=True,
                )
            )

    session.flush()
    marina_count = session.scalar(
        select(func.count()).select_from(Port).where(Port.is_marina.is_(True))
    )
    return _record_run(
        session,
        source_version=source_version,
        entity_kind=EntityKind.MARINAS,
        count=int(marina_count or len(valid_features)),
        checksum=checksum,
        strict_mode=strict_mode,
    )
