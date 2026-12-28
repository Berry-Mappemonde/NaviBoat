# NaviBoat

NaviBoat is a map-first marketplace for bareboat rentals, skippered charters, cabins and individual legs of multi-stop voyages.

## Berry-Mappemonde

The Berry-Mappemonde expedition plans 17 stopovers over approximately 39,300 nautical miles. No vessel has been acquired yet. The expedition will depart after a vessel is acquired. No date has been set. Crew berths and cabins are priced on request.

L'expédition Berry-Mappemonde prévoit 17 escales sur environ 39 300 milles marins. Aucun bateau n'a encore été acquis. Le départ aura lieu après l'acquisition du bateau. Aucune date n'est fixée. Places d'équipier et cabines sur demande, sans tarif publié.

The NAVIGUIDE map shows an **illustrative planning route**. The 32 expedition listings are enquiries only. No availability is confirmed.

La carte NAVIGUIDE présente un **tracé de planification illustratif**. Les 32 annonces de l'expédition sont sur demande. Aucune disponibilité n'est confirmée.

The other catalogue cards are labelled **Example**: their euro amounts are illustrations, and a deposit inside the published €1,000–€3,000 range cites Click&Boat help (22 Apr 2022) via [the MVP brief](docs/cahier-des-charges-mvp.md). PSP fees and the simulated payment flow stay demonstration data.

## Architecture

| Layer | Implementation |
| --- | --- |
| Marketplace | React, TypeScript, Vite and Leaflet. Live search filters combine offer type, legal mode, skipper service, port, dates and berths. Offer sheets display commercial evidence and selected-date availability. |
| API and storage | FastAPI, SQLAlchemy and Alembic. PostgreSQL/PostGIS stores transactional and geospatial data in production. SQLite supports local development. PostGIS viewport queries and vector tiles serve catalogue and map overlays. |
| Identity and trust | JWT accounts and role checks cover publishers, guests and compliance reviewers. Owners attach vessel, professional skipper and insurance evidence. Booking participants sign contracts, record condition photos, exchange messages and submit separate reviews. |
| Ledger | Prices, PSP fees, deposits, cash-box entries, escrow movements and invoices use integer cents. The launch quote adds the estimated PSP cost and **EUR 0.01** to the booking amount. The payment adapter and escrow used in the challenge are simulated. |
| Partner data | Blue Intelligence provides read-only marina, port-of-entry and EEZ data. NaviBoat reads the illustrative planning route from NAVIGUIDE. The association supplies the expedition facts. NaviBoat has a bundled route snapshot for degraded operation. |
| Agentic layer | Open Agentic Web Challenge (OAWC) MVP Profile 0.2. The static manifest publishes the network, named peers and site actions. The browser runs the local graph, requires consent before calling either named partner and asks for approval before a demo reservation. |

**Mode A · co-navigation.** The skipper pays an equal share. The ship’s cash box keeps a capped per-person daily contribution, with zero profit and no deposit. A settlement records actual shared costs and any regularization. Documentation and API responses flag Mode A explicitly.

**Mode B · commercial charter.** A charter lists the applicable NUC or flag-equivalent evidence, passenger liability insurance and professional skipper credential. Whole-boat reservations exclude overlapping date ranges per listing. Seat-based charter bookings use the leg’s berth inventory. The deposit hold sits outside the quote. The commercial contract, official weather cancellation clause, condition reports and escrow lifecycle are tied to the booking.

The P8 interoperability record describes the pinned OAWC specification, site actions and consent boundaries. The P9 report records release checks, browser evidence and remaining deployment steps. [P8 interoperability](docs/P8_VALIDATION.md) · [P9 validation](docs/P9_VALIDATION.md) · [Product decisions](docs/adr-001-arbitrages-mvp.md)

## Local development

Use Python 3.11+ and Node.js 20+. Start the API in one terminal. Startup creates an SQLite database and loads the demo catalogue in development.

