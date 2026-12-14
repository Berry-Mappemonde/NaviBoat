"""ProtectedSeas guardrails. Transport is in-process; no socket is opened."""

from __future__ import annotations

import hashlib
import pathlib
import threading
import urllib.parse
from datetime import UTC, date, datetime

import pytest
from app.clients import credits
from app.clients.protectedseas import (
    ARCGIS_SERVICE_NAME,
    DEFAULT_USER_AGENT,
    MIN_REQUEST_INTERVAL_S,
    NAVIGATOR_API_V2_STATUS,
    NAVIGATOR_ATTRIBUTION,
    NAVIGATOR_ATTRIBUTION_URL,
    OUT_FIELDS,
    PROTECTEDSEAS_CREDIT,
    UNESCO_ATTRIBUTION,
    UNESCO_ATTRIBUTION_URL,
    UNESCO_MARINE_SITES,
    UNESCO_PUBLISHER,
    BoundaryWithheld,
    ClientResponse,
    ContourRetained,
    DisabledTransport,
    MissingBaseURL,
    NavigatorError,
    NetworkDisabled,
    ProtectedSeasClient,
    ProtectedSeasConfig,
    PublicRedistributionRefused,
    RateLimiter,
    SiteState,
    UrllibTransport,
    WithheldBoundaryStore,
    apply_site,
    boundary_refresh_needed,
    credit_line,
    remember_boundary,
)

CREDIT = (
    "The ProtectedSeas Navigator Map of Conservation Regulations, "
    "ProtectedSeas®, https://mpa.protectedseas.net/"
)
SERVICE = "Navigator_AllSites_010925_attributes/FeatureServer/0/query"


class FakeClock:
    def __init__(self) -> None:
        self._time = 0.0
        self._lock = threading.Lock()
        self.sleeps: list[float] = []

    def now(self) -> float:
        with self._lock:
            return self._time

    def sleep(self, seconds: float) -> None:
        with self._lock:
            self.sleeps.append(seconds)
            self._time += seconds


class FakeTransport:
    performs_request = True

    def __init__(self, payload: object, status_code: int = 200) -> None:
        self.payload = payload
        self.status_code = status_code
        self.calls: list[dict[str, object]] = []

    def get(self, url, *, headers, params):
        self.calls.append(
            {
                "url": url,
                "headers": dict(headers),
                "params": dict(params),
            }
        )
        return ClientResponse(self.status_code, self.payload, "")


def _client(transport, **kwargs) -> ProtectedSeasClient:
    return ProtectedSeasClient(
        base_url="https://protectedseas.invalid/query",
        transport=transport,
        clock=kwargs.pop("clock", None) or (lambda: 0.0),
        sleep=kwargs.pop("sleep", None) or (lambda _seconds: None),
        now=kwargs.pop("now", None) or (lambda: date(2026, 12, 7)),
        **kwargs,
    )


def test_credit_constant_is_exact() -> None:
    assert PROTECTEDSEAS_CREDIT == CREDIT
    assert credit_line(date(2026, 12, 7)) == f"{CREDIT} (last visited 2026-12-07)"
    aware = datetime(2026, 12, 7, 23, 30, tzinfo=UTC)
    assert credit_line(aware) == f"{CREDIT} (last visited 2026-12-07)"


def test_credit_line_uses_the_given_date_not_a_clock(monkeypatch) -> None:
    def _explode():
        raise AssertionError("credit_line must not read a clock")

    monkeypatch.setattr(
        "app.clients.protectedseas.datetime",
        type(
            "D",
            (),
            {"now": staticmethod(_explode)},
        ),
    )
    assert credit_line(date(2020, 1, 2)).endswith("(last visited 2020-01-02)")


def test_credits_export_for_ui() -> None:
    assert credits.credit_for("protectedseas-navigator") == CREDIT
    text = credits.credit_for("protectedseas-navigator", retrieved_on=date(2026, 5, 1))
    assert text == f"{CREDIT} (last visited 2026-05-01)"
    register = credits.credits_register()
    assert register["protectedseas-navigator"]["licence"] == "CC BY 4.0"
    assert register["protectedseas-navigator"]["use"] == "internal"
    blob = credits.credits_json()
    assert "ProtectedSeas®" in blob
    with pytest.raises(KeyError):
        credits.credit_for("ajaccio")


