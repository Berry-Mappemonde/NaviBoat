# P4 worldwide map and vector tiles

Validated on 4 December 2026 in the existing NaviBoat Codex Cloud environment with Python 3.12.14, Node 24.22.3, PostgreSQL 17.12, PostGIS 3.5.2, and Chromium 156.

| Revision | Verified value |
| --- | --- |
| Latest `origin/main` with P3 merged in PR #12 | `17ce8ecbf7c378cc4b428f9da8654f2d6c5b3d51` |
| Single baseline Alembic head | `e2b7f4a19c30` |
| Single P4 Alembic head | `a46d3b9120ef` |
| Read-only Blue Intelligence partner snapshot | `cec8356248812a6dd82e785dc8b7dd746d8c0d74` |

## Data and provenance

| Layer | Blue Intelligence reference total | Imported into NaviBoat |
| --- | ---: | ---: |
| Marinas | 31,780 | 31,780 |
| MPAs | 4,195 | 0 |
| EEZs | 285 | 285 |

The snapshot also supplied 1,280 ports of entry. Together with 21 NaviBoat demonstration ports, the worldwide database had 33,081 rows in `ports`, zero in `mpas`, 285 in `eezs`, zero in `port_mpa`, and 10,322 in `port_eez`. Two imports returned the same five table counts and the same checksum of ordered EEZ link IDs. Ingestion audit entries track each import. The EEZ loader uses Marine Regions IDs and repairs invalid polygonal geometry in memory while discarding collapsed non-polygon pieces. The partner checkout stayed unchanged. [Partner snapshot and source licences](https://github.com/Berry-Mappemonde/blue-intelligence-partner-api/blob/cec8356248812a6dd82e785dc8b7dd746d8c0d74/DATA_SOURCES.md)

The approved input digests cover the checked-out snapshot and bundled synthetic fixtures. The snapshot excludes ProtectedSeas pending commercial licensing. MPA ingestion, tiles, counts, and port context are verified using the synthetic fixture in the test database. Previously stored MPA rows and audit entries require approved provenance before appearing in the new public reads. The live worldwide MPA toggle returns an empty MVT layer. Existing demonstration ports appear on the map and are excluded from the ingested marina count. The legacy `ports_seeded` field still reports the total number of port rows.

OSM-derived marina positions are attributed to OpenStreetMap contributors under ODbL 1.0. EEZ shapes are attributed to Marine Regions under CC BY 4.0. Port context lists geometric intersections with the ingested polygons. A marina point on shore or in inland water may have no intersecting EEZ. [OpenStreetMap attribution](https://www.openstreetmap.org/copyright) · [Marine Regions](https://www.marineregions.org/)

## API and map behavior

- `GET /api/geo/ports` takes a WGS84 `bbox` and `zoom`. West greater than east queries both sides of the antimeridian. Zooms 0–7 return server-side grid clusters with point counts. Zooms 8–22 return individual ports. Supply the returned `next_cursor` as `after` to read the next page for the same viewport.
- `GET /api/geo/tiles/{layer}/{z}/{x}/{y}.mvt` accepts `mpas` and `eezs` through native tile zoom 18 and returns MVT, an ETag, and a five-minute cache lifetime. Matching conditional requests return HTTP 304. Leaflet overzooms tiles at map zoom 19.
- `GET /api/geo/ports/{port_id}/context` returns the linked MPA and EEZ records with public source and sovereignty metadata. Market offer and itinerary labels use bounded port-ID lookups. The publishing form searches by port name.
- Viewport reads wait 250 ms after Leaflet move or zoom and cancel superseded requests. EEZ tiles are enabled by default. Port markers and layers remain available when the offer list is empty.

## Validation

| Check | Result |
| --- | --- |
| `python -m alembic heads` | One head before and after P4. |
| `python -m alembic upgrade head` | Passed on empty task databases and on a populated P3 schema. The legacy port retained its ID and acquired a point with SRID 4326. |
| PostgreSQL index inspection | GiST indexes on all three geometry columns, GIN `gin_trgm_ops` and B-tree on port names, and a unique B-tree on port source IDs. |
| `ruff check .`, `ruff format --check .`, `mypy app` | Passed. |
| `python -m pytest` | 104 passed on PostGIS, including wrapped bbox, invalid coordinates, linked context, rejected inputs, non-empty fixture tiles, conditional requests, and response size and latency. |
| SQLite backend regression | 96 passed and eight PostGIS or imported-catalog checks skipped. |
| `npm run lint`, `npm run typecheck`, `npm run test -- --run`, `npm run build` | Passed. Vitest ran 26 tests, including debounce, cancellation, and stale-response coverage. |
| Playwright, 1440 × 900 and 390 × 844 | Both P4 scenarios passed against the production build and live PostGIS. Six P2 marketplace tests and both P3 publishing tests passed against the same build. |

The full-catalog latency check made 60 timed requests across five bounding boxes, including the whole world at zooms 2 and 7, an antimeridian crossing, a dense high-zoom page, and a local high-zoom view. It measured **45.59 ms p95** and a maximum response size of **59,115 bytes**, under the 150 ms and 200,000 byte targets. The timing includes FastAPI dispatch, database access, and response serialization on the Cloud machine. It excludes internet transit and browser rendering.

Chromium verified viewport requests, cluster drill-down, individual port selection, the port context card, and the map with zero matching offers. Both overlay toggles made real requests. The EEZ test verified that decoded vector features painted pixels on Leaflet's canvas. The Cloud egress policy returned HTTP 403 for OpenStreetMap raster tiles, so the browser suite blocked the raster requests and validated the local MVT and port layers.

## Reproduction

Use two new databases on the configured Cloud PostgreSQL service. Point `NAVIBOAT_DATABASE_URL` at the imported catalogue database for the first block. The build and browser checks used a local FastAPI instance and Vite preview with `NAVIBOAT_API_TARGET` set to its URL.

```sh
cd backend
python -m alembic heads
python -m alembic upgrade head
python -m app.seed.run_seed
python -m app.ingest.blue_intelligence \
  --partner-snapshot /workspace/blue-intelligence-partner-api \
  --source-version cec8356248812a6dd82e785dc8b7dd746d8c0d74
```

Set `NAVIBOAT_P4_CATALOG_URL` to that catalogue and point `NAVIBOAT_DATABASE_URL` at the separate migrated pytest database before running `python -m pytest -s`. The existing pytest fixtures truncate tables in their test database. The performance test only reads the imported database.

```sh
cd frontend
npm run lint
npm run typecheck
npm run test -- --run
npm run build
P2_BASE_URL=http://127.0.0.1:5176 P2_CHROMIUM_PATH=/usr/bin/chromium \
  P2_UNAVAILABLE_TILES=1 npm run test:e2e -- p2-marketplace.spec.ts p4-worldwide-map.spec.ts
```

The P3 publishing checks used a disposable captain, owner, and compliance reviewer. Their credentials were supplied through the existing `P3_*` environment variables.
