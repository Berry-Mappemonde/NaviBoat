import pytest


@pytest.mark.parametrize(
    ("params", "cents", "psp"),
    [
        ({"base_amount_cents": 5000}, 5000, 170),
        ({"base_amount_eur": 50}, 5000, 170),
        ({"base_amount_cents": 1}, 1, 25),
        ({"base_amount_cents": 1500}, 1500, 69),
        ({"base_amount_eur": 15.005}, 1501, 69),
    ],
)
def test_price_preview_preserves_euros_and_returns_integer_cents(client, params, cents, psp):
    response = client.get("/api/pricing/preview", params=params)
    assert response.status_code == 200
    price = response.json()
    assert price["currency"] == "EUR"
    assert price["label_naviboat_fee"]
    expected = {
        "base_amount_cents": (cents, "base_amount_eur"),
        "psp_fee_cents": (psp, "psp_fee_eur"),
        "naviboat_fee_cents": (1, "naviboat_fee_eur"),
        "total_amount_cents": (cents + psp + 1, "total_eur"),
    }
    for key, (amount, legacy_key) in expected.items():
        assert type(price[key]) is int
        assert price[key] == amount
        assert price[legacy_key] == amount / 100


@pytest.mark.parametrize(
    "params",
    [
        {},
        {"base_amount_cents": 5000, "base_amount_eur": 50},
        {"base_amount_cents": 1.1},
        {"base_amount_cents": 0},
        {"base_amount_cents": -1},
        {"base_amount_cents": "abc"},
        {"base_amount_eur": 0},
        {"base_amount_eur": -1},
        {"base_amount_eur": "Infinity"},
    ],
)
def test_price_preview_rejects_invalid_input(client, params):
    assert client.get("/api/pricing/preview", params=params).status_code == 422


def test_offers_expose_cents_without_changing_the_five_catalogue_combinations(client):
    response = client.get("/api/offers")
    assert response.status_code == 200
    offers = response.json()
    assert {(offer["offer_type"], offer["legal_mode"]) for offer in offers} == {
        ("bareboat", "commercial_charter"),
        ("skippered_charter", "commercial_charter"),
        ("cabin", "commercial_charter"),
        ("voyage_leg", "commercial_charter"),
        ("voyage_leg", "co_navigation"),
    }

    leg = client.get("/api/offers/offer-berry-leg-01").json()
    assert leg["catalog_kind"] == "expedition"
    assert leg["price_on_request"] is True
    assert leg["price_source"] is None
    assert leg["base_amount_cents"] == 0
    assert leg["base_amount_eur"] == 0
    assert leg["daily_cost_cap_per_person_cents"] is None
    assert "Leopard 46" in leg["description"]
    assert leg["zero_profit_acknowledged"] is True
    assert leg["skipper_equal_share"] is True
    assert leg["deposit_amount_cents"] is None
    assert leg["deposit_amount_eur"] is None

    bareboat = client.get("/api/offers/offer-bareboat-split").json()
    assert bareboat["catalog_kind"] == "example"
    assert "Click&Boat help (22 Apr 2022)" in bareboat["price_source"]
    assert "docs/cahier-des-charges-mvp.md" in bareboat["price_source"]
    assert bareboat["deposit_amount_cents"] == 250000
    assert bareboat["deposit_amount_eur"] == 2500
    assert bareboat["daily_cost_cap_per_person_cents"] is None
    sample_cabin = client.get("/api/offers/offer-cabin-caribbean").json()
    assert sample_cabin["catalog_kind"] == "example"
    assert sample_cabin["price_source"] is None


def test_voyage_reads_expose_known_and_unknown_leg_schedules(client):
    showcase_response = client.get("/api/voyages/showcase/berry-mappemonde")
    assert showcase_response.status_code == 200
    showcase = showcase_response.json()
    assert len(showcase["legs"]) == 16
    leg = showcase["legs"][0]
    assert leg["id"] == "leg-berry-01"
    assert leg["offer_id"] == "offer-berry-leg-01"
    assert leg["departure_at"] == "2027-05-15T12:00:00"
    assert leg["arrival_eta"] > leg["departure_at"]
    assert (leg["berths_left"], leg["berths_total"]) == (5, 6)

    voyages_response = client.get("/api/voyages")
    assert voyages_response.status_code == 200
    voyages = {voyage["id"]: voyage for voyage in voyages_response.json()}
    assert voyages[showcase["id"]]["legs"] == showcase["legs"]
    unscheduled = voyages["voyage-med-hop"]["legs"][0]
    assert unscheduled["departure_at"] is None
    assert unscheduled["arrival_eta"] is None
    assert unscheduled["berths_left"] == 3
