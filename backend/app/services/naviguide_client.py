"""Read-only access to the NAVIGUIDE partner contract and its published snapshot."""

import json
import os
import time
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass
from functools import cached_property, lru_cache
from itertools import pairwise
from pathlib import Path
from threading import Lock
from typing import Any, Literal

import httpx
from pydantic import AwareDatetime, BaseModel
from shapely.geometry import LineString, MultiLineString, Point, shape
from shapely.strtree import STRtree

APP_DIRECTORY = Path(__file__).resolve().parent.parent
BUNDLED_SNAPSHOT = APP_DIRECTORY / "data" / "naviguide"
PARTNER_CHECKOUT = (APP_DIRECTORY / "../../../naviguide-partner-api/data").resolve()
EEZ_FIELDS = ("mrgid", "name", "geoname", "iso2", "sovereign", "pol_type")
EEZ_SOURCE = "Flanders Marine Institute · Marine Regions Maritime Boundaries v12 (CC BY 4.0)"
RETRIES = 2
CACHE_TTL_SECONDS = 900
FAILURE_TTL_SECONDS = 30

Position = tuple[float, float]


class Summary(BaseModel):
    voyageId: str
    officialDeparture: str
    officialTotalNm: int
    computedRouteNm: int
    gapNm: int
    officialSource: str
    routerSource: str


class Leg(BaseModel):
    index: int
    departIso: AwareDatetime
    arriveIso: AwareDatetime
    legNm: int
    zees: list[Any] = []
    ampCount: int | None = None
    weatherWindow: dict[str, Any] | list[Any] | str | None = None
    formalities: dict[str, Any] | list[Any] | str | None = None


@dataclass(frozen=True)
class RoutedLeg:
    plan: Leg
    origin: str
    destination: str
    coordinates: list[Position]
    eez_observation: dict[str, Any] | None = None


@dataclass(frozen=True)
class RouteRead:
    summary: Summary
    legs: list[RoutedLeg]


@dataclass(frozen=True)
class PartnerRead:
    route: RouteRead
    degraded_reason: str | None
    provider: Literal["remote", "snapshot"]


class NaviguideUnavailable(Exception):
    """The partner route could not be retrieved or validated."""


def _same_position(left: Position, right: Position) -> bool:
    # The source cuts its dateline crossing at -180/+180. Keep both vertices.
    delta = abs(left[0] - right[0])
    return min(delta, 360 - delta) < 1e-9 and abs(left[1] - right[1]) < 1e-9


def _line_positions(raw: list[list[float]]) -> list[Position]:
    positions = [(lon, lat) for lon, lat in raw]
    if len(positions) < 2 or any(
        not (-180 <= lon <= 180 and -90 <= lat <= 90) for lon, lat in positions
    ):
        raise ValueError("Invalid NAVIGUIDE line coordinates")
    return positions


def surface_line(coordinates: list[Position]) -> Any:
    """Represent the source's dateline cut in planar polygon intersections."""
    parts: list[list[Position]] = [[coordinates[0]]]
    for left, right in pairwise(coordinates):
        if abs(left[0] - right[0]) > 180:
            if not _same_position(left, right):
                raise ValueError("NAVIGUIDE route crosses the dateline without a source cut")
            parts.append([])
        parts[-1].append(right)
    lines = [LineString(part) for part in parts if len(part) > 1]
    return lines[0] if len(lines) == 1 else MultiLineString(lines)


