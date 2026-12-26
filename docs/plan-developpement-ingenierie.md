# NaviBoat — Engineering development plan

> Verified baseline: `Berry-Mappemonde/NaviBoat`, branch `main`, commit `cdbf0a49` (green CI, 2 December 2026, Toronto time, UTC−5).
> Written 2 December 2026. Steering document: update at each milestone. Not pushed to GitHub.

The Berry-Mappemonde expedition plans 17 stopovers over approximately 39,300 nautical miles. No vessel has been acquired yet. The expedition will depart after a vessel is acquired. No date has been set. Crew berths and cabins are priced on request.

Blue Intelligence reference figures are **31,780 marinas**, **4,195 MPAs** and **285 EEZs**. Pricing follows **cost + €0.01**.

---

## 1. Summary

The merged MVP is a functional prototype aligned with ADR-001 (unified typed offer, Mode A / Mode B, cost + €0.01 calculation, simulated escrow, Berry-Mappemonde showcase), but everything runs on SQLite with `create_all`, no users, no real PSP, and 20 sample ports. The plan industrializes across six milestones (M1 → M6) and 10 two-week sprints, 7 December 2026 through 7 May 2027, with hypercare 10–14 May 2027.

| Indicator (commit `cdbf0a49`) | Value |
| --- | --- |
| REST endpoints | 14 (6 routers under `/api`) |
| SQLAlchemy tables | 8 |
| pytest tests | 14 (green) |
| Seed ports | 20 (of 31,780 Blue Intelligence marinas) |
| Seed offers (current catalogue) | 38 including 32 expedition listings on request and six labelled examples |

---

## 2. Baseline M0 — verified inventory

### 2.1 Tree

```
.github/workflows/ci.yml
README.md · docs/cahier-des-charges-mvp.md · docs/adr-001-arbitrages-mvp.md
backend/
  app/main.py · config.py · database.py
  app/api/router.py · api/routes/{bookings,health,offers,ports,pricing,voyages}.py
  app/models/{booking,enums,offer,port,tariff,voyage}.py
  app/schemas/common.py
  app/services/{escrow,pricing,validation}.py
  app/seed/run_seed.py
  requirements.txt · pytest.ini
  tests/{conftest,test_api,test_escrow,test_models,test_pricing,test_validation}.py
frontend/
  package.json · vite.config.ts · tsconfig.json · index.html
  src/{App.tsx,MapView.tsx,api.ts,main.tsx,styles.css,vite-env.d.ts}
```

### 2.2 Existing endpoints (prefix `/api`)

| Method | Path | File | Role |
| --- | --- | --- | --- |
| GET | `/health` | `routes/health.py` | Liveness probe |
| GET | `/offers` | `routes/offers.py` | Filtered list `offer_type`, `legal_mode`, `active_only` |
| GET | `/offers/{offer_id}` | `routes/offers.py` | Offer detail |
| GET | `/offers/{offer_id}/compliance` | `routes/offers.py` | `validate_offer_compliance` result |
| GET | `/ports` | `routes/ports.py` | Name search `q` + bbox `min_lat/max_lat/min_lon/max_lon`, `limit` ≤ 2000 |
| GET | `/ports/catalog/stats` | `routes/ports.py` | Reference counts 31,780 / 4,195 / 285 (constants) + seed ports/offers |
| GET | `/voyages` | `routes/voyages.py` | List (optional `showcase_only`) |
| GET | `/voyages/showcase/berry-mappemonde` | `routes/voyages.py` | Showcase (`voyage-berry-mappemonde`) |
| GET | `/voyages/{voyage_id}` | `routes/voyages.py` | Voyage detail + legs |
| GET | `/pricing/preview` | `routes/pricing.py` | Breakdown cost + PSP fees + €0.01 |
| POST | `/bookings` | `routes/bookings.py` | Booking + simulated escrow authorization |
| POST | `/bookings/escrow/{escrow_id}/departure` | `routes/bookings.py` | Capture at leg departure |
| POST | `/bookings/escrow/{escrow_id}/arrival` | `routes/bookings.py` | Capture at arrival |
| POST | `/bookings/escrow/{escrow_id}/release` | `routes/bookings.py` | Release after payout window |

