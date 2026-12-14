"""ProtectedSeas Navigator client (internal use).

Guardrails for this repository. The module is standalone: the standard
library only. It was written here and does not copy Blue-Intelligence or
Blue-Intelligence-V3.

Field names used when a caller asks for one site (``site_id`` / ``SITE_ID``,
``site_name``, ``url``, ``country``, ``state``, ``managing_authority``,
``designation``, ``category_name``, ``wdpa_id``, ``iucn_cat``, ``purpose``,
``lfp``, ``other_helpful_links``, ``gov_level``, ``year_est``, ``entry``,
``speed``) are the attribute names from a read-only look at Blue-Intelligence
``backend/app/services/amp.py`` on main ``d85f4d9``. No host from that file
is used.

Endpoints (no default host — ``base_url`` defaults to empty and a request
refuses to run until a caller sets it):

* ArcGIS service name, as used by Blue-Intelligence main ``d85f4d9``
  (read-only inspection of ``backend/app/services/amp.py`` only):
  ``Navigator_AllSites_010925_attributes/FeatureServer/0/query``.
* Navigator API V2: URL not given in the master → status ``unverified``.

Master §3.18 (licence CC BY 4.0, internal use only):

* Credit: ``PROTECTEDSEAS_CREDIT``, plus ``(last visited <date>)`` from the
  retrieval date.
* Descriptive User-Agent on every request, including
  ``contact@berrymappemonde.org``.
* At most one request per 2 seconds (monotonic clock, thread-safe).
* A boundary the service reports as withheld or unavailable is stored and
  never requested again. A contour whose ``boundary_source`` is MarViva,
  WDPA, or the Convention on Biological Diversity is the same kind of
  refusal: it is stored and not requested again.
* Public redistribution is refused. A public API needs a written agreement.
* Incremental sync is ``sites_updated`` on ``{base_url}/search/`` with
  ``type=sites_updated``, ``changed_since`` (``YYYY-MM-DD``), and
  ``include_inactive=true``. A contour is requested from
  ``{base_url}/boundary/site/`` only when it is not withheld. Adapted from
  NaviBoat pull request #27, ``backend/app/ingest/mpa/protectedseas.py`` at
  ``863ed6f55c5cdd894344cc6a4e78977a61dca56e`` (read-only). The same
  User-Agent, pace, empty ``base_url`` refusal, and withheld store apply.
  No host is built in.
* ``UNESCO_MARINE_SITES`` lists the 50 UNESCO World Heritage marine sites
  (v02, 2023). Attribution is ``UNESCO_ATTRIBUTION``. Identifiers, names,
  and countries were copied from that pull request's snapshot properties.
  Geometries were not copied.
* A local copy of a Navigator zone stays on ``SiteState`` when the contour
  is not withheld. There is no public-redistribution mode.
"""

from __future__ import annotations

import json
import re
import threading
import time
import urllib.error
import urllib.parse
import urllib.request
from collections.abc import Callable, Mapping
from dataclasses import dataclass, replace
from datetime import UTC, date, datetime
from pathlib import Path
from typing import Protocol

PROTECTEDSEAS_CREDIT = (
    "The ProtectedSeas Navigator Map of Conservation Regulations, "
    "ProtectedSeas®, https://mpa.protectedseas.net/"
)

# Service name only. Not a URL and not a default endpoint.
ARCGIS_SERVICE_NAME = (
    "Navigator_AllSites_010925_attributes/FeatureServer/0/query"
)
NAVIGATOR_API_V2_STATUS = "unverified"

# Relative to the caller-supplied base_url. Not a host.
SITES_UPDATED_PATH = "search/"
SITE_BOUNDARY_PATH = "boundary/site/"
_CHANGED_SINCE = re.compile(r"^\d{4}-\d{2}-\d{2}$")
_PAGE_SIZE = 1000
_MAX_PAGES = 80

# Contour sources Navigator will not redistribute. Read from NaviBoat PR #27.
WITHHELD_BOUNDARY_SOURCES = frozenset({
    "MarViva",
    "WDPA",
    "Convention on Biological Diversity",
})

# Display label from the same pull request. The required citation stays
# PROTECTEDSEAS_CREDIT (master §3.18). This URL is not a request host.
NAVIGATOR_ATTRIBUTION = "ProtectedSeas Navigator"
NAVIGATOR_ATTRIBUTION_URL = "https://navigatormap.org"

UNESCO_ATTRIBUTION = (
    "UNESCO (2023). Boundaries of UNESCO World Heritage Marine Sites (v02). CC BY 4.0."
)
UNESCO_ATTRIBUTION_URL = "https://doi.org/10.14284/592"
UNESCO_CATALOG_NAME = "UNESCO World Heritage Marine Sites (v02, 2023)"
UNESCO_LICENCE = "CC BY 4.0"
UNESCO_PUBLISHER = "Flanders Marine Institute (VLIZ) / Marine Regions"
UNESCO_SOURCE_VERSION = "unesco-marine-v02-10.14284/592"

