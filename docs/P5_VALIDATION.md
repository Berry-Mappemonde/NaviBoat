# P5 voyages, legs, and NAVIGUIDE

Validated in the NaviBoat Codex Cloud environment with Python 3.12.14, Node 24.22.3, PostgreSQL 17.12, PostGIS 3.5.2, and Chromium 156. The branch starts at `8f8d31d0ae070d4a84e608231d3403d1ce47025f`, the merge of P4 in PR #13. Alembic reported the single baseline head `a46d3b9120ef` before changes and the single P5 head `b5a270c14d60` after the migration.

## Expedition and source coverage

The Berry-Mappemonde expedition plans 17 stopovers over approximately 39,300 nautical miles. No vessel has been acquired yet. The expedition will depart after a vessel is acquired. No date has been set. Crew berths and cabins are priced on request.

L'expédition Berry-Mappemonde prévoit 17 escales sur environ 39 300 milles marins. Aucun bateau n'a encore été acquis. Le départ aura lieu après l'acquisition du bateau. Aucune date n'est fixée. Places d'équipier et cabines sur demande, sans tarif publié.

The NAVIGUIDE snapshot provides an **illustrative planning route** (tracé de planification illustratif). Its distances describe the map geometry. The planned stopovers and approximate expedition distance come from the association. The map retains the Halifax–Saint-Pierre round trip in source order. The migration stores each route as PostGIS `geography(LineString, 4326)`. The importer joins the source maritime line features and omits only identical adjacent endpoints at feature seams. It keeps both source antimeridian vertices. Leaflet splits the line for the world view and wraps longitudes for the selected view. A dashed straight line and map legend identify legacy legs whose stored route is null. [Official expedition](https://berrymappemonde.org) · [NAVIGUIDE snapshot and data sources](https://github.com/Berry-Mappemonde/naviguide-partner-api/blob/28526888299326473f06ce134005a11f66fe9a88/DATA_SOURCES.md)

The partner snapshot has no weather windows or port-entry formalities. The API returns null and the browser displays “Unavailable from NAVIGUIDE” for these fields. EEZ crossings use line intersections with the simplified Marine Regions v12 polygons from the partner checkout, or the ingested NaviBoat EEZ catalogue when the checkout data is absent. The partner point lookup is recorded separately at a source vertex. MPA crossings use the public NaviBoat polygon catalogue when present. The published snapshot excludes ProtectedSeas geometry, and the Cloud browser catalogue had zero public MPA polygons. The leg detail shows unavailable coverage in that case. PostgreSQL tests verify that public intersecting MPA records appear and private records stay excluded. [Marine Regions](https://www.marineregions.org/) · [Partner MPA coverage](https://github.com/Berry-Mappemonde/naviguide-partner-api/blob/28526888299326473f06ce134005a11f66fe9a88/DATA_SOURCES.md)

The catalogue links 32 expedition enquiries to this geometry. Crew berths and cabins use the same listing IDs across refreshes. These listings have no published tariff, confirmed availability or checkout.

## API and fallback

- `GET /api/voyages/showcase/berry-mappemonde` and `GET /api/voyages/{voyage_id}` distinguish the expedition's `planned_stopovers` and approximate `total_distance_nm` from the map's `routed_distance_nm`. The departure date and crew size are null.
- `GET /api/voyages/{voyage_id}/legs/{leg_index}` uses the zero-based geometry index and returns the route label, weather window, formalities, MPA/EEZ alerts and degraded status. The public expedition schedule and berth counts are null even when saved data predates this change.
- `POST /api/voyages/showcase/berry-mappemonde/sync` requires a NaviBoat administrator. It updates NaviBoat's database in one transaction. Startup also hydrates the showcase. Browser reads use persisted data.
- Set `NAVIGUIDE_API_BASE_URL` to enable live partner reads, with `https://api.naviguide.fr` as the planned host. All five partner endpoints are accessed with GET and redirects disabled. Retries on timeouts, transport failures, HTTP 429, and HTTP 5xx use exponential backoff with at most three attempts per call. The process caches a successful route for 15 minutes and a failed refresh for 30 seconds. A failed refresh keeps the last hydrated database route with a degraded flag and reason. An initial run uses the partner checkout snapshot when available and the bundled plan and route otherwise. Set `NAVIGUIDE_SNAPSHOT_DIR` to the partner checkout's data directory to override discovery. The remote host returned a proxy CONNECT 403 in Cloud. Live contract verification reached all five GET endpoints on the checked-out partner API over loopback after its EEZ index loaded.

## Checks

| Check | Result |
| --- | --- |
| `python -m alembic heads` and `python -m alembic upgrade head` | Passed on disposable Cloud databases. |
| `ruff check .`, `ruff format --check .`, `mypy app` | Passed. |
| `python -m pytest` | 108 passed on PostgreSQL/PostGIS. The four P5 checks also passed on SQLite. |
| `npm run lint`, `npm run typecheck`, `npm run test -- --run`, `npm run build` | Passed. Vitest ran 26 tests. |
| Playwright | 13 passed across P2–P5, including desktop and mobile P5, dashed fallback, and both publishing modes. |

Use separate disposable PostgreSQL databases for pytest and the browser. The existing pytest fixtures reset the test tables. The browser and P4 performance checks use a separately imported local Blue Intelligence catalogue. The browser tests use real Leaflet, local API routes, and a production Vite build. Start the local FastAPI server on that browser database and set `NAVIBOAT_API_TARGET` to its URL when starting Vite preview. Cloud egress blocks OpenStreetMap raster tiles, so Playwright aborts those requests with `P2_UNAVAILABLE_TILES=1` and exercises the local geometry and vector layers.

```sh
cd backend
python -m alembic heads
python -m alembic upgrade head
ruff check .
ruff format --check .
mypy app
python -m pytest
```

```sh
cd frontend
npm run lint
npm run typecheck
npm run test -- --run
npm run build
P2_BASE_URL=http://127.0.0.1:5176 P2_CHROMIUM_PATH=/usr/bin/chromium \
  P2_UNAVAILABLE_TILES=1 npm run test:e2e
```

For the full browser suite, the P3 publishing tests use disposable captain, owner, and compliance reviewer accounts supplied through the existing `P3_*` environment variables.
