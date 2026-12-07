"""Expedition offers stay on request, examples stay labelled, and the seed does not overwrite."""

from app.models.booking import Booking
from app.models.enums import LegalMode, OfferType
from app.models.offer import Offer
from app.models.voyage import Voyage, VoyageLeg
from app.seed.run_seed import seed_catalogue
from app.services.berry_voyage import BERRY_ID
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
    assert all("Leopard 46" in offer["description"] for offer in crew + cabins)
    assert all("not a third-party charter listing" in offer["description"] for offer in cabins)

    showcase = client.get("/api/voyages/showcase/berry-mappemonde").json()
    assert showcase["departure_date"] == "2027-05-15"
    assert showcase["crew_size"] == 6
    assert showcase["total_distance_nm"] == 38747
    first = showcase["legs"][0]
    assert first["departure_at"].startswith("2027-05-15")
    assert first["offer_id"] == "offer-berry-leg-01"
    assert first["cabin_offer_id"] == "offer-berry-cabin-01"
    assert (first["berths_left"], first["berths_total"]) == (5, 6)
    refused = client.post(
        "/api/bookings",
        headers={"Idempotency-Key": "expedition-on-request"},
        json={"offer_id": "offer-berry-cabin-01", "guest_name": "Guest"},
    )
    assert refused.status_code == 422
    assert "on request" in refused.json()["detail"].lower()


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