CLIENT_VERSION = "0.1.0"
CONTACT_EMAIL = "contact@berrymappemonde.org"
DEFAULT_USER_AGENT = (
    f"BerryMappemonde-BlueIntelligence/{CLIENT_VERSION} (+{CONTACT_EMAIL})"
)
MIN_REQUEST_INTERVAL_S = 2.0

# Attribute names aligned with the read-only amp.py inspection named above.
OUT_FIELDS: tuple[str, ...] = (
    "site_id",
    "SITE_ID",
    "site_name",
    "url",
    "country",
    "state",
    "managing_authority",
    "designation",
    "category_name",
    "wdpa_id",
    "iucn_cat",
    "purpose",
    "lfp",
    "other_helpful_links",
    "gov_level",
    "year_est",
    "entry",
    "speed",
)

_STATUS_KEYS = frozenset({
    "boundary_status",
    "status",
    "availability",
    "geometry_status",
})
_WITHHELD_VALUES = frozenset({"withheld", "unavailable"})
_PUBLIC_MARKERS = ("public", "redistrib")


class ProtectedSeasError(Exception):
    """Base error for this client."""


class PublicRedistributionRefused(ProtectedSeasError):
    """Public redistribution was requested. A written agreement is required."""


class MissingBaseURL(ProtectedSeasError):
    """``base_url`` is empty, so the client will not run."""


class NetworkDisabled(ProtectedSeasError):
    """No transport was supplied, so no request is sent."""


class BoundaryWithheld(ProtectedSeasError):
    """The boundary is withheld or unavailable and must not be requested."""

    def __init__(self, site_id: str, state: str) -> None:
        self.site_id = site_id
        self.state = state
        super().__init__(f"boundary {site_id} is {state}")


class ContourRetained(BoundaryWithheld):
    """The site's contour is withheld. Do not call the boundary endpoint."""

    def __init__(self, ps_id: str) -> None:
        super().__init__(ps_id, "withheld")


class NavigatorError(ProtectedSeasError):
    """The incremental sync payload or ``changed_since`` is not usable."""


class WithheldStoreError(ProtectedSeasError):
    """The withheld-boundary file cannot be read. Fail closed."""


class TransportError(ProtectedSeasError):
    """The transport returned an error that is not a withheld boundary."""

    def __init__(self, status_code: int, detail: str) -> None:
        self.status_code = status_code
        super().__init__(f"HTTP {status_code}: {detail}")


def credit_line(retrieved_on: date | datetime) -> str:
    """Citation plus ``(last visited <date>)`` for the retrieval date.

    ``retrieved_on`` is the date the caller actually retrieved the data.
    Aware datetimes are converted to the UTC calendar date. Naive datetimes
    keep the calendar date they carry. This function does not call a clock.
    """
    if isinstance(retrieved_on, datetime):
        if retrieved_on.tzinfo is not None:
            day = retrieved_on.astimezone(UTC).date()
        else:
            day = retrieved_on.date()
    elif isinstance(retrieved_on, date):
        day = retrieved_on
    else:
        raise TypeError("retrieved_on must be a date or datetime")
    return f"{PROTECTEDSEAS_CREDIT} (last visited {day.isoformat()})"


def refuse_public_redistribution(use: str) -> None:
    """Raise if ``use`` is a public-redistribution mode.

    The only accepted mode is ``internal``.
    """
    normalized = (use or "").strip().lower().replace("-", "_")
    if normalized == "internal":
        return
    if any(marker in normalized for marker in _PUBLIC_MARKERS):
        raise PublicRedistributionRefused(
            "Public redistribution of ProtectedSeas Navigator requires a "
            "written agreement. Internal use only."
        )
    raise ValueError(f"unsupported use mode: {use!r}")


def require_user_agent(user_agent: str) -> str:
    """Accept a descriptive User-Agent that names this app and the contact."""
    if "BerryMappemonde-BlueIntelligence/" not in user_agent:
        raise ValueError(
            "User-Agent must identify BerryMappemonde-BlueIntelligence/<version>"
        )
    if CONTACT_EMAIL not in user_agent:
        raise ValueError(f"User-Agent must contain {CONTACT_EMAIL}")
    return user_agent


def _require_min_interval(min_interval_s: float) -> None:
    """Refuse any interval shorter than one request per 2 seconds."""
    if float(min_interval_s) < MIN_REQUEST_INTERVAL_S:
        raise ValueError(
            f"min_interval_s must be >= {MIN_REQUEST_INTERVAL_S} "
            "(ProtectedSeas: at most one request per 2 s)"
        )


