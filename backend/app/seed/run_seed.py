"""Seed the demonstration catalogue and publish the sourced expedition headline.

The official Berry-Mappemonde distance (38,747 nm), departure (15 May 2027),
and crew size (6) come from the expedition and its NAVIGUIDE snapshot. The
showcase legs and ETAs are planning data. Berth inventory, rental examples,
compliance declarations, cost-sharing items, deposits and PSP fees are demo values.
"""

import json

from sqlalchemy.orm import Session

from app.database import SessionLocal, init_db
from app.models.enums import LegalMode, OfferType
from app.models.offer import CostShareLedger, Offer
from app.models.port import Port
from app.models.tariff import TariffConfig
from app.models.voyage import Voyage, VoyageLeg
from app.money import eur_to_cents
from app.services.berry_voyage import BERRY_CREW, BERRY_ID, sync_berry_voyage
from app.services.naviguide_client import get_naviguide_client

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

# Preserve the ten existing demonstration offer prices on a clean seed.
BERRY_OFFER_CENTS = (
    63315,
    184695,
    116095,
    168875,
    126630,
    68600,
    147735,
    221620,
    58030,
    200550,
)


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


def _seed_berry_voyage(db: Session) -> None:
    new_showcase = db.get(Voyage, BERRY_ID) is None
    voyage = sync_berry_voyage(db, get_naviguide_client())
    if not new_showcase:
        db.commit()
        return
    for leg, price_cents in zip(voyage.legs, BERRY_OFFER_CENTS, strict=False):
        idx = leg.leg_index
        offer_id = f"offer-berry-leg-{idx + 1:02d}"
        if db.get(Offer, offer_id) is not None:
            continue
        leg.berths_left = BERRY_CREW - 1
        origin = db.get_one(Port, leg.origin_port_id)
        dest = db.get_one(Port, leg.dest_port_id)
        offer = Offer(
            id=offer_id,
            offer_type=OfferType.voyage_leg,
            legal_mode=LegalMode.co_navigation,
            title=f"Berry-Mappemonde — leg {idx + 1} ({origin.name} → {dest.name})",
            description="Demo crew berth with estimated Mode A capped cost sharing.",
            origin_port_id=leg.origin_port_id,
            dest_port_id=leg.dest_port_id,
            voyage_id=voyage.id,
            voyage_leg_id=leg.id,
            base_amount_cents=price_cents,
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
            title="Commercial leg Las Palmas → La Palma",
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
            description="Demo listing with estimated pricing, deposit and sample declarations.",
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
