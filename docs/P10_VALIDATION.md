# P10 validation — bilingual screens and confirmed writes

Validated on 7 December 2026 on branch `feat/marketplace-emergent`, which starts at `79a1d903eea3d7673a8522f696c0a041e7617bf2`. Phase 1 (REQ-1…52, JRN-1…22) and Phase 2 (REQ-53…76, JRN-23…36) were checked together. Backend behaviour is unchanged; only tests were added.

## Release gate

| Check | Observed result |
| --- | --- |
| Protected files | `git diff --stat 79a1d90 -- frontend/public frontend/http-policy.json frontend/src/apiOrigin.ts frontend/api-origin.mjs frontend/package.json frontend/package-lock.json backend/app` is empty. |
| `ruff check .`, `ruff format --check .`, `mypy app` | Passed (112 files formatted, 79 source files type-checked). |
| `python -m pytest tests --cov=app` | **142 passed, 15 skipped** (PostgreSQL-only tests skipped on SQLite), 83% coverage. |
| Frontend CI on Node 20.20.2, clean worktree of HEAD | `npm ci`, `npm run lint`, `npx tsc --noEmit`, `npm run test -- --run` (**50 tests in 8 files**, including `src/agent.test.mjs` with 6), `npm run build`: all passed. |
| Chromium/Playwright p2–p8 | **49 passed, 0 failed**: p2 17, p3 2, p4 2, p5 3, p6 9, p7 3, p8 13. Each spec ran on a fresh, seeded, disposable database. `p9-live` was not run. |
| Live API guard | 0 requests reached `https://naviboat-api.onrender.com` in any spec. In p8, the 12 requests made by the vendored agent artifacts to their hard-coded publisher URL were answered by the local API copy inside the test. |
| OAWC tooling (upstream `c670081c4b15610d68901e3ff648e5ae03ad7e6f`) | `build_network.mjs … --check`: all generated files up to date. `diff -qr $SKILL_DIR/runtime frontend/public/runtime`: identical. `check_partner.mjs http://127.0.0.1:4179/naviboat`: OK. Informational: the preview origin also reported OK. |

## Reproduction

- **Databases.** p3, p6, p7 and p8 used SQLite. p2, p4 and p5 used a local PostgreSQL 15 + PostGIS 3.3 cluster, because EEZ vector tiles return 503 on SQLite and NAVIGUIDE EEZ crossings need PostGIS. These databases were migrated with `alembic upgrade head`, seeded, and loaded with `python -m app.ingest.blue_intelligence --partner-snapshot <checkout>` from `Berry-Mappemonde/blue-intelligence-partner-api`. `NAVIGUIDE_SNAPSHOT_DIR` pointed at the same checkout.
- **Fixtures.** p7 used `tests/fixtures/p7_browser.py`. p3 used a captain, an owner and an `ops_compliance` reviewer, created in the disposable database with the application's password hashing.
- **Bundle.** Built with `VITE_NAVIBOAT_API_ORIGIN` set to the local preview origin, then served with `vite preview`.

## Test-only changes for environment limits

- **p2 — Leaflet voyage line.** The test now clicks a point on the rendered SVG stroke (`getPointAtLength` mapped through `getScreenCTM`) and retries while Leaflet finishes moving the view. It no longer clicks the centre of the bounding box. `MapView.tsx` is unchanged.
- **p2 — 90 s timeout.** The assertion is scoped to the offers error, because other reads can also time out when the fake clock jumps.
- **p8 — third-party caller.** The bridge is served from the origin the bundle was built for, so the bridge CSP `'self'` covers its API calls. `http-policy.json`, the runtime and the manifest are unchanged.

## Frontend write calls

"Confirmed" means a `ConfirmAction` dialog opens before the request. Go back and Escape send nothing, and Confirm sends exactly one request (the confirm button ignores a second click). Vitest covers the compliance decision and the Phase 1 booking/escrow dialogs. p3 and p7 check Go back → 0 and Confirm → 1 for publishing, compliance approval, check-in/out, reviews, contract signing, booking-request confirmation, the weather clause and the emergency alert.

| Method and path | Component | Irreversible | Confirmed |
| --- | --- | --- | --- |
| `POST /api/auth/login`, `POST /api/auth/register` | AccountWorkspace | No (session) | No |
| `POST /api/bookings` | CheckoutPanel | Yes | Yes (Phase 1) |
| `POST /api/bookings/escrow/{id}/{departure,arrival,release,cancel,dispute}` | CheckoutPanel, GuestBookingsPanel | Yes | Yes (Phase 1) |
| `POST /api/bookings/{id}/invoice` | CheckoutPanel | Yes | Yes (Phase 1) |
| `POST /api/bookings/{id}/confirm` | ParticipantBookings | Yes | Yes |
| `POST /api/bookings/{id}/check-events` (+ photo upload) | BookingTrustPanel | Yes | Yes |
| `POST /api/bookings/{id}/reviews` | BookingTrustPanel | Yes | Yes |
| `POST /api/bookings/{id}/contract/sign` | BookingTrustPanel | Yes | Yes |
| `POST /api/bookings/{id}/weather-clause` | BookingTrustPanel | Yes | Yes |
| `POST /api/voyages/{id}/emergency` | VoyageTracker | Yes (demo alert) | Yes |
| `POST /api/messages` | MessagingDrawer | No (message send) | No |
| `POST /api/offers`, `PATCH /api/offers/{id}` | PublishWizard | No (private draft) | No |
| `POST /api/offers/{id}/publish` | PublishWizard | Yes | Yes |
| `PATCH /api/offers/{id}` `{is_active:false}` (unpublish) | PublishWizard | No (can republish) | No |
| `POST /api/{vessels,skipper-credentials,insurance-policies}`, `PUT …/{id}` | FleetPanel | No (editable record) | No |
| `DELETE /api/{vessels,skipper-credentials,insurance-policies}/{id}` | FleetPanel | Yes | Yes |
| `PUT /api/skipper-credentials/{id}/publishers` | FleetPanel | No (grant can be removed) | No |
| `DELETE /api/skipper-credentials/{id}/publishers/{publisher}` | FleetPanel | Yes | Yes |
| `PUT /api/nautical-cvs/me` | FleetPanel | No | No |
| `DELETE /api/nautical-cvs/me` | FleetPanel | Yes | Yes |
| `POST /api/documents`, `POST /api/documents/{id}/upload-url` + upload | FleetPanel | No (pending, can be withdrawn) | No |
| `DELETE /api/documents/{id}` | FleetPanel | Yes | Yes |
| `POST /api/compliance/{id}/review` | ReviewQueue | Yes | Yes |
| Assistant `website_reserve_demo` | AgenticAssistant / vendored runtime | Yes (simulation) | Yes — unchanged runtime consent and booking review |

## Known limits

- `p9-live` targets production and was deliberately not run.
- The workspace preview uses SQLite, so its map shows the translated "EEZ tiles unavailable" notice. The PostGIS runs above cover the tiles.
- API-provided text (offer and port names, server error details, partner and LLM replies) is shown verbatim and is not translated.