class RateLimiter:
    """At most one :meth:`acquire` per ``min_interval_s`` seconds.

    ``clock`` returns a monotonic timestamp in seconds (default
    :func:`time.monotonic`). ``sleep`` waits that many seconds. Both are
    injectable so tests can use a fake clock. The lock is held for the wait
    so two threads cannot share one slot.
    """

    def __init__(
        self,
        min_interval_s: float = MIN_REQUEST_INTERVAL_S,
        *,
        clock: Callable[[], float] | None = None,
        sleep: Callable[[float], None] | None = None,
    ) -> None:
        _require_min_interval(min_interval_s)
        self.min_interval_s = float(min_interval_s)
        self._clock = clock or time.monotonic
        self._sleep = sleep or time.sleep
        self._lock = threading.Lock()
        self._earliest: float | None = None

    def acquire(self) -> float:
        """Block until a request slot is free. Return the slot timestamp."""
        with self._lock:
            now = float(self._clock())
            if self._earliest is not None and now < self._earliest:
                self._sleep(self._earliest - now)
                now = float(self._clock())
                if now < self._earliest:
                    now = self._earliest
            scheduled = now
            self._earliest = scheduled + self.min_interval_s
            return scheduled


class WithheldBoundaryStore:
    """Persistent set of site ids whose boundaries must not be requested.

    The JSON file is ``{"withheld": {"<site_id>": "withheld"|"unavailable"}}``.
    A missing file means an empty set. An unreadable file fails closed.
    ``path`` may be omitted for an in-process set only.
    """

    def __init__(self, path: str | Path | None) -> None:
        self.path = Path(path) if path else None
        self._lock = threading.Lock()
        self._states: dict[str, str] = {}
        if self.path is not None and self.path.exists():
            self._states = self._read(self.path)

    def contains(self, site_id: str) -> bool:
        with self._lock:
            return site_id in self._states

    def state(self, site_id: str) -> str | None:
        with self._lock:
            return self._states.get(site_id)

    def add(self, site_id: str, state: str) -> None:
        if state not in _WITHHELD_VALUES:
            raise ValueError(f"unsupported withheld state: {state!r}")
        with self._lock:
            self._states[site_id] = state
            if self.path is not None:
                self._write()

    @staticmethod
    def _read(path: Path) -> dict[str, str]:
        try:
            raw = path.read_text(encoding="utf-8")
            data = json.loads(raw)
        except (OSError, json.JSONDecodeError) as exc:
            raise WithheldStoreError(f"cannot read withheld set: {path}") from exc
        if not isinstance(data, dict) or not isinstance(data.get("withheld"), dict):
            raise WithheldStoreError(f"cannot read withheld set: {path}")
        states: dict[str, str] = {}
        for site_id, state in data["withheld"].items():
            if state not in _WITHHELD_VALUES:
                raise WithheldStoreError(f"cannot read withheld set: {path}")
            states[str(site_id)] = state
        return states

    def _write(self) -> None:
        assert self.path is not None
        self.path.parent.mkdir(parents=True, exist_ok=True)
        payload = {"withheld": dict(sorted(self._states.items()))}
        text = json.dumps(payload, indent=2) + "\n"
        temporary = self.path.with_suffix(self.path.suffix + ".tmp")
        temporary.write_text(text, encoding="utf-8")
        temporary.replace(self.path)


@dataclass(frozen=True)
class ClientResponse:
    status_code: int
    payload: object
    text: str


class Transport(Protocol):
    performs_request: bool

    def get(
        self,
        url: str,
        *,
        headers: Mapping[str, str],
        params: Mapping[str, str],
    ) -> ClientResponse:
        """Perform one GET. Implementations used in tests must not use the network."""


class DisabledTransport:
    """Default transport. It never opens a socket."""

    performs_request = False

    def get(
        self,
        url: str,
        *,
        headers: Mapping[str, str],
        params: Mapping[str, str],
    ) -> ClientResponse:
        raise NetworkDisabled(
            "Refusing to call ProtectedSeas. Pass an explicit transport. "
            "Tests and CI use a mock transport."
        )


class UrllibTransport:
    """Opt-in stdlib transport. Tests must mock :func:`urllib.request.urlopen`."""

    performs_request = True

    def __init__(self, timeout_s: float = 30.0) -> None:
        if timeout_s <= 0:
            raise ValueError("timeout_s must be > 0")
        self.timeout_s = timeout_s

    def get(
        self,
        url: str,
        *,
        headers: Mapping[str, str],
        params: Mapping[str, str],
    ) -> ClientResponse:
        query = urllib.parse.urlencode(params)
        if not query:
            full = url
        else:
            separator = "&" if "?" in url else "?"
            full = f"{url}{separator}{query}"
        request = urllib.request.Request(
            full,
            headers=dict(headers),
            method="GET",
        )
        try:
            with urllib.request.urlopen(request, timeout=self.timeout_s) as response:
                raw = response.read()
                status = int(response.status)
        except urllib.error.HTTPError as exc:
            raw = exc.read()
            status = int(exc.code)
        text = raw.decode("utf-8", errors="replace")
        return ClientResponse(
            status_code=status,
            payload=_decode_payload(text),
            text=text,
        )


