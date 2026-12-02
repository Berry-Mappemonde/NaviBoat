import json
from datetime import date, datetime

from sqlalchemy.orm import Session

from app.database import SessionLocal, init_db
from app.money import eur_to_cents
from app.models.enums import LegalMode, OfferType
from app.models.offer import CostShareLedger, Offer
from app.models.port import Port
from app.models.tariff import TariffConfig
from app.models.voyage import Voyage, VoyageLeg

BERRY_TOTAL_NM = 38747
BERRY_DEPARTURE = date(2027, 5, 15)
BERRY_CREW = 6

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
    ("port-helsinki", "Helsinki", "FI", 60.17, 24.96, "Uusimaa"),
]

BERRY_LEG_CHAIN = [
    ("port-brest", "port-las-palmas", 1200),
    ("port-las-palmas", "port-cape-town", 3500),
    ("port-cape-town", "port-mauritius", 2200),
    ("port-mauritius", "port-fremantle", 3200),
    ("port-fremantle", "port-sydney", 2400),
    ("port-sydney", "port-auckland", 1300),
    ("port-auckland", "port-papeete", 2800),
    ("port-papeete", "port-panama", 4200),
    ("port-panama", "port-miami", 1100),
    ("port-miami", "port-brest", 3800),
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


def _seed_berry_voyage(db: Session) -> None:
    if db.get(Voyage, "voyage-berry-mappemonde"):
        return
    voyage = Voyage(
        id="voyage-berry-mappemonde",
        title="Expédition Berry-Mappemonde — circumnavigation vitrine",
        showcase_flag=True,
        total_distance_nm=BERRY_TOTAL_NM,
        departure_date=BERRY_DEPARTURE,
        crew_size=BERRY_CREW,
        planned_route_note=(
            f"Route inaugurale officielle : {BERRY_TOTAL_NM} milles nautiques, "
            f"départ le {BERRY_DEPARTURE.isoformat()}, équipage de {BERRY_CREW}."
        ),
    )
    db.add(voyage)
    db.flush()

    base_depart = datetime(2027, 5, 15, 10, 0, 0)
    for idx, (origin, dest, dist) in enumerate(BERRY_LEG_CHAIN):
        leg_id = f"leg-berry-{idx + 1:02d}"
        leg = VoyageLeg(
            id=leg_id,
            voyage_id=voyage.id,
            leg_index=idx,
            origin_port_id=origin,
            dest_port_id=dest,
            distance_nm=float(dist),
            departure_at=base_depart,
            berths_total=BERRY_CREW,
            berths_left=max(0, BERRY_CREW - 1),
        )
        db.add(leg)
        db.flush()
        offer = Offer(
            id=f"offer-berry-leg-{idx + 1:02d}",
            offer_type=OfferType.voyage_leg,
            legal_mode=LegalMode.co_navigation,
            title=f"Berry-Mappemonde — leg {idx + 1} ({origin} → {dest})",
            description="Poste équipier en co-navigation (Mode A), caisse de bord plafonnée.",
            origin_port_id=origin,
            dest_port_id=dest,
            voyage_id=voyage.id,
            voyage_leg_id=leg_id,
            base_amount_cents=eur_to_cents(round(35.0 * (dist / 100), 2)),
            daily_cost_cap_per_person_cents=eur_to_cents(42.0),
            zero_profit_acknowledged=True,
            skipper_equal_share=True,
        )
        db.add(offer)
        db.add(
            CostShareLedger(
                offer_id=offer.id,
                daily_cap_per_person_cents=eur_to_cents(42.0),
                cap_respected=True,
                skipper_share_included=True,
                items_json=json.dumps([{"label": "provisioning", "eur": 12.0}]),
            )
        )
    db.commit()


def _seed_med_hop_voyage(db: Session) -> None:
    if db.get(Voyage, "voyage-med-hop"):
        return
    v = Voyage(id="voyage-med-hop", title="Hop Méditerranée — co-navigation", showcase_flag=False)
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
            title="Co-navigation Lorient → Cádiz",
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
        title="Hop commercial Canaries",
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
            title="Leg commercial Las Palmas → La Palma",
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
    samples = [
        (
            "offer-bareboat-split",
            OfferType.bareboat,
            LegalMode.commercial_charter,
            "Catamaran 42′ — Split sans skipper",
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
            "Voilier 50′ — Cannes avec skipper pro",
            "port-split",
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
            "Cabine double — Antigua → Miami",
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
            "Baltique — Helsinki week-end",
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
        if db.get(Offer, oid):
            continue
        offer = Offer(
            id=oid,
            offer_type=otype,
            legal_mode=lmode,
            title=title,
            origin_port_id=origin,
            dest_port_id=dest,
            base_amount_cents=eur_to_cents(price),
            daily_cost_cap_per_person_cents=eur_to_cents(daily_cap) if daily_cap is not None else None,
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


def seed_if_empty() -> None:
    init_db()
    db = SessionLocal()
    try:
        _seed_tariff(db)
        _seed_ports(db)
        _seed_berry_voyage(db)
        _seed_atlantic_hop_voyage(db)
        _seed_med_hop_voyage(db)
        _seed_sample_offers(db)
    finally:
        db.close()


if __name__ == "__main__":
    seed_if_empty()
    print("Seed complete.")