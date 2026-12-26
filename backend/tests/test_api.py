from uuid import uuid4


def test_health(client):
    r = client.get("/api/health")
    assert r.status_code == 200
    assert r.json()["status"] == "ok"


def test_list_offers_filters(client):
    r = client.get(
        "/api/offers",
        params={"offer_type": "voyage_leg", "legal_mode": "co_navigation"},
    )
    assert r.status_code == 200
    data = r.json()
    assert len(data) >= 1
    assert all(o["legal_mode"] == "co_navigation" for o in data)


def test_berry_showcase(client):
    r = client.get("/api/voyages/showcase/berry-mappemonde")
    assert r.status_code == 200
    body = r.json()
    assert body["total_distance_nm"] == 39_300
    assert body["distance_is_approximate"] is True
    assert body["planned_stopovers"] == 17
    assert body["vessel_acquired"] is False
    assert body["crew_size"] is body["departure_date"] is None
    assert body["planned_route_note"] == "illustrative planning route"
    assert body["distance_gap_nm"] is None


def test_pricing_preview(client):
    r = client.get("/api/pricing/preview", params={"base_amount_eur": 50})
    assert r.status_code == 200
    j = r.json()
    assert j["naviboat_fee_eur"] == 0.01
    assert j["total_eur"] > 50


def test_catalog_stats(client):
    r = client.get("/api/ports/catalog/stats")
    assert r.status_code == 200
    j = r.json()
    assert j["marinas_reference_count"] == 31780
    assert j["mpa_reference_count"] == 4195
    assert j["eez_reference_count"] == 285
    assert j["ingested_counts"]["marinas"] == 0
    assert j["ports_seeded"] >= 1
    assert j["reference_catalog"]["eezs"] == 285


def test_berry_leg_distances_sum_to_partner_total(client):
    r = client.get("/api/voyages/showcase/berry-mappemonde")
    assert r.status_code == 200
    voyage = r.json()
    assert (
        sum(leg["distance_nm"] for leg in voyage["legs"]) == voyage["routed_distance_nm"] == 38624
    )


def test_create_booking(client):
    r = client.post(
        "/api/bookings",
        headers={"Idempotency-Key": uuid4().hex},
        json={
            "offer_id": "offer-leg-med-modea",
            "guest_name": "Clément",
            "capture_trigger": "leg_departure",
        },
    )
    assert r.status_code == 200
    assert r.json()["pricing"]["naviboat_fee_eur"] == 0.01
    assert r.json()["pricing"]["label_naviboat_fee"] == "Frais NaviBoat (prix coûtant + 0,01 €)"


def test_create_booking_berth_conflict(client):
    offer_id = "offer-leg-atlantic-modeb"
    for _ in range(2):
        r = client.post(
            "/api/bookings",
            headers={"Idempotency-Key": uuid4().hex},
            json={"offer_id": offer_id, "guest_name": "Guest", "berths_reserved": 1},
        )
        assert r.status_code == 200
    r = client.post(
        "/api/bookings",
        headers={"Idempotency-Key": uuid4().hex},
        json={"offer_id": offer_id, "guest_name": "One too many", "berths_reserved": 1},
    )
    assert r.status_code == 409