def _assemble_route(
    summary: Summary, manifest: list[dict[str, Any]], route: dict[str, Any]
) -> RouteRead:
    if route["type"] != "FeatureCollection" or summary.voyageId != "berry-mappemonde-2027-officiel":
        raise ValueError("Unexpected NAVIGUIDE voyage")
    segments = [
        feature
        for feature in route["features"]
        if feature["geometry"]["type"] == "LineString"
        and feature["properties"]["type"] == "maritime"
    ]
    legs: list[RoutedLeg] = []
    cursor = 0
    for record in sorted(manifest, key=lambda row: row["index"]):
        leg = Leg.model_validate(record)
        origin, destination = record["from"], record["to"]
        coordinates: list[Position] = []
        port = origin
        while cursor < len(segments):
            segment = segments[cursor]
            props = segment["properties"]
            points = _line_positions(segment["geometry"]["coordinates"])
            dateline_continuation = (
                port == destination
                and props["from"] == origin
                and props["to"] == destination
                and coordinates
                and abs(coordinates[-1][0] - points[0][0]) == 360
            )
            if (props["from"] != port and not dateline_continuation) or (
                coordinates and not _same_position(coordinates[-1], points[0])
            ):
                raise ValueError("Disconnected NAVIGUIDE route segment")
            # Omit only byte-for-byte duplicate positions at adjacent feature boundaries.
            coordinates.extend(
                points[1:] if coordinates and coordinates[-1] == points[0] else points
            )
            port = props["to"]
            cursor += 1
            if port == destination and (
                cursor == len(segments)
                or segments[cursor]["properties"]["to"] != destination
                or segments[cursor]["properties"]["from"] != origin
            ):
                break
        if port != destination or len(coordinates) < 2:
            raise ValueError("Missing NAVIGUIDE leg geometry")
        surface_line(coordinates)  # Validate source dateline cuts before caching.
        legs.append(RoutedLeg(leg, origin, destination, coordinates))

    if (
        cursor != len(segments)
        or [leg.plan.index for leg in legs] != list(range(16))
        or any(a.plan.arriveIso > b.plan.departIso for a, b in pairwise(legs))
        or any(leg.plan.departIso >= leg.plan.arriveIso or leg.plan.legNm <= 0 for leg in legs)
        or legs[0].plan.departIso.date().isoformat() != summary.officialDeparture
        or summary.officialDeparture != "2027-05-15"
        or summary.officialTotalNm != 38747
        or sum(leg.plan.legNm for leg in legs) != summary.computedRouteNm
        or summary.officialTotalNm - summary.computedRouteNm != summary.gapNm
    ):
        raise ValueError("NAVIGUIDE voyage invariants failed")
    return RouteRead(summary, legs)


