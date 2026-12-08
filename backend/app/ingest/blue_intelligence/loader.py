"""GeoJSON loading and idempotent upsert."""

from __future__ import annotations

import hashlib
import json
import re
import uuid
from collections.abc import Iterator
from pathlib import Path
from typing import Any

from sqlalchemy import or_, select
from sqlalchemy.dialects.postgresql import insert as pg_insert
from sqlalchemy.dialects.sqlite import insert as sqlite_insert
from sqlalchemy.orm import Session

from app.ingest.blue_intelligence.config import EntityKind
from app.ingest.blue_intelligence.validation import (
    GeometryValidationError,
    feature_name,
    feature_source_id,
    polygon_to_wkt,
    properties_json,
    validate_feature_geometry,
    validate_geojson_root,
)
from app.models.geo import Eez, GeoIngestRun, Mpa
from app.models.port import Port
from app.time_utils import utc_now

# Public partner snapshot cec8356 and bundled synthetic fixtures. Per-layer
# digests prevent a restricted file from entering via a mislabeled layer.
APPROVED_INPUTS = {
    EntityKind.MARINAS: {
        "a2ad3b3cc1d0de7258a9bc1e6dbe3f3b24d73d6d933faa984729768556884c9c",
        "50e6905c3ea7cdc67294693df5416980ec2c9013a084e4aa1fc30922d9ae2939",
    },
    EntityKind.PORTS_OF_ENTRY: {
        "878b80ae773d9dbab7a9c1752f90fcc8a98b09490b0428507d05b445c9ffd7a0",
    },
    EntityKind.EEZS: {
        "37351ce0b1f852880bc2c86b546d03e6d81949991b791cc0ef1b7435004e78dd",
        "efe0fbf123a3d4a1acf0d76995158384460f934496e4331b4415a8ec6790bb29",
    },
    EntityKind.MPAS: {
        "13ff645be5da692d576a3c73608f1e1c24327d3cfa531af16259104b7b35964f",
        # 94 Brittany ProtectedSeas contours (contour_withheld false) and 50 UNESCO sites.
        "45e0af40dc20e7f67f6c76660f400e745fdce6083794c97c0954c8e05e3a997d",
    },
}


def load_geojson(path: Path, entity_kind: EntityKind) -> dict[str, Any]:
    raw = path.read_bytes()
    if hashlib.sha256(raw).hexdigest() not in APPROVED_INPUTS[entity_kind]:
        raise GeometryValidationError(f"Unapproved Blue Intelligence input for {entity_kind.value}")
    payload = json.loads(raw)
    if not isinstance(payload, dict):
        raise GeometryValidationError("GeoJSON root must be an object")
    validate_geojson_root(payload)
    return payload


def _features(
    payload: dict[str, Any],
) -> Iterator[tuple[str, dict[str, Any]]]:
    features = payload.get("features")
    if not isinstance(features, list):
        raise GeometryValidationError("features must be a list")
    seen: set[str] = set()
    for index, feature in enumerate(features):
        if not isinstance(feature, dict):
            raise GeometryValidationError(f"feature at index {index} is not an object")
        source_id = feature_source_id(feature, index)
        if not source_id or len(source_id) > 128:
            raise GeometryValidationError("source ID must contain 1–128 characters")
        if source_id not in seen:
            seen.add(source_id)
            yield (
                source_id,
                {**feature, "geometry": validate_feature_geometry(feature.get("geometry"))},
            )


def _record_run(
    session: Session,
    features: list[tuple[str, dict[str, Any]]],
    *,
    source_version: str,
    entity_kind: EntityKind,
    strict_mode: bool,
) -> GeoIngestRun:
    normalized = json.dumps(
        [feature for _, feature in features], sort_keys=True, separators=(",", ":")
    )
    run = GeoIngestRun(
        id=f"ingest-{uuid.uuid4().hex[:16]}",
        source_version=source_version,
        entity_kind=entity_kind.value,
        record_count=len(features),
        checksum_sha256=hashlib.sha256(normalized.encode("utf-8")).hexdigest(),
        ingested_at=utc_now(),
        strict_mode=strict_mode,
        is_public=True,
    )
    session.add(run)
    return run