### 2.3 Models

| Table | Model | Key points |
| --- | --- | --- |
| `offers` | `Offer` | `offer_type` × `legal_mode`, Mode A fields (`daily_cost_cap_per_person_eur`, `zero_profit_acknowledged`, `skipper_equal_share`) and Mode B (`nuc_flag`, `skipper_credential`, `passenger_liability_insurance_ref`, `deposit_amount_eur`), `base_amount_eur` as `Float` |
| `cost_share_ledgers` | `CostShareLedger` | Mode A, `items_json` text, declarative `cap_respected` boolean |
| `ports` | `Port` | `latitude`/`longitude` `Float`, “PostGIS-ready” comment |
| `tariff_config` | `TariffConfig` | `naviboat_fee_amount` 0.01, `psp_fee_percent` 0.029, `psp_fee_fixed` 0.25, `effective_from/to` |
| `voyages` | `Voyage` | `showcase_flag`, `total_distance_nm`, `departure_date`, `crew_size` |
| `voyage_legs` | `VoyageLeg` | `leg_index`, ports, `departure_at`, `arrival_eta`, `distance_nm`, `berths_total/left` |
| `bookings` | `Booking` | free-text `guest_name`, `BookingStatus` |
| `escrow_authorizations` | `EscrowAuthorization` | 1 per booking, `ALLOWED_TRANSITIONS` authorized → capture_pending → captured → released, refunded branch |

Enums (`models/enums.py`): `OfferType` (4), `LegalMode` (2, ADR alias `cost_share` / `commercial`), `BookingStatus` (4), `EscrowStatus` (5), `CaptureTrigger` (`leg_departure`, `leg_arrival`, `checkin`).

### 2.4 Services, seed, frontend, CI

- `services/pricing.py`: `Decimal` + `ROUND_HALF_UP`, `total = base + psp + naviboat_fee`, tariff read from `TariffConfig` (created on the fly if missing).
- `services/escrow.py`: in-memory transaction state machine, no PSP.
- `services/validation.py`: Mode A / Mode B rules applied only at `POST /bookings`.
- `seed/run_seed.py` links the expedition listings to the illustrative planning route. Examples include `voyage-med-hop`, `voyage-atlantic-hop` and four Mode B listings.
- Frontend React 18 + Vite 5 + TypeScript 5.6 + `react-leaflet` 4: `explore` / `berry` views, filters, price breakdown, straight polylines between ports, OSM tiles without key.
- CI `.github/workflows/ci.yml`: `backend` job (Python 3.11, pytest) and `frontend` job (Node 20, typecheck + build); push on `main` and `"paypal-*"`.

### 2.5 Gaps to industrialize

| # | Gap | Evidence | Severity |
| --- | --- | --- | --- |
| G1 | SQLite + `Base.metadata.create_all`, no migrations | `database.py` `init_db()` | Prod blocker |
| G2 | Amounts as `Float` in DB | `Offer.base_amount_eur`, `EscrowAuthorization.authorized_amount_eur` | Finance blocker |
| G3 | No users, auth, or RBAC | free-text `Booking.guest_name` | Blocker |
| G4 | 100% simulated escrow, no idempotency, no void/refund exposed | `services/escrow.py`, `routes/bookings.py` | Blocker |
| G5 | Mode A/B compliance only at checkout | `assert_offer_valid` in `create_booking` | High |
| G6 | commercial `voyage_leg` accepted with NUC OR insurance (ADR requires all proofs) | `validation.py` | High |
| G7 | `berths_left` never decremented, no concurrency lock | `create_booking_with_escrow` | High |
| G8 | Keep the expedition estimate separate from the sum of map distances | `berry_voyage.py`, `naviguide_client.py` | Medium |
| G9 | Floating bbox without spatial index or antimeridian; front loads `limit=500` ports at once | `routes/ports.py`, `api.ts` | Medium |
| G10 | `offer-skippered-cannes` titled “Cannes” but `origin_port_id = port-split` | `_seed_sample_offers` | Low |
| G11 | Hard-coded CORS, naive `datetime.utcnow`, fee labels in English | `main.py`, models, `pricing.py` | Low |
| G12 | No lint, Python typing, coverage, front tests or E2E; `"paypal-*"` filter | `ci.yml` | Medium |