def _decode_payload(text: str) -> object:
    stripped = text.strip()
    if not stripped:
        return None
    try:
        return json.loads(stripped)
    except json.JSONDecodeError:
        return {"_raw": text}


def reported_boundary_state(payload: object) -> str | None:
    """Return ``withheld`` or ``unavailable`` when the payload says so.

    A missing geometry is not enough: the service has to report the boundary
    as withheld or unavailable. Navigator API V2's body is unverified, so
    this looks at explicit status fields only.
    """
    if not isinstance(payload, dict):
        return None
    for key, value in payload.items():
        if str(key).lower() in _STATUS_KEYS and isinstance(value, str):
            normalized = value.strip().lower()
            if normalized in _WITHHELD_VALUES:
                return normalized
    if payload.get("withheld") is True:
        return "withheld"
    error = payload.get("error")
    if isinstance(error, dict):
        nested = reported_boundary_state(error)
        if nested:
            return nested
        message = error.get("message")
        if isinstance(message, str):
            lowered = message.lower()
            if "withheld" in lowered:
                return "withheld"
            if "unavailable" in lowered:
                return "unavailable"
    return None


def response_boundary_state(payload: object) -> str | None:
    """Status on the body, or on a feature / its attributes."""
    state = reported_boundary_state(payload)
    if state:
        return state
    if not isinstance(payload, dict):
        return None
    features = payload.get("features")
    if not isinstance(features, list):
        return None
    for feature in features:
        if not isinstance(feature, dict):
            continue
        state = reported_boundary_state(feature)
        if state:
            return state
        attributes = feature.get("attributes")
        if not isinstance(attributes, dict):
            attributes = feature.get("properties")
        state = reported_boundary_state(attributes)
        if state:
            return state
    return None


def site_query_params(site_id: str) -> dict[str, str]:
    """Query parameters for one ``site_id``. The caller supplies the URL."""
    safe = site_id.replace("'", "''")
    return {
        "where": f"site_id = '{safe}'",
        "outFields": ",".join(OUT_FIELDS),
        "returnGeometry": "true",
        "f": "json",
    }


def project_attributes(payload: object) -> dict[str, object]:
    """Copy aligned attribute names present on the first feature or the body."""
    source: dict[str, object] | None = None
    if isinstance(payload, dict):
        features = payload.get("features")
        if isinstance(features, list):
            for feature in features:
                if not isinstance(feature, dict):
                    continue
                attributes = feature.get("attributes")
                if not isinstance(attributes, dict):
                    attributes = feature.get("properties")
                if isinstance(attributes, dict):
                    source = attributes
                    break
        if source is None and isinstance(payload.get("attributes"), dict):
            source = payload["attributes"]
    if source is None:
        return {}
    projected = {key: source[key] for key in OUT_FIELDS if key in source}
    site_id = str(source.get("SITE_ID") or source.get("site_id") or "").strip()
    if site_id:
        projected["site_id"] = site_id
    return projected


def _as_date(value: date | datetime) -> date:
    if isinstance(value, datetime):
        if value.tzinfo is not None:
            return value.astimezone(UTC).date()
        return value.date()
    if isinstance(value, date):
        return value
    raise TypeError("clock must return a date or datetime")


@dataclass(frozen=True)
class UnescoMarineSite:
    """One of the 50 UNESCO World Heritage marine sites (identity only)."""

    source_id: str
    name: str
    country: str


