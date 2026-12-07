"""ProtectedSeas Navigator API V2, public read, no API key.

The published limit is 5 requests per 10 seconds per IP. This client waits
2.2 seconds between request starts, which stays at or under that ceiling.
Incremental sync uses ``type=sites_updated`` with ``changed_since`` and
``include_inactive=true``. A correction can land without a new version number,
so ``last_update`` is the only change signal. A site whose contour is retained
keeps its attributes and is never asked for that contour again.
"""

from __future__ import annotations

import re
from collections.abc import Callable
from dataclasses import dataclass, replace
from typing import Any

import httpx

USER_AGENT = (
    "NaviBoat MPA sync (https://github.com/Berry-Mappemonde/NaviBoat; contact@berrymappemonde.org)"
)
API_ROOT = "https://map.navigatormap.org/api/"
MIN_INTERVAL_SECONDS = 2.2
WITHHELD_BOUNDARY_SOURCES = frozenset(
    {
        "MarViva",
        "WDPA",
        "Convention on Biological Diversity",
    }
)
_DATE = re.compile(r"^\d{4}-\d{2}-\d{2}$")


class ContourRetained(RuntimeError):
    """The site's contour is withheld. Do not call the boundary endpoint."""

    def __init__(self, ps_id: str) -> None:
        self.ps_id = ps_id
        super().__init__(ps_id)


class NavigatorError(RuntimeError):
    pass


@dataclass
class SiteState:
    ps_id: str
    name: str
    last_update: str
    last_boundary_update: str
    boundary_source: str
    contour_withheld: bool
    status: str
    geometry: dict[str, Any] | None
    boundary_retrieved_for: str
    site_major_version: int | None
    site_minor_version: int | None
    country: str | None = None
    state: str | None = None
    designation: str | None = None


def contour_is_withheld(site: dict[str, Any]) -> bool:
    """True when Navigator will not redistribute this site's contour."""
    source = site.get("boundary_source")
    return isinstance(source, str) and source in WITHHELD_BOUNDARY_SOURCES


def _text(value: object) -> str:
    return value.strip() if isinstance(value, str) else ""


def _optional(value: object) -> str | None:
    text = _text(value)
    return text or None


def _version(value: object) -> int | None:
    return value if isinstance(value, int) else None


def apply_site(local: SiteState | None, remote: dict[str, Any]) -> SiteState | None:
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
    if not _DATE.fullmatch(changed_since):
        raise NavigatorError("changed_since must be YYYY-MM-DD")
    if state.boundary_retrieved_for and state.boundary_retrieved_for >= state.last_boundary_update:
        return False
    return bool(state.last_boundary_update) and state.last_boundary_update >= changed_since


def remember_boundary(state: SiteState, payload: dict[str, Any]) -> SiteState:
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
        # not ask again until ``last_boundary_update`` moves.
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


class Pace:
    """Spaces request starts by at least ``interval`` seconds."""

    def __init__(
        self,
        interval: float = MIN_INTERVAL_SECONDS,
        *,
        now: Callable[[], float],
        sleep: Callable[[float], None],
    ) -> None:
        self.interval = interval
        self._now = now
        self._sleep = sleep
        self._last: float | None = None

    def wait(self) -> None:
        current = self._now()
        if self._last is not None:
            delay = self.interval - (current - self._last)
            if delay > 0:
                self._sleep(delay)
                current = self._now()
        self._last = current


class NavigatorClient:
    def __init__(
        self,
        *,
        transport: httpx.BaseTransport | None = None,
        pace: Pace | None = None,
        retained_ids: frozenset[str] = frozenset(),
    ) -> None:
        import time

        self._pace = pace or Pace(now=time.monotonic, sleep=time.sleep)
        self._retained = retained_ids
        self._client = httpx.Client(
            transport=transport,
            headers={"User-Agent": USER_AGENT, "Accept": "application/json"},
            timeout=httpx.Timeout(180.0, connect=10.0),
            follow_redirects=False,
        )

    def close(self) -> None:
        self._client.close()

    def _get(self, path: str, params: dict[str, str]) -> Any:
        self._pace.wait()
        response = self._client.get(API_ROOT + path, params=params)
        if response.status_code != 200:
            raise NavigatorError(f"Navigator HTTP {response.status_code} for {path}")
        payload = response.json()
        if not isinstance(payload, dict):
            raise NavigatorError(f"Navigator {path} did not return an object")
        return payload

    def sites_updated(
        self,
        changed_since: str,
        *,
        page: int | None = None,
        limit: int | None = None,
    ) -> dict[str, Any]:
        if not _DATE.fullmatch(changed_since):
            raise NavigatorError("changed_since must be YYYY-MM-DD")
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
        payload: dict[str, Any] = self._get("search/", params)
        return payload

    def site_boundary(self, ps_id: str, *, contour_withheld: bool) -> dict[str, Any]:
        if contour_withheld or ps_id in self._retained:
            raise ContourRetained(ps_id)
        payload: dict[str, Any] = self._get("boundary/site/", {"ps_id": ps_id})
        return payload


def sync_sites(
    client: NavigatorClient,
    local: dict[str, SiteState],
    changed_since: str,
    *,
    pages: list[dict[str, Any]] | None = None,
) -> dict[str, SiteState]:
    """Apply one incremental sync. Boundary calls obey the retained-contour rule."""
    if pages is None:
        pages = []
        page_number = 1
        while True:
            # Page size 1000 matches the documented catalog sweep.
            payload = client.sites_updated(changed_since, page=page_number, limit=1000)
            pages.append(payload)
            sites = payload.get("sites")
            if not isinstance(sites, list) or len(sites) < 1000:
                break
            page_number += 1
            if page_number > 80:
                raise NavigatorError("sites_updated exceeded 80 pages")
    updated = dict(local)
    for payload in pages:
        sites = payload.get("sites")
        if not isinstance(sites, list):
            raise NavigatorError("sites_updated response has no sites list")
        for remote in sites:
            if not isinstance(remote, dict):
                raise NavigatorError("sites_updated site was not an object")
            ps_id = _text(remote.get("ps_id"))
            state = apply_site(updated.get(ps_id), remote)
            if state is None:
                updated.pop(ps_id, None)
                continue
            if boundary_refresh_needed(state, changed_since):
                payload_boundary = client.site_boundary(
                    state.ps_id, contour_withheld=state.contour_withheld
                )
                state = remember_boundary(state, payload_boundary)
            updated[ps_id] = state
    return updated
