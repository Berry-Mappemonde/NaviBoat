from app.models.enums import LegalMode, OfferType
from app.models.offer import Offer
from app.money import eur_to_cents
from app.services.validation import assert_offer_valid, validate_offer_compliance


def test_mode_a_requires_cap_and_skipper_share(db_session):
    bad = Offer(
        id="x",
        offer_type=OfferType.voyage_leg,
        legal_mode=LegalMode.co_navigation,
        title="bad",
        base_amount_cents=eur_to_cents(10),
        voyage_id="voyage-berry-mappemonde",
        origin_port_id="port-brest",
        dest_port_id="port-las-palmas",
    )
    errors = validate_offer_compliance(bad)
    assert any("daily cost cap" in e for e in errors)
    assert any("skipper equal share" in e for e in errors)


def test_mode_b_skippered_requires_credentials(db_session):
    offer = db_session.query(Offer).filter(Offer.id == "offer-skippered-cannes").one()
    assert_offer_valid(offer)


def test_commercial_voyage_leg_requires_all_mode_b_proofs(db_session):
    offer = db_session.query(Offer).filter(Offer.id == "offer-leg-atlantic-modeb").one()
    assert_offer_valid(offer)

    missing_nuc = Offer(
        id="leg-bad-nuc",
        offer_type=OfferType.voyage_leg,
        legal_mode=LegalMode.commercial_charter,
        title="bad",
        base_amount_cents=eur_to_cents(10),
        voyage_id="voyage-atlantic-hop",
        origin_port_id="port-las-palmas",
        dest_port_id="port-santa-cruz",
        passenger_liability_insurance_ref="RC-X",
        skipper_credential="Capitaine 200",
    )
    errors = validate_offer_compliance(missing_nuc)
    assert any("NUC" in e for e in errors)


def test_bareboat_must_be_commercial(db_session):
    bad = Offer(
        id="y",
        offer_type=OfferType.bareboat,
        legal_mode=LegalMode.co_navigation,
        title="invalid",
        base_amount_cents=eur_to_cents(100),
    )
    errors = validate_offer_compliance(bad)
    assert any("commercial_charter" in e for e in errors)
