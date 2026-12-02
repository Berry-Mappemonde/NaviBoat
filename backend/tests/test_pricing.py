from decimal import Decimal

from app.services.pricing import compute_price_breakdown


def test_cost_plus_one_cent(db_session):
    bd = compute_price_breakdown(db_session, 100.0)
    assert bd.naviboat_fee_eur == Decimal("0.01")
    assert bd.base_amount_eur == Decimal("100.00")
    assert bd.total_eur == bd.base_amount_eur + bd.psp_fee_eur + bd.naviboat_fee_eur