def test_docstring_records_both_endpoints() -> None:
    import app.clients.protectedseas as module

    text = module.__doc__ or ""
    assert ARCGIS_SERVICE_NAME == SERVICE
    assert SERVICE in text
    assert "Navigator API V2" in text
    assert NAVIGATOR_API_V2_STATUS == "unverified"
    assert "unverified" in text
    assert "read-only" in text
    assert "d85f4d9" in text
    assert "sites_updated" in text
    assert "changed_since" in text
    assert "include_inactive" in text
    assert "863ed6f55c5cdd894344cc6a4e78977a61dca56e" in text
    source = module.__file__
    assert source is not None
    body = pathlib.Path(source).read_text(encoding="utf-8")
    assert "services9.arcgis.com" not in body
    assert "map.navigatormap.org" not in body
    assert "httpx" not in body
    for field in (
        "site_id",
        "SITE_ID",
        "site_name",
        "url",
        "managing_authority",
        "other_helpful_links",
        "entry",
        "speed",
    ):
        assert field in OUT_FIELDS


def test_empty_base_url_refuses_before_transport() -> None:
    transport = FakeTransport({"attributes": {"site_id": "S1"}})
    client = ProtectedSeasClient(transport=transport, now=lambda: date(2026, 12, 7))
    assert client.base_url == ""
    with pytest.raises(MissingBaseURL):
        client.fetch_boundary("S1")
    assert transport.calls == []


def test_public_redistribution_raises_before_transport() -> None:
    transport = FakeTransport({})
    with pytest.raises(PublicRedistributionRefused):
        ProtectedSeasClient(use="public_redistribution", transport=transport)
    with pytest.raises(PublicRedistributionRefused):
        ProtectedSeasClient(use="public-redistribution", transport=transport)
    assert transport.calls == []


def test_user_agent_on_every_request() -> None:
    transport = FakeTransport({"attributes": {"site_id": "S1", "site_name": "Example"}})
    clock = FakeClock()
    client = _client(transport, clock=clock.now, sleep=clock.sleep)
    client.fetch_boundary("S1")
    clock._time = 2.0
    client.fetch_boundary("S1")
    assert len(transport.calls) == 2
    assert DEFAULT_USER_AGENT == (
        "BerryMappemonde-BlueIntelligence/0.1.0 (+contact@berrymappemonde.org)"
    )
    for call in transport.calls:
        headers = call["headers"]
        assert headers["User-Agent"] == DEFAULT_USER_AGENT
        assert "contact@berrymappemonde.org" in headers["User-Agent"]
        assert call["url"] == "https://protectedseas.invalid/query"
        assert "site_id" in call["params"]["outFields"]
        assert call["params"]["where"] == "site_id = 'S1'"


def test_rate_limiter_fake_clock_spaces_calls_by_two_seconds() -> None:
    clock = FakeClock()
    limiter = RateLimiter(clock=clock.now, sleep=clock.sleep)
    assert limiter.min_interval_s == MIN_REQUEST_INTERVAL_S == 2.0
    first = limiter.acquire()
    second = limiter.acquire()
    third = limiter.acquire()
    assert (first, second, third) == (0.0, 2.0, 4.0)
    assert clock.sleeps == [2.0, 2.0]


def test_rate_limiter_is_thread_safe_with_fake_clock() -> None:
    clock = FakeClock()
    limiter = RateLimiter(clock=clock.now, sleep=clock.sleep)
    stamps: list[float] = []
    lock = threading.Lock()

    def worker() -> None:
        stamp = limiter.acquire()
        with lock:
            stamps.append(stamp)

    threads = [threading.Thread(target=worker) for _ in range(4)]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join()
    assert sorted(stamps) == [0.0, 2.0, 4.0, 6.0]