def _upsert_area_geojson(
    session: Session,
    path: Path,
    model: type[Mpa] | type[Eez],
    *,
    source_version: str,
    strict_mode: bool,
) -> GeoIngestRun:
    is_mpa = model is Mpa
    entity_kind = EntityKind.MPAS if is_mpa else EntityKind.EEZS
    features = list(_features(load_geojson(path, entity_kind)))
    old_ids = {
        source_id: row_id
        for source_id, row_id in session.execute(select(model.source_id, model.id))
    }
    # The old loader used positional IDs for the partner EEZ file. Recover the
    # stable Marine Regions ID from stored properties before creating any rows.
    if not is_mpa:
        legacy = session.scalars(select(Eez).where(Eez.source_id.like("feature-%"))).all()
        for area in legacy:
            mrgid = json.loads(area.properties_json or "{}").get("mrgid")
            if mrgid is not None and str(mrgid) not in old_ids:
                area.source_id = str(mrgid)
                old_ids[area.source_id] = area.id
        session.flush()

    rows = []
    for source_id, feature in features:
        props = feature.get("properties") or {}
        withheld = bool(props.get("contour_withheld")) if is_mpa else False
        row_version = source_version
        feature_version = props.get("source_version") if is_mpa else None
        if isinstance(feature_version, str) and feature_version.strip():
            row_version = feature_version.strip()[:64]
        row: dict[str, Any] = {
            "id": old_ids.get(source_id) or _stable_id("mpa" if is_mpa else "eez", source_id),
            "source_id": source_id,
            "name": feature_name(feature, source_id),
            "source_version": row_version,
            "geom": None if withheld else polygon_to_wkt(feature["geometry"], repair=not is_mpa),
            "properties_json": properties_json(feature),
        }
        if is_mpa:
            row["is_public"] = True
            row["source"] = str(props.get("source") or "blue-intelligence")
            row["contour_withheld"] = withheld
        rows.append(row)
    _upsert(session, model, rows, conflict_key="source_id")
    return _record_run(
        session,
        features,
        source_version=source_version,
        entity_kind=entity_kind,
        strict_mode=strict_mode,
    )


def upsert_mpa_geojson(
    session: Session, path: Path, *, source_version: str, strict_mode: bool = False
) -> GeoIngestRun:
    return _upsert_area_geojson(
        session, path, Mpa, source_version=source_version, strict_mode=strict_mode
    )


def upsert_eez_geojson(
    session: Session, path: Path, *, source_version: str, strict_mode: bool = False
) -> GeoIngestRun:
    return _upsert_area_geojson(
        session, path, Eez, source_version=source_version, strict_mode=strict_mode
    )


def _stable_id(prefix: str, source_id: str) -> str:
    if len(prefix) + len(source_id) < 64 and re.fullmatch(r"[a-zA-Z0-9_-]+", source_id):
        return f"{prefix}-{source_id}"
    return f"{prefix}-{uuid.uuid5(uuid.NAMESPACE_URL, source_id).hex}"


def _upsert(
    session: Session,
    model: type[Port] | type[Mpa] | type[Eez],
    rows: list[dict[str, Any]],
    *,
    conflict_key: str,
) -> None:
    if not rows:
        return
    insert = pg_insert if session.get_bind().dialect.name == "postgresql" else sqlite_insert
    statement = insert(model.__table__)
    # Skip identical rows on re-import, preserving indexes and data pages.
    updates = {key: statement.excluded[key] for key in rows[0] if key != "id"}
    statement = statement.on_conflict_do_update(
        index_elements=[conflict_key],
        set_=updates,
        where=or_(
            *(model.__table__.c[key].is_distinct_from(value) for key, value in updates.items())
        ),
    )
    for start in range(0, len(rows), 1000):
        session.execute(statement, rows[start : start + 1000])


def upsert_port_geojson(
    session: Session,
    path: Path,
    *,
    source_version: str,
    entity_kind: EntityKind,
    strict_mode: bool = False,
) -> GeoIngestRun:
    is_marina = entity_kind == EntityKind.MARINAS
    features = list(_features(load_geojson(path, entity_kind)))
    existing = session.execute(select(Port.id, Port.source_id)).all()
    by_source = {source_id: port_id for port_id, source_id in existing if source_id is not None}
    legacy_ids = {port_id for port_id, source_id in existing if source_id is None}
    rows = []
    for source_id, feature in features:
        geometry = feature["geometry"]
        if geometry.get("type") != "Point":
            raise GeometryValidationError("port geometry must be Point")
        lon, lat = geometry["coordinates"][:2]
        props = feature.get("properties") or {}
        if not is_marina:
            source_id = f"poe:{source_id}"
        legacy_id = f"port-{source_id}"[:64]
        port_id = by_source.get(source_id)
        if port_id is None:
            port_id = legacy_id if legacy_id in legacy_ids else _stable_id("port", source_id)
        rows.append(
            {
                "id": port_id,
                "source_id": source_id,
                "source_version": source_version,
                "name": feature_name(feature, "Unnamed marina" if is_marina else "Unnamed port")[
                    :256
                ],
                "country_code": str(
                    props.get("country_code")
                    or props.get("country_iso2")
                    or props.get("ISO_SOV1")
                    or "XX"
                )[:2],
                "latitude": lat,
                "longitude": lon,
                "region": str(props.get("region") or props.get("city") or "")[:128] or None,
                "is_marina": is_marina,
            }
        )
    _upsert(session, Port, rows, conflict_key="id")
    return _record_run(
        session,
        features,
        source_version=source_version,
        entity_kind=entity_kind,
        strict_mode=strict_mode,
    )


def upsert_marina_geojson(
    session: Session, path: Path, *, source_version: str, strict_mode: bool = False
) -> GeoIngestRun:
    return upsert_port_geojson(
        session,
        path,
        source_version=source_version,
        entity_kind=EntityKind.MARINAS,
        strict_mode=strict_mode,
    )
