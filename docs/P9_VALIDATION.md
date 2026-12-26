# P9 release validation

Validated in the NaviBoat Codex Cloud environment on 4 December 2026. The branch `codex/p9-hardening-submission` starts at `930ed0dafc2842968e436ec8787b422e148d6e10`, the P8 merge in `origin/main`.

## Release gate

| Check | Observed result |
| --- | --- |
| `python -m alembic heads` | One head, `f83a91bc56d2`. Fresh PostgreSQL/PostGIS databases upgraded to the head. The largest test catalogue included 31,780 ingested marinas and 285 EEZs. |
| `ruff check .`, `ruff format --check .`, `mypy app` | Passed. Ruff checked formatting for 108 files. mypy checked 77 source files. |
| `python -m pytest --cov=app --cov-report=term-missing` | **142 passed**, **82%** branch-aware coverage on PostgreSQL 17.12 and PostGIS 3.5. The P4 performance check used a separate imported catalogue. The test runner reported dependency deprecation warnings. |
| `npm run lint`, `npm run typecheck`, `npm run test -- --run`, `npm run build` | Passed. **31 tests in six Vitest files**. |
| Chromium/Playwright | **33 distinct scenarios passed** on the Vite production build and PostgreSQL/PostGIS. The main and account-fixture runs passed 27 and four scenarios respectively. The remaining two passed separately with a 90-second timeout on fresh fixtures after reaching the 30-second limit. |
| Observability | An OTLP HTTP receiver decoded the FastAPI and SQLAlchemy spans from one catalogue read. They shared a trace ID, the HTTP span matched the response’s `X-Request-ID`, and its attributes excluded the probe query value. With no collector, the app uses its structured request log and skips tracing setup. Disabling FastAPI’s automatic telemetry enables this behavior with OpenTelemetry 1.46 on the GitHub runners. |
| Security and quotas | FastAPI tests verified production secret rejection, request/log correlation, wildcard health preflight, and independent limits for public reads, vector tiles and malformed LLM attempts. Existing PostgreSQL tests verified atomic LLM quota reservation across connections and budget rejection before provider contact. |
| OAWC tooling | `build_network.mjs --check` passed at upstream revision `c670081c4b15610d68901e3ff648e5ae03ad7e6f`. `check_partner.mjs` passed for NaviBoat and both locally served partner checkouts. |
| Compose and Render | `docker compose -f docker-compose.prod.yml config --quiet` passed. `render.yaml` passed the published Render JSON Schema. Account-level Render validation requires a configured workspace. [Render schema](https://render.com/schema/render.yaml.json) |
| Docker packaging | Both images built with the Cloud proxy CA mounted as a build secret for package installation. The unprivileged Nginx container passed its smoke checks. The API entrypoint ran directly in Cloud and migrated and seeded a fresh PostGIS database. The Docker VFS storage limit blocked the backend container launch and unpacking the PostGIS image for an all-container Compose run. |
| Secret scan | `git grep` found no private key headers or high-confidence provider and GitHub token formats in the staged tree. Credential-like matches included the development and test values, the isolated PostGIS CI URL and the upstream browser bundle’s redaction placeholder. |

## Live HTTP and security headers

GET and OPTIONS preflight used `Origin: https://caller.example`. Preflights requested `GET` and `content-type`. The frontend listened on `localhost:5173` and proxied `/api` to FastAPI on `localhost:8021`, with the PostgreSQL/PostGIS browser catalogue. The Cloud host reserves port 8000 for a system service.

| URL | GET status | OPTIONS status | CORS origin for both |
| --- | --- | --- | --- |
| `http://localhost:8021/api/health` | `HTTP/1.1 200 OK` | `HTTP/1.1 204 No Content` | `*` |
| `http://localhost:5173/agent-manifest.json` | `HTTP/1.1 200 OK` | `HTTP/1.1 204 No Content` | `*` |
| `http://localhost:5173/links.json` | `HTTP/1.1 200 OK` | `HTTP/1.1 204 No Content` | `*` |
| `http://localhost:5173/site-actions.js` | `HTTP/1.1 200 OK` | `HTTP/1.1 204 No Content` | `*` |

The requested headers from FastAPI’s `curl -i` GET at 10:37 EST follow. OPTIONS returned the same policy and CORS values and its own request ID.

```http
HTTP/1.1 200 OK
x-request-id: b0f917eeac474c5dab59224b5fd6fb91
x-content-type-options: nosniff
referrer-policy: strict-origin-when-cross-origin
permissions-policy: camera=(), microphone=(), geolocation=(), payment=(), usb=()
content-security-policy: default-src 'none'; base-uri 'none'; frame-ancestors 'none'; form-action 'none'
access-control-allow-origin: *
access-control-allow-methods: GET, HEAD, OPTIONS
access-control-allow-headers: *
```

All six frontend responses returned these exact `curl -i` policy and CORS values. The bridge page permits HTTP(S) callers to frame it. The sandbox worker allows its blob module and denies network connections.

```http
X-Content-Type-Options: nosniff
Referrer-Policy: strict-origin-when-cross-origin
Permissions-Policy: camera=(), microphone=(), geolocation=(), payment=(), usb=()
Content-Security-Policy: default-src 'none'; base-uri 'none'; object-src 'none'; script-src 'self'; style-src 'self' 'unsafe-inline'; img-src 'self' data: blob: https://tile.openstreetmap.org https://*.tile.openstreetmap.org; font-src 'self'; connect-src 'self' https://api.naviguide.fr https://api.blueintelligence.online https://api.otari.ai; worker-src 'self'; frame-src 'self' https://api.naviguide.fr https://api.blueintelligence.online; frame-ancestors 'none'; form-action 'self'
Access-Control-Allow-Origin: *
Access-Control-Allow-Methods: GET, HEAD, OPTIONS
Access-Control-Allow-Headers: *
```

The unprivileged Nginx image also served the built page, discovery artifacts, bridge, and runtime with HTTP 200, returned HTTP 204 for the manifest preflight, and proxied the health check to FastAPI. Its sandbox response contained `script-src blob:; connect-src 'none'; worker-src 'none'`.

## Keyless walkthrough and OAWC interoperability

Chromium loaded the Leaflet map and vector data, filtered Mode A voyage legs, and received the result from the deterministic inference route. It declined a NAVIGUIDE consent prompt and observed zero partner requests. NaviBoat then returned an integer-cent quote with the EUR 0.01 fee and recorded a simulated reservation only after the visitor confirmed it. A new consent approval loaded the partner network and its bridge, which read NAVIGUIDE’s expedition summary. The unlisted origin received zero requests. The walkthrough observed **zero CSP violations** and made **17 inference calls** with the default 20-per-minute inference quota. Every inference request omitted visitor authorization.

Cloud egress required a controlled raster response at the allowlisted OpenStreetMap URL. The approved NAVIGUIDE HTTPS browser origin was routed to the real local partner checkout for its manifest, network, bridge and API response. The NaviBoat inference, quote and booking calls used the actual local backend. The P8 BYOK cases used a synthetic Otari credential and controlled model responses.

| Profile 0.2 Section 6 check | Chromium evidence |
| --- | --- |
| 1. Local multi-agent graph | The front agent delegated the live catalogue read to its offers specialist. |
| 2. Publisher-funded and BYOK | The keyless graph used the publisher endpoint, and the BYOK tests switched to Otari and back after reload. |
| 3. Grounded reads and confirmed mutation | Reads came from the local API. Cancellation sent zero writes, approval sent one idempotent write, and the third-party caller used NaviBoat’s confirmation window. |
| 4. Named cross-origin composition | The NAVIGUIDE and Blue Intelligence tests enforced consent on the exact approved HTTPS origins. The keyless test used the NAVIGUIDE bridge and a real partner summary from the local checkout. |
| 5. Credential boundaries | The synthetic visitor credential went only to Otari. The test checked peer requests, cookies, browser storage and redirection behavior. |
| 6. Private context | The peer received the approved public question. Earlier messages, browser session data and explicit private context were absent from the peer call. |
| 7. Fail-closed behavior | Chromium covered an unlisted origin, an invalid graph, a cycle, repeated peer calls, quota exhaustion, upstream failure and an unknown reservation outcome. |

## Partner HTTPS status

`scripts/verify_partners.sh` used GET and OPTIONS on both public manifests. The Curl transfers returned status `000` with a Cloud proxy `CONNECT` response of `403`. Direct resolution was unavailable and Node reported `EAI_AGAIN` for both names. The public HTTPS, CORS and network checks remain open. The locally served NAVIGUIDE and Blue Intelligence manifests and graphs passed the upstream checker. The Bash verifier also passed against the local NAVIGUIDE checkout over HTTPS with a trusted test certificate. All four manifest and graph GET/OPTIONS responses returned HTTP 200 and wildcard CORS.

| Named network | Local checkout | Public DNS/TLS and CORS |
| --- | --- | --- |
| `https://api.naviguide.fr/naviguide_partner` | Manifest, graph, links and read-only bridge passed. | Cloud DNS failure and proxy denial. |
| `https://api.blueintelligence.online/blue_intelligence_partner` | Manifest, graph, links and read-only bridge passed. | Cloud DNS failure and proxy denial. |

## Boat-rental and charter marketplace audit

| Capability | Evidence and scope |
| --- | --- |
| Map-first search | Desktop and mobile Leaflet cases exercised clusters, zoom, individual ports, route overlays and navigation history. Applying offer filters refreshed results for the typed catalogue (`bareboat`, `skippered_charter`, `cabin`, and `voyage_leg`). Schedule and berth filters apply to leg inventory. |
| Vessel and listing sheet | P3 browser verification covered vessel name and flag, optional length, cabins and capacity, home/departure port, and current NUC, liability insurance and professional skipper verification. The public response selects display fields for a vessel and omits administrative records. Seeded declarations are labeled as samples. |
| Calendar and inventory | The P6 browser checked that adjacent whole-boat dates are available and overlapping dates disable submission. The final booking transaction enforces non-overlap per listing, including concurrent requests. Cabins and voyage legs use berth inventory. |
| Quote and separate deposit | P6 verified a cost-plus-one-cent quote and a separate Mode B deposit authorization and release. Mode A exercised the capped cash box with no deposit. |
| Commercial contract and weather | P7 exercised guest and host signatures for Mode B, a BMS notice that voided the authorization, and an official government warning that refunded captured funds. |
| Condition reporting and reviews | P7 verified photo check-in and check-out, participant access, and reviews from both sides after completion. Reviews are available to the booking participants. |
| Simulated escrow and payout | P6 exercised authorization, scheduled capture, arrival, payout, deposit release and the simulated VAT invoice. P7 exercised the cancellation and refund paths. |
| Branding | The application source and built marketplace were scanned for competitor names and branding. They display NaviBoat, the named partner integrations and required data/software attributions. |

The Berry-Mappemonde expedition plans 17 stopovers over approximately 39,300 nautical miles. No vessel has been acquired yet. The expedition will depart after a vessel is acquired. No date has been set. Crew berths and cabins are priced on request. The map shows an illustrative planning route. Availability remains unconfirmed.

## Reproduction

Use one fresh migrated database for pytest and a separate imported catalogue for the P4 performance check. Create fresh browser databases for writes and the publishing/participant fixtures. [PostGIS catalogue setup](P4_VALIDATION.md#reproduction) · [Browser participant fixtures](P7_VALIDATION.md#reproduction)

```sh
cd backend
python -m alembic heads
python -m alembic upgrade head
ruff check .
ruff format --check .
mypy app
python -m pytest --cov=app --cov-report=term-missing
```

Serve the built app on port 5173 and point it at the FastAPI instance for the browser catalogue. Run `p3-publishing.spec.ts` and `p7-trust-safety.spec.ts` against a separately seeded backend with the P3 and P7 accounts. The other six spec files use the base demonstration catalogue. Set `P2_CHROMIUM_PATH` to your Chromium executable and `P2_UNAVAILABLE_TILES=1` in a restricted Cloud session. `P9_NAVIGUIDE_LOCAL_URL` substitutes the local NAVIGUIDE server for the approved HTTPS endpoint during the P9 browser check.

```sh
cd frontend
npm ci
npm run lint
npm run typecheck
npm run test -- --run
npm run build
NAVIBOAT_API_TARGET=http://127.0.0.1:8021 npm run preview -- --host 127.0.0.1 --port 5173 --strictPort
```

From the repository root with the upstream skill checkout pinned as in P8, replay the network checks. The public HTTPS verifier is safe to repeat.

```sh
node "$SKILL_DIR/scripts/build_network.mjs" frontend/public/naviboat.hocon --manifest frontend/public/agent-manifest.json --check
node "$SKILL_DIR/scripts/check_partner.mjs" http://localhost:5173/naviboat
scripts/verify_partners.sh
```

## Human deployment and submission

1. Deploy the NAVIGUIDE and Blue Intelligence partner APIs. Add the provider-specified DNS CNAME or A records for `api.naviguide.fr` and `api.blueintelligence.online`. Once public TLS is ready, rerun the Bash and Node checks from a network that reaches both hosts.
2. Apply the NaviBoat deployment configuration, provision the production JWT secret and enable demonstration seeding on the challenge database. Confirm the public app and partner consent path on the deployed origins.
3. Record the **human-presented video under two minutes**. Show the world map and filters, find a Mode A leg, review the partner consent, display the one-cent quote, approve a demo reservation, then approve a public partner call and show an unlisted-origin refusal.
4. Submit on Devpost before **11 January 2027 at 11:00 EST**.
