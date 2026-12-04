# NaviBoat

**NaviBoat** is the “Uber of circumnavigation”: a multi-leg voyage marketplace that connects skippers, crew, and—where applicable—cabin or hull renters, one leg at a time.

This is not a SamBoat clone. The boat-rental market is already consolidated (Click&Boat Group, SamBoat / Dream Yacht Group, Boatsetter × GetMyBoat merger). NaviBoat stands out through **legs as first-class segments**, skipper ↔ crew matching, a smart nautical map, formalities and weather per stop, and **escrow captured at the start of each leg**. From Phase 1, the product covers the full spectrum: bare hull, skippered charter, cabin, and long-cruise legs.

## Synergy with existing assets

NaviBoat builds on blocks already created by Clément Filisetti (NAVIGUIDE / Blue Intelligence / Berry-Mappemonde):

- **Blue Intelligence**: 31,780 marinas, 4,195 marine protected areas (MPAs), 285 EEZs, to anchor each leg to a real port and flag sensitive zones.
- **NAVIGUIDE Simulator**: ocean routing, weather, and port briefs, to give each leg a weather window and ETA.
- **BI Escales**: authorization then conditional capture at departure of a watch or arrival at a port of call.

Target stack for the MVP: FastAPI, PostgreSQL/PostGIS, React/Leaflet, Stripe Connect.

## Documents

- MVP product specification (sourced public analysis, 2 December 2026, Toronto time, UTC−5): [`docs/cahier-des-charges-mvp.md`](docs/cahier-des-charges-mvp.md)
- Phase 1 decisions recorded on 2 December 2026: [`docs/adr-001-arbitrages-mvp.md`](docs/adr-001-arbitrages-mvp.md)
- Interactive specification page: [Uber of circumnavigation — MVP product specification](https://cursor.com/canvas/store-44a3dc71-7ec9-4b11-9a75-a8cdae45cc03/6ba72ef5-bb7a-48a0-82ab-04f98226348f)

The product specification and ADR-001 clearly separate two legal regimes, both open from day one—never mixed in the same listing, price, or invoice:

- **Mode A** — co-navigation / ship’s cash box (strict cost-sharing, zero profit, skipper’s equal share, displayed and audited cap).
- **Mode B** — commercial (cabin charter or rental, professional skipper, NUC (Navire à Utilisation Commerciale — commercial-use vessel), passenger third-party liability insurance).

## Recorded decisions (ADR-001)

Decisions by Clément Filisetti, 2 December 2026 (Toronto time, UTC−5). Detail, technical impact, and guardrails are in [`docs/adr-001-arbitrages-mvp.md`](docs/adr-001-arbitrages-mvp.md).

1. **Phase 1 product — full hybrid.** The full spectrum, from a functional SamBoat-style copy (whole-boat / bare-hull rental, day trip or cruise) through cabin rental with a professional skipper, to long-cruise and circumnavigation legs. A single typed `Listing` / `Offer` entity (`bareboat`, `skippered_charter`, `cabin`, `voyage_leg`) shares the same map/search engine, calendar, escrow, and reviews.
2. **Legal framework — Mode A and Mode B open on day 1.** Capped, audited co-navigation on one side; commercial charter (Capitaine 200 / BACPN (Brevet d’aptitude à la conduite des petits navires — small-craft competency certificate), NUC vessel, passenger liability insurance, dematerialized contract) on the other, with explicit separation in schema, UI, and billing.
3. **Coverage — worldwide + Berry-Mappemonde showcase.** Global map at launch, wired to Blue Intelligence’s 31,780 marinas, 4,195 MPAs, and 285 EEZs. Highlight the official Berry-Mappemonde expedition route (**38,747 nautical miles**, departure **15 May 2027**, **crew of 6**) as the inaugural multi-leg voyage.
4. **Pricing — cost + €0.01.** Zero platform margin at launch: transparent pass-through of real payment/escrow fees, plus 1 cent NaviBoat fee per transaction, adjustable without refactoring. Acquisition goal: 10–20× cheaper than established marketplaces on the platform take.

Still to be clarified during Phase 1 (outside these four decisions): insurance broker partnership without carrying risk, and detailed legal vehicle (intermediary, licensed PSP, possible ORIAS registration).

## License

Copyright 2026 Association Berry-Mappemonde.

NaviBoat is released under the [Apache License, Version 2.0](LICENSE), the same license as the open agentic web runtime of [cognizant-ai-labs/agentic-web](https://github.com/cognizant-ai-labs/agentic-web).

Third-party components keep their own licenses:

- Backend dependencies are MIT, BSD-3-Clause or Unlicense, except `psycopg` (LGPL-3.0-only, used as an unmodified, dynamically imported library) and `hypothesis` (MPL-2.0, tests only).
- Frontend runtime dependencies: `react`, `react-dom` (MIT), `leaflet` (BSD-2-Clause), and `react-leaflet` with `@react-leaflet/core` (Hippocratic License 2.1, which adds ethical use conditions to the built bundle).
- Map tiles and data: © OpenStreetMap contributors (ODbL). Blue Intelligence reference data (marinas, marine protected areas, EEZs) keeps the licenses of its upstream sources, including the EEZ dataset license to be reviewed before commercial use.

## Method

Documents in this repository rely only on public sources (help centers, terms of use, press releases, institutional sites). They do not reproduce proprietary code, listing databases, or private APIs.

## MVP — local run

Requirements: **Python 3.11+**, **Node.js 20+**.

### Backend (FastAPI + SQLite dev)

```bash
cd backend
pip install -r requirements.txt
uvicorn app.main:app --reload --host 0.0.0.0 --port 8000
```

On startup, the SQLite database is created and seeded (Berry-Mappemonde showcase voyage, sample Mode A / Mode B offers, sample ports compatible with the Blue Intelligence schema). API: `http://127.0.0.1:8000/api/health`.

### PostgreSQL / PostGIS (local)

```bash
docker compose up -d db
cd backend
export NAVIBOAT_DATABASE_URL=postgresql+psycopg://naviboat:naviboat@localhost:5432/naviboat
python -m alembic upgrade head
uvicorn app.main:app --reload --host 0.0.0.0 --port 8000
```

Environment variables (`NAVIBOAT_` prefix): `DATABASE_URL`, `CORS_ORIGINS` (comma-separated list), `PSP_FEE_PERCENT`, `PSP_FEE_FIXED_EUR`. PostGIS CI also runs `.github/workflows/ci-postgis.yml` (Alembic round-trip + pytest on PostgreSQL).

### Frontend (React + Vite + Leaflet)

```bash
cd frontend
npm install
npm run dev
```

UI: `http://127.0.0.1:5173` (proxy `/api` → backend). No map API key: OpenStreetMap tiles.

### Tests and build

```bash
cd backend && python -m pytest -q
cd frontend && npm run typecheck && npm run build
```

GitHub Actions CI (`.github/workflows/ci.yml`) runs the same checks on every push and pull request.