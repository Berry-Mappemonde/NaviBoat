# Demo stock, persistence and public discovery

## Video and jury

Until the API with the isolated Mode A simulation is running, use a disposable local copy to record confirmations. On the public site stop at the review dialog. The earlier API debits shared seats and gives the assistant no cancellation token.

Once the isolated API and the matching frontend are live, the video and each juror can use the same **Example** with the Agentic Assistant.

1. Enter `Quote offer-leg-med-modea for 1 seat`.
2. Enter `Reserve demo offer-leg-med-modea for 1 seat`.
3. Review the **Example**, Mode A co-navigation, amount, simulated payment notice and seat count. Cancelling the dialog sends no reservation. Explicit approval records one simulation and returns its reference. No money moves.

| Action | Effect |
| --- | --- |
| Assistant or approved peer, Mode A, `POST /api/bookings/demo` | Each confirmation has its own simulated departure for one to three guests. The skipper occupies the fourth berth. No shared seat, escrow, journal entry, deposit, invoice or cash-box participant is created or changed. |
| Marketplace checkout, `POST /api/bookings` | The original simulation continues to use shared inventory and the normal cash box or charter workflow. It can fill the shared departure without blocking the Mode A assistant example. |
| Mode B assistant example | Uses the commercial charter simulation, its availability checks, charter contract and applicable simulated deposit. A seat or rental period can be consumed. |
| Publisher and on-request expedition listings | Ineligible for the assistant reservation action. |

The server locks the offer and checks the offer identity, mode, eligibility, dates, guest count, cost cap and quoted total. A confirmed Mode A simulation writes one row in `mode_a_demo_reservations`, with a simulated authorization reference. The response and receipt commit together.

## Mode A receipt retention

For 24 hours, repeating the same key and payload returns the original receipt. A different payload with that key returns HTTP 409. Replays do not extend the window. Once it expires, a valid confirmation with the same key creates a new receipt.

Each receipt gets another 24 hours of grace for troubleshooting. After committing a new Mode A assistant confirmation, the API deletes at most 50 receipts **strictly older than 48 hours** in a separate transaction. The index on `(created_at, id)` selects the oldest receipts first. PostgreSQL skips locked rows. If cleanup fails, the API logs a warning and keeps the confirmation and its replay response. The next new confirmation can retry cleanup.

Replays, rejected requests, marketplace checkout and Mode B do not trigger cleanup. Without new Mode A confirmations, older receipts may remain longer. No scheduled job runs. Cleanup only deletes rows from `mode_a_demo_reservations`. Idempotency records, shared inventory and the ship’s cash box stay untouched.

Restarting against the same database preserves the receipts and previously used inventory. Seeding leaves existing shared stock and older bookings alone. An empty database starts with three shared guest seats if demo seeding is enabled. Discarding the database loses the previous receipts and replay protection. The code does not restore seats consumed before the change.

## Storage change proposal

A Blueprint or public health response cannot establish which database a running service uses. Inspect the active service, disks, startup logs and the database configuration without exposing credentials. The [default filesystem is ephemeral](https://render.com/docs/disks). Treat a restart or deploy without durable storage as a data loss event.

The following is an operator proposal. No infrastructure is provisioned by this change.

1. Decide whether to keep the current SQLite data **before any restart or deploy**. If it matters, pause writes, make a consistent SQLite backup, transfer it to restricted storage and verify a restore. Plan and test a separate import into the migrated PostgreSQL schema. Compare booking, inventory, ledger and receipt counts before cutover. Startup seeding cannot perform that transfer. Otherwise explicitly authorize starting with a fresh demo catalogue.
2. With separate approval, open [New → Postgres](https://render.com/docs/postgresql-creating-connecting) in the API workspace. Choose Frankfurt, PostgreSQL 16, a dedicated name such as `naviboat-judging`, and Free. Verify the displayed cost is $0, the free slot is available and no payment method or plan change is required. Stop if any condition fails.
3. Check the [free limits](https://render.com/docs/free). One active free database per workspace, 1 GB, no managed backups, access ends after 30 days. The upgrade grace period does not extend access. A database created on 26 December 2026 would expire on 25 January 2027, after judging ends on 18 January. Verify the actual expiration and monitor storage. Arrange a protected export before expiry if data must be retained.
4. When available, use **Connect → Internal**. Keep the URL secret. In **naviboat-api → Environment**, set `NAVIBOAT_DATABASE_URL` to that URL and use [Save only](https://render.com/docs/configure-environment-variables). Keep `NAVIBOAT_DEMO_SEED_ENABLED=true` for the dedicated demo catalogue. Schedule this change only when ready for the next deploy, including any automatic deploy from main.
5. Activate only with separate deployment approval. The API runs Alembic before seeding. Check the PostgreSQL migration logs, including the [PostGIS, pg_trgm and btree_gist extensions](https://render.com/docs/postgresql-extensions), health, the 38 seed offers and Mode A stock. A later separately authorized restart can validate retention against existing records. No demo confirmation is required.
6. For rollback, pause writes and preserve the PostgreSQL data. Restore the prior variable setting (remove the override for default SQLite) and deploy the prior approved configuration. This recovers the original storage mode. Recovering old SQLite data requires the verified backup. Keep the PostgreSQL instance until the data decision is settled within its free lifetime.

## Public manifest and graph

Check both origins using `scripts/verify_partners.sh --naviboat`. This reads each manifest, resolves its same-origin graph and verifies the front agent. It uses only GET and OPTIONS. A missing or duplicate wildcard, credentials, or an invalid preflight causes a nonzero exit even when the other origin passes.

In **Render Dashboard → naviboat (Static Site) → Headers**, check these [HTTP response rules](https://render.com/docs/static-site-headers) once per path. Use paths relative to the origin. Avoid duplicate rules.

| Path | Name | Value |
| --- | --- | --- |
| `/agent-manifest.json` | `Access-Control-Allow-Origin` | `*` |
| `/agent-manifest.json` | `Access-Control-Allow-Methods` | `GET, HEAD, OPTIONS` |
| `/agent-manifest.json` | `Access-Control-Allow-Headers` | `*` |
| `/naviboat.network.json` | `Access-Control-Allow-Origin` | `*` |
| `/naviboat.network.json` | `Access-Control-Allow-Methods` | `GET, HEAD, OPTIONS` |
| `/naviboat.network.json` | `Access-Control-Allow-Headers` | `*` |

These rules were already present on 26 December 2026. The static host returned GET 200 with the wildcard and OPTIONS 200 without CORS headers. The [API manifest](https://naviboat-api.onrender.com/agent-manifest.json) and [API graph](https://naviboat-api.onrender.com/naviboat.network.json) returned GET 200 and OPTIONS 204 with the wildcard. For cross-origin discovery, use both files from the API origin where the caller can select it.

A [static-site Blueprint](https://render.com/docs/blueprint-spec#headers) supports a `headers` list of `path`, `name`, `value` under `type: web`, `runtime: static`. It has no documented per-method OPTIONS handler. This repository's root Blueprint describes a different paid Docker stack. The free example describes only the Python API. Neither manages the current static site's rules. [Rewrites do not override existing files](https://render.com/docs/redirects-rewrites).

If discovery has to use the static hostname, retain the rules and report the failing preflight to Render with the two paths, an Origin, requested method GET and requested header content-type. If Render cannot apply headers to OPTIONS, an HTTP origin that handles both methods is required. The repository's Nginx template and FastAPI already implement that behavior. Moving traffic would require a separate hosting decision.
