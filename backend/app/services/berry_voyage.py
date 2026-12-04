"""Hydrate the showcase atomically while preserving NaviBoat inventory and pricing."""

from datetime import UTC, date, datetime
from typing import Any

from app.models.geo import Eez, Mpa
from app.models.port import Port
from app.models.voyage import Voyage, VoyageLeg
from app.services.naviguide_client import EEZ_SOURCE, NaviguideClient, surface_line
from geoalchemy2.shape import to_shape
from shapely.geometry import LineString
from shapely.wkb import loads as load_wkb
from shapely.wkt import loads as load_wkt
from sqlalchemy import func, select
from sqlalchemy.orm import Session, selectinload

BERRY_ID = "voyage-berry-mappemonde"
BERRY_CREW = 6

# Country/territory codes for named NAVIGUIDE ports. Positions come from source lines.
PORTS = {
    "La Rochelle": ("la-rochelle", "FR"),
    "Ajaccio (Corse)": ("ajaccio", "FR"),
    "Fort-de-France (Martinique)": ("fort-de-france", "MQ"),
    "Pointe-à-Pitre (Guadeloupe)": ("pointe-a-pitre", "GP"),
    "Gustavia (Saint-Barthélemy)": ("gustavia", "BL"),
    "Marigot (Saint-Martin)": ("marigot", "MF"),
    "Cayenne (Guyane)": ("cayenne", "GF"),
    "Halifax (Nouvelle-Écosse)": ("halifax", "CA"),
    "Saint-Pierre (Saint-Pierre-et-Miquelon)": ("saint-pierre", "PM"),
    "Papeete (Polynésie française)": ("papeete", "PF"),
    "Mata-Utu (Wallis-et-Futuna)": ("mata-utu", "WF"),
    "Nouméa (Nouvelle-Calédonie)": ("noumea", "NC"),
    "Dzaoudzi (Mayotte)": ("dzaoudzi", "YT"),
    "Tromelin (TAAF)": ("tromelin", "TF"),
    "Saint-Gilles (La Réunion)": ("saint-gilles", "RE"),
    "Europa (TAAF)": ("europa", "TF"),
}


def _port(
    db: Session,
    ports: dict[str, Port],
    name: str,
    position: tuple[float, float],
) -> Port:
    if name not in ports:
        slug, country = PORTS[name]
        port_id = f"port-berry-{slug}"
        port = db.get(Port, port_id)
        if port is None:
            lon, lat = position
            port = Port(id=port_id, name=name, country_code=country, latitude=lat, longitude=lon)
            db.add(port)
        ports[name] = port
    return ports[name]


def _db_crossings(db: Session, layer: type[Eez] | type[Mpa], line: Any) -> list[dict] | None:
    public_only = [Mpa.is_public.is_(True)] if layer is Mpa else []
    fields = (layer.name, layer.source_id, layer.source_version)
    if db.get_bind().dialect.name == "postgresql":
        if db.scalar(select(layer.id).where(*public_only).limit(1)) is None:
            return None
        hits = db.execute(
            select(*fields)
            .where(*public_only)
            .where(func.ST_Intersects(layer.geom, func.ST_GeomFromWKB(line.wkb, 4326)))
        ).all()
        crossings = [(name, source_id, version) for name, source_id, version in hits]
    else:
        catalog = db.execute(select(*fields, layer.geom).where(*public_only)).all()
        if not catalog:
            return None
        crossings = [
            (name, source_id, version)
            for name, source_id, version, geometry in catalog
            if line.intersects(load_wkt(geometry))
        ]
    return [
        {"name": name, "source_id": source_id, "source_version": version}
        for name, source_id, version in sorted(crossings, key=lambda item: item[1])
    ]


def route_geojson(value: Any) -> dict[str, Any] | None:
    if value is None:
        return None
    line = load_wkb(bytes.fromhex(value)) if isinstance(value, str) else to_shape(value)
    return {"type": "LineString", "coordinates": [list(point) for point in line.coords]}