---

## 3. Target architecture

```
[Browser React/TS + Leaflet] --HTTPS--> [API FastAPI (uvicorn/gunicorn)]
[API] --SQLAlchemy 2 / Alembic--> [PostgreSQL 16 + PostGIS 3.4]
[API] --enqueue / cache--> [Redis] --> [Arq workers: scheduled captures, reconciliation, ingest]
[PSP Stripe Connect | PayPal] --signed webhooks--> [API /webhooks] --outbox--> [Workers]
[Workers] --PSP API (Idempotency-Key)--> [PSP]
[Blue Intelligence pipeline (Blue-Intelligence-Map)] --GeoJSON / ETL--> [PostGIS: ports, mpas, eez]
[NAVIGUIDE Simulator] --routes, ETA, weather--> [API services/naviguide_client.py]
[Object storage S3 (receipts, KYC, contracts)] <-- [API]
[OpenTelemetry + Sentry + JSON logs] <-- API, Workers, Front
```

### Proposed ADRs

| ADR | Decision | Rationale | Rejected alternative |
| --- | --- | --- | --- |
| ADR-002 | PostgreSQL 16 + PostGIS 3.4, `geography(Point/MultiPolygon, 4326)` + GiST index | Indexed bbox/radius queries, `ST_Intersects` MPA/EEZ, already targeted by ADR-001 | MongoDB geospatial (weaker relational constraints) |
| ADR-003 | Alembic, expand/contract migrations, no `create_all` outside tests | Zero downtime, replayable | current `create_all` |
| ADR-004 | Amounts in minor units `BIGINT` (cents) + `currency CHAR(3)` | No float errors, exact ledger | current `Float` |
| ADR-005 | Internal double-entry ledger as source of truth; PSP = source of truth for funds | Reconciliation, audit, disputes | status on escrow table only |
| ADR-006 | Stripe Connect (Express accounts, `capture_method=manual`, separate charges + transfers) as primary PSP; PayPal adapter (`BI-Escales-PayPal` know-how) behind same `PaymentProvider` interface | Delegated KYC/KYB, multi-country payouts, card hold | Hard-coded single PSP |
| ADR-007 | Redis + Arq (async-native) for scheduled tasks and outbox | Fits FastAPI async, lightweight | Celery (heavier) |
| ADR-008 | External OIDC auth (JWT RS256) + app RBAC in DB | No home-grown passwords | Home-grown sessions |
| ADR-009 | Map: keep Leaflet (ADR-001); points as viewport-clustered GeoJSON, MPA/EEZ polygons as vector tiles `ST_AsMVT` | 31,780 points + heavy polygons stay fluid | Send full dataset to client |
| ADR-010 | Containerized deploy, staging + prod (Render target, TBC) | Blueprints, managed Postgres, preview envs | Manual VPS |

---

## 4. Data model & Mode A / Mode B isolation

### 4.1 Target tables

| Domain | Tables | Key constraints |
| --- | --- | --- |
| Identity | `users`, `user_roles`, `profiles` (encrypted PII) | `UNIQUE(oidc_sub)`, enumerated roles |
| Fleet & credentials | `vessels`, `skipper_credentials`, `insurance_policies`, `documents` | `credential_type IN (capitaine_200, bacpn, titre_etranger)`, `verified_at`, `expires_at` |
| Catalog | `offers` (extended), `availability` | `EXCLUDE USING gist (vessel_id WITH =, period WITH &&)` for bareboat |
| Voyages | `voyages`, `voyage_legs` (+ `route geography(LineString)`) | `UNIQUE(voyage_id, leg_index)`, `CHECK (berths_left BETWEEN 0 AND berths_total)` |
| BI reference | `ports`, `mpas`, `eez`, `port_mpa`, `port_eez` | GiST on `geom`, `source_version`, unique `source_id` |
| Bookings | `bookings`, `booking_seats` | `SELECT … FOR UPDATE` lock on leg |
| Mode A | `cost_share_ledgers`, `cost_share_items`, `receipts` | justified items, cap recalculated in DB |
| Mode B | `invoices`, `invoice_lines`, `tax_rates` | invoice forbidden if `legal_mode = co_navigation` |
| Finance | `payment_intents`, `escrow_holds`, `ledger_accounts`, `journal_entries`, `journal_lines`, `payouts`, `disputes`, `psp_events`, `idempotency_keys`, `outbox` | balanced debits = credits per entry, `UNIQUE(psp_event_id)` |
| Configuration | `tariff_config` (versioned) | `EXCLUDE` on overlapping periods |
| Audit | `audit_log` | append-only, hash chain |

