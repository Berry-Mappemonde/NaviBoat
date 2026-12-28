from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy import select
from sqlalchemy.orm import Session, joinedload

from app.api.deps import DbSession, require_roles
from app.expedition import (
    APPROXIMATE_DISTANCE_NM,
    BERRY_ID,
    EXPEDITION_SUMMARY,
    PLANNED_STOPOVERS,
    PLANNING_ROUTE,
)
from app.models.enums import OfferType, UserRole
from app.models.voyage import Voyage, VoyageLeg
from app.schemas.common import LegLineString, VoyageLegDetailOut, VoyageLegOut, VoyageOut
from app.services.berry_voyage import route_geojson, sync_berry_voyage
from app.services.naviguide_client import NaviguideClient, get_naviguide_client

router = APIRouter(prefix="/voyages", tags=["voyages"])


def _leg_to_out(leg: VoyageLeg) -> VoyageLegOut:
    planning = leg.voyage_id == BERRY_ID
    geometry = route_geojson(leg.route)
    return VoyageLegOut(
        id=leg.id,
        voyage_id=leg.voyage_id,
        leg_index=leg.leg_index,
        origin_port_id=leg.origin_port_id,
        dest_port_id=leg.dest_port_id,
        distance_nm=leg.distance_nm,
        source_distance_nm=leg.source_distance_nm,
        planned_route_note=PLANNING_ROUTE if planning else None,
        berths_total=None if planning else leg.berths_total,
        berths_left=None if planning else leg.berths_left,
        departure_at=None if planning else leg.departure_at,
        arrival_eta=None if planning else leg.arrival_eta,
        offer_id=leg.offer.id if leg.offer and leg.offer.is_active else None,
        cabin_offer_id=_cabin_offer_id(leg),
        route=LegLineString.model_validate(geometry) if geometry else None,
    )


def _cabin_offer_id(leg: VoyageLeg) -> str | None:
    cabin = next(
        (
            offer
            for offer in leg.stage_offers
            if offer.is_active and offer.offer_type == OfferType.cabin
        ),
        None,
    )
    return cabin.id if cabin else None


def _voyage_options():
    return (
        joinedload(Voyage.legs).joinedload(VoyageLeg.offer),
        joinedload(Voyage.legs).joinedload(VoyageLeg.stage_offers),
    )


def _voyage_to_out(voyage: Voyage) -> VoyageOut:
    # Apply current facts even when reading a saved route before the next sync.
    planning = voyage.id == BERRY_ID
    state = voyage.naviguide_state or {}
    if planning:
        state = state | {"distance_gap_nm": None}
    return VoyageOut(
        id=voyage.id,
        title=voyage.title,
        showcase_flag=voyage.showcase_flag,
        total_distance_nm=APPROXIMATE_DISTANCE_NM if planning else voyage.total_distance_nm,
        distance_is_approximate=True if planning else None,
        planned_stopovers=PLANNED_STOPOVERS if planning else None,
        vessel_acquired=False if planning else None,
        expedition_summary=EXPEDITION_SUMMARY if planning else None,
        departure_date=(
            voyage.departure_date.isoformat() if not planning and voyage.departure_date else None
        ),
        crew_size=None if planning else voyage.crew_size,
        planned_route_note=PLANNING_ROUTE if planning else voyage.planned_route_note,
        legs=[_leg_to_out(leg) for leg in voyage.legs],
        **state,
    )


def _read_voyage(db: Session, voyage_id: str) -> VoyageOut:
    voyage = db.get(Voyage, voyage_id, options=_voyage_options())
    if not voyage:
        raise HTTPException(status_code=404, detail="Voyage not found")
    return _voyage_to_out(voyage)


@router.get("", response_model=list[VoyageOut])
def list_voyages(db: DbSession, showcase_only: bool = False):
    query = select(Voyage).options(*_voyage_options())
    if showcase_only:
        query = query.where(Voyage.showcase_flag.is_(True))
    return [_voyage_to_out(voyage) for voyage in db.scalars(query).unique()]


@router.get("/showcase/berry-mappemonde", response_model=VoyageOut)
def berry_mappemonde_showcase(db: DbSession):
    return _read_voyage(db, BERRY_ID)


@router.post(
    "/showcase/berry-mappemonde/sync",
    response_model=VoyageOut,
    dependencies=[Depends(require_roles(UserRole.admin))],
)
def sync_berry_showcase(
    db: DbSession, partner: Annotated[NaviguideClient, Depends(get_naviguide_client)]
):
    voyage = sync_berry_voyage(db, partner)
    db.commit()
    return _voyage_to_out(voyage)


@router.get("/{voyage_id}/legs/{leg_index}", response_model=VoyageLegDetailOut)
def get_voyage_leg(voyage_id: str, leg_index: int, db: DbSession):
    leg = db.scalar(
        select(VoyageLeg)
        .where(VoyageLeg.voyage_id == voyage_id, VoyageLeg.leg_index == leg_index)
        .options(
            joinedload(VoyageLeg.offer),
            joinedload(VoyageLeg.stage_offers),
            joinedload(VoyageLeg.voyage),
        )
    )
    if leg is None:
        raise HTTPException(status_code=404, detail="Voyage leg not found")
    state = leg.voyage.naviguide_state or {}
    return VoyageLegDetailOut(
        **_leg_to_out(leg).model_dump(),
        weather_window=leg.weather_window_json,
        formalities=leg.formalities_json,
        mpa_eez_alerts=leg.mpa_eez_alerts_json,
        degraded=state.get("degraded", False),
        degraded_reason=state.get("degraded_reason"),
    )


@router.get("/{voyage_id}", response_model=VoyageOut)
def get_voyage(voyage_id: str, db: DbSession):
    return _read_voyage(db, voyage_id)