def test_withheld_boundary_is_never_requested_again(tmp_path) -> None:
    path = tmp_path / "withheld.json"
    payload = {"boundary_status": "withheld", "features": []}
    first_transport = FakeTransport(payload)
    clock = FakeClock()
    client = _client(
        first_transport,
        withheld_path=path,
        clock=clock.now,
        sleep=clock.sleep,
    )
    with pytest.raises(BoundaryWithheld) as caught:
        client.fetch_boundary("SITE-9")
    assert caught.value.state == "withheld"
    assert len(first_transport.calls) == 1

    second_transport = FakeTransport({"attributes": {"site_id": "SITE-9"}})
    again = _client(second_transport, withheld_path=path)
    with pytest.raises(BoundaryWithheld):
        again.fetch_boundary("SITE-9")
    assert second_transport.calls == []
    stored = WithheldBoundaryStore(path)
    assert stored.state("SITE-9") == "withheld"


def test_unavailable_boundary_is_stored(tmp_path) -> None:
    path = tmp_path / "withheld.json"
    transport = FakeTransport(
        {
            "error": {"message": "Boundary unavailable for this site"},
        }
    )
    client = _client(transport, withheld_path=path)
    with pytest.raises(BoundaryWithheld) as caught:
        client.fetch_boundary("SITE-3")
    assert caught.value.state == "unavailable"
    with pytest.raises(BoundaryWithheld):
        client.fetch_boundary("SITE-3")
    assert len(transport.calls) == 1


def test_null_geometry_without_status_is_not_withheld() -> None:
    transport = FakeTransport(
        {
            "features": [
                {
                    "attributes": {"site_id": "S1", "site_name": "Named"},
                    "geometry": None,
                }
            ],
        }
    )
    client = _client(transport)
    result = client.fetch_boundary("S1")
    assert result["retrieved_on"] == "2026-12-07"
    assert result["credit"] == f"{CREDIT} (last visited 2026-12-07)"
    assert result["attributes"] == {"site_id": "S1", "site_name": "Named"}
    assert "country" not in result["attributes"]


def test_default_transport_sends_nothing() -> None:
    client = ProtectedSeasClient(
        base_url="https://protectedseas.invalid/query",
        now=lambda: date(2026, 12, 7),
    )
    assert isinstance(client._transport, DisabledTransport)
    with pytest.raises(NetworkDisabled):
        client.fetch_boundary("S1")


def test_urllib_transport_attaches_user_agent(monkeypatch) -> None:
    captured: dict[str, object] = {}

    class _Response:
        status = 200

        def read(self) -> bytes:
            return b'{"attributes":{"site_id":"S1","entry":0}}'

        def __enter__(self):
            return self

        def __exit__(self, *_args) -> bool:
            return False

    def fake_urlopen(request, timeout=0):
        captured["header"] = request.get_header("User-agent")
        captured["url"] = request.full_url
        captured["timeout"] = timeout
        return _Response()

    monkeypatch.setattr("urllib.request.urlopen", fake_urlopen)
    clock = FakeClock()
    client = ProtectedSeasClient(
        base_url="https://protectedseas.invalid/query",
        transport=UrllibTransport(timeout_s=5),
        clock=clock.now,
        sleep=clock.sleep,
        now=lambda: date(2026, 12, 7),
    )
    result = client.fetch_boundary("S1")
    assert captured["header"] == DEFAULT_USER_AGENT
    assert captured["timeout"] == 5
    assert str(captured["url"]).startswith("https://protectedseas.invalid/query?")
    assert "entry" in result["attributes"]


def test_client_rate_limit_uses_injected_clock() -> None:
    transport = FakeTransport({"attributes": {"site_id": "S1"}})
    clock = FakeClock()
    client = _client(transport, clock=clock.now, sleep=clock.sleep)
    client.fetch_boundary("S1")
    client.fetch_boundary("S1")
    assert clock.sleeps == [2.0]
    assert len(transport.calls) == 2


@pytest.mark.parametrize("interval", [0.1, 1.99])
def test_min_interval_below_two_seconds_is_refused(interval):
    with pytest.raises(ValueError):
        ProtectedSeasConfig(min_interval_s=interval)
    with pytest.raises(ValueError):
        RateLimiter(interval)


@pytest.mark.parametrize("interval", [2.0, 5.0])
def test_min_interval_two_seconds_or_more_is_accepted(interval):
    assert ProtectedSeasConfig(min_interval_s=interval).min_interval_s == interval
    assert RateLimiter(interval).min_interval_s == interval
    client = ProtectedSeasClient(ProtectedSeasConfig(min_interval_s=interval))
    assert client._limiter.min_interval_s == interval


