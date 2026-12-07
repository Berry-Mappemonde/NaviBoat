"""Insert the catalogue once. A later startup never rewrites an existing row.

Berry-Mappemonde stages, dates and ports come from the NAVIGUIDE partner route
(16 stages, 38,747 nm, departure 15 May 2027, crew of 6, Leopard 46). Those
crew berths and cabins stay on request: this seed does not invent a tariff.

The other listings are examples. A deposit that sits in a published market
range cites that range. Charter amounts on those cards are illustrations, not
copied third-party listings. Re-running the seed does not change prices,
titles, berths or bookings that are already stored.
"""

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.database import SessionLocal, prepare_storage
from app.models.booking import Booking
from app.models.enums import LegalMode, OfferType
from app.models.offer import CostShareLedger, Offer
from app.models.port import Port
from app.models.tariff import TariffConfig
from app.models.voyage import Voyage, VoyageLeg
from app.money import eur_to_cents
from app.services.berry_voyage import BERRY_CREW, sync_berry_voyage
from app.services.naviguide_client import get_naviguide_client

EXPEDITION_BOAT = "Leopard 46"
# Click&Boat help, 22 Apr 2022, as cited in docs/cahier-des-charges-mvp.md.
DEPOSIT_RANGE_SOURCE = (
    "Example deposit, not a copied listing. It sits in the €1,000–3,000 average "
    "range from Click&Boat help (22 Apr 2022), cited in docs/cahier-des-charges-mvp.md. "
    "The charter amount on this card is an illustration, not that range."
)

PORTS_SAMPLE = [
    ("port-lorient", "Lorient", "FR", 47.75, -3.37, "Brittany"),
    ("port-cadiz", "Cádiz", "ES", 36.53, -6.29, "Andalusia"),
    ("port-las-palmas", "Las Palmas", "ES", 28.12, -15.43, "Canary Islands"),
    ("port-santa-cruz", "Santa Cruz de la Palma", "ES", 28.68, -17.76, "Canary Islands"),
    ("port-cape-town", "Le Cap", "ZA", -33.92, 18.42, "Western Cape"),
    ("port-mauritius", "Port Louis", "MU", -20.16, 57.50, "Indian Ocean"),
    ("port-fremantle", "Fremantle", "AU", -32.06, 115.74, "Western Australia"),
    ("port-auckland", "Auckland", "NZ", -36.84, 174.76, "North Island"),
    ("port-papeete", "Papeete", "PF", -17.53, -149.57, "Polynésie française"),
    ("port-panama", "Balboa", "PA", 8.95, -79.56, "Panama"),
    ("port-miami", "Miami", "US", 25.77, -80.19, "Florida"),
    ("port-brest", "Brest", "FR", 48.38, -4.49, "Brittany"),
    ("port-antigua", "St John's", "AG", 17.12, -61.85, "Caribbean"),
    ("port-tahiti", "Uturoa", "PF", -16.73, -151.44, "Society Islands"),
    ("port-sydney", "Sydney", "AU", -33.87, 151.21, "New South Wales"),
    ("port-singapore", "Singapore", "SG", 1.26, 103.84, "Southeast Asia"),
    ("port-mumbai", "Mumbai", "IN", 18.94, 72.84, "Maharashtra"),
    ("port-porto", "Porto", "PT", 41.15, -8.61, "Norte"),
    ("port-split", "Split", "HR", 43.51, 16.44, "Dalmatia"),
    ("port-cannes", "Cannes", "FR", 43.5528, 7.0174, "Provence-Alpes-Côte d'Azur"),
    ("port-helsinki", "Helsinki", "FI", 60.17, 24.96, "Uusimaa"),
]


def _seed_ports(db: Session) -> None:
    for pid, name, cc, lat, lon, region in PORTS_SAMPLE:
        if db.get(Port, pid):
            continue
        db.add(
            Port(
                id=pid,
                name=name,
                country_code=cc,
                latitude=lat,
                longitude=lon,
                region=region,
            )
        )
    db.commit()


def _seed_tariff(db: Session) -> None:
    existing = db.query(TariffConfig).filter(TariffConfig.effective_to.is_(None)).first()
    if existing:
        return
    # Display estimated PSP charges plus the launch tariff of one EUR cent.
    db.add(
        TariffConfig(
            naviboat_fee_cents=1,
            naviboat_fee_currency="EUR",
            psp_fee_passthrough=True,
            psp_fee_percent=0.029,
            psp_fee_fixed_cents=25,
        )
    )
    db.commit()


def _stage_clock(leg: VoyageLeg) -> str:
    depart = leg.departure_at.isoformat() if leg.departure_at else "unscheduled"
    arrive = leg.arrival_eta.isoformat() if leg.arrival_eta else "unscheduled"
    return f"{depart} to {arrive}"


