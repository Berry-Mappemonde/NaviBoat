from fastapi import APIRouter, Depends, Query
from sqlalchemy import func
from sqlalchemy.orm import Session

from app.database import get_db
from app.models.port import Port
from app.schemas.common import CatalogStatsOut, PortOut

router = APIRouter(prefix="/ports", tags=["ports"])


@router.get("", response_model=list[PortOut])
def list_ports(
    db: Session = Depends(get_db),
    q: str | None = None,
    min_lat: float | None = None,
    max_lat: float | None = None,
    min_lon: float | None = None,
    max_lon: float | None = None,
    limit: int = Query(500, le=2000),
):
    query = db.query(Port)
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
    return query.limit(limit).all()


@router.get("/catalog/stats", response_model=CatalogStatsOut)
def catalog_stats(db: Session = Depends(get_db)):
    from app.models.offer import Offer

    ports_count = db.query(func.count(Port.id)).scalar() or 0
    offers_count = db.query(func.count(Offer.id)).scalar() or 0
    return CatalogStatsOut(ports_seeded=ports_count, offers_count=offers_count)
