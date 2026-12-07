from decimal import ROUND_HALF_UP, Decimal

import pytest
from app.models.enums import LegalMode, OfferType
from app.models.offer import Offer
from app.models.voyage import VoyageLeg
from app.money import eur_to_cents
from app.services.escrow import BerthCapacityError, create_booking_with_escrow
from app.services.pricing import compute_price_breakdown
from app.services.validation import validate_offer_compliance
from hypothesis import HealthCheck, given, settings
from hypothesis import strategies as st


def _rounded_eur(amount: Decimal) -> Decimal:
    return amount.quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)


@given(
    base_cents=st.integers(min_value=0, max_value=5_000_000),
)
@settings(
    max_examples=200,
    deadline=None,
    suppress_health_check=[HealthCheck.function_scoped_fixture],
)
def test_total_equals_base_plus_psp_plus_naviboat_fee(db_session, base_cents: int):
    base_amount = Decimal(base_cents) / Decimal(100)
    bd = compute_price_breakdown(db_session, float(base_amount))
    assert bd.total_eur == _rounded_eur(bd.base_amount_eur + bd.psp_fee_eur + bd.naviboat_fee_eur)
    assert bd.naviboat_fee_eur == Decimal("0.01")
    assert bd.base_amount_eur >= Decimal("0")
    assert bd.psp_fee_eur >= Decimal("0")
    assert bd.total_eur >= Decimal("0")
    assert bd.as_dict()["label_naviboat_fee"] == "Frais NaviBoat (prix coûtant + 0,01 €)"


def test_commercial_voyage_leg_rejects_partial_credentials():
    partial = Offer(
        id="leg-commercial-partial",
        offer_type=OfferType.voyage_leg,
        legal_mode=LegalMode.commercial_charter,
        title="Partial",
        base_amount_cents=eur_to_cents(100),
        voyage_id="voyage-atlantic-hop",
        origin_port_id="port-las-palmas",
        dest_port_id="port-santa-cruz",
        nuc_flag=True,
        passenger_liability_insurance_ref="RC-ONLY",
    )
    errors = validate_offer_compliance(partial)
    assert any("skipper credential" in e for e in errors)

    with_insurance_only = Offer(
        id="leg-commercial-insurance",
        offer_type=OfferType.voyage_leg,
        legal_mode=LegalMode.commercial_charter,
        title="Insurance only",
        base_amount_cents=eur_to_cents(100),
        voyage_id="voyage-atlantic-hop",
        origin_port_id="port-las-palmas",
        dest_port_id="port-santa-cruz",
        passenger_liability_insurance_ref="RC-1",
    )
    errors = validate_offer_compliance(with_insurance_only)
    assert any("NUC" in e for e in errors)
    assert any("skipper credential" in e for e in errors)
    assert not any("passenger liability insurance reference" in e for e in errors)


def test_mode_a_voyage_leg_requires_cost_sharing_fields():
    offer = Offer(
        id="mode-a-leg",
        offer_type=OfferType.voyage_leg,
        legal_mode=LegalMode.co_navigation,
        title="Mode A",
        base_amount_cents=eur_to_cents(50),
        voyage_id="voyage-med-hop",
        origin_port_id="port-lorient",
        dest_port_id="port-cadiz",
        daily_cost_cap_per_person_cents=eur_to_cents(40.0),
        zero_profit_acknowledged=True,
        skipper_equal_share=True,
    )
    assert validate_offer_compliance(offer) == []


def test_berth_overbooking_rejected(db_session):
    leg = db_session.get(VoyageLeg, "leg-med-hop-01")
    leg.berths_left = 1
    db_session.commit()

    with pytest.raises(BerthCapacityError):
        create_booking_with_escrow(
            db_session,
            booking_id="bkg_overbook",
            offer_id="offer-leg-med-modea",
            guest_name="Over",
            base_amount_eur=10.0,
            berths_reserved=2,
        )
    db_session.rollback()
    leg = db_session.get(VoyageLeg, "leg-med-hop-01")
    assert leg.berths_left == 1