_UNESCO_IDENTITY_SHA256 = "b1e6ff105233c187e164ec0e07ae4f6a9d4ec1cd15e02ddeb36f823eceb1f81a"


def _remote(**overrides: object) -> dict[str, object]:
    values: dict[str, object] = {
        "ps_id": "KEEP",
        "site_name": "Kept",
        "status": "active",
        "boundary_source": "Office Francais de la Biodiversite",
        "last_update": "2026-06-01",
        "last_boundary_update": "2026-06-01",
        "site_major_version": 1,
        "site_minor_version": 0,
        "country": "France",
        "state": "Bretagne",
        "designation": "Marine Protected Area",
    }
    values.update(overrides)
    return values


class RouteTransport:
    performs_request = True

    def __init__(
        self,
        sites: dict[str, object] | None = None,
        boundary: dict[str, object] | None = None,
    ) -> None:
        self.sites = sites if sites is not None else {"sites": []}
        self.boundary = boundary if boundary is not None else {}
        self.calls: list[dict[str, object]] = []

    def get(self, url, *, headers, params):
        self.calls.append(
            {
                "url": url,
                "headers": dict(headers),
                "params": dict(params),
            }
        )
        if str(url).endswith("/boundary/site/"):
            return ClientResponse(200, self.boundary, "")
        return ClientResponse(200, self.sites, "")


def test_unesco_catalog_is_the_fifty_naviboat_sites() -> None:
    assert len(UNESCO_MARINE_SITES) == 50
    blob = "".join(
        f"{site.source_id}\t{site.name}\t{site.country}\n" for site in UNESCO_MARINE_SITES
    )
    assert hashlib.sha256(blob.encode()).hexdigest() == _UNESCO_IDENTITY_SHA256
    by_id = {site.source_id: site for site in UNESCO_MARINE_SITES}
    assert len(by_id) == 50
    assert by_id["1"].name == "Galápagos Islands"
    assert by_id["1"].country == "Ecuador"
    assert by_id["258"].name == (
        "Gulf of Porto: Calanche of Piana, Gulf of Girolata, Scandola Reserve"
    )
    assert by_id["258"].country == "France"
    assert by_id["1603"].name == "French Austral Lands and Seas"
    assert UNESCO_ATTRIBUTION == (
        "UNESCO (2023). Boundaries of UNESCO World Heritage Marine Sites (v02). CC BY 4.0."
    )
    assert UNESCO_ATTRIBUTION_URL == "https://doi.org/10.14284/592"
    assert UNESCO_PUBLISHER == "Flanders Marine Institute (VLIZ) / Marine Regions"
    assert not hasattr(UNESCO_MARINE_SITES[0], "geometry")


def test_unesco_credit_for_ui() -> None:
    assert credits.credit_for("unesco-marine-sites") == UNESCO_ATTRIBUTION
    text = credits.credit_for("unesco-marine-sites", retrieved_on=date(2026, 12, 7))
    assert text == f"{UNESCO_ATTRIBUTION} (last visited 2026-12-07)"
    register = credits.credits_register()
    assert register["unesco-marine-sites"]["licence"] == "CC BY 4.0"
    assert register["unesco-marine-sites"]["use"] == "internal"
    assert register["unesco-marine-sites"]["publisher"] == UNESCO_PUBLISHER


def test_attributions_do_not_call_the_network() -> None:
    transport = FakeTransport({})
    client = _client(transport)
    cited = client.attributions()
    assert cited["protectedseas"] == f"{CREDIT} (last visited 2026-12-07)"
    assert cited["navigator"] == NAVIGATOR_ATTRIBUTION
    assert cited["navigator_url"] == NAVIGATOR_ATTRIBUTION_URL
    assert cited["unesco"] == UNESCO_ATTRIBUTION
    assert transport.calls == []