# Identifiers, names, and countries copied from NaviBoat PR #27
# backend/app/data/mpa/areas.geojson at 863ed6f (source == "unesco").
# Numeric source_id order. No geometry is stored here.
UNESCO_MARINE_SITES: tuple[UnescoMarineSite, ...] = (
    UnescoMarineSite(
        "1",
        "Galápagos Islands",
        "Ecuador",
    ),
    UnescoMarineSite(
        "72",
        "Kluane / Wrangell-St Elias / Glacier Bay / Tatshenshini-Alsek",
        "Canada/United States of America",
    ),
    UnescoMarineSite(
        "76",
        "Everglades National Park",
        "United States of America",
    ),
    UnescoMarineSite(
        "154",
        "Great Barrier Reef",
        "Australia",
    ),
    UnescoMarineSite(
        "185",
        "Aldabra Atoll",
        "Seychelles",
    ),
    UnescoMarineSite(
        "186",
        "Lord Howe Island Group",
        "Australia",
    ),
    UnescoMarineSite(
        "258",
        "Gulf of Porto: Calanche of Piana, Gulf of Girolata, Scandola Reserve",
        "France",
    ),
    UnescoMarineSite(
        "262",
        "Sanganeb Marine National Park and Dungonab Bay - Mukkawar Island Marine National Park",
        "Sudan",
    ),
    UnescoMarineSite(
        "387",
        "St Kilda",
        "United Kingdom",
    ),
    UnescoMarineSite(
        "410",
        "Sian Ka'an",
        "Mexico",
    ),
    UnescoMarineSite(
        "417",
        "Ibiza, Biodiversity and Culture",
        "Spain",
    ),
    UnescoMarineSite(
        "452",
        "Sundarbans National Park",
        "India",
    ),
    UnescoMarineSite(
        "506",
        "Banc d'Arguin National Park",
        "Mauritania",
    ),
    UnescoMarineSite(
        "554",
        "Whale Sanctuary of El Vizcaino",
        "Mexico",
    ),
    UnescoMarineSite(
        "577",
        "Heard and McDonald Islands",
        "Australia",
    ),
    UnescoMarineSite(
        "578",
        "Shark Bay, Western Australia",
        "Australia",
    ),
    UnescoMarineSite(
        "608",
        "Ujung Kulon National Park",
        "Indonesia",
    ),
    UnescoMarineSite(
        "609",
        "Komodo National Park",
        "Indonesia",
    ),
    UnescoMarineSite(
        "629",
        "Macquarie Island",
        "Australia",
    ),
    UnescoMarineSite(
        "652",
        "Puerto-Princesa Subterranean River National Park",
        "Philippines",
    ),
    UnescoMarineSite(
        "653",
        "Tubbataha Reefs Natural Park",
        "Philippines",
    ),
    UnescoMarineSite(
        "672",
        "Ha Long Bay",
        "Vietnam",
    ),
    UnescoMarineSite(
        "740",
        "Gough and Inaccessible Islands",
        "United Kingdom",
    ),
    UnescoMarineSite(
        "764",
        "Belize Barrier Reef Reserve System",
        "Belize",
    ),
    UnescoMarineSite(
        "798",
        "The Sundarbans",
        "Bangladesh",
    ),
    UnescoMarineSite(
        "820",
        "Cocos Island National Park",
        "Costa Rica",
    ),
    UnescoMarineSite(
        "854",
        "East Rennell",
        "Solomon Islands",
    ),
    UnescoMarineSite(
        "877",
        "New Zealand Sub-Antarctic Islands",
        "New Zealand",
    ),
    UnescoMarineSite(
        "898",
        "High Coast / Kvarken Archipelago",
        "Finland/Sweden",
    ),
    UnescoMarineSite(
        "914",
        "iSimangaliso Wetland Park",
        "South Africa",
    ),
    UnescoMarineSite(
        "928",
        "Area de Conservación Guanacaste",
        "Costa Rica",
    ),
    UnescoMarineSite(
        "937",
        "Península Valdés",
        "Argentina",
    ),
    UnescoMarineSite(
        "1000",
        "Brazilian Atlantic Islands: Fernando de Noronha and Atol das Rocas Reserves",
        "Brazil",
    ),
    UnescoMarineSite(
        "1023",
        "Natural System of Wrangel Island Reserve",
        "Russian Federation",
    ),
    UnescoMarineSite(
        "1115",
        "Lagoons of New Caledonia: Reef Diversity and Associated Ecosystems",
        "France",
    ),
    UnescoMarineSite(
        "1138",
        "Coiba National Park and its Special Zone of Marine Protection",
        "Panama",
    ),
    UnescoMarineSite(
        "1182",
        "Islands and Protected Areas of the Gulf of California",
        "Mexico",
    ),
    UnescoMarineSite(
        "1193",
        "Shiretoko",
        "Japan",
    ),
    UnescoMarineSite(
        "1195",
        "West Norwegian Fjords – Geirangerfjord and Nærøyfjord",
        "Norway",
    ),
    UnescoMarineSite(
        "1216",
        "Malpelo Fauna and Flora Sanctuary",
        "Colombia",
    ),
    UnescoMarineSite(
        "1263",
        "Socotra Archipelago",
        "Yemen",
    ),
    UnescoMarineSite(
        "1267",
        "Surtsey",
        "Iceland",
    ),
    UnescoMarineSite(
        "1314",
        "Wadden Sea",
        "Germany/Netherlands/Denmark",
    ),
    UnescoMarineSite(
        "1325",
        "Phoenix Islands Protected Area",
        "Kiribati",
    ),
    UnescoMarineSite(
        "1326",
        "Papahānaumokuākea",
        "United States of America",
    ),
    UnescoMarineSite(
        "1362",
        "Ogasawara Islands",
        "Japan",
    ),
    UnescoMarineSite(
        "1369",
        "Ningaloo Coast",
        "Australia",
    ),
    UnescoMarineSite(
        "1386",
        "Rock Islands Southern Lagoon",
        "Palau",
    ),
    UnescoMarineSite(
        "1510",
        "Archipiélago de Revillagigedo",
        "Mexico",
    ),
    UnescoMarineSite(
        "1603",
        "French Austral Lands and Seas",
        "France",
    ),
)