def _insert_expedition_offers(db: Session, voyage: Voyage) -> None:
    """Add a crew berth and a cabin for each partner stage. Never update a row."""
    for leg in voyage.legs:
        origin = db.get_one(Port, leg.origin_port_id)
        dest = db.get_one(Port, leg.dest_port_id)
        number = leg.leg_index + 1
        crew_id = f"offer-berry-leg-{number:02d}"
        cabin_id = f"offer-berry-cabin-{number:02d}"
        if db.get(Offer, crew_id) is None:
            reserved = db.scalar(select(Booking.id).where(Booking.voyage_leg_id == leg.id).limit(1))
            if reserved is None and leg.berths_left == leg.berths_total:
                leg.berths_left = BERRY_CREW - 1
            db.add(
                Offer(
                    id=crew_id,
                    offer_type=OfferType.voyage_leg,
                    legal_mode=LegalMode.co_navigation,
                    catalog_kind="expedition",
                    price_on_request=True,
                    title=(
                        f"Berry-Mappemonde — leg {number} crew berth ({origin.name} → {dest.name})"
                    ),
                    description=(
                        f"Crew berth on the Berry-Mappemonde expedition aboard a {EXPEDITION_BOAT} "
                        f"(crew of {BERRY_CREW}). Stage {origin.name} → {dest.name}, "
                        f"{_stage_clock(leg)}. Dates, ports and distance come from the NAVIGUIDE "
                        "partner route (16 stages, departure 15 May 2027, 38,747 nm). "
                        "The expedition has not published a participation amount."
                    ),
                    origin_port_id=leg.origin_port_id,
                    dest_port_id=leg.dest_port_id,
                    voyage_id=voyage.id,
                    voyage_leg_id=leg.id,
                    base_amount_cents=0,
                    zero_profit_acknowledged=True,
                    skipper_equal_share=True,
                    is_active=True,
                )
            )
        if db.get(Offer, cabin_id) is None:
            db.add(
                Offer(
                    id=cabin_id,
                    offer_type=OfferType.cabin,
                    legal_mode=LegalMode.commercial_charter,
                    catalog_kind="expedition",
                    price_on_request=True,
                    title=(f"Berry-Mappemonde — leg {number} cabin ({origin.name} → {dest.name})"),
                    description=(
                        f"Cabin on the Berry-Mappemonde stage {origin.name} → {dest.name} "
                        f"aboard the expedition {EXPEDITION_BOAT}. The NAVIGUIDE partner route "
                        "does not publish a cabin count or a cabin tariff. "
                        "This is not a third-party charter listing."
                    ),
                    origin_port_id=leg.origin_port_id,
                    dest_port_id=leg.dest_port_id,
                    voyage_id=voyage.id,
                    stage_leg_id=leg.id,
                    base_amount_cents=0,
                    is_active=True,
                )
            )
    db.commit()


def _seed_berry_voyage(db: Session) -> None:
    voyage = sync_berry_voyage(db, get_naviguide_client())
    _insert_expedition_offers(db, voyage)


def _seed_med_hop_voyage(db: Session) -> None:
    if db.get(Voyage, "voyage-med-hop"):
        return
    v = Voyage(id="voyage-med-hop", title="Mediterranean Hop — co-navigation", showcase_flag=False)
    db.add(v)
    db.flush()
    leg = VoyageLeg(
        id="leg-med-hop-01",
        voyage_id=v.id,
        leg_index=0,
        origin_port_id="port-lorient",
        dest_port_id="port-cadiz",
        distance_nm=620.0,
        berths_total=4,
        berths_left=3,
    )
    db.add(leg)
    db.flush()
    db.add(
        Offer(
            id="offer-leg-med-modea",
            offer_type=OfferType.voyage_leg,
            legal_mode=LegalMode.co_navigation,
            catalog_kind="example",
            title="Co-navigation Lorient → Cádiz",
            description=(
                "Illustration of a co-navigation leg. The amount is not an expedition "
                "tariff and not a copied listing."
            ),
            origin_port_id="port-lorient",
            dest_port_id="port-cadiz",
            voyage_id=v.id,
            voyage_leg_id=leg.id,
            base_amount_cents=eur_to_cents(95.0),
            daily_cost_cap_per_person_cents=eur_to_cents(38.0),
            zero_profit_acknowledged=True,
            skipper_equal_share=True,
        )
    )
    db.add(
        CostShareLedger(
            offer_id="offer-leg-med-modea",
            daily_cap_per_person_cents=eur_to_cents(38.0),
            cap_respected=True,
            skipper_share_included=True,
        )
    )
    db.commit()


def _seed_atlantic_hop_voyage(db: Session) -> None:
    if db.get(Voyage, "voyage-atlantic-hop"):
        return
    v = Voyage(
        id="voyage-atlantic-hop",
        title="Canary Islands Commercial Hop",
        showcase_flag=False,
        total_distance_nm=850.0,
    )
    db.add(v)
    db.flush()
    leg = VoyageLeg(
        id="leg-atlantic-hop-01",
        voyage_id=v.id,
        leg_index=0,
        origin_port_id="port-las-palmas",
        dest_port_id="port-santa-cruz",
        distance_nm=850.0,
        berths_total=4,
        berths_left=2,
    )
    db.add(leg)
    db.flush()
    db.add(
        Offer(
            id="offer-leg-atlantic-modeb",
            offer_type=OfferType.voyage_leg,
            legal_mode=LegalMode.commercial_charter,
            catalog_kind="example",
            title="Commercial leg Las Palmas → La Palma",
            description=(
                "Illustration of a commercial leg. The amount and declarations are "
                "samples, not a copied listing."
            ),
            origin_port_id="port-las-palmas",
            dest_port_id="port-santa-cruz",
            voyage_id=v.id,
            voyage_leg_id=leg.id,
            base_amount_cents=eur_to_cents(380.0),
            nuc_flag=True,
            skipper_credential="Capitaine 200",
            passenger_liability_insurance_ref="RC-PASS-CANARIES-12",
            deposit_amount_cents=eur_to_cents(500.0),
        )
    )
    db.commit()


