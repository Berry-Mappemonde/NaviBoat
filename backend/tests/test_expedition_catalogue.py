"""Expedition offers stay on request, examples stay labelled, and the seed does not overwrite."""

from datetime import date, datetime

from app.expedition import BERRY_ID, EXPEDITION_DESCRIPTION
from app.models.booking import Booking
from app.models.enums import LegalMode, OfferType
from app.models.offer import Offer
from app.models.voyage import Voyage, VoyageLeg
from app.seed.run_seed import seed_catalogue
from app.services.escrow import create_booking_with_escrow
from sqlalchemy import func, select


def test_partner_stages_publish_crew_berths_and_cabins_without_a_tariff(client):
    offers = client.get("/api/offers").json()
    crew = [offer for offer in offers if offer["id"].startswith("offer-berry-leg-")]
    cabins = [offer for offer in offers if offer["id"].startswith("offer-berry-cabin-")]
    assert len(crew) == len(cabins) == 16
    assert {offer["catalog_kind"] for offer in crew + cabins} == {"expedition"}
    assert all(offer["price_on_request"] and offer["base_amount_cents"] == 0 for offer in crew)
    assert all(offer["price_on_request"] and offer["price_source"] is None for offer in cabins)
    assert all(offer["legal_mode"] == "co_navigation" for offer in crew)
    assert all(offer["offer_type"] == "cabin" for offer in cabins)
    assert len(offers) == 38
    assert len(crew + cabins) == 32
    assert all(offer["description"] == EXPEDITION_DESCRIPTION for offer in crew + cabins)
    assert all(offer["base_amount_cents"] == 0 for offer in crew + cabins)

    showcase = client.get("/api/voyages/showcase/berry-mappemonde").json()
    assert showcase["expedition_summary"] == (
        "The Berry-Mappemonde expedition plans 17 stopovers over approximately "
        "39,300 nautical miles. No vessel has been acquired yet. The expedition will depart "
        "after a vessel is acquired. No date has been set. Crew berths and cabins are "
        "priced on request."
    )
    for leg in showcase["legs"]:
        assert leg["departure_at"] is leg["arrival_eta"] is None
        assert leg["berths_left"] is leg["berths_total"] is None
    first = showcase["legs"][0]
    assert first["offer_id"] == "offer-berry-leg-01"
    assert first["cabin_offer_id"] == "offer-berry-cabin-01"
    refused = client.post(
        "/api/bookings",
        headers={"Idempotency-Key": "expedition-on-request"},
        json={"offer_id": "offer-berry-cabin-01", "guest_name": "Guest"},
    )
    assert refused.status_code == 422
    assert "on request" in refused.json()["detail"].lower()


def test_saved_route_and_prior_seed_cannot_republish_a_schedule_or_inventory(client, db_session):
    voyage = db_session.get_one(Voyage, BERRY_ID)
    voyage.departure_date = date(2030, 1, 1)
    voyage.crew_size = 8
    voyage.total_distance_nm = 100
    voyage.naviguide_state = voyage.naviguide_state | {"provider": "remote", "distance_gap_nm": 8}
    leg = voyage.legs[0]
    leg.departure_at = datetime(2030, 1, 1)
    leg.arrival_eta = datetime(2030, 1, 2)
    leg.berths_left = 4
    leg.berths_total = 8
    leg.offer.description = "Crew berth on the Berry-Mappemonde expedition aboard a prior vessel"
    cabin = db_session.get_one(Offer, "offer-berry-cabin-01")
    cabin.description = "Cabin on the Berry-Mappemonde stage from the prior plan"
    db_session.commit()

    for reseed in (False, True):
        if reseed:
            seed_catalogue(db_session)
            assert leg.offer.description == cabin.description == EXPEDITION_DESCRIPTION
            assert leg.berths_left == 4
            assert leg.departure_at is leg.arrival_eta is None
        summary = client.get(f"/api/voyages/{BERRY_ID}").json()
        assert summary["total_distance_nm"] == 39_300
        assert (
            summary["departure_date"] is summary["crew_size"] is summary["distance_gap_nm"] is None
        )
        tracking = client.get(f"/api/voyages/{BERRY_ID}/tracking").json()
        detail = client.get(f"/api/voyages/{BERRY_ID}/legs/0").json()
        for item in (tracking, detail, summary["legs"][0]):
            assert item["departure_at"] is item["arrival_eta"] is None
            assert item["planned_route_note"] == "illustrative planning route"
        assert detail["berths_left"] is detail["berths_total"] is None
        for offer in (leg.offer, cabin):
            public = client.get(f"/api/offers/{offer.id}").json()
            assert public["description"] == EXPEDITION_DESCRIPTION
            assert public["price_on_request"] is True


def test_seed_does_not_overwrite_prices_bookings_or_publisher_offers(db_session):
    split = db_session.get_one(Offer, "offer-bareboat-split")
    split.title = "Kept by the publisher"
    split.base_amount_cents = 1234
    crew = db_session.get_one(Offer, "offer-berry-leg-01")
    crew.title = "Edited expedition title"
    berry = db_session.get_one(VoyageLeg, "leg-berry-01")
    berry.berths_left = 2
    med = db_session.get_one(VoyageLeg, "leg-med-hop-01")
    remaining = med.berths_left
    booking, _escrow = create_booking_with_escrow(
        db_session,
        booking_id="bkg_keep",
        offer_id="offer-leg-med-modea",
        guest_name="Kept",
    )
    db_session.add(
        Offer(
            id="offer-user-extra",
            offer_type=OfferType.bareboat,
            legal_mode=LegalMode.commercial_charter,
            catalog_kind="publisher",
            title="Publisher listing",
            origin_port_id="port-lorient",
            base_amount_cents=111,
            nuc_flag=True,
            passenger_liability_insurance_ref="USER-POLICY",
            is_active=True,
        )
    )
    db_session.commit()
    before = db_session.scalar(select(func.count()).select_from(Offer))

    seed_catalogue(db_session)
    db_session.expire_all()

    assert db_session.scalar(select(func.count()).select_from(Offer)) == before
    assert db_session.get_one(Offer, "offer-bareboat-split").title == "Kept by the publisher"
    assert db_session.get_one(Offer, "offer-bareboat-split").base_amount_cents == 1234
    assert db_session.get_one(Offer, "offer-berry-leg-01").title == "Edited expedition title"
    assert db_session.get_one(Offer, "offer-berry-leg-01").base_amount_cents == 0
    assert db_session.get_one(VoyageLeg, "leg-berry-01").berths_left == 2
    assert db_session.get_one(VoyageLeg, "leg-med-hop-01").berths_left == remaining - 1
    assert db_session.get(Booking, booking.id) is not None
    assert db_session.get_one(Offer, "offer-user-extra").title == "Publisher listing"
    assert db_session.get(Voyage, BERRY_ID) is not None