### 4.2 Mode A / Mode B rules

| Rule | Mode A `co_navigation` | Mode B `commercial_charter` |
| --- | --- | --- |
| Offer types | `voyage_leg` only | `bareboat`, `skippered_charter`, `cabin`, `voyage_leg` |
| Price | participation cap / day / person, settled on ledger | rental or charter price |
| Profit | forbidden, skipper share included | allowed |
| Documents | expense receipts | NUC, Capitaine 200 / BACPN or recognized title, passenger liability insurance |
| Deposit | forbidden | allowed (hold near check-in) |
| Financial document | ship’s cash box statement, no transport invoice | contract + VAT invoice |
| NaviBoat fee | €0.01 | €0.01 |
| DAC7 | qualify with counsel | declarable |

### 4.3 SQL constraints (Alembic migration)

```sql
ALTER TABLE offers ADD CONSTRAINT ck_offer_type_mode
  CHECK (offer_type = 'voyage_leg' OR legal_mode = 'commercial_charter');
ALTER TABLE offers ADD CONSTRAINT ck_mode_a
  CHECK (legal_mode <> 'co_navigation' OR (
    daily_cost_cap_per_person_minor > 0
    AND zero_profit_acknowledged AND skipper_equal_share
    AND deposit_amount_minor IS NULL));
ALTER TABLE offers ADD CONSTRAINT ck_mode_b
  CHECK (legal_mode <> 'commercial_charter' OR (
    vessel_nuc_verified AND insurance_policy_id IS NOT NULL));
ALTER TABLE offers ADD CONSTRAINT ck_voyage_leg
  CHECK (offer_type <> 'voyage_leg' OR (
    origin_port_id IS NOT NULL AND dest_port_id IS NOT NULL AND voyage_id IS NOT NULL));
-- invoices: BEFORE INSERT trigger rejecting any invoice linked to Mode A offer
-- legal_mode immutable after publish: BEFORE UPDATE trigger
```

---

## 5. “Cost + €0.01” financial engine & escrow

`total = offer_amount_or_share + real_psp_fees + €0.01`

- Calculation stays in `backend/app/services/pricing.py`, moved to integer (cents), tariff from `TariffConfig`.
- PSP fees shown at checkout are estimates from the schedule; real fees come from PSP transaction balance and are regularized in the ledger.

### 5.1 Target escrow state machine

`requires_payment_method` → `authorized` → (`reauth_required` → `authorized`) → `capture_scheduled` → `captured` → `payout_pending` → `paid_out`
Branches: `authorized`/`capture_scheduled` → `voided` (cancel before capture); `captured` → `refunded_partial` / `refunded`; `captured`/`paid_out` → `disputed` → `dispute_won` / `dispute_lost`; any PSP state → `failed`.

Triggers: `leg.departed` (check-in signed by captain), `leg.arrived` (port arrival), `booking.cancelled`, weather clause, authorization expiry.

### 5.2 Ledger entries (cents)

| Event | Debit | Credit |
| --- | --- | --- |
| Authorization | — (off-balance, `escrow_holds`) | — |
| Capture | `psp_clearing` | `escrow_liability` (base) + `naviboat_fee_revenue` (€0.01) + `psp_fee_recovery` |
| Real PSP fees | `psp_fee_expense` | `psp_clearing` |
| D+1 payout | `escrow_liability` | `host_payable` → `psp_clearing` on payout |
| Refund | `escrow_liability` | `psp_clearing` |
| Mode A regularization (under cap) | `escrow_liability` | `guest_refund` |

Invariants: sum of debits = sum of credits per `journal_entry` (deferred trigger); no negative `escrow_liability` balance per booking.

### 5.3 Reliability