```sh
cd backend
python -m pip install -r requirements.txt
python -m uvicorn app.main:app --reload --host 127.0.0.1 --port 8000 --no-access-log
```

Start the frontend in another terminal. Vite proxies `/api` to the API. Set `NAVIBOAT_API_TARGET` if the API runs on a different port.

```sh
cd frontend
npm ci
npm run dev
```

Open [the marketplace](http://localhost:5173). For a built-app check, run `npm run build` and then `npm run preview -- --port 5173 --strictPort` in place of `npm run dev`.

To use PostgreSQL/PostGIS for local development, start `docker compose up -d db` and set `NAVIBOAT_DATABASE_URL`. When that URL is PostgreSQL, API startup runs Alembic to head before it serves. Use separate disposable databases for pytest and browser bookings. The PostgreSQL test fixtures truncate their database. [PostGIS CI](.github/workflows/ci-postgis.yml)

## How to test without an API key

1. **Browse the marketplace.** In **Explore**, select an offer type and apply filters on the map. Open **Berry-Mappemonde** to explore the illustrative planning route. On an **Example** listing, open **Booking simulation** and choose seats or rental dates. The quote shows the amount, estimated PSP fee and EUR 0.01 NaviBoat fee. Mode B lists the separate simulated deposit. The simulation supports capture, arrival, payout and applicable invoice or cash-box steps.
2. **Try the participant workflow.** Register a free guest account before booking. The guest and owner accounts use ordinary NaviBoat sign-in for signatures, messaging, condition reports and reviews. Create a disposable PostgreSQL/PostGIS database named `naviboat_p7_browser_<suffix>`, migrate and seed it, then run `PYTHONPATH=. python tests/fixtures/p7_browser.py` from `backend/` with `P7_FIXTURE_RUN` and `P7_HOST_PASSWORD` set. Sign in as `p7-host-<run>@example.com` with that disposable password to confirm the owned offers and exercise the host side. The fleet publishing and reviewer setup uses local roles described in the P3 instructions. [Participant setup](docs/P7_VALIDATION.md#reproduction) · [Publishing setup](docs/P3_VALIDATION.md)
3. **Use the Agentic Assistant.** Keep **NaviBoat-funded inference** selected. A deployed publisher sets `OTARI_API_KEY` on the API service (`NAVIBOAT_AGENT_PROVIDER_KEY` remains a fallback alias). That key spends Otari’s one-time welcome credit only: the service never tops up, and $0 is billed beyond the credit. When Otari refuses the priced model (`402` or a budget ceiling), the same request tries catalog models priced at $0, then the deterministic rules mode. An offer search in that mode still calls the live site action when the client provides it, so the answer is the active catalogue. `backend/app/data/offers/catalogue.json` is read only when that action cannot run, with or without a server key. The file is the existing seed, serialized with the public `OfferOut` schema, and its SHA-256 checksum is the single value `PINNED_SHA256` in `backend/app/offer_catalogue.py`. The reply says that result is a copy of the seed, not the live catalogue. It lists at most 10 matches, the same default as the live search action, and it marks each example listing. Inactive rows are skipped. A checksum mismatch keeps the deterministic site actions and lists no offers from the file. Other commands keep those same actions. The assistant states that mode in the reply and under the title. Leave Otari auto top-up off. With no server key, the rules mode handles local site actions and the partner demo using the same in-browser consent and booking review. The visitor needs no API key and pays no fee for these simulations. When the site’s own request allowance is used up, the chat shows a plain-text message asking the visitor to add their own Otari key. A visitor key stays in the browser and is sent only to `https://api.otari.ai/api/v1`, never to the NaviBoat API.
4. **Try the deterministic commands.** Enter a command and let its turn complete before sending the next one.

   | Command | Site action |
   | --- | --- |
   | `Search Mode A voyage legs` or `Search Mode B bareboats` | Search the active catalogue and return offer IDs. |
   | `Get offer offer-berry-leg-01` | Read an expedition crew berth enquiry. Price is on request and availability is unconfirmed. |
   | `List voyage legs` and `Read port port-lorient` | Read the showcase and map context. |
   | `Check compliance for offer-berry-leg-01` | Read the structural checks for that expedition berth. |
   | `Quote offer-leg-med-modea for 1 seat` | Read the integer-cent quote of the labelled example Mode A leg. |
   | `Reserve demo offer-leg-med-modea for 1 seat` | Review and approve a simulated booking of that example. |
   | `Reserve demo offer-bareboat-split from 2027-06-01 to 2027-06-03` | Review a simulated whole-boat rental for the selected dates. |
   | `Ask NAVIGUIDE for the published expedition summary` or `Ask Blue Intelligence for the Martinique zones` | Review the public question and approve contact with the named partner. Live answers require the corresponding partner deployment. |
   | `Ask https://unlisted.example/other about the route` | See the destination refused before contact. |

To try **Otari BYOK**, open **AI model settings**, enter an Otari API key and a supported model, and choose **Use my key**. The browser holds the key in tab memory and sends it to the Otari router. Reloading returns to NaviBoat-funded inference. Otari usage follows the visitor’s plan.

## Languages, confirmations and tab bookings

- **English and French.** The **EN | FR** switch in the header translates every screen: Explore, Berry-Mappemonde, account, fleet, publishing, review queue, bookings, trust and safety, messaging and the assistant chrome. English is the default. The choice is stored in `localStorage` (`naviboat.locale`) and sets `<html lang>`. Dictionaries live in `frontend/src/i18n` (`en.ts`, `fr.ts`, `phrases.ts`) and are typed, so a missing French string fails `tsc`. API data, server error details, partner content and assistant replies stay verbatim.
- **Legal modes.** Mode A (co-navigation, cost sharing) never shows deposit, commercial invoice or charter-contract wording in either language. Mode B shows a deposit or invoice only when the API returns one.
- **Confirmations.** Every irreversible write opens a confirmation dialog first: booking, escrow steps, cancellation, publishing an offer, signing a contract, confirming a booking request, archiving or withdrawing fleet records and evidence, removing a publisher, compliance decisions, check-in/check-out, reviews, the weather clause and the demo emergency alert. **Go back** or **Escape** sends nothing; **Confirm** sends exactly one request. Reversible edits (draft saves, record updates, messages) are not confirmed.
- **My simulated bookings.** Guest bookings made without an account are listed for the current browser tab only (`sessionStorage`); closing the tab forgets them. Prices are always the server’s integer-cent quote.

## Production configuration

The production Compose file runs Nginx, the FastAPI container and PostGIS. The API runs Alembic before listening. Nginx serves the built application and the public agent artifacts and proxies `/api` over the private container network. The default host binding is `127.0.0.1:8080`. Set `NAVIBOAT_HTTP_PORT` for a different local port.

```sh
export NAVIBOAT_JWT_SECRET="$(openssl rand -hex 32)"
export NAVIBOAT_DB_PASSWORD="$(openssl rand -hex 24)"
docker compose -f docker-compose.prod.yml config --quiet
docker compose -f docker-compose.prod.yml up --build --wait
```

Set `NAVIBOAT_DEMO_SEED_ENABLED=true` on a dedicated challenge demo database for the showcase and test offers. Production defaults to a migration-only startup. Keep the JWT secret stable across restarts. Production startup requires a unique secret of at least 32 bytes. Store deployment credentials in the service environment or secret store.

The root [Render Blueprint](render.yaml) defines a paid stack: a Starter Nginx edge, a Starter private FastAPI service and a Basic PostgreSQL database in Frankfurt. It generates the JWT secret and supplies the database URL from the managed instance. Automatic deploys are disabled. Do not apply that Blueprint for the free challenge deployment.

## Free public API

The public site stays the free static service at [https://naviboat.onrender.com](https://naviboat.onrender.com). Catalogue and assistant calls use a second free web service, [https://naviboat-api.onrender.com](https://naviboat-api.onrender.com). [render.free.yaml](render.free.yaml) describes only that service. Render does not apply it. Create the service by hand in the dashboard. Do not rename the file to `render.yaml`.

| Setting | Value |
| --- | --- |
| Name | `naviboat-api` |
| Runtime | Python |
| Plan | `free` |
| Branch | `main` |
| Build | `pip install -r backend/requirements.txt` |
| Start | `cd backend && uvicorn app.main:app --host 0.0.0.0 --port $PORT` |
| Health check | `/api/health` |
| Database | Set `NAVIBOAT_DATABASE_URL` to a Postgres URL so offers and bookings survive a restart. Leave it unset only for a disposable SQLite demo. |

Set these environment variables in the Render dashboard. Never put `OTARI_API_KEY`, `NAVIBOAT_AGENT_PROVIDER_KEY` or `NAVIBOAT_JWT_SECRET` in git, a log or a pull request.

| Key | Value |
| --- | --- |
| `NAVIBOAT_ENVIRONMENT` | `production` |
| `NAVIBOAT_DEMO_SEED_ENABLED` | `true` |
| `NAVIBOAT_JWT_SECRET` | Unique secret of at least 32 bytes. Generate it in the dashboard or with `openssl rand -hex 32` and paste it there. |
| `NAVIBOAT_CORS_ORIGINS` | `https://naviboat.onrender.com` |
| `OTARI_API_KEY` | Otari key for the EU gateway. Dashboard secret only. |
| `NAVIBOAT_AGENT_PROVIDER_KEY` | Optional fallback alias for the same key. Leave unset when `OTARI_API_KEY` is set. |
| `NAVIBOAT_AGENT_PROVIDER_URL` | `https://eu.api.otari.ai/api/v1` |
| `NAVIBOAT_AGENT_PROVIDER_MODEL` | `alibaba/qwen3.8-flash` |
| `FORWARDED_ALLOW_IPS` | `*` so quotas use the visitor address Render appends, not the proxy address. |

A free web service spins down after 15 minutes without traffic. The next request can take about a minute while it starts. Open `https://naviboat-api.onrender.com/api/health` before a demo. The workspace includes 750 free instance hours per month. Do not add a card to lift a limit.

The free web service has no persistent disk. SQLite is wiped on spin-down or restart, and the next boot inserts the catalogue again. The seed adds missing listings and refreshes the original expedition descriptions. It preserves existing prices, edited titles, inventory and bookings. That protection applies only while the database file still exists. To keep offers and reservations, set `NAVIBOAT_DATABASE_URL` in the Render dashboard (never in git). When the URL is PostgreSQL, startup runs Alembic before it seeds.

Two free choices, neither of which this change creates or pays for:

- **Render Postgres Free**, in the same account and region as the API. Use the internal database URL. It is the smallest dashboard step. The published free plan (checked 7 Dec 2026) is 1 GB, one database per workspace, and it expires 30 days after creation. A database created on 7 Dec 2026 becomes inaccessible around 6 Jan 2027, before the 11 Jan 2027 submission and the judging window through 18 Jan 2027. There is a 14-day grace to upgrade; after that the data is deleted. This plan has no backups.
- **Neon or Supabase free Postgres**, if the catalogue must still be there after those 30 days. Paste that provider’s TLS connection URL (`sslmode=require` is kept). The API rewrites `postgres://` and `postgresql://` to the `postgresql+psycopg` driver.

A fresh catalogue contains 38 listings. The 32 expedition listings have `price_on_request` set. The six **Example** listings support simulated checkout. The public expedition responses keep dates, crew size and berth counts null even when reading a saved route.

The production frontend build calls `https://naviboat-api.onrender.com` unless `VITE_NAVIBOAT_API_ORIGIN` is set. Local `npm run dev` keeps relative `/api` and the Vite proxy. After this change is on `main`, let the static site rebuild so the manifest and scripts use the API origin.

The API relies on Render's proxy plus `FORWARDED_ALLOW_IPS` for the visitor address. A client-supplied `X-Forwarded-For` prefix is not the quota bucket.

API process settings:

| Setting | Default or effect |
| --- | --- |
| `NAVIBOAT_LOG_LEVEL` | `INFO`. Request completion logs are JSON with a server-generated `X-Request-ID`, method, route, status and duration. |
| `NAVIBOAT_OTEL_EXPORTER_OTLP_ENDPOINT` | Optional full OTLP HTTP trace URL ending in `/v1/traces`. Unset leaves FastAPI and SQLAlchemy uninstrumented. `NAVIBOAT_OTEL_SERVICE_NAME` defaults to `naviboat-api`. |
| `NAVIBOAT_PUBLIC_READ_IP_MINUTE_REQUESTS`, `NAVIBOAT_PUBLIC_READ_MINUTE_REQUESTS` | 600 per IP and 20,000 per API process per minute across the catalogue, geo, voyages and pricing reads. |
| `NAVIBOAT_MAP_TILE_IP_MINUTE_REQUESTS`, `NAVIBOAT_MAP_TILE_MINUTE_REQUESTS` | 1,200 per IP and 30,000 per API process per minute for vector tiles. |
| `NAVIBOAT_AGENT_INGRESS_IP_MINUTE_REQUESTS`, `NAVIBOAT_AGENT_INGRESS_MINUTE_REQUESTS` | 30 per IP and 300 per API process per minute across both LLM routes, including rejected requests. |
| `NAVIBOAT_AGENT_IP_MINUTE_REQUESTS`, `NAVIBOAT_AGENT_IP_DAY_REQUESTS`, `NAVIBOAT_AGENT_IP_DAY_TOKENS` | Database-backed valid inference limits of 20 requests/minute, 150 requests/day and 1,500,000 reserved tokens/day per IP. |
| `NAVIBOAT_AGENT_DAY_REQUESTS`, `NAVIBOAT_AGENT_DAY_TOKENS` | At most 1,000 requests and 10,000,000 reserved tokens per UTC day, shared across workers. |
| `OTARI_API_KEY`, `NAVIBOAT_AGENT_PROVIDER_KEY` | Publisher credential read only on the server. `OTARI_API_KEY` wins. The second name is the fallback alias. Never commit either value. |
| `NAVIBOAT_AGENT_PROVIDER_URL`, `NAVIBOAT_AGENT_PROVIDER_MODEL` | Upstream Otari base URL and pinned model. Defaults are `https://eu.api.otari.ai/api/v1` and `alibaba/qwen3.8-flash`. The proxy appends `/chat/completions`, sets `max_tokens` to 768 and ignores the browser model and `Authorization` header. |
| `NAVIBOAT_CORS_ORIGINS` | Comma-separated browser origins for catalogue reads and the assistant proxy. The default includes `http://localhost:5173`, `http://127.0.0.1:5173` and `https://naviboat.onrender.com`. Public health and agent artifacts allow credential-free cross-origin reads. |
| `FORWARDED_ALLOW_IPS` | Comma-separated proxy addresses, or `*`, whose appended `X-Forwarded-For` hop is the visitor address. Unset, the direct peer is used. |
| `VITE_NAVIBOAT_API_ORIGIN` | Frontend build origin for `/api`. Unset, a production build uses `https://naviboat-api.onrender.com`. Unset during `npm run dev`, calls stay relative. |

### Cross-origin agent discovery

For the free setup, use the [API manifest](https://naviboat-api.onrender.com/agent-manifest.json) and its [same-origin graph](https://naviboat-api.onrender.com/naviboat.network.json). Check the pair with `scripts/verify_partners.sh https://naviboat-api.onrender.com/naviboat`. Both GET and a browser preflight OPTIONS must return exactly one `Access-Control-Allow-Origin: *` without credentials.

FastAPI, the Nginx template and Vite handle these requests directly. A static host can answer OPTIONS before the application runs. If the site hostname is used for discovery, it must serve both methods with the same headers on the manifest and graph. Check that hostname separately before publishing its network URL.

Run `scripts/verify_partners.sh` when the named partner APIs are deployed. It uses TLS-verified GET and OPTIONS requests and checks the manifest, wildcard CORS, published graph and front agent. It reports the local DNS result for each host.

## License and attribution

Copyright 2026 Association Berry-Mappemonde. NaviBoat is released under Apache-2.0. Keep the license and applicable notices in redistributed copies. [Apache-2.0 license](LICENSE)

The browser runtime in `frontend/public/runtime/` comes from **cognizant-ai-labs/agentic-web** at revision `c670081c4b15610d68901e3ff648e5ae03ad7e6f`. It retains its Apache-2.0 license and upstream notices. The bundled React and Leaflet packages retain their own terms, including Hippocratic License 2.1 for React Leaflet and BSD terms for Leaflet. [Upstream runtime](https://github.com/cognizant-ai-labs/agentic-web/tree/c670081c4b15610d68901e3ff648e5ae03ad7e6f/skills/agentify-website) · [Vendored license](frontend/public/runtime/LICENSE.txt)

- **OpenStreetMap contributors** provide the base-map data and OSM-derived marina positions under the **ODbL 1.0**. The map displays attribution. Retain it and comply with ODbL share-alike requirements when distributing an adapted database. [OpenStreetMap attribution and license](https://www.openstreetmap.org/copyright)
- **Marine Regions** provides EEZ geometries under **CC BY 4.0**. Retain source and license attribution and identify any adaptations. The ingest pipeline repairs invalid polygons and derives port intersections. [Marine Regions](https://www.marineregions.org/) · [CC BY 4.0](https://creativecommons.org/licenses/by/4.0/)
- **ProtectedSeas Navigator** supplies the 94 Brittany conservation contours on the public map and the attributes of sites whose contour is retained. Alex Driedger, Lead GIS Analyst, agreed by email on 21 August 2026 that Blue Intelligence and NAVIGUIDE may read the public Navigator API. That agreement covers NaviBoat. Contours with `contour_withheld` false are drawn. The 2,038 retained sites stay in `backend/app/data/mpa/withheld.json` as attributes only; their contours are not published. The client is the existing file `backend/app/clients/protectedseas.py`, blob `a75bd314a312de269237f034846d6c648a15addc`, copied as-is from BLUE-INTELLIGENCE-APP. The published API text is **CC BY 4.0**; cite Zetterlind et al. 2025, Scientific Data ([10.1038/s41597-025-05535-2](https://doi.org/10.1038/s41597-025-05535-2)). Keep the visible credit **ProtectedSeas Navigator** linking to [navigatormap.org](https://navigatormap.org). A withheld contour is stored and not requested again.
- **UNESCO World Heritage Marine Sites (v02, 2023)** are published by the Flanders Marine Institute (VLIZ) through Marine Regions under **CC BY 4.0**, DOI [10.14284/592](https://doi.org/10.14284/592). The snapshot keeps the 50 site polygons and drops the buffer parts.
- **EEA marine Natura 2000** geometries are not included. On 7 December 2026 the dataset pages answered HTTP 503, and the [EEA legal notice](https://www.eea.europa.eu/en/legal-notice) (modified 2 July 2026) licenses EEA-owned website content as CC BY 4.0 unless a dataset states otherwise. That notice does not identify a redistribution licence for these geometries.
- Additional partner datasets retain their upstream terms. [Blue Intelligence data sources](https://github.com/Berry-Mappemonde/blue-intelligence-partner-api/blob/main/DATA_SOURCES.md)
