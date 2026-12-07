"""ProtectedSeas sync rules. No live HTTP."""

from __future__ import annotations

import httpx
import pytest
from app.ingest.mpa.protectedseas import (
    USER_AGENT,
    ContourRetained,
    NavigatorClient,
    Pace,
    SiteState,
    apply_site,
    boundary_refresh_needed,
    remember_boundary,
    sync_sites,
)


def _clock():
    state = {"t": 0.0}

    def now() -> float:
        return state["t"]

    def sleep(delay: float) -> None:
        state["t"] += delay

    return now, sleep


def _pace() -> Pace:
    now, sleep = _clock()
    return Pace(2.2, now=now, sleep=sleep)


def _site(**overrides: object) -> SiteState:
    values: dict[str, object] = {
        "ps_id": "KEEP",
        "name": "Kept",
        "last_update": "2026-01-01",
        "last_boundary_update": "2026-01-01",
        "boundary_source": "Office Francais de la Biodiversite",
        "contour_withheld": False,
        "status": "active",
        "geometry": {"type": "MultiPolygon", "coordinates": []},
        "boundary_retrieved_for": "2026-01-01",
        "site_major_version": 1,
        "site_minor_version": 0,
        "country": "France",
        "state": "Bretagne",
        "designation": "Marine Protected Area",
    }
    values.update(overrides)
    return SiteState(**values)  # type: ignore[arg-type]


def test_pace_spaces_request_starts():
    now, sleep = _clock()
    pace = Pace(2.2, now=now, sleep=sleep)
    pace.wait()
    pace.wait()
    pace.wait()
    assert now() == 4.4


def test_sites_updated_sends_the_documented_query():
    seen: list[httpx.Request] = []

    def handler(request: httpx.Request) -> httpx.Response:
        seen.append(request)
        return httpx.Response(200, json={"sites": []})

    client = NavigatorClient(transport=httpx.MockTransport(handler), pace=_pace())
    client.sites_updated("2026-12-07", page=1, limit=2)
    request = seen[0]
    assert request.headers["user-agent"] == USER_AGENT
    assert request.headers["accept"] == "application/json"
    query = request.url.params
    assert query["type"] == "sites_updated"
    assert query["changed_since"] == "2026-12-07"
    assert query["include_inactive"] == "true"
    assert query["export_bounds"] == "false"
    assert "contact@berrymappemonde.org" in USER_AGENT
    assert "https://github.com/Berry-Mappemonde/NaviBoat" in USER_AGENT


def test_version_numbers_do_not_refresh_a_stored_contour():
    local = _site(site_major_version=1, site_minor_version=2)
    remote = {
        "ps_id": "KEEP",
        "site_name": "Kept",
        "status": "active",
        "boundary_source": "Office Francais de la Biodiversite",
        "last_update": "2026-06-01",
        "last_boundary_update": "2026-01-01",
        "site_major_version": 9,
        "site_minor_version": 4,
    }
    updated = apply_site(local, remote)
    assert updated is not None
    assert updated.site_major_version == 9
    assert updated.geometry == local.geometry
    assert boundary_refresh_needed(updated, "2026-01-01") is False


def test_withheld_site_drops_geometry_and_is_never_requested():
    calls: list[str] = []

    def handler(request: httpx.Request) -> httpx.Response:
        calls.append(request.url.path)
        if "boundary" in request.url.path:
            raise AssertionError("retained contour was requested")
        return httpx.Response(
            200,
            json={
                "sites": [
                    {
                        "ps_id": "AIFRA646",
                        "site_name": "Fiers d'Ars et Fosse de Loix",
                        "status": "active",
                        "boundary_source": "WDPA",
                        "last_update": "2026-11-21",
                        "last_boundary_update": "2024-05-31",
                        "site_major_version": 2,
                        "site_minor_version": 0,
                    }
                ]
            },
        )

    client = NavigatorClient(
        transport=httpx.MockTransport(handler),
        pace=_pace(),
        retained_ids=frozenset({"AIFRA646"}),
    )
    stored = _site(
        ps_id="AIFRA646",
        geometry={"type": "MultiPolygon", "coordinates": []},
        boundary_retrieved_for="2024-05-31",
    )
    updated = sync_sites(client, {"AIFRA646": stored}, "2020-01-01")
    assert calls == ["/api/search/"]
    assert updated["AIFRA646"].contour_withheld is True
    assert updated["AIFRA646"].geometry is None
    with pytest.raises(ContourRetained):
        client.site_boundary("AIFRA646", contour_withheld=True)


def test_restricted_boundary_payload_retains_the_contour():
    state = _site(geometry={"type": "Polygon", "coordinates": []})
    remembered = remember_boundary(
        state,
        {"boundary_source": "WDPA", "site_boundary": None},
    )
    assert remembered.contour_withheld is True
    assert remembered.geometry is None
    assert remembered.boundary_retrieved_for == ""
    assert boundary_refresh_needed(remembered, "2020-01-01") is False


def test_null_unrestricted_contour_is_not_retried_until_the_date_moves():
    state = _site(geometry=None, boundary_retrieved_for="", last_boundary_update="2026-03-01")
    remembered = remember_boundary(
        state,
        {"boundary_source": "Office Francais de la Biodiversite", "site_boundary": None},
    )
    assert remembered.contour_withheld is False
    assert remembered.boundary_retrieved_for == "2026-03-01"
    assert boundary_refresh_needed(remembered, "2026-01-01") is False
    moved = apply_site(
        remembered,
        {
            "ps_id": "KEEP",
            "site_name": "Kept",
            "status": "active",
            "boundary_source": "Office Francais de la Biodiversite",
            "last_update": "2026-04-01",
            "last_boundary_update": "2026-04-01",
            "site_major_version": 1,
            "site_minor_version": 0,
        },
    )
    assert moved is not None
    assert boundary_refresh_needed(moved, "2026-01-01") is True