- Idempotency keys: `Idempotency-Key` header on all financial POSTs, table `idempotency_keys(key, request_hash, response, expires_at)`; same key sent to PSP.
- Signed webhooks: verify `Stripe-Signature` (or PayPal `verify-webhook-signature`), store raw in `psp_events` with `UNIQUE(event_id)`, async processing, replayable.
- Transactional outbox for any PSP action triggered by state change.
- Card authorization generally limited to 7 days: save payment method (SetupIntent) at booking, off-session authorization at D−7 before leg, capture at departure or arrival, SCA handling.
- Auto cancel/void: Arq job on cancelled legs, expired authorizations, weather conditions.
- Daily reconciliation: ledger ↔ balance transactions ↔ payouts, variance report, alert if variance > 0 cent.
- KYC/KYB: Stripe Connect Express (captains, lessors), payouts blocked while `charges_enabled`/`payouts_enabled` false; Mode B documents reviewed by `ops_compliance`.

---

## 6. Berry-Mappemonde asset integration

### 6.1 Blue Intelligence → PostGIS

1. Export contract: versioned GeoJSON from `Blue-Intelligence-Map` (`backend/app/services/marina_world.py`, `zee_crossings.py`, `geojson_import.py`, `weekly-data-build.yml`).
2. ETL `backend/app/ingest/blue_intelligence/`: load to staging, validation (`ST_IsValid` geometries, SRID 4326, duplicates), idempotent upsert by `source_id`, `source_version`.
3. Blocking count checks: **31,780 marinas**, **4,195 MPAs**, **285 EEZs**; `/api/ports/catalog/stats` reads real DB counts instead of constants.
4. Indexes: GiST on `geom`, `pg_trgm` on `name`, simplified geometries per zoom for MPA/EEZ.
5. Precomputed `port_mpa` / `port_eez` joins (`ST_Intersects`, `ST_DWithin`) to flag “sensitive zone” on each leg.
6. License: verify `backend/data/LICENSE_EEZ_v12.txt` (Blue-Intelligence-Map) for commercial use.

API viewport: `GET /api/geo/ports?bbox=minLon,minLat,maxLon,maxLat&zoom=z` (`ST_MakeEnvelope`, antimeridian bbox split, server clustering at low zoom), `GET /api/geo/tiles/{layer}/{z}/{x}/{y}.mvt` for `mpas` and `eez`. Targets: p95 < 150 ms (bbox), payload < 200 KB, Redis cache + ETag.

Frontend: `frontend/src/map/` (`useViewportPorts` hook with debounced `moveend`, cluster layer, toggleable MPA/EEZ layers), remove global `fetchPorts()` load.

### 6.2 NAVIGUIDE Simulator

- Read the NAVIGUIDE geometry, distances and available weather windows through `backend/app/services/naviguide_client.py`.
- The map draws the illustrative planning route from `voyage_legs.route geography(LineString)` and labels straight-line estimates.
- For `voyage-berry-mappemonde`, test the approved expedition facts separately from the map geometry. The public API leaves dates, crew size and berth counts null.
- Degraded mode if NAVIGUIDE unavailable: last known route + banner.

---

## 7. Roadmap M0 → M6

Two-week sprints (Toronto time, UTC−5). Break 21 December 2026 – 1 January 2027.

| Sprint | Dates |
| --- | --- |
| S1 | 7 → 18 Dec 2026 |
| S2 | 4 → 15 Jan 2027 |
| S3 | 18 → 29 Jan 2027 |
| S4 | 1 → 12 Feb 2027 |
| S5 | 15 → 26 Feb 2027 |
| S6 | 1 → 12 Mar 2027 |
| S7 | 15 → 26 Mar 2027 |
| S8 | 29 Mar → 9 Apr 2027 |
| S9 | 12 → 23 Apr 2027 |
| S10 | 26 Apr → 7 May 2027 |
| Hypercare | 10 → 14 May 2027 |

### M0 — Baseline (delivered 2 December 2026)
Commit `cdbf0a49`, 14 endpoints, 8 tables, 14 green tests, backend + frontend CI.

