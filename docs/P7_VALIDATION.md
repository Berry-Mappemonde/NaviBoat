# P7 trust, messaging, contracts, and maritime safety

P7 starts from `f767f17f42fdb5284ecf5424a8af89177c1d3607`, the P6 merge in PR #15. Alembic reported one baseline head, `c601ac7e50d6`, and one P7 head, `d74d9cb415b2`. The Cloud checks use PostgreSQL 17.12 with PostGIS 3.5.2, Python 3.12.14, Node 24.22.3, and Chromium 156. Pytest and the browser run against separate disposable databases on the existing Cloud service.

## Booking and safety behavior

| Feature | Behavior |
| --- | --- |
| Messages | A signed-in guest can open a private enquiry on an active offer with a host. An enquiry stays between that guest and the host. A booking thread stays between the associated guest and host accounts. The server resolves recipients and scopes each read to the caller. The inbox shows the latest message per thread, and each conversation supports paging through older messages. Opening Messages from a booking or offer loads that conversation directly, including threads beyond the first inbox page. |
| Condition reports | Each participant can submit one check-in and one subsequent check-out on a confirmed or completed booking. Each report records the checklist, notes, and one to three photos or evidence references. The browser uploads JPEG, PNG, or WebP photos up to 1 MiB each. The API serves uploaded photos only to that booking’s participants. |
| Dual reviews | Each participant can submit one review per booking. Eligibility uses the completed booking status, a P6 captured or later payout status, or the elapsed booked end date or leg arrival time on a confirmed booking. Guests review the skipper or owner, and hosts review the guest. |
| Mode B contract | The API snapshots the text and its SHA-256 at booking creation. For existing Mode B bookings it creates a draft from the available booking details and persists it when signed or when the weather clause is triggered. Both signatures are tied to the same digest. Anonymous bookings can read the contract with the P6 booking token. Signing requires the participant’s account. |
| Official weather notice | A host, admin, or finance user can record a BMS, named storm, or government warning with a notice reference. The signed-in guest on an ownerless demonstration booking can simulate the same operation. The notice and P6 escrow transition commit together. A repeated identical notice returns the recorded result. The endpoint treats the official reference as operator-supplied evidence. |
| Tracking and demo beacon | The tracker refreshes every 30 seconds and estimates progress along NAVIGUIDE route points from scheduled departure to ETA. The marker and coordinates show a simulated position. The beacon stores that position and the signed-in actor, with `demo_mode=true` and an empty notifications list. No rescue, SMS, or satellite provider is called. |

The Phase P6 generic escrow endpoint directs weather requests to the booking’s Mode B weather-clause endpoint, where the trigger and reference are required. Regular cancellation remains available for both legal modes. Anonymous or hostless bookings can use the P6 payment simulation. Messaging and reviews require two participant accounts.

## Validation

| Check | Result |
| --- | --- |
| `python -m alembic heads`, `python -m alembic upgrade head` | Passed. The disposable backend database upgraded from P6 and the browser database migrated from empty. |
| `ruff check .`, `ruff format --check .`, `mypy app` | Passed. |
| `python -m pytest` | Passed. 124 tests on PostgreSQL and PostGIS, including the P4 catalogue performance check and the P6 concurrency tests. |
| `npm run lint`, `npm run typecheck`, `npm run test -- --run`, `npm run build` | Passed. Vitest ran 26 tests. |
| Playwright | Passed. All three P7 journeys passed in Chromium. A combined run also passed the three P6 checkout scenarios. |

P7 Playwright uses a production Vite build, a local FastAPI server, and owned offers created with synthetic compliance records on the browser-only database. It exercises offer and booking messages, the mobile check-in and check-out flow, reviews from both participants, contract signatures, weather void and refund, and the demo beacon. Cloud egress blocks external raster tiles. Browser checks use the local API, route geometry, and vector catalogue.

## Messaging follow-up

The follow-up starts from the merged P7 revision, `82b0ea1d61c153de143a1bf87aeee7c5f996b58d` (PR #16). `GET /api/messages` accepts a single conversation selector, `thread_id`, `booking_id`, or `offer_id`. The regression tests verify that participants can open an older booking conversation directly and that an offer enquiry reveals only the caller's conversation with the host. In Chromium, the Mode A guest reopens the offer to see the host's reply, then verifies that the booking conversation contains its own messages.

On December 4, 2026, the follow-up reran the backend and frontend checks above on separate Cloud test and browser databases. The P6-to-P7 migration and single-head check passed, along with all 124 pytest tests, 26 Vitest tests, and the production build. All three P7 Playwright journeys passed. The browser database recorded one captured, one voided, and one refunded escrow, plus a demo beacon record with an empty contact notification list.

## Reproduction

Use the existing Cloud PostgreSQL service with two disposable databases. Point `NAVIBOAT_DATABASE_URL` at the backend test database and `NAVIBOAT_P4_CATALOG_URL` at the separately imported browser catalogue when running pytest. The pytest fixture resets tables in its test database.

```sh
cd backend
python -m alembic heads
python -m alembic upgrade head
ruff check .
ruff format --check .
mypy app
python -m pytest
```

For the browser checks, point `NAVIBOAT_DATABASE_URL` at a disposable database named `naviboat_p7_browser_*`. Set `P7_FIXTURE_RUN` to a new alphanumeric value of up to 16 characters for each fixture set. Set `P7_HOST_PASSWORD` to a disposable test password and use the same values when launching Playwright.

```sh
cd backend
python -m alembic upgrade head
python -m app.seed.run_seed
python -m app.ingest.blue_intelligence \
  --partner-snapshot /workspace/blue-intelligence-partner-api \
  --source-version cec8356248812a6dd82e785dc8b7dd746d8c0d74
PYTHONPATH=. python tests/fixtures/p7_browser.py
python -m uvicorn app.main:app --host 127.0.0.1 --port 8017
```

Build and start the Vite preview in another terminal.

```sh
cd frontend
npm run lint
npm run typecheck
npm run test -- --run
npm run build
NAVIBOAT_API_TARGET=http://127.0.0.1:8017 npm run preview -- --host 127.0.0.1 --port 5177
```

Run Playwright from a separate terminal in `frontend`.

```sh
P2_BASE_URL=http://127.0.0.1:5177 P2_CHROMIUM_PATH=/usr/bin/chromium \
  P2_UNAVAILABLE_TILES=1 npm run test:e2e -- p7-trust-safety.spec.ts
```
