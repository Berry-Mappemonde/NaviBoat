# P6 booking concurrency, cents ledger, and simulated escrow

P6 starts at `5a03951423a7da41fe9e9286cda59c902c87d209`, the merge of P5 in PR #14. Alembic reported one baseline head, `b5a270c14d60`, and one P6 head, `c601ac7e50d6`. Validation uses the existing Cloud PostgreSQL 17.12 and PostGIS 3.5.2 service with disposable databases for pytest, the browser, and upgrade verification. Python is 3.12.14, Node is 24.22.3, and the Playwright browser is Chromium 156.

## Booking and replay

- Bareboat and skippered charters use half-open date ranges. The end date can be the next booking’s start date. PostgreSQL’s partial GiST exclusion constraint releases a range on cancellation, void, or refund. A completed booking keeps its range.
- Cabin and voyage-leg bookings lock the linked `voyage_legs` row before checking and decrementing capacity. Voids and full refunds return the exact seats reserved. The seed catalogue’s Antigua–Miami cabin now has a two-berth leg. Previously published seat offers without an assigned leg need a link before they can take bookings.
- Every booking POST requires an `Idempotency-Key`. A key replays the original JSON and status for 24 hours. Changing the payload, endpoint, or caller scope returns HTTP 409. PostgreSQL claims the key in the same transaction as the operation. The checkout retains its key when the result of a submission is uncertain.
- The quote is recalculated server-side. Seat fares use the listed amount per seat. Whole-boat fares use the listed amount for the booking. For Mode A, the checkout fare is limited to the configured daily cap times the number of chargeable days. This preserves the P5 catalogue prices and applies the cap at checkout even when P5’s hydrated schedules are shorter than the original estimates. The launch fee is one cent and the total is the base plus the simulated PSP fee plus one cent.
- Anonymous booking requests remain available. The create response provides a booking capability token for viewing the booking and authorized guest actions. The interactive demo can progress immediately on seeded offers. Owned offers still require the normal manager confirmation or verified Instant Book.

## Escrow and settlement

The simulated adapter creates stable receipts for authorizing, capturing, voiding, refunding, paying out, and releasing a deposit. The adapter performs all payment operations locally. Authorizations and deposit holds are recorded separately from the journal because they reserve funds without moving them.

| Event | Escrow result |
| --- | --- |
| First departure, or first arrival for an arrival-triggered booking | `authorized → capture_scheduled` |
| Next event of the configured capture type, with a fresh idempotency key | `capture_scheduled → captured` |
| Arrival after capture | `captured → payout_pending` |
| Release | `payout_pending → paid_out` |
| Cancel or weather clause | `voided` before capture, or `refunded` while eligible after capture |
| Dispute | Freezes a capture or pending payout. A manager can release from a disputed pending payout or refund an eligible booking. |

These are explicit simulated steps. The journal records the capture, PSP expense and recovery, escrow liability, host payable, payout, and guest refund movements. Python validates every posting. A PostgreSQL deferred constraint trigger checks the final state at commit, including entries with missing lines and edits that affect either of two journals. Amounts are non-negative integer cents. A full refund reverses the guest’s fees while retaining the simulated PSP expense.

**Mode A** uses one Ship’s Cash Box for each offer’s departure. A manager or finance user can submit an expense and its receipt reference via `POST /api/bookings/{booking_id}/cash-box/items`. Arrival settles the box once the participating bookings have been captured or cancelled. It divides receipted expenses between booked guests and the skipper, assigns any remainder one cent at a time starting with the skipper, caps each guest’s contribution at their prepaid and legal limits, and journals any difference as a guest refund. The skipper covers any remaining cost. The arrangement has no deposit, and the invoice service and PostgreSQL trigger reject Mode A invoices.

**Mode B** records a separate simulated deposit hold and contract reference. The invoice summary uses a demonstration gross-inclusive VAT rate of 20% on the charter fare. It excludes the separate platform and PSP fees and the deposit hold. `POST /api/bookings/{booking_id}/invoice` issues the simulated VAT invoice after payout. The deposit hold is released on void, full refund, or payout.

Pre-P6 bookings retain their IDs, authorized amounts, and existing inventory. Pending or confirmed legacy charters with unknown dates block new reservations for that offer until resolved. Legacy captured escrows use the recorded authorized total as the opening principal when they first progress. Their historical fee split and individual seats were unavailable, so settlement uses no inferred fee split or berth restoration for those records. Already released or refunded legacy escrows also close any stale pending or confirmed booking status.

## Validation results

| Check | Result |
| --- | --- |
| `python -m alembic heads` and `python -m alembic upgrade head` | Passed on empty disposable databases and a database populated by P5. |
| Populated P5 upgrade | Preserved a legacy undated charter, captured leg, released charter, and occupied berths. Confirmed that the undated charter blocks another reservation until voided and a legacy capture can settle with a balanced opening entry. Verified that old released or refunded escrows close stale active booking states and permit new charter reservations. |
| `ruff check .`, `ruff format --check .`, `mypy app` | Passed. |
| `python -m pytest` | 119 passed on PostgreSQL/PostGIS, including the P4 performance check and P6 Hypothesis, concurrency, replay, and direct SQL constraint tests. |
| `npm run lint`, `npm run typecheck`, `npm run test -- --run`, `npm run build` | Passed. Vitest ran 26 tests. |
| Playwright | All 16 scenarios passed across runs. All three P6 flows passed in the final full run. One existing Leaflet line-click check passed on earlier runs and timed out intermittently in the final full run. |

## Reproduction

Run the backend checks with `NAVIBOAT_DATABASE_URL` pointing at a disposable migrated Cloud database. The existing fixture resets its test tables. For the P4 performance check, point `NAVIBOAT_P4_CATALOG_URL` at the separate imported browser catalogue.

```sh
cd backend
python -m alembic heads
python -m alembic upgrade head
ruff check .
ruff format --check .
mypy app
python -m pytest
```

The browser suite uses the production Vite build, a local FastAPI server with a separate migrated and seeded database, and the locally imported Blue Intelligence snapshot. Supply disposable `P3_CAPTAIN_*`, `P3_OWNER_*`, and `P3_REVIEWER_*` credentials for the existing publishing checks. The full suite starts from a fresh catalogue because the publishing checks add offers and the Mode A checkout settles a seeded departure. To rerun the P6 file alone on that database, set `P6_MODE_A_OFFER=offer-leg-med-modea` while that one-day fixture is unsettled. Cloud egress blocks the external raster tiles. The tests use the local API, route geometry, and vector layers.

```sh
cd frontend
npm run lint
npm run typecheck
npm run test -- --run
npm run build
P2_BASE_URL=http://127.0.0.1:5177 P2_CHROMIUM_PATH=/usr/bin/chromium \
  P2_UNAVAILABLE_TILES=1 npm run test:e2e
```