### M1 — Industrial foundations (S1)
- Goals: PostgreSQL/PostGIS + Alembic, hardened CI, ADR-001-aligned compliance.
- Deliverables: `backend/alembic/`, `backend/app/database.py`, `backend/app/config.py`, `docker-compose.yml`, `.github/workflows/ci.yml`, `.github/workflows/ci-postgis.yml`, `backend/app/services/validation.py`, `backend/app/seed/run_seed.py`.
- Dependencies: none.
- Estimate: 4 agent-days.
- DoD: `alembic upgrade head` on empty DB = full schema; green tests on SQLite and PostGIS; ruff + mypy + eslint in CI; `"paypal-*"` removed; G6, G8 (timeline), G10, G11 fixed.

### M2 — Identity, roles & compliance (S2–S3)
- Goals: accounts, RBAC, fleet, credentials, insurance, Mode A/B DB constraints, offer publish.
- Deliverables: `backend/app/auth/`, `backend/app/api/deps.py`, `backend/app/models/{user,vessel,credential,insurance,document,audit}.py`, `backend/app/api/routes/{me,vessels,compliance}.py`, `POST /api/offers`.
- Dependencies: M1.
- Estimate: 9 agent-days.
- DoD: no write route without JWT; non-compliant Mode A offer rejected by PostgreSQL (integration test); `legal_mode` immutable after publish; append-only audit log tested.

### M3 — Blue Intelligence geospatial reference & map (S3–S5, parallel with M2)
- Goals: **31,780 marinas**, **4,195 MPAs**, **285 EEZs** in PostGIS, viewport search.
- Deliverables: `backend/app/ingest/blue_intelligence/`, `backend/app/models/geo.py`, `backend/app/api/routes/geo.py`, `frontend/src/map/`, `frontend/src/MapView.tsx`.
- Dependencies: M1 (PostGIS).
- Estimate: 8 agent-days.
- DoD: exact counts enforced by pipeline; p95 bbox < 150 ms on 31,780 points; map never empty in zone without offers; `catalog/stats` reads DB.

### M4 — Financial engine & PSP escrow (S5–S8)
- Goals: double-entry ledger, Stripe Connect sandbox, webhooks, state machine v2, reconciliation, Mode B invoicing, Mode A regularization.
- Deliverables: `backend/app/services/{ledger,escrow,reconciliation}.py`, `backend/app/services/psp/{base,stripe_adapter,paypal_adapter}.py`, `backend/app/api/routes/webhooks.py`, `backend/app/workers/`, `backend/app/models/{ledger,payment,invoice}.py`.
- Dependencies: M2 (connected accounts, KYC).
- Estimate: 14 agent-days.
- DoD: Hypothesis property tests green; no double debit under webhook replay; 7-day sandbox reconciliation at 0 variance; auto void tested; invoices Mode B only.

### M5 — NAVIGUIDE, Berry-Mappemonde showcase & booking flow (S7–S9)
- Show the illustrative planning route and test Mode A and Mode B checkout on example offers.
- Deliverables: `backend/app/services/naviguide_client.py`, migration `voyage_legs.route`, `frontend/src/pages/{Checkout,Booking,Ledger}.tsx`, `frontend/e2e/` (Playwright).
- Dependencies: M3, M4.
- Estimate: 9 agent-days.
- Verify 32 expedition listings on request with no confirmed availability and passing Mode A and Mode B checkout tests on examples.

### M6 — Pre-production, security & launch (S9–S10 + hypercare)
- Goals: staging + prod, observability, security, load, runbooks.
- Deliverables: `render.yaml` (or equivalent), `backend/app/observability.py`, `.github/workflows/deploy.yml`, `docs/runbooks/`.
- Dependencies: M4, M5.
- Estimate: 7 agent-days.
- Verify the 30 April 2027 feature freeze, ZAP baseline with no high alerts, load testing and backup restoration before launch.

---

## 8. Next PR backlog (Cursor cloud agents)

Constraints: max 3 concurrent cloud agents, one PR = one topic, green CI before merge, files “owned” by a single PR per wave. Numbers are indicative (GitHub assigns on open).