@dataclass(frozen=True)
class SiteState:
    """Local copy of one Navigator site. Geometry is kept only when allowed."""

    ps_id: str
    name: str
    last_update: str
    last_boundary_update: str
    boundary_source: str
    contour_withheld: bool
    status: str
    geometry: dict[str, object] | None
    boundary_retrieved_for: str
    site_major_version: int | None
    site_minor_version: int | None
    country: str | None = None
    state: str | None = None
    designation: str | None = None


def contour_is_withheld(site: Mapping[str, object]) -> bool:
    """True when Navigator will not redistribute this site's contour."""
    source = site.get("boundary_source")
    return isinstance(source, str) and source in WITHHELD_BOUNDARY_SOURCES


def _text(value: object) -> str:
    return value.strip() if isinstance(value, str) else ""


def _optional(value: object) -> str | None:
    text = _text(value)
    return text or None


def _version(value: object) -> int | None:
    return value if isinstance(value, int) and not isinstance(value, bool) else None


def _require_changed_since(changed_since: str) -> str:
    if not isinstance(changed_since, str) or not _CHANGED_SINCE.fullmatch(changed_since):
        raise NavigatorError("changed_since must be YYYY-MM-DD")
    return changed_since


def apply_site(local: SiteState | None, remote: Mapping[str, object]) -> SiteState | None:
    """Fold one ``sites_updated`` record into the local copy.

    ``status=removed`` deletes the site. Version numbers are stored for
    identity and are not used to decide whether anything changed. A retained
    contour drops any geometry already stored.
    """
    ps_id = _text(remote.get("ps_id"))
    if not ps_id:
        raise NavigatorError("sites_updated record has no ps_id")
    status = _text(remote.get("status")) or "active"
    if status == "removed":
        return None
    withheld = contour_is_withheld(remote)
    previous_geometry = None if local is None or withheld else local.geometry
    retrieved = "" if local is None or withheld else local.boundary_retrieved_for
    return SiteState(
        ps_id=ps_id,
        name=_text(remote.get("site_name")) or (local.name if local else ps_id),
        last_update=_text(remote.get("last_update")),
        last_boundary_update=_text(remote.get("last_boundary_update")),
        boundary_source=_text(remote.get("boundary_source")),
        contour_withheld=withheld,
        status=status,
        geometry=previous_geometry,
        boundary_retrieved_for=retrieved,
        site_major_version=_version(remote.get("site_major_version")),
        site_minor_version=_version(remote.get("site_minor_version")),
        country=_optional(remote.get("country")) or (None if local is None else local.country),
        state=_optional(remote.get("state")) or (None if local is None else local.state),
        designation=_optional(remote.get("designation"))
        or (None if local is None else local.designation),
    )


def boundary_refresh_needed(state: SiteState, changed_since: str) -> bool:
    """Whether this sync may call the boundary endpoint once.

    A retained contour is never requested. A contour already stored for the
    same ``last_boundary_update`` is not requested again. Anything else is
    requested only when that date is on or after ``changed_since``.
    """
    if state.contour_withheld or state.status == "removed":
        return False
    _require_changed_since(changed_since)
    if state.boundary_retrieved_for and state.boundary_retrieved_for >= state.last_boundary_update:
        return False
    return bool(state.last_boundary_update) and state.last_boundary_update >= changed_since


def remember_boundary(state: SiteState, payload: Mapping[str, object]) -> SiteState:
    """Store a boundary response. A retained contour drops the geometry for good."""
    if state.contour_withheld:
        raise ContourRetained(state.ps_id)
    source = _text(payload.get("boundary_source")) or state.boundary_source
    geometry = payload.get("site_boundary")
    if source in WITHHELD_BOUNDARY_SOURCES:
        return replace(
            state,
            boundary_source=source,
            contour_withheld=True,
            geometry=None,
            boundary_retrieved_for="",
        )
    if geometry is None:
        # The site has no contour. Remember the attempt so the next sync does
        # not ask again until last_boundary_update moves.
        return replace(
            state,
            boundary_source=source,
            contour_withheld=False,
            geometry=None,
            boundary_retrieved_for=state.last_boundary_update,
        )
    if not isinstance(geometry, dict):
        raise NavigatorError(f"boundary for {state.ps_id} was not GeoJSON")
    return replace(
        state,
        boundary_source=source,
        contour_withheld=False,
        geometry=geometry,
        boundary_retrieved_for=state.last_boundary_update,
    )


def _service_url(base_url: str, path: str) -> str:
    return f"{base_url.rstrip('/')}/{path.lstrip('/')}"