def test_sites_updated_sends_the_documented_query() -> None:
    transport = FakeTransport({"sites": []})
    clock = FakeClock()
    client = _client(transport, clock=clock.now, sleep=clock.sleep)
    payload = client.sites_updated("2026-12-07", page=1, limit=2)
    assert payload == {"sites": []}
    assert len(transport.calls) == 1
    call = transport.calls[0]
    assert call["url"] == "https://protectedseas.invalid/query/search/"
    assert call["headers"]["User-Agent"] == DEFAULT_USER_AGENT
    assert "contact@berrymappemonde.org" in call["headers"]["User-Agent"]
    assert call["params"] == {
        "type": "sites_updated",
        "changed_since": "2026-12-07",
        "include_inactive": "true",
        "export_bounds": "false",
        "lang": "en_EN",
        "limit": "2",
        "page": "1",
    }
    assert clock.sleeps == []


def test_include_inactive_cannot_be_turned_off() -> None:
    transport = FakeTransport({"sites": []})
    client = _client(transport)
    with pytest.raises(ValueError):
        client.sites_updated("2026-12-07", include_inactive=False)
    assert transport.calls == []


def test_empty_base_url_refuses_incremental_sync() -> None:
    transport = FakeTransport({"sites": []})
    client = ProtectedSeasClient(transport=transport, now=lambda: date(2026, 12, 7))
    with pytest.raises(MissingBaseURL):
        client.sites_updated("2026-12-07")
    with pytest.raises(MissingBaseURL):
        client.sync_sites({}, "2026-12-07")
    with pytest.raises(MissingBaseURL):
        client.site_boundary("S1")
    assert transport.calls == []


def test_default_transport_refuses_sites_updated() -> None:
    client = ProtectedSeasClient(
        base_url="https://protectedseas.invalid/query",
        now=lambda: date(2026, 12, 7),
    )
    assert isinstance(client._transport, DisabledTransport)
    with pytest.raises(NetworkDisabled):
        client.sites_updated("2026-12-07")


def test_bad_changed_since_makes_no_request() -> None:
    transport = FakeTransport({"sites": []})
    client = _client(transport)
    with pytest.raises(NavigatorError):
        client.sites_updated("7 December 2026")
    with pytest.raises(NavigatorError):
        client.sync_sites({}, "2026-1-1", pages=[{"sites": []}])
    assert transport.calls == []


def test_incremental_sync_keeps_a_local_contour_and_paces_requests() -> None:
    geometry = {"type": "Polygon", "coordinates": []}
    transport = RouteTransport(
        sites={"sites": [_remote()]},
        boundary={
            "boundary_source": "Office Francais de la Biodiversite",
            "site_boundary": geometry,
        },
    )
    clock = FakeClock()
    client = _client(transport, clock=clock.now, sleep=clock.sleep)
    first = client.sync_sites({}, "2026-01-01")
    assert first["KEEP"].geometry == geometry
    assert first["KEEP"].boundary_retrieved_for == "2026-06-01"
    assert first["KEEP"].contour_withheld is False
    second = client.sync_sites(first, "2026-01-01")
    assert second["KEEP"].geometry == geometry
    urls = [call["url"] for call in transport.calls]
    assert urls == [
        "https://protectedseas.invalid/query/search/",
        "https://protectedseas.invalid/query/boundary/site/",
        "https://protectedseas.invalid/query/search/",
    ]
    assert clock.sleeps == [2.0, 2.0]
    for call in transport.calls:
        assert call["headers"]["User-Agent"] == DEFAULT_USER_AGENT
        assert "contact@berrymappemonde.org" in call["headers"]["User-Agent"]
    assert transport.calls[0]["params"]["include_inactive"] == "true"
    assert transport.calls[0]["params"]["type"] == "sites_updated"
    assert transport.calls[0]["params"]["changed_since"] == "2026-01-01"
    assert transport.calls[1]["params"] == {"ps_id": "KEEP"}


def test_version_numbers_do_not_refresh_a_stored_contour() -> None:
    stored = SiteState(
        ps_id="KEEP",
        name="Kept",
        last_update="2026-01-01",
        last_boundary_update="2026-01-01",
        boundary_source="Office Francais de la Biodiversite",
        contour_withheld=False,
        status="active",
        geometry={"type": "MultiPolygon", "coordinates": []},
        boundary_retrieved_for="2026-01-01",
        site_major_version=1,
        site_minor_version=2,
        country="France",
    )
    updated = apply_site(
        stored,
        _remote(
            last_update="2026-06-01",
            last_boundary_update="2026-01-01",
            site_major_version=9,
            site_minor_version=4,
        ),
    )
    assert updated is not None
    assert updated.site_major_version == 9
    assert updated.geometry == stored.geometry
    assert boundary_refresh_needed(updated, "2026-01-01") is False