| PR | Wave | Title | Scope | Depends on | Est. |
| --- | --- | --- | --- | --- | --- |
| #2 | 1 | `chore(ci)` CI hygiene | `ci.yml`: remove `"paypal-*"`, ruff, mypy, eslint, `pytest-cov`, `concurrency`; `backend/pyproject.toml`, `requirements-dev.txt`, `frontend/eslint.config.js` | — | 0.5 d |
| #3 | 1 | `feat(db)` PostgreSQL/PostGIS + Alembic + cent amounts | `backend/alembic/`, `database.py`, `config.py` (CORS, env), models as `BIGINT` minor units, `docker-compose.yml`, `.github/workflows/ci-postgis.yml` | — | 1.5 d |
| #4 | 1 | `fix(domain)` ADR-001 compliance + coherent seed + property tests | `services/validation.py` (G6), `services/pricing.py` (integers), `schemas/common.py`, `seed/run_seed.py` (G8 timeline, G10), Hypothesis tests | — | 1.5 d |
| #5 | 2 | `feat(auth)` OIDC + users + RBAC | `app/auth/`, `api/deps.py`, `models/user.py`, migration | #3 | 2 d |
| #6 | 2 | `feat(compliance)` fleet, credentials, insurance, S3 documents | `models/{vessel,credential,insurance,document}.py`, `routes/compliance.py` | #5 | 2.5 d |
| #7 | 2 | `feat(offers)` Mode A/B CHECK constraints + `POST /api/offers` + audit log | migration, `routes/offers.py`, `models/audit.py` | #3, #4 | 2 d |
| #8 | 3 | `feat(geo)` Blue Intelligence ingest → PostGIS | `app/ingest/blue_intelligence/`, `models/geo.py` | #3 | 2.5 d |
| #9 | 3 | `feat(geo)` viewport API + clustering + MVT | `routes/geo.py`, `routes/ports.py` | #8 | 2 d |
| #10 | 3 | `feat(map)` viewport map + MPA/EEZ layers | `frontend/src/map/`, `MapView.tsx`, `api.ts` | #9 | 2 d |
| #11 | 4 | `feat(finance)` double-entry ledger + idempotency | `services/ledger.py`, `models/ledger.py`, middleware | #3 | 2.5 d |
| #12 | 4 | `feat(workers)` Redis + Arq + outbox | `app/workers/`, `docker-compose.yml` | #3 | 1.5 d |
| #13 | 4 | `feat(psp)` Stripe Connect adapter (manual capture, D−7) | `services/psp/` | #5, #11 | 3 d |
| #14 | 5 | `feat(psp)` signed webhooks + `psp_events` | `routes/webhooks.py` | #12, #13 | 1.5 d |
| #15 | 5 | `feat(escrow)` state machine v2 + auto void + reconciliation | `services/escrow.py`, `services/reconciliation.py` | #11–#14 | 3 d |
| #16 | 5 | `feat(billing)` Mode B invoices + VAT + justified Mode A ledger | `models/invoice.py`, `services/cost_share.py` | #7, #11 | 2.5 d |
| #17 | 6 | `feat(naviguide)` client and LineString geometry for the illustrative planning route | `services/naviguide_client.py`, seed | #8 | 2.5 d |
| #18 | 6 | `feat(checkout)` booking flow + Playwright | `frontend/src/pages/`, `frontend/e2e/` | #10, #15 | 3 d |
| #19 | 6 | `feat(obs)` OpenTelemetry + Sentry + JSON logs | `app/observability.py`, front | #2 | 1.5 d |
| #20 | 7 | `chore(deploy)` staging + prod + zero-downtime migrations | `render.yaml`, `deploy.yml` | #3, #19 | 2 d |
| #21 | 7 | `chore(security)` ZAP, gitleaks, rate limiting, headers | CI, middleware | #20 | 1.5 d |

Wave 1 merge order: #2 → #4 → #3 (rebase #3 on `main` if model conflict).

---

## 9. Quality, security, testing & CI/CD

### 9.1 Test pyramid

| Level | Tools | Target |
| --- | --- | --- |
| Unit | pytest | ≥ 90% coverage on `services/` |
| Property | Hypothesis (`RuleBasedStateMachine`) | price: `total = base + psp + €0.01`, rounding; balanced ledger; no illegal transitions |
| Integration | pytest + testcontainers PostGIS | Mode A/B CHECK constraints, bbox queries, up/down migrations |
| Contract | Schemathesis on FastAPI OpenAPI; generated front types (`openapi-typescript`) | 0 drift between `api.ts` and API |
| E2E | Playwright | Mode A, Mode B, Berry-Mappemonde showcase flows |
| Load | k6 | bbox p95 < 150 ms, checkout p95 < 400 ms |

