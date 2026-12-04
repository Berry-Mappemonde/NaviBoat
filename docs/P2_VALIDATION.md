# P2 marketplace validation

Validated in the existing NaviBoat Codex Cloud environment on 4 December 2026 (Toronto time).

| Revision | SHA |
| --- | --- |
| Audited and observed `origin/main` | `06f0cdc4d3e3a3d8d548596f97c9cefffd340ade` |
| Previous Cloud integration ancestor | `a80a2ac03ef87eebd99a11fa28f7c3ab3ca568f5` |
| Validated implementation head | `61a75522abfd93676a76ec9305b16c42d35ef288` |

Branch `codex/p2-marketplace-existing` starts at the audited main. The previous integration head differed only in `LICENSE` and `README.md`. The report commit follows the validated implementation and contains only this report. The local PostgreSQL service ran PostgreSQL 17.12 and PostGIS 3.5.2 with Python 3.12.14, Node 24.22.3 and Chromium 156. The test database and the baseline and candidate browser databases were newly created on that service. The truncating pytest fixture used only the disposable test database.

## Changed files

| Files | Rationale |
| --- | --- |
| `backend/app/schemas/common.py`, `backend/app/api/routes/voyages.py` | Add read-only offer cents, Mode A declarations and nullable leg schedules. Keep legacy EUR fields, voyage ordering and links. |
| `backend/app/api/routes/pricing.py`, `backend/app/services/pricing.py` | Accept one positive pricing input in cents or legacy EUR. Expose the four computed cents fields using the existing tariff and rounding. |
| `backend/app/seed/run_seed.py` | Translate demonstration copy and identify the seeded itinerary as a demonstration. Keep existing IDs, amounts, dates, coordinates, capacity and seed behavior. |
| `frontend/src/App.tsx`, `frontend/src/api.ts` | Keep the shell and typed `/api` clients. Read detail by ID independently, synchronize History state and ignore or abort stale reads. Display errors and retries per resource. |
| `frontend/src/MapView.tsx`, `frontend/src/components/OfferClusters.tsx` | Retain Leaflet, port markers and voyage segments. Bind each path to its leg ID and cluster offer markers, including coincident markers. |
| `frontend/src/components/OfferFilters.tsx`, `frontend/src/search.ts` | Add type, mode, area, schedule, berth and skipper-service filters. Validate URL state, join by IDs and use inclusive calendar overlap. |
| `frontend/src/components/OfferCard.tsx`, `OfferDetails.tsx`, `LegalModeBadge.tsx`, `PriceBreakdown.tsx`, `frontend/src/format.ts` | Render the four variants through one offer detail, distinguish legal modes and declarations, and display only a consistent cents quote from the API. |
| `frontend/src/components/BerryShowcase.tsx` | Preserve the expedition facts and show demonstration legs with port names, schedules and API berth counts. |
| `frontend/src/styles.css`, `frontend/index.html` | Preserve the maritime palette, `minmax(280px, 380px)` desktop sidebar and 900px breakpoint. Add English labels, focus indicators, compact filters and scrolling that keeps the map reachable. |
| `frontend/package.json`, `frontend/package-lock.json`, `.github/workflows/ci.yml`, `.gitignore` | Pin and lock the test and clustering dependencies, run Vitest in the existing frontend CI job, and ignore the two Playwright output directories. |
| `backend/tests/test_p2_read_contracts.py` | Exercise both pricing inputs, rounding, invalid requests, the five offer combinations and nullable schedules through HTTP. |
| `frontend/vitest.config.ts`, `frontend/src/test/setup.ts`, `fixtures.ts`, `frontend/src/api.test.ts`, `App.test.tsx`, `search.test.ts`, `frontend/src/components/PriceBreakdown.test.tsx` | Test request units, cancellation and stale results, filters, leg geometry and invalid quote handling deterministically. |
| `frontend/playwright.config.ts`, `frontend/tests/p2-marketplace.spec.ts` | Exercise the real API and Leaflet in Chromium and capture delivery screenshots. |
| `docs/P2_VALIDATION.md` | Record validation, visual evidence and data limits. |

## Commands and results

The original backend suite passed 50 tests on PostgreSQL/PostGIS. Baseline `npm ci`, lint, typecheck and production build exited 0. The following checks apply to the P2 implementation.

| Command | Exit | Result |
| --- | --- | --- |
| `python -m alembic heads` | 0 | One head, `d1e2f3a4b5c6`, before and after. |
| `python -m alembic upgrade head` | 0 | Applied only to the new disposable databases. |
| `ruff check .` | 0 | All checks passed. |
| `ruff format --check .` | 0 | 67 files formatted. |
| `mypy app` | 0 | No issues in 50 source files. |
| `python -m pytest --cov=app --cov-report=term-missing` | 0 | 66 passed on PostgreSQL/PostGIS, including 16 new cases. Coverage was 75%. |
| `NAVIBOAT_DATABASE_URL=sqlite:// python -m pytest --cov=app --cov-report=term` | 0 | 62 passed and 4 existing PostgreSQL-only cases skipped. All 16 new cases passed. |
| `npm ci` | 0 | Installed from the lockfile. |
| `npm run lint` | 0 | ESLint passed. |
| `npm run typecheck` | 0 | TypeScript passed. |
| `npm run test -- --run` | 0 | 24 passed in 4 files. |
| `npm run build` | 0 | Vite production build passed. |
| `npm run test:e2e` | 0 | 6 passed on the production build and 6 passed in React StrictMode on the Vite development server. |