class NaviguideClient:
    def __init__(
        self,
        base_url: str | None = None,
        snapshot_dir: Path | None = None,
        *,
        transport: httpx.BaseTransport | None = None,
    ) -> None:
        self.base_url = base_url.strip().rstrip("/") if base_url else ""
        self.snapshot_dir = snapshot_dir or (
            PARTNER_CHECKOUT if PARTNER_CHECKOUT.is_dir() else BUNDLED_SNAPSHOT
        )
        self._transport = transport
        self._lock = Lock()
        self._route: RouteRead | None = None
        self._expires_at = 0.0
        self._failure: str | None = None

    def _get(
        self, client: httpx.Client, path: str, *, params: dict[str, float] | None = None
    ) -> dict[str, Any]:
        for attempt in range(RETRIES + 1):
            try:
                response = client.get(path, params=params)
                response.raise_for_status()
                data = response.json()
                if not isinstance(data, dict):
                    raise ValueError("NAVIGUIDE returned an invalid response")
                return data
            except httpx.HTTPStatusError as exc:
                code = exc.response.status_code
                reason = f"NAVIGUIDE returned HTTP {code}"
                if code != 429 and code < 500:
                    raise NaviguideUnavailable(reason) from exc
            except httpx.TimeoutException:
                reason = "NAVIGUIDE request timed out"
            except httpx.RequestError:
                reason = "NAVIGUIDE is unreachable"
            if attempt < RETRIES:
                time.sleep(0.15 * 2**attempt)
        raise NaviguideUnavailable(reason)

    def _remote_route(self) -> RouteRead:
        with (
            httpx.Client(
                base_url=self.base_url,
                timeout=httpx.Timeout(4.0, connect=1.0, pool=1.0),
                follow_redirects=False,
                transport=self._transport,
            ) as client,
            ThreadPoolExecutor(max_workers=8) as workers,
        ):
            summary = Summary.model_validate(self._get(client, "/api/voyage/summary"))
            manifest = self._get(client, "/api/voyage/legs")
            if manifest["voyageId"] != summary.voyageId or len(manifest["legs"]) != 16:
                raise ValueError("Unexpected NAVIGUIDE manifest")
            route = self._get(client, "/api/route.geojson")
            listing = sorted(manifest["legs"], key=lambda leg: leg["index"])
            if [leg["index"] for leg in listing] != list(range(16)):
                raise ValueError("Unexpected NAVIGUIDE leg indexes")

            def detail(entry: dict[str, Any]) -> dict[str, Any]:
                record = entry | self._get(client, f"/api/voyage/legs/{entry['index']}")
                for key in ("index", "from", "to", "departIso", "arriveIso", "legNm"):
                    if record[key] != entry[key]:
                        raise ValueError("NAVIGUIDE leg detail differs from the manifest")
                return record

            assembled = _assemble_route(summary, list(workers.map(detail, listing)), route)

            def observe(leg: RoutedLeg) -> RoutedLeg:
                lon, lat = leg.coordinates[len(leg.coordinates) // 2]
                result = self._get(client, "/api/eez/at", params={"lat": lat, "lon": lon})
                return RoutedLeg(leg.plan, leg.origin, leg.destination, leg.coordinates, result)

            # The partner builds its polygon index on the first point lookup.
            # Let that request finish before sending concurrent lookups.
            first, *remaining = assembled.legs
            return RouteRead(summary, [observe(first), *workers.map(observe, remaining)])

    def read(self) -> PartnerRead:
        """Read a coherent remote version; reuse the last valid version after failure."""
        if not self.base_url:
            return PartnerRead(self.snapshot, "NAVIGUIDE live API is unconfigured", "snapshot")
        with self._lock:
            if time.monotonic() >= self._expires_at:
                try:
                    self._route = self._remote_route()
                    self._failure = None
                except NaviguideUnavailable as exc:
                    self._failure = str(exc)
                except (KeyError, TypeError, ValueError, httpx.InvalidURL):
                    self._failure = "NAVIGUIDE returned an invalid voyage"
                ttl = FAILURE_TTL_SECONDS if self._failure else CACHE_TTL_SECONDS
                self._expires_at = time.monotonic() + ttl
            if self._route is not None:
                return PartnerRead(self._route, self._failure, "remote")
            return PartnerRead(self.snapshot, self._failure, "snapshot")

    @cached_property
    def snapshot(self) -> RouteRead:
        directory = self.snapshot_dir
        if not all(
            (directory / name).is_file() for name in ("plan_2027.json", "route_2027.geojson")
        ):
            directory = BUNDLED_SNAPSHOT
        plan = json.loads((directory / "plan_2027.json").read_text(encoding="utf-8"))
        route = json.loads((directory / "route_2027.geojson").read_text(encoding="utf-8"))
        return _assemble_route(Summary.model_validate(plan), plan["legs"], route)

    @cached_property
    def _eez_index(self) -> tuple[Any, list[dict[str, Any]]] | None:
        path = self.snapshot_dir / "eez_v12.geojson"
        if not path.is_file():
            return None
        collection = json.loads(path.read_text(encoding="utf-8"))
        geometries, properties = [], []
        for feature in collection["features"]:
            if feature["geometry"]:
                geometries.append(shape(feature["geometry"]))
                properties.append({key: feature["properties"].get(key) for key in EEZ_FIELDS})
        return STRtree(geometries), properties

    def eez_at_snapshot(self, point: Position) -> dict[str, Any] | None:
        if self._eez_index is None:
            return None
        tree, zones = self._eez_index
        matches = tree.query(Point(point), predicate="covered_by")
        return {
            "lon": point[0],
            "lat": point[1],
            "eez": zones[min(matches)] if len(matches) else None,
        }

    def eez_crossings(self, line: Any) -> list[dict[str, Any]] | None:
        if self._eez_index is None:
            return None
        tree, zones = self._eez_index
        return [zones[index] for index in sorted(tree.query(line, predicate="intersects"))]


@lru_cache(maxsize=1)
def get_naviguide_client() -> NaviguideClient:
    directory = os.getenv("NAVIGUIDE_SNAPSHOT_DIR")
    return NaviguideClient(
        os.getenv("NAVIGUIDE_API_BASE_URL"), Path(directory) if directory else None
    )