### 9.2 Application security

- RBAC: `guest`, `crew`, `captain`, `owner`, `ops_compliance`, `finance`, `admin`; FastAPI dependency and per-resource checks.
- Immutable audit log: append-only `audit_log` (`REVOKE UPDATE, DELETE`), SHA-256 chain, periodic export.
- PII: app-level encryption (KMS envelope) for documents and contact data, S3 encrypted objects with signed URLs, GDPR retention.
- Secrets: hosting provider env vars, gitleaks in CI, PSP key rotation.
- Mode A anti-fraud: cap recalculated from receipts, block if skipper share missing, suspicious recurrence detection (same captain, frequency, cap amounts), manual review.
- Webhooks: mandatory signature, timestamp tolerance, idempotent replay.

### 9.3 CI/CD pipeline

1. PR: lint (ruff, eslint), types (mypy, `tsc`), unit tests, PostGIS tests, OpenAPI contract, front build.
2. `main`: same jobs + Playwright E2E + Docker image.
3. Staging: auto deploy, pre-deploy `alembic upgrade head`, smoke tests.
4. Prod: manual promotion, expand/contract migrations (`lock_timeout`, `CREATE INDEX CONCURRENTLY`), app rollback.
5. Observability: OpenTelemetry (FastAPI, SQLAlchemy, Arq traces), Sentry front + back, JSON logs with `request_id`, alerts on webhook failures and reconciliation gaps.

Immediate CI diff (PR #2):

```yaml
on:
  push:
    branches: [main]
  pull_request:
    branches: [main]
concurrency:
  group: ci-${{ github.ref }}
  cancel-in-progress: true
```

---

## 10. Risk register

| # | Risk | Prob. | Impact | Mitigation |
| --- | --- | --- | --- | --- |
| R1 | Mode A reclassified as paid transport | Medium | Critical | DB constraints, justified ledger, anti-fraud, legal review before opening |
| R2 | Card authorization expires before distant leg | High | High | SetupIntent + D−7 off-session auth, SCA handling |
| R3 | Fund custody status (payment intermediation) | Medium | Critical | Funds only at licensed PSP, legal validation of Connect setup |
| R4 | EEZ data license for commercial use | Medium | High | Review `LICENSE_EEZ_v12.txt`, attribution, alternative if restricted |
| R5 | Map performance (31,780 points + polygons) | Medium | Medium | GiST, clustering, MVT, cache, p95 budgets |
| R6 | Planning data presented as confirmed expedition facts | Medium | Medium | Separate map geometry and expedition facts in the API and tests |
| R7 | Forged or expired Mode B credentials | Medium | High | Manual review, monitored expiry, checkout block |
| R8 | VAT, DAC7, invoicing | Medium | High | Tax counsel, DAC7 export, Mode B invoices only |
| R9 | Merge conflicts with 3 parallel agents | High | Medium | Waves, file ownership, atomic PRs |
| R10 | Release delay | Medium | High | Freeze 30 April 2027, priority showcase + Mode A |
| R11 | PII leak (documents, certificates) | Low | Critical | Encryption, signed URLs, RBAC access, audit |
| R12 | NAVIGUIDE dependency | Medium | Medium | Cache, degraded mode, versioned API contract |

---

## 11. Inspected sources

- https://github.com/Berry-Mappemonde/NaviBoat/tree/cdbf0a49de737fd0650b141a0cdd7c44be074d09
- `README.md`, `docs/adr-001-arbitrages-mvp.md`, `docs/cahier-des-charges-mvp.md`, `.github/workflows/ci.yml`
- `backend/app/**`, `backend/tests/**`, `backend/requirements.txt`, `frontend/package.json`, `frontend/src/**`
- Data source repos: `Berry-Mappemonde/Blue-Intelligence-Map`, `Berry-Mappemonde/NAVIGUIDE`, `Berry-Mappemonde/BI-Escales-PayPal`