def test_withheld_source_is_never_requested_again(tmp_path) -> None:
    path = tmp_path / "withheld.json"
    transport = RouteTransport(
        sites={
            "sites": [
                _remote(
                    ps_id="AIFRA646",
                    site_name="Fiers d'Ars et Fosse de Loix",
                    boundary_source="WDPA",
                    last_update="2026-11-21",
                    last_boundary_update="2024-05-31",
                    site_major_version=2,
                    site_minor_version=0,
                )
            ]
        }
    )
    clock = FakeClock()
    client = _client(transport, withheld_path=path, clock=clock.now, sleep=clock.sleep)
    updated = client.sync_sites({}, "2020-01-01")
    assert [call["url"] for call in transport.calls] == [
        "https://protectedseas.invalid/query/search/",
    ]
    assert updated["AIFRA646"].contour_withheld is True
    assert updated["AIFRA646"].geometry is None
    assert WithheldBoundaryStore(path).state("AIFRA646") == "withheld"

    second = FakeTransport({"boundary_source": "WDPA", "site_boundary": {"type": "Polygon"}})
    again = _client(second, withheld_path=path)
    with pytest.raises(BoundaryWithheld):
        again.site_boundary("AIFRA646")
    with pytest.raises(BoundaryWithheld):
        again.site_boundary("AIFRA646", contour_withheld=True)
    fresh = _client(FakeTransport({}))
    with pytest.raises(ContourRetained):
        fresh.site_boundary("NEW", contour_withheld=True)
    assert second.calls == []


def test_restricted_boundary_payload_retains_the_contour(tmp_path) -> None:
    state = SiteState(
        ps_id="KEEP",
        name="Kept",
        last_update="2026-01-01",
        last_boundary_update="2026-01-01",
        boundary_source="Office Francais de la Biodiversite",
        contour_withheld=False,
        status="active",
        geometry={"type": "Polygon", "coordinates": []},
        boundary_retrieved_for="2026-01-01",
        site_major_version=1,
        site_minor_version=0,
    )
    remembered = remember_boundary(
        state,
        {
            "boundary_source": "WDPA",
            "site_boundary": {"type": "Polygon", "coordinates": [[[0, 0]]]},
        },
    )
    assert remembered.contour_withheld is True
    assert remembered.geometry is None
    assert remembered.boundary_retrieved_for == ""
    assert boundary_refresh_needed(remembered, "2020-01-01") is False
    with pytest.raises(ContourRetained):
        remember_boundary(remembered, {"boundary_source": "WDPA"})

    path = tmp_path / "withheld.json"
    transport = RouteTransport(
        sites={"sites": [_remote(last_boundary_update="2026-06-01")]},
        boundary={
            "boundary_source": "WDPA",
            "site_boundary": {"type": "Polygon", "coordinates": []},
        },
    )
    client = _client(transport, withheld_path=path, clock=FakeClock().now, sleep=lambda _s: None)
    updated = client.sync_sites({}, "2026-01-01")
    assert updated["KEEP"].geometry is None
    assert updated["KEEP"].contour_withheld is True
    assert WithheldBoundaryStore(path).state("KEEP") == "withheld"
    assert [call["url"] for call in transport.calls].count(
        "https://protectedseas.invalid/query/boundary/site/"
    ) == 1


def test_null_unrestricted_contour_is_not_retried_until_the_date_moves() -> None:
    state = SiteState(
        ps_id="KEEP",
        name="Kept",
        last_update="2026-03-01",
        last_boundary_update="2026-03-01",
        boundary_source="Office Francais de la Biodiversite",
        contour_withheld=False,
        status="active",
        geometry=None,
        boundary_retrieved_for="",
        site_major_version=1,
        site_minor_version=0,
    )
    remembered = remember_boundary(
        state,
        {"boundary_source": "Office Francais de la Biodiversite", "site_boundary": None},
    )
    assert remembered.contour_withheld is False
    assert remembered.boundary_retrieved_for == "2026-03-01"
    assert boundary_refresh_needed(remembered, "2026-01-01") is False
    moved = apply_site(
        remembered,
        _remote(last_update="2026-04-01", last_boundary_update="2026-04-01"),
    )
    assert moved is not None
    assert boundary_refresh_needed(moved, "2026-01-01") is True


