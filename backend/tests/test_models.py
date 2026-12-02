from app.models.enums import LegalMode, OfferType


def test_offer_type_coverage(db_session):
    from app.models.offer import Offer

    types = {o.offer_type for o in db_session.query(Offer).all()}
    assert types == {
        OfferType.bareboat,
        OfferType.skippered_charter,
        OfferType.cabin,
        OfferType.voyage_leg,
    }


def test_both_legal_modes_seeded(db_session):
    from app.models.offer import Offer

    modes = {o.legal_mode for o in db_session.query(Offer).all()}
    assert LegalMode.co_navigation in modes
    assert LegalMode.commercial_charter in modes