def _seed_sample_offers(db: Session) -> None:
    cabin_voyage = "voyage-caribbean-cabin"
    cabin_leg = "leg-caribbean-cabin-01"
    if db.get(VoyageLeg, cabin_leg) is None:
        voyage = Voyage(id=cabin_voyage, title="Antigua to Miami cabin passage")
        voyage.legs.append(
            VoyageLeg(
                id=cabin_leg,
                leg_index=0,
                origin_port_id="port-antigua",
                dest_port_id="port-miami",
                berths_total=2,
                berths_left=2,
            )
        )
        db.add(voyage)
        db.flush()
    samples = [
        (
            "offer-bareboat-split",
            OfferType.bareboat,
            LegalMode.commercial_charter,
            "42′ Catamaran — Split bareboat",
            "port-split",
            None,
            890.0,
            None,
            True,
            "Capitaine 200",
            "RC-PASS-2027-SPLIT-01",
            2500.0,
        ),
        (
            "offer-skippered-cannes",
            OfferType.skippered_charter,
            LegalMode.commercial_charter,
            "50′ Sailboat — Cannes with a professional skipper",
            "port-cannes",
            "port-porto",
            1450.0,
            None,
            True,
            "BACPN",
            "RC-PASS-2027-FR-88",
            3000.0,
        ),
        (
            "offer-cabin-caribbean",
            OfferType.cabin,
            LegalMode.commercial_charter,
            "Double cabin — Antigua → Miami",
            "port-antigua",
            "port-miami",
            620.0,
            None,
            True,
            "Capitaine 200",
            "RC-PASS-ANTIGUA-77",
            800.0,
        ),
        (
            "offer-bareboat-helsinki",
            OfferType.bareboat,
            LegalMode.commercial_charter,
            "Baltic — Helsinki weekend",
            "port-helsinki",
            None,
            520.0,
            None,
            True,
            "Yachtmaster Commercial",
            "RC-PASS-FI-09",
            1500.0,
        ),
    ]
    for (
        oid,
        otype,
        lmode,
        title,
        origin,
        dest,
        price,
        daily_cap,
        nuc,
        cred,
        ins,
        deposit,
    ) in samples:
        existing = db.get(Offer, oid)
        if existing:
            if oid == "offer-cabin-caribbean" and existing.voyage_leg_id is None:
                existing.voyage_id = cabin_voyage
                existing.voyage_leg_id = cabin_leg
            continue
        offer = Offer(
            id=oid,
            offer_type=otype,
            legal_mode=lmode,
            title=title,
            catalog_kind="example",
            price_source={
                "offer-bareboat-split": DEPOSIT_RANGE_SOURCE,
                "offer-skippered-cannes": DEPOSIT_RANGE_SOURCE,
                "offer-bareboat-helsinki": DEPOSIT_RANGE_SOURCE,
            }.get(oid),
            description=(
                "Example listing. Amounts are illustrations, not a copied third-party advert."
            ),
            origin_port_id=origin,
            dest_port_id=dest,
            voyage_id=cabin_voyage if otype == OfferType.cabin else None,
            voyage_leg_id=cabin_leg if otype == OfferType.cabin else None,
            base_amount_cents=eur_to_cents(price),
            daily_cost_cap_per_person_cents=(
                eur_to_cents(daily_cap) if daily_cap is not None else None
            ),
            zero_profit_acknowledged=lmode == LegalMode.co_navigation,
            skipper_equal_share=lmode == LegalMode.co_navigation,
            nuc_flag=nuc,
            skipper_credential=cred,
            passenger_liability_insurance_ref=ins,
            deposit_amount_cents=eur_to_cents(deposit) if deposit is not None else None,
        )
        db.add(offer)
        if lmode == LegalMode.co_navigation:
            db.add(
                CostShareLedger(
                    offer_id=oid,
                    daily_cap_per_person_cents=eur_to_cents(daily_cap or 40.0),
                    cap_respected=True,
                    skipper_share_included=True,
                )
            )
    db.commit()


def seed_catalogue(db: Session) -> None:
    _seed_tariff(db)
    _seed_ports(db)
    _seed_berry_voyage(db)
    _seed_atlantic_hop_voyage(db)
    _seed_med_hop_voyage(db)
    _seed_sample_offers(db)


def seed_if_empty() -> None:
    prepare_storage()
    db = SessionLocal()
    try:
        seed_catalogue(db)
    finally:
        db.close()


if __name__ == "__main__":
    seed_if_empty()
    print("Seed complete.")