def sync_berry_voyage(db: Session, client: NaviguideClient) -> Voyage:
    partner = client.read()
    postgres = db.get_bind().dialect.name == "postgresql"
    if postgres:
        # Serialize bootstrap and updates from concurrent workers, even before the first seed.
        db.execute(select(func.pg_advisory_xact_lock(func.hashtext(BERRY_ID))))
    voyage = db.get(
        Voyage,
        BERRY_ID,
        populate_existing=True,
        options=[selectinload(Voyage.legs).selectinload(VoyageLeg.offer)],
    )
    if (
        voyage
        and voyage.naviguide_state
        and partner.degraded_reason
        and (
            voyage.naviguide_state.get("provider") == "remote"
            or (client.base_url and partner.provider == "snapshot")
        )
    ):
        # The hydrated database survives worker restarts and is preferred over the bundled route.
        voyage.naviguide_state = voyage.naviguide_state | {
            "degraded": True,
            "degraded_reason": f"{partner.degraded_reason}. Serving saved route.",
        }
        return voyage

    route = partner.route
    fallback = "cached live route" if partner.provider == "remote" else "partner snapshot"
    if voyage is None:
        voyage = Voyage(id=BERRY_ID, title="Berry-Mappemonde Expedition", showcase_flag=True)
        db.add(voyage)
    voyage.total_distance_nm = route.summary.officialTotalNm
    voyage.departure_date = date.fromisoformat(route.summary.officialDeparture)
    voyage.crew_size = BERRY_CREW
    voyage.planned_route_note = "Official expedition distance and NAVIGUIDE route distance differ."
    voyage.naviguide_state = {
        "provider": partner.provider,
        "routed_distance_nm": route.summary.computedRouteNm,
        "distance_gap_nm": route.summary.gapNm,
        "official_source": route.summary.officialSource,
        "route_source": route.summary.routerSource,
        "degraded": partner.degraded_reason is not None,
        "degraded_reason": (
            f"{partner.degraded_reason}. Serving {fallback}." if partner.degraded_reason else None
        ),
    }
    existing_legs = {leg.leg_index: leg for leg in voyage.legs}
    ports: dict[str, Port] = {}
    for routed in route.legs:
        plan = routed.plan
        leg = existing_legs.get(plan.index)
        if leg is None:
            leg = VoyageLeg(
                id=f"leg-berry-{plan.index + 1:02d}",
                leg_index=plan.index,
                berths_left=BERRY_CREW,
            )
            voyage.legs.append(leg)
        origin = _port(db, ports, routed.origin, routed.coordinates[0])
        destination = _port(db, ports, routed.destination, routed.coordinates[-1])
        offer = leg.offer
        if (
            offer
            and offer.id == f"offer-berry-leg-{plan.index + 1:02d}"
            and offer.owner_id is None
            and offer.title
            == (
                f"Berry-Mappemonde — leg {plan.index + 1} "
                f"({offer.origin_port_id} → {offer.dest_port_id})"
            )
        ):
            # Correct the autogenerated legacy catalogue label and ports in place.
            offer.origin_port_id = origin.id
            offer.dest_port_id = destination.id
            offer.title = (
                f"Berry-Mappemonde — leg {plan.index + 1} ({origin.name} → {destination.name})"
            )
        leg.origin_port_id = origin.id
        leg.dest_port_id = destination.id
        leg.berths_total = BERRY_CREW
        leg.distance_nm = leg.source_distance_nm = plan.legNm
        leg.departure_at = _utc_naive(plan.departIso)
        leg.arrival_eta = _utc_naive(plan.arriveIso)
        line = LineString(routed.coordinates)
        leg.route = func.ST_GeogFromWKB(line.wkb) if postgres else line.wkb_hex
        leg.weather_window_json = plan.weatherWindow
        leg.formalities_json = plan.formalities

        planar_line = surface_line(routed.coordinates)
        eez_crossings = client.eez_crossings(planar_line)
        eez_source = EEZ_SOURCE if eez_crossings is not None else None
        if eez_crossings is None:
            eez_crossings = _db_crossings(db, Eez, planar_line)
            if eez_crossings is not None:
                eez_source = "NaviBoat EEZ catalogue"
        leg.mpa_eez_alerts_json = {
            "eez_crossings": eez_crossings,
            "eez_source": eez_source,
            "eez_observation": routed.eez_observation
            or client.eez_at_snapshot(routed.coordinates[len(routed.coordinates) // 2]),
            "partner_eez": plan.zees,
            "mpa_crossings": _db_crossings(db, Mpa, planar_line),
            "partner_mpa_count": plan.ampCount,
        }
    db.flush()
    return voyage


def _utc_naive(value: datetime) -> datetime:
    # The existing schedule columns have no timezone. Keep their UTC storage convention.
    return value.astimezone(UTC).replace(tzinfo=None)
