from datetime import UTC, datetime
from math import asin, cos, radians, sin, sqrt
from typing import Literal

from fastapi import APIRouter, HTTPException, Query
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy import or_, select

from app.api.deps import CurrentUser, DbSession
from app.expedition import BERRY_ID, PLANNING_ROUTE
from app.models.booking import Booking
from app.models.enums import BookingStatus
from app.models.offer import Offer
from app.models.trust import EmergencyAlert
from app.models.voyage import Voyage, VoyageLeg
from app.services.berry_voyage import route_geojson
from app.time_utils import utc_now

router = APIRouter(prefix="/voyages", tags=["maritime safety"])
TrackingStatus = Literal["planned", "underway", "arrived", "unavailable"]


class RoutePosition(BaseModel):
    lat: float
    lon: float
    last_known_at: datetime


class TrackingOut(BaseModel):
    voyage_id: str
    leg_index: int | None
    status: TrackingStatus
    source: Literal["naviguide"] | None = None
    demo_mode: Literal[True] = True
    planned_route_note: str | None = None
    departure_at: datetime | None = None
    arrival_eta: datetime | None = None
    route_point_count: int = 0
    progress_percent: int | None = None
    position: RoutePosition | None = None


class EmergencyIn(BaseModel):
    model_config = ConfigDict(extra="forbid")

    leg_index: int = Field(ge=0, le=2**31 - 1, strict=True)


class EmergencyOut(RoutePosition):
    model_config = ConfigDict(from_attributes=True)

    id: int
    voyage_id: str
    leg_index: int
    triggered_by: str
    contacts_notified_json: list[str]
    demo_mode: Literal[True]
    created_at: datetime


def _utc(value: datetime | None) -> datetime | None:
    if value is None:
        return None
    return value.astimezone(UTC) if value.tzinfo else value.replace(tzinfo=UTC)


def _select_leg(voyage: Voyage, leg_index: int | None, now: datetime) -> VoyageLeg | None:
    if leg_index is not None:
        for leg in voyage.legs:
            if leg.leg_index == leg_index:
                return leg
        raise HTTPException(404, "Voyage leg not found.")
    if voyage.id == BERRY_ID:
        return next(iter(voyage.legs), None)
    for leg in voyage.legs:
        arrival = _utc(leg.arrival_eta)
        if arrival is None or now < arrival:
            return leg
    return voyage.legs[-1] if voyage.legs else None


def _route_position(points: list[list[float]], progress: float) -> list[float]:
    # Route vertices are unequally spaced. Advance by cumulative great-circle distance.
    if progress == 0:
        return points[0]
    if progress == 1:
        return points[-1]
    cumulative = [0.0]
    for (lon1, lat1), (lon2, lat2) in zip(points, points[1:], strict=False):
        a = sin(radians(lat2 - lat1) / 2) ** 2
        a += cos(radians(lat1)) * cos(radians(lat2)) * sin(radians(lon2 - lon1) / 2) ** 2
        cumulative.append(cumulative[-1] + 2 * asin(sqrt(min(1.0, a))))
    target = cumulative[-1] * progress
    index = min(range(len(cumulative)), key=lambda i: abs(cumulative[i] - target))
    return points[index]


def _tracking(voyage: Voyage, leg: VoyageLeg | None, now: datetime) -> TrackingOut:
    result = TrackingOut(
        voyage_id=voyage.id,
        leg_index=leg.leg_index if leg else None,
        status="unavailable",
    )
    if leg is None:
        return result
    if voyage.id == BERRY_ID:
        result.planned_route_note = PLANNING_ROUTE
    else:
        result.departure_at, result.arrival_eta = _utc(leg.departure_at), _utc(leg.arrival_eta)
    departure, arrival = result.departure_at, result.arrival_eta
    geometry = route_geojson(leg.route)
    if not geometry or not geometry["coordinates"]:
        return result

    points = geometry["coordinates"]
    progress = 0.0
    status: TrackingStatus = "planned"
    if departure and arrival and arrival > departure and now >= departure:
        progress = min(1.0, (now - departure) / (arrival - departure))
        status = "arrived" if progress == 1 else "underway"
    lon, lat = _route_position(points, progress)
    result.status = status
    result.source = "naviguide"
    result.route_point_count = len(points)
    result.progress_percent = round(progress * 100)
    result.position = RoutePosition(lat=lat, lon=lon, last_known_at=now)
    return result


@router.get("/{voyage_id}/tracking", response_model=TrackingOut)
def voyage_tracking(voyage_id: str, db: DbSession, leg_index: int | None = Query(None, ge=0)):
    voyage = db.get(Voyage, voyage_id)
    if voyage is None:
        raise HTTPException(404, "Voyage not found.")
    now = utc_now()
    return _tracking(voyage, _select_leg(voyage, leg_index, now), now)


@router.post("/{voyage_id}/emergency", response_model=EmergencyOut, status_code=201)
def record_demo_emergency(voyage_id: str, body: EmergencyIn, db: DbSession, user: CurrentUser):
    voyage = db.get(Voyage, voyage_id)
    if voyage is None:
        raise HTTPException(404, "Voyage not found.")
    now = utc_now()
    leg = _select_leg(voyage, body.leg_index, now)
    assert leg is not None
    if not voyage.showcase_flag:
        access = db.scalar(
            select(Offer.id)
            .outerjoin(Booking, Booking.offer_id == Offer.id)
            .where(
                Offer.voyage_leg_id == leg.id,
                or_(
                    Offer.owner_id == user.id,
                    (Booking.guest_user_id == user.id)
                    & (Booking.voyage_leg_id == leg.id)
                    & Booking.status.in_([BookingStatus.confirmed, BookingStatus.completed]),
                ),
            )
            .limit(1)
        )
        if access is None:
            raise HTTPException(404, "Voyage leg not found.")
    position = _tracking(voyage, leg, now).position
    if position is None:
        raise HTTPException(409, "This leg has no NAVIGUIDE position for the demo.")
    alert = EmergencyAlert(
        voyage_id=voyage.id,
        leg_index=leg.leg_index,
        triggered_by=user.id,
        **position.model_dump(),
        contacts_notified_json=[],
        demo_mode=True,
    )
    db.add(alert)
    db.commit()
    return alert