The browser runner used the installed Chromium with `P2_CHROMIUM_PATH=/usr/bin/chromium`. `P2_BASE_URL` pointed to the local production build on port 5174 and the development app on 5175. Each Vite server proxied to FastAPI on 8101 with the seeded PostgreSQL/PostGIS candidate database. The Cloud harness used those ports so that the application proxy configuration and reserved service ports could remain in place. A reproduction can also use the existing local Vite and FastAPI configuration and set `P2_BASE_URL` to the running app. Playwright can use its managed Chromium when `P2_CHROMIUM_PATH` is omitted.

FastAPI served every application request in Playwright. The suite covered the four detail variants, both legal modes for legs, keyboard activation and visible focus, desktop sidebar geometry, mobile width, port retention after empty results, actual marker cluster expansion with two coincident offers, map line selection, detail reload and Back/Forward, HTTP 404 and offline retry. It also observed HTTP methods during the visual flows. The quote for 5,000 cents returned 170 PSP cents, one NaviBoat cent and 5,171 total cents. The Split offer displayed €916.07 with its €2,500.00 deposit separately.

The focus outline on the sidebar panel has a contrast ratio of 10.54:1. Muted text on the panel is 6.09:1, primary button text is 7.19:1, and filter outlines against their field fill are 3.37:1. Chromium verified focus and layout at both viewport widths. Screen-reader output was outside the automated checks.

## Before and after

The six baseline screenshots were captured from the audited UI before UI edits. Each series began in Explore, selected the Split bareboat and then switched to Berry-Mappemonde. All screenshots use the stated browser viewport and full-page capture, so file heights may exceed the viewport. The baseline grows vertically with the list and carries the selected Split quote into Berry. P2 keeps the desktop sidebar independently scrollable, limits mobile sidebar height, shows the selected quote near the top of the detail, and fits the demonstration itinerary on entry to Berry. This keeps the original header, dark sidebar and map composition while making filters, quote, legal mode and catalogue coverage explicit.

| View | Before | After |
| --- | --- | --- |
| Explore at 1440 × 900 | `before/desktop-explore.png` | `after/desktop-explore.png` |
| Split bareboat quote at 1440 × 900 | `before/desktop-detail.png` | `after/desktop-detail.png` |
| Berry-Mappemonde at 1440 × 900 | `before/desktop-berry.png` | `after/desktop-berry.png` |
| Explore at 390 × 844 | `before/mobile-explore.png` | `after/mobile-explore.png` |
| Split bareboat quote at 390 × 844 | `before/mobile-detail.png` | `after/mobile-detail.png` |
| Berry-Mappemonde at 390 × 844 | `before/mobile-berry.png` | `after/mobile-berry.png` |

The candidate also includes `mobile-detail-overview.png`, `desktop-mode-a.png`, `desktop-filtered.png`, `desktop-empty.png`, `desktop-404.png` and `desktop-network-error.png` under `after/`. The test harness captured browser console logs next to the images. The PNGs and logs are in the originating Codex Cloud task under `/workspace/scratch/p2-evidence`, with a downloadable `/workspace/scratch/NaviBoat-P2-evidence.zip` alongside the delivery. The PR includes this comparison and the evidence index. The images are kept outside Git.

The Cloud egress policy returned HTTP 403 at the external tile host and the Leaflet CDN. Baseline Chromium used the installed Leaflet 1.9.4 stylesheet and images for the matching CDN requests. Candidate builds include the same Leaflet CSS from the package as a fallback. In Cloud, `P2_UNAVAILABLE_TILES=1` aborts the two unavailable external asset origins for repeatable captures. The console logs show those expected failures. The API, map layers, zoom controls, markers, clusters and lines were exercised locally. OpenStreetMap raster imagery remains unverified in Cloud.

## Dependencies

| Package | Version | License |
| --- | --- | --- |
| `leaflet.markercluster` | 1.5.3 | MIT |
| `@types/leaflet.markercluster` | 1.5.6 | MIT |
| `vitest` | 2.1.9 | MIT |
| `@testing-library/react`, `@testing-library/dom` | 16.3.0, 10.4.1 | MIT |
| `@testing-library/user-event`, `@testing-library/jest-dom` | 14.6.1, 6.9.1 | MIT |
| `jsdom` | 25.0.1 | MIT |
| `@playwright/test` | 1.55.1 | Apache-2.0 |

The markercluster package exports a Leaflet plugin that augments `L`. Its peer range includes Leaflet 1.9.4. npm resolved one copy each of Leaflet 1.9.4, React 18.3.1 and Vite 5.4.21.

## Data and follow-on phases

- Schedule and berth filters apply to linked legs with both calendar endpoints. A berth threshold also requires a known remaining count. Rentals have unknown schedule and capacity until the P6 availability model. The search results represent the recorded schedule.
- The Mode A cap is per day and person. The quote and declarations leave receipt auditing to its own workflow. Commercial declarations and the structural check leave documentary verification to P3. The PSP line is an estimate from the demonstration tariff.
- The Berry-Mappemonde headline retains 38,747 nm, 15 May 2027 and crew of 6. The ten seeded legs use scaled distances and straight connections. The separate NAVIGUIDE read-only snapshot has 16 legs, 38,624 computed nm and the explicit 123 nm gap. Official route integration is P5.
- The seed loads 21 ports. The stats distinguish what is loaded on the map, ingested in NaviBoat and listed in the Blue Intelligence reference catalogue. The public Blue Intelligence snapshot excludes ProtectedSeas geometry pending licensing. Global viewport and MVT ingestion are P4.
- Marketplace interactions use typed reads. The MVP Profile 0.2 interoperability work, partner-origin consent and inference are scheduled for P8 and P9. [Normative specification at `fd872b9221aeb8ff762b75a5badbf84b23c133cc`](https://github.com/cognizant-ai-labs/agentic-web/blob/fd872b9221aeb8ff762b75a5badbf84b23c133cc/docs/worldwide_agentic_web_mvp_spec.md)
