import json
from collections import Counter
from pathlib import Path

import httpx
import pytest
from app.api.deps import get_current_user
from app.expedition import BERRY_ID
from app.main import app
from app.models.enums import UserRole
from app.models.geo import Mpa
from app.models.user import User
from app.models.voyage import Voyage
from app.services.naviguide_client import BUNDLED_SNAPSHOT, NaviguideClient, get_naviguide_client
from fastapi.testclient import TestClient

SHOWCASE = "/api/voyages/showcase/berry-mappemonde"
SYNC = f"{SHOWCASE}/sync"
LEGS = f"/api/voyages/{BERRY_ID}/legs"


def _snapshot(directory: Path):
    return (
        json.loads((directory / "plan_2027.json").read_text()),
        json.loads((directory / "route_2027.geojson").read_text()),
    )


def test_illustrative_planning_route_and_unmodified_postgis_coordinates(client):
    response = client.get(SHOWCASE)
    assert response.status_code == 200
    voyage = response.json()
    legs = voyage["legs"]
    assert voyage["departure_date"] is voyage["crew_size"] is None
    assert voyage["planned_stopovers"] == 17
    assert voyage["official_source"] == "https://berrymappemonde.org"
    assert [leg["leg_index"] for leg in legs] == list(range(16))
    assert all(leg["departure_at"] is leg["arrival_eta"] is None for leg in legs)
    assert all(leg["berths_total"] is leg["berths_left"] is None for leg in legs)
    assert [leg["offer_id"] for leg in legs] == [
        f"offer-berry-leg-{index:02d}" for index in range(1, 17)
    ]
    assert [leg["cabin_offer_id"] for leg in legs] == [
        f"offer-berry-cabin-{index:02d}" for index in range(1, 17)
    ]
    assert voyage["total_distance_nm"] == 39_300
    assert voyage["routed_distance_nm"] == 38624
    assert voyage["distance_gap_nm"] is None
    assert sum(leg["source_distance_nm"] for leg in legs) == 38624
    assert all(leg["distance_nm"] == leg["source_distance_nm"] for leg in legs)

    plan, route = _snapshot(BUNDLED_SNAPSHOT)
    assert [leg["source_distance_nm"] for leg in legs] == [leg["legNm"] for leg in plan["legs"]]
    # Compare every source feature to the persisted legs. Only identical endpoints at
    # adjacent feature seams may repeat once instead of twice.
    actual = [tuple(point) for leg in legs for point in leg["route"]["coordinates"]]
    expected = [
        tuple(point)
        for feature in route["features"]
        if feature["geometry"]["type"] == "LineString"
        and feature["properties"]["type"] == "maritime"
        for point in feature["geometry"]["coordinates"]
    ]

    def without_adjacent_duplicates(points):
        return [point for i, point in enumerate(points) if not i or points[i - 1] != point]

    assert without_adjacent_duplicates(actual) == without_adjacent_duplicates(expected)
    date_line = client.get(f"{LEGS}/10").json()
    assert date_line["route"] == legs[10]["route"]
    assert [-180, -20] in date_line["route"]["coordinates"]
    assert [180, -20] in date_line["route"]["coordinates"]
    assert date_line["weather_window"] is None
    assert date_line["formalities"] is None
    assert date_line["degraded"] is True
    assert date_line["degraded_reason"]
    assert client.get(f"{LEGS}/16").status_code == 404
    assert client.get("/api/voyages/voyage-med-hop/legs/0").json()["route"] is None
    assert client.post(SYNC).status_code == 401