def test_removed_site_is_dropped_without_a_boundary_call() -> None:
    transport = FakeTransport({})
    client = _client(transport)
    stored = SiteState(
        ps_id="KEEP",
        name="Kept",
        last_update="2026-01-01",
        last_boundary_update="2026-01-01",
        boundary_source="Office Francais de la Biodiversite",
        contour_withheld=False,
        status="active",
        geometry={"type": "Polygon", "coordinates": []},
        boundary_retrieved_for="2026-01-01",
        site_major_version=1,
        site_minor_version=0,
    )
    updated = client.sync_sites(
        {"KEEP": stored},
        "2020-01-01",
        pages=[{"sites": [_remote(status="removed")]}],
    )
    assert updated == {}
    assert transport.calls == []


def test_stored_withheld_id_is_not_requested_even_if_the_source_changes(tmp_path) -> None:
    path = tmp_path / "withheld.json"
    WithheldBoundaryStore(path).add("KEEP", "unavailable")
    transport = RouteTransport(sites={"sites": [_remote()]})
    client = _client(transport, withheld_path=path)
    updated = client.sync_sites({}, "2020-01-01")
    assert updated["KEEP"].contour_withheld is True
    assert updated["KEEP"].geometry is None
    assert [call["url"] for call in transport.calls] == [
        "https://protectedseas.invalid/query/search/",
    ]
    assert WithheldBoundaryStore(path).state("KEEP") == "unavailable"


def test_sites_updated_stops_after_eighty_full_pages() -> None:
    full = {"sites": [{}] * 1000}

    class AlwaysFull:
        performs_request = True

        def __init__(self) -> None:
            self.calls = 0

        def get(self, url, *, headers, params):
            self.calls += 1
            assert params["include_inactive"] == "true"
            assert params["type"] == "sites_updated"
            assert "contact@berrymappemonde.org" in headers["User-Agent"]
            return ClientResponse(200, full, "")

    transport = AlwaysFull()
    clock = FakeClock()
    client = _client(transport, clock=clock.now, sleep=clock.sleep)
    with pytest.raises(NavigatorError, match="80 pages"):
        client.sync_sites({}, "2020-01-01")
    assert transport.calls == 80
    assert clock.sleeps == [2.0] * 79


def test_urllib_sites_updated_attaches_user_agent(monkeypatch) -> None:
    captured: dict[str, object] = {}

    class _Response:
        status = 200

        def read(self) -> bytes:
            return b'{"sites":[]}'

        def __enter__(self):
            return self

        def __exit__(self, *_args) -> bool:
            return False

    def fake_urlopen(request, timeout=0):
        captured["header"] = request.get_header("User-agent")
        captured["url"] = request.full_url
        captured["timeout"] = timeout
        return _Response()

    monkeypatch.setattr("urllib.request.urlopen", fake_urlopen)
    clock = FakeClock()
    client = ProtectedSeasClient(
        base_url="https://protectedseas.invalid/api/",
        transport=UrllibTransport(timeout_s=5),
        clock=clock.now,
        sleep=clock.sleep,
        now=lambda: date(2026, 12, 7),
    )
    assert client.sites_updated("2026-12-07", page=3) == {"sites": []}
    assert captured["header"] == DEFAULT_USER_AGENT
    assert captured["timeout"] == 5
    parsed = urllib.parse.urlsplit(str(captured["url"]))
    assert parsed.scheme == "https"
    assert parsed.netloc == "protectedseas.invalid"
    assert parsed.path == "/api/search/"
    query = urllib.parse.parse_qs(parsed.query)
    assert query["type"] == ["sites_updated"]
    assert query["changed_since"] == ["2026-12-07"]
    assert query["include_inactive"] == ["true"]
    assert query["page"] == ["3"]
