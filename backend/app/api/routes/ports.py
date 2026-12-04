from typing import Annotated

from fastapi import APIRouter, Depends, Query
from sqlalchemy import func
from sqlalchemy.orm import Session

from app.database import get_db
from app.models.port import Port
from app.schemas.common import (
    CatalogStatsOut,
    IngestedCountsOut,
    LastGeoIngestRunOut,
    PortOut,
    ReferenceCatalogOut,
)

router = APIRouter(prefix="/ports", tags=["ports"])


@router.get("", response_model=list[PortOut])
def list_ports(
    db: Session = Depends(get_db),
    q: str | None = None,
    min_lat: float | None = None,
    max_lat: float | None = None,
    min_lon: float | None = None,
    max_lon: float | None = None,
    limit: int = Query(500, ge=1, le=2000),
    ids: Annotated[list[str] | None, Query(max_length=200)] = None,
):
    query = db.query(Port)
    if ids is not None:
        query = query.filter(Port.id.in_(ids))
    if q:
        like = f"%{q}%"
        query = query.filter(Port.name.ilike(like))
    if min_lat is not None:
        query = query.filter(Port.latitude >= min_lat)
    if max_lat is not None:
        query = query.filter(Port.latitude <= max_lat)
    if min_lon is not None:
        query = query.filter(Port.longitude >= min_lon)
    if max_lon is not None:
        query = query.filter(Port.longitude <= max_lon)
    return query.order_by(Port.name, Port.id).limit(limit).all()


@router.get("/catalog/stats", response_model=CatalogStatsOut)
def catalog_stats(db: Session = Depends(get_db)):
    from app.models.geo import Eez, GeoIngestRun, Mpa
    from app.models.offer import Offer

    ports_count = db.query(func.count(Port.id)).scalar() or 0
    marina_count = (
        db.query(func.count(Port.id))
        .filter(Port.is_marina.is_(True), Port.source_id.is_not(None))
        .scalar()
        or 0
    )
    mpa_count = db.query(func.count(Mpa.id)).filter(Mpa.is_public.is_(True)).scalar() or 0
    eez_count = db.query(func.count(Eez.id)).scalar() or 0
    offers_count = db.query(func.count(Offer.id)).filter(Offer.is_active.is_(True)).scalar() or 0

    ingest_runs = (
        db.query(GeoIngestRun)
        .filter((GeoIngestRun.entity_kind != "mpas") | GeoIngestRun.is_public.is_(True))
        .order_by(GeoIngestRun.ingested_at.desc())
        .limit(5)
        .all()
    )
    last_runs = [
        LastGeoIngestRunOut(
            source_version=run.source_version,
            entity_kind=run.entity_kind,
            record_count=int(run.record_count),
            ingested_at=run.ingested_at.isoformat(),
        )
        for run in ingest_runs
    ]

    return CatalogStatsOut(
        reference_catalog=ReferenceCatalogOut(),
        ingested_counts=IngestedCountsOut(
            marinas=marina_count,
            mpas=mpa_count,
            eezs=eez_count,
        ),
        ports_seeded=ports_count,
        offers_count=offers_count,
        last_geo_ingest_runs=last_runs,
    )
