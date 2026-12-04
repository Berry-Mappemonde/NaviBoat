from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy.orm import Session, joinedload

from app.database import get_db
from app.models.voyage import Voyage, VoyageLeg
from app.schemas.common import VoyageLegOut, VoyageOut

router = APIRouter(prefix="/voyages", tags=["voyages"])


def _voyage_to_out(v: Voyage) -> VoyageOut:
    legs = []
    for leg in v.legs:
        offer_id = leg.offer.id if leg.offer and leg.offer.is_active else None
        legs.append(
            VoyageLegOut(
                id=leg.id,
                voyage_id=leg.voyage_id,
                leg_index=leg.leg_index,
                origin_port_id=leg.origin_port_id,
                dest_port_id=leg.dest_port_id,
                distance_nm=leg.distance_nm,
                berths_total=leg.berths_total,
                berths_left=leg.berths_left,
                departure_at=leg.departure_at,
                arrival_eta=leg.arrival_eta,
                offer_id=offer_id,
            )
        )
    return VoyageOut(
        id=v.id,
        title=v.title,
        showcase_flag=v.showcase_flag,
        total_distance_nm=v.total_distance_nm,
        departure_date=v.departure_date.isoformat() if v.departure_date else None,
        crew_size=v.crew_size,
        planned_route_note=v.planned_route_note,
        legs=legs,
    )


@router.get("", response_model=list[VoyageOut])
def list_voyages(db: Session = Depends(get_db), showcase_only: bool = False):
    q = db.query(Voyage).options(joinedload(Voyage.legs).joinedload(VoyageLeg.offer))
    if showcase_only:
        q = q.filter(Voyage.showcase_flag.is_(True))
    voyages = q.all()
    return [_voyage_to_out(v) for v in voyages]


@router.get("/showcase/berry-mappemonde", response_model=VoyageOut)
def berry_mappemonde_showcase(db: Session = Depends(get_db)):
    v = (
        db.query(Voyage)
        .options(joinedload(Voyage.legs).joinedload(VoyageLeg.offer))
        .filter(Voyage.id == "voyage-berry-mappemonde")
        .first()
    )
    if not v:
        raise HTTPException(status_code=404, detail="Showcase voyage not seeded")
    return _voyage_to_out(v)


@router.get("/{voyage_id}", response_model=VoyageOut)
def get_voyage(voyage_id: str, db: Session = Depends(get_db)):
    v = (
        db.query(Voyage)
        .options(joinedload(Voyage.legs).joinedload(VoyageLeg.offer))
        .filter(Voyage.id == voyage_id)
        .first()
    )
    if not v:
        raise HTTPException(status_code=404, detail="Voyage not found")
    return _voyage_to_out(v)