@pytest.mark.parametrize(("failure", "reason"), [("timeout", "timed out"), ("503", "HTTP 503")])
def test_live_sync_is_get_only_and_falls_back_after_upstream_failure(
    client: TestClient, db_session, tmp_path, monkeypatch, failure, reason
):
    plan, route = _snapshot(BUNDLED_SNAPSHOT)
    # Even a live summary with a date and an unrelated headline supplies geometry only.
    plan.update(officialDeparture="2030-01-01", officialTotalNm=100)
    plan["legs"][0].update(departIso="2030-01-01T00:00:00Z", arriveIso="2030-01-02T00:00:00Z")
    requested = Counter()
    unavailable = False

    def handle(request: httpx.Request):
        nonlocal unavailable
        assert request.method == "GET"
        requested[request.url.path] += 1
        if unavailable:
            if failure == "timeout":
                raise httpx.ReadTimeout("simulated timeout", request=request)
            return httpx.Response(503)
        if request.url.path == "/api/voyage/summary":
            payload = plan
        elif request.url.path == "/api/voyage/legs":
            payload = {"voyageId": plan["voyageId"], "legs": plan["legs"]}
        elif request.url.path.startswith("/api/voyage/legs/"):
            index = int(request.url.path.rsplit("/", 1)[-1])
            payload = plan["legs"][index] | {
                "weatherWindow": {"status": "Available"},
                "formalities": ["Contact the port"],
            }
        elif request.url.path == "/api/route.geojson":
            payload = route
        else:
            assert request.url.path == "/api/eez/at"
            assert -90 <= float(request.url.params["lat"]) <= 90
            assert -180 <= float(request.url.params["lon"]) <= 180
            payload = {"eez": {"name": "Partner point result"}}
        return httpx.Response(200, json=payload)

    def new_partner():
        return NaviguideClient(
            "https://api.naviguide.fr", tmp_path, transport=httpx.MockTransport(handle)
        )

    partner = new_partner()
    app.dependency_overrides[get_naviguide_client] = lambda: partner
    app.dependency_overrides[get_current_user] = lambda: User(role=UserRole.admin)

    # Simulate a pre-P5 row with a retained booking and a modified offer price.
    voyage = db_session.get(Voyage, BERRY_ID)
    voyage.naviguide_state = None
    first = voyage.legs[0]
    first.route = None
    first.berths_left = 2
    first.offer.price_on_request = False
    first.offer.daily_cost_cap_per_person_cents = 50000
    first.offer.base_amount_cents = 12345
    first.offer.origin_port_id = "port-brest"
    first.offer.dest_port_id = "port-las-palmas"
    first.offer.title = "Berry-Mappemonde — leg 1 (port-brest → port-las-palmas)"
    db_session.commit()

    assert client.post(SYNC).status_code == 200
    healthy = client.get(f"{LEGS}/0").json()
    assert healthy["degraded"] is False
    assert healthy["weather_window"] == {"status": "Available"}
    assert healthy["formalities"] == ["Contact the port"]
    assert healthy["mpa_eez_alerts"]["eez_observation"]["eez"]["name"] == "Partner point result"
    assert healthy["departure_at"] is healthy["arrival_eta"] is None
    assert healthy["berths_left"] is None
    assert client.get(SHOWCASE).json()["total_distance_nm"] == 39_300
    assert first.berths_left == 2
    assert healthy["offer_id"] == "offer-berry-leg-01"
    offer = client.get("/api/offers/offer-berry-leg-01").json()
    assert offer["base_amount_cents"] == 12345
    assert offer["origin_port_id"] == "port-berry-la-rochelle"
    assert requested["/api/route.geojson"] == 1
    assert requested["/api/eez/at"] == 16
    assert all(requested[f"/api/voyage/legs/{index}"] == 1 for index in range(16))
    assert sum(requested.values()) == 35

    unavailable = True
    assert partner.read().degraded_reason is None
    assert sum(requested.values()) == 35  # Fresh TTL cache.
    monkeypatch.setattr(partner, "_expires_at", 0)
    stale = partner.read()
    assert stale.route
    assert reason in stale.degraded_reason
    assert requested["/api/voyage/summary"] == 4
    assert client.post(SYNC).json()["degraded"] is True

    partner = new_partner()  # Empty memory after a worker restart.
    response = client.post(SYNC)
    assert response.status_code == 200
    assert response.json()["degraded"] is True
    degraded = client.get(f"{LEGS}/0").json()
    assert reason in degraded["degraded_reason"]
    assert degraded["route"] == healthy["route"]
    assert degraded["weather_window"] == healthy["weather_window"]
    assert degraded["berths_left"] == healthy["berths_left"]

    unavailable = False
    monkeypatch.setattr(partner, "_expires_at", 0)
    assert client.post(SYNC).json()["degraded"] is False


def test_initial_snapshot_and_public_polygon_crossings(client, db_session, tmp_path):
    # These test-only geometries cross the first source leg near La Rochelle.
    polygon = [[-2, 45], [0, 45], [0, 47], [-2, 47], [-2, 45]]
    (tmp_path / "eez_v12.geojson").write_text(
        json.dumps(
            {
                "type": "FeatureCollection",
                "features": [
                    {
                        "type": "Feature",
                        "geometry": {"type": "Polygon", "coordinates": [polygon]},
                        "properties": {"name": "EEZ fixture", "mrgid": 1},
                    }
                ],
            }
        )
    )
    for is_public in (True, False):
        db_session.add(
            Mpa(
                id=f"mpa-{is_public}",
                source_id=f"mpa-{is_public}",
                name=f"MPA {is_public}",
                source_version="p5-test",
                geom="MULTIPOLYGON(((-2 45,0 45,0 47,-2 47,-2 45)))",
                is_public=is_public,
            )
        )
    voyage = db_session.get(Voyage, BERRY_ID)
    voyage.naviguide_state = None
    db_session.commit()
    partner = NaviguideClient(
        "https://api.naviguide.fr",
        tmp_path,
        transport=httpx.MockTransport(lambda _: httpx.Response(503)),
    )
    app.dependency_overrides[get_naviguide_client] = lambda: partner
    app.dependency_overrides[get_current_user] = lambda: User(role=UserRole.admin)
    response = client.post(SYNC)
    assert response.status_code == 200
    assert "HTTP 503. Serving partner snapshot" in response.json()["degraded_reason"]
    alerts = client.get(f"{LEGS}/0").json()["mpa_eez_alerts"]
    assert [zone["name"] for zone in alerts["eez_crossings"]] == ["EEZ fixture"]
    assert [zone["name"] for zone in alerts["mpa_crossings"]] == ["MPA True"]
