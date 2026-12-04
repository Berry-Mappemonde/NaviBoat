# P3 identity, fleet and compliance validation

Validated on 4 December 2026 in the existing NaviBoat Codex Cloud environment using Python 3.12.14, Node 24.22.3, PostgreSQL 17.12, PostGIS 3.5.2 and Chromium 156. The pytest database and browser database were newly created on the existing service. The truncating pytest fixture ran only against the disposable pytest database.

| Revision | SHA or ID |
| --- | --- |
| Base `origin/main` after P2 PR #11 merged | `8f42d25e481dfa6159544b2c7d2d747835ef1b94` |
| Validated implementation head | `22b29feb0eaf0c6d1b1b937a1160d8c1b06bf9b6` |
| Previous Alembic head | `d1e2f3a4b5c6` |
| P3 migration and resulting Alembic head | `e2b7f4a19c30` |

The validation report is a documentation-only commit after the validated implementation head. The PR branch is `codex/p3-identity-compliance`.

## Results

| Command | Result |
| --- | --- |
| `python -m alembic heads` | One head before implementation and one after. |
| `alembic upgrade head` | Passed from an empty database and from the P2 head with seeded data. The existing 16 published offers stayed active and received a publication timestamp. |
| `ruff check .` | Passed. |
| `ruff format --check .` | Passed, 76 files already formatted. |
| `mypy app` | Passed, 57 source files. |
| `python -m pytest` | 87 passed on PostgreSQL and PostGIS, including 21 P3 cases. |
| `NAVIBOAT_DATABASE_URL=sqlite:// python -m pytest` | 82 passed and five PostgreSQL-specific cases skipped. |
| `npm ci` | Installed from the existing lockfile. |
| `npm run lint` | Passed. |
| `npm run typecheck` | Passed. |
| `npm run test -- --run` | 24 passed in four files. |
| `npm run build` | Vite production build passed. |
| `npm run test:e2e` | Eight passed against the production build and real FastAPI. Six P2 regression flows and both named P3 publication flows. |

PostgreSQL coverage includes Mode A constraints and exact cents, draft visibility and ownership, the trigger after unpublishing, verified Mode B evidence, rejected or stale evidence, expiry and coverage, signed transfers, a designated skipper grant and revocation, review history, and the two independent Instant Book checks. pytest reported dependency deprecation notices for the Starlette test client and pytest-asyncio.

The Mode A Playwright flow used a captain on a 390 × 844 viewport. It saved a private draft, published it, and checked the public detail and the daily cap. The Mode B flow used an owner and a separate compliance reviewer. It verified the initial publication block, created fleet records, uploaded three files, downloaded evidence, approved each file with a reason, checked the audit trail, and published the cabin.

To repeat the browser checks, seed a disposable database and provision active `captain`, `owner` and `ops_compliance` accounts there using the existing user model and password hash helper. Set `P3_CAPTAIN_EMAIL`, `P3_OWNER_EMAIL`, `P3_REVIEWER_EMAIL` and their matching `_PASSWORD` variables. Run FastAPI and Vite against that database and set `P2_BASE_URL` to the Vite URL. This run used FastAPI port 8102, Vite port 5175 through `NAVIBOAT_API_TARGET`, and `P2_CHROMIUM_PATH=/usr/bin/chromium`. `P2_UNAVAILABLE_TILES=1` kept the Cloud-blocked external tile and stylesheet requests out of the browser runs. Leaflet interactions, local assets and API traffic were exercised.

## Changed files

| Files | Change |
| --- | --- |
| `backend/alembic/versions/e2b7f4a19c30_identity_fleet_compliance.py` | Add fleet, identity and evidence tables, skipper grants, offer proof references and booking identity. Extend the existing PostgreSQL offer trigger to preserve legal mode across unpublishing and backfill publication history. |
| `backend/app/models/__init__.py`, `backend/app/models/booking.py`, `backend/app/models/compliance.py`, `backend/app/models/offer.py`, `backend/app/schemas/common.py`, `backend/app/schemas/compliance.py` | Map the new tables and define offer, booking, fleet, profile, evidence and review contracts. |
| `backend/app/api/router.py`, `backend/app/api/routes/fleet.py`, `backend/app/api/routes/documents.py`, `backend/app/api/routes/compliance.py` | Register owner-scoped fleet and profile operations, private evidence transfers and the role-restricted review queue and audit trail. |
| `backend/app/api/routes/offers.py`, `backend/app/api/routes/ports.py`, `backend/app/api/routes/voyages.py`, `backend/app/services/offers.py` | Add private drafts and publication. Keep drafts out of the public catalogue, counts and leg links. |
| `backend/app/api/routes/bookings.py`, `backend/app/services/escrow.py`, `backend/app/services/pricing.py`, `backend/app/services/validation.py` | Enforce legal modes, cost-sharing caps, current commercial proof and Instant Book eligibility. Keep ordinary requests pending until confirmed and preserve exact cents across authorization. |
| `backend/app/services/audit.py`, `backend/app/services/compliance.py`, `backend/app/services/document_storage.py` | Keep review decisions and skipper grants in the hash chain, match documents to record revisions and provide signed, checksummed transfers. |
| `backend/tests/test_offers_and_audit.py`, `backend/tests/test_p3_compliance.py` | Update offer-write fixtures for RBAC and exercise Phase P3 protections through the API and PostgreSQL. |
| `frontend/src/App.tsx`, `frontend/src/api.ts`, `frontend/src/components/AccountWorkspace.tsx`, `frontend/src/components/FleetPanel.tsx`, `frontend/src/components/OfferDetails.tsx`, `frontend/src/components/PublishWizard.tsx`, `frontend/src/components/ReviewQueue.tsx`, `frontend/src/format.ts`, `frontend/src/styles.css`, `frontend/src/workspace.ts` | Add account navigation, fleet and CV management, the publication wizard and the reviewer workspace using the existing maritime palette. |
| `frontend/tests/p3-publishing.spec.ts`, `frontend/vite.config.ts` | Cover both publication paths in Chromium and allow the local Vite proxy to use the task API port. |
| `docs/P3_VALIDATION.md` | Record the revisions, commands, counts and limitations. |

## Product decisions and remaining limitations

- A bareboat supplies no skipper. Mode B cabins, skippered charters and voyage legs require a verified professional skipper credential. An owner may use their own credential or one shared by another skipper. Removing access, archiving records or letting evidence expire blocks new bookings on managed commercial offers. A scheduled background listing withdrawal is outside P3.
- Existing P2 listings retain their visibility and legacy declarations. Republishing an inactive listing uses the P3 evidence checks. This migration does not infer NUC, licence or insurance approvals for legacy offers.
- Mode A caps apply to per-person participation before the existing platform and payment fees. Scheduled legs use elapsed days rounded up. Offers without a linked schedule use one day. The existing P2 standalone price-preview endpoint still expects a positive price. Documentary expense reconciliation and actual cost settlement remain future work.
- Uploaded evidence uses private PostgreSQL blobs and five-minute signed links bound to the authenticated account and HTTP method. Uploads currently accept files up to 5 MiB. Reviewers inspect downloaded evidence and take a recorded decision. External object storage, issuer integrations and automated document verification are outside P3.
- The existing registration endpoint creates guest accounts. Privileged roles are provisioned by the existing operational setup. Booking verification and manual confirmation are exposed through the API. The new account panel displays Instant Book eligibility.
- Browser validation covered Chromium and the locally loaded map. OpenStreetMap raster rendering under an unrestricted network and screen-reader output were outside the automated checks.