@dataclass(frozen=True)
class ProtectedSeasConfig:
    """Runtime settings. ``base_url`` is empty unless the caller sets it."""

    base_url: str = ""
    use: str = "internal"
    withheld_path: str | None = None
    min_interval_s: float = MIN_REQUEST_INTERVAL_S
    user_agent: str = DEFAULT_USER_AGENT

    def __post_init__(self) -> None:
        _require_min_interval(self.min_interval_s)


class ProtectedSeasClient:
    """Internal-use client. The default transport sends nothing."""

    def __init__(
        self,
        config: ProtectedSeasConfig | None = None,
        *,
        base_url: str | None = None,
        use: str | None = None,
        withheld_path: str | Path | None = None,
        user_agent: str | None = None,
        transport: Transport | None = None,
        clock: Callable[[], float] | None = None,
        sleep: Callable[[float], None] | None = None,
        now: Callable[[], date | datetime] | None = None,
    ) -> None:
        settings = config or ProtectedSeasConfig()
        chosen_use = settings.use if use is None else use
        refuse_public_redistribution(chosen_use)
        chosen_agent = settings.user_agent if user_agent is None else user_agent
        self.user_agent = require_user_agent(chosen_agent)
        self.base_url = settings.base_url if base_url is None else base_url
        path = settings.withheld_path if withheld_path is None else withheld_path
        self.withheld = WithheldBoundaryStore(path)
        self._transport = transport if transport is not None else DisabledTransport()
        self._limiter = RateLimiter(
            settings.min_interval_s,
            clock=clock,
            sleep=sleep,
        )
        self._now = now or (lambda: datetime.now(UTC))
        self.arcgis_service_name = ARCGIS_SERVICE_NAME
        self.navigator_api_v2_status = NAVIGATOR_API_V2_STATUS

    def fetch_boundary(self, site_id: str) -> dict[str, object]:
        """Fetch one site boundary, or refuse before any request.

        A withheld id is not requested again, including after a new client
        opens the same withheld file.
        """
        cleaned = str(site_id).strip()
        if not cleaned:
            raise ValueError("site_id is required")
        if self.withheld.contains(cleaned):
            stored = self.withheld.state(cleaned) or "withheld"
            raise BoundaryWithheld(cleaned, stored)
        if not self.base_url.strip():
            raise MissingBaseURL(
                "ProtectedSeas base_url is empty. No default endpoint is "
                "configured; refusing to run."
            )
        if not getattr(self._transport, "performs_request", True):
            raise NetworkDisabled(
                "Refusing to call ProtectedSeas. Pass an explicit transport."
            )
        self._limiter.acquire()
        response = self._transport.get(
            self.base_url.strip(),
            headers=self.headers(),
            params=site_query_params(cleaned),
        )
        state = response_boundary_state(response.payload)
        if state:
            self.withheld.add(cleaned, state)
            raise BoundaryWithheld(cleaned, state)
        if response.status_code >= 400:
            detail = response.text[:200]
            raise TransportError(response.status_code, detail)
        retrieved = _as_date(self._now())
        return {
            "site_id": cleaned,
            "attributes": project_attributes(response.payload),
            "retrieved_on": retrieved.isoformat(),
            "credit": credit_line(retrieved),
        }

    def sites_updated(
        self,
        changed_since: str,
        *,
        page: int | None = None,
        limit: int | None = None,
        include_inactive: bool = True,
    ) -> dict[str, object]:
        """One page of ``type=sites_updated``.

        ``include_inactive`` is always sent as ``true``. An empty ``base_url``
        refuses before any request. Every request uses :meth:`headers` and the
        shared rate limiter.
        """
        if include_inactive is not True:
            raise ValueError("include_inactive must be true")
        _require_changed_since(changed_since)
        base = self._acquire_request()
        params = {
            "type": "sites_updated",
            "changed_since": changed_since,
            "include_inactive": "true",
            "export_bounds": "false",
            "lang": "en_EN",
        }
        if limit is not None:
            params["limit"] = str(limit)
        if page is not None:
            params["page"] = str(page)
        response = self._transport.get(
            _service_url(base, SITES_UPDATED_PATH),
            headers=self.headers(),
            params=params,
        )
        if response.status_code >= 400:
            raise TransportError(response.status_code, response.text[:200])
        if not isinstance(response.payload, dict):
            raise NavigatorError("Navigator search/ did not return an object")
        return response.payload

    def site_boundary(self, ps_id: str, *, contour_withheld: bool = False) -> dict[str, object]:
        """Fetch one contour, or refuse when it is already withheld.

        A withheld id is stored and not requested, including on a later client
        that opens the same withheld file. A response whose boundary source is
        retained is stored and returned without its geometry.
        """
        cleaned = str(ps_id).strip()
        if not cleaned:
            raise ValueError("ps_id is required")
        if self.withheld.contains(cleaned):
            stored = self.withheld.state(cleaned) or "withheld"
            raise BoundaryWithheld(cleaned, stored)
        if contour_withheld:
            self._record_withheld(cleaned)
            raise ContourRetained(cleaned)
        base = self._acquire_request()
        response = self._transport.get(
            _service_url(base, SITE_BOUNDARY_PATH),
            headers=self.headers(),
            params={"ps_id": cleaned},
        )
        reported = response_boundary_state(response.payload)
        if reported:
            self.withheld.add(cleaned, reported)
            raise BoundaryWithheld(cleaned, reported)
        if response.status_code >= 400:
            raise TransportError(response.status_code, response.text[:200])
        if not isinstance(response.payload, dict):
            raise NavigatorError("Navigator boundary/site/ did not return an object")
        source = response.payload.get("boundary_source")
        if isinstance(source, str) and source in WITHHELD_BOUNDARY_SOURCES:
            self._record_withheld(cleaned)
            redacted = dict(response.payload)
            redacted["site_boundary"] = None
            return redacted
        return response.payload

    def sync_sites(
        self,
        local: Mapping[str, SiteState],
        changed_since: str,
        *,
        pages: list[Mapping[str, object]] | None = None,
    ) -> dict[str, SiteState]:
        """Apply one incremental sync.

        ``pages`` is the already-fetched ``sites_updated`` bodies. When it is
        omitted, this method fetches them. Boundary calls obey the withheld
        rule and the shared rate limiter. The returned dict is the local copy.
        """
        _require_changed_since(changed_since)
        if pages is None:
            pages = self._fetch_update_pages(changed_since)
        updated = dict(local)
        for payload in pages:
            sites = payload.get("sites")
            if not isinstance(sites, list):
                raise NavigatorError("sites_updated response has no sites list")
            for remote in sites:
                if not isinstance(remote, Mapping):
                    raise NavigatorError("sites_updated site was not an object")
                ps_id = _text(remote.get("ps_id"))
                state = apply_site(updated.get(ps_id), remote)
                if state is None:
                    updated.pop(ps_id, None)
                    if ps_id and (
                        contour_is_withheld(remote) or self.withheld.contains(ps_id)
                    ):
                        self._record_withheld(ps_id)
                    continue
                if state.contour_withheld or self.withheld.contains(state.ps_id):
                    self._record_withheld(state.ps_id)
                    updated[state.ps_id] = replace(
                        state,
                        contour_withheld=True,
                        geometry=None,
                        boundary_retrieved_for="",
                    )
                    continue
                if boundary_refresh_needed(state, changed_since):
                    try:
                        boundary_payload = self.site_boundary(
                            state.ps_id,
                            contour_withheld=False,
                        )
                    except BoundaryWithheld:
                        updated[state.ps_id] = replace(
                            state,
                            contour_withheld=True,
                            geometry=None,
                            boundary_retrieved_for="",
                        )
                        continue
                    state = remember_boundary(state, boundary_payload)
                    if state.contour_withheld:
                        self._record_withheld(state.ps_id)
                updated[state.ps_id] = state
        return updated

    def attributions(self) -> dict[str, str]:
        """Citations for a local copy. This method does not call the network."""
        retrieved = _as_date(self._now())
        return {
            "protectedseas": credit_line(retrieved),
            "navigator": NAVIGATOR_ATTRIBUTION,
            "navigator_url": NAVIGATOR_ATTRIBUTION_URL,
            "unesco": UNESCO_ATTRIBUTION,
            "unesco_url": UNESCO_ATTRIBUTION_URL,
            "unesco_publisher": UNESCO_PUBLISHER,
        }

    def _fetch_update_pages(self, changed_since: str) -> list[dict[str, object]]:
        pages: list[dict[str, object]] = []
        page_number = 1
        while True:
            payload = self.sites_updated(
                changed_since,
                page=page_number,
                limit=_PAGE_SIZE,
            )
            pages.append(payload)
            sites = payload.get("sites")
            if not isinstance(sites, list) or len(sites) < _PAGE_SIZE:
                break
            page_number += 1
            if page_number > _MAX_PAGES:
                raise NavigatorError("sites_updated exceeded 80 pages")
        return pages

    def _acquire_request(self) -> str:
        """Return the stripped base URL, or refuse before a request is sent."""
        base = self.base_url.strip()
        if not base:
            raise MissingBaseURL(
                "ProtectedSeas base_url is empty. No default endpoint is "
                "configured; refusing to run."
            )
        if not getattr(self._transport, "performs_request", True):
            raise NetworkDisabled(
                "Refusing to call ProtectedSeas. Pass an explicit transport."
            )
        self._limiter.acquire()
        return base

    def _record_withheld(self, site_id: str) -> None:
        if site_id and not self.withheld.contains(site_id):
            self.withheld.add(site_id, "withheld")

    def headers(self) -> dict[str, str]:
        """Headers sent on every request, including the descriptive User-Agent."""
        return {
            "User-Agent": self.user_agent,
            "Accept": "application/json",
        }
