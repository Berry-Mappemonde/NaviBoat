# P8 Open Agentic Web validation

P8 branches from `47650af2e80a602ce41a23f7c7de0ebf4decf82a`, the P7 follow-up merge (PR #17). The normative baseline is MVP Profile 0.2 at `fd872b9221aeb8ff762b75a5badbf84b23c133cc`. The specification revision predates the `agentify-website` skill. The runtime, compiler, and partner checker come from the same upstream skill revision, `c670081c4b15610d68901e3ff648e5ae03ad7e6f`. A recursive diff verified the vendored runtime against upstream. [Pinned specification](https://github.com/cognizant-ai-labs/agentic-web/blob/fd872b9221aeb8ff762b75a5badbf84b23c133cc/docs/worldwide_agentic_web_mvp_spec.md) · [Pinned skill](https://github.com/cognizant-ai-labs/agentic-web/tree/c670081c4b15610d68901e3ff648e5ae03ad7e6f/skills/agentify-website)

## Published network and site actions

A calling site identifies the network as `<NaviBoat origin>/naviboat`. It reads the manifest, loads `naviboat.network.json`, and runs `naviboat_front` and its offers, voyages, and compliance specialists in the browser. The generated JSON uses Neuro SAN `commondefs` substitutions resolved within the graph by the runtime. It has no HOCON includes or environment substitutions.

| Action | Effect | NaviBoat endpoint |
| --- | --- | --- |
| `search_offers` | Read | `GET /api/offers` |
| `get_offer` | Read | `GET /api/offers/{id}` |
| `check_compliance` | Read | `GET /api/offers/{id}/compliance` |
| `list_voyage_legs` | Read | `GET /api/voyages/{id}` or the Berry-Mappemonde showcase |
| `quote_price` | Read | Offer checkout basis plus `GET /api/pricing/preview` |
| `get_port_context` | Read | `GET /api/geo/ports/{id}/context` |
| `reserve_demo` | Irreversible simulation | `POST /api/bookings/demo` |

The action bridge shares the six public reads with every caller. The two configured HTTPS partner origins can also open the NaviBoat confirmation window for a simulated reservation. The demo request contains only the offer, its legal mode, the quantity, any applicable dates, and the reviewed total. The backend locks the offer, checks eligibility and legal mode, rechecks the quoted total and records the result under the idempotency key. The [Mode A assistant example](DEMO_OPERATIONS.md) records an independent simulated reservation. Mode B retains its charter booking and escrow flow. The booking receipt contains a simulation reference and omits the booking access token. A lost response stays unknown and blocks further demo attempts in the same tab. No real payment occurs.

The runtime uses origin-level `allowed_peers` for its protocol check. `peer_policy.allowed_peers` and `links.json` additionally record the exact named network URLs. NaviBoat's host adapter enforces those exact URLs, shows the full public question before contact, and rejects redirects and undeclared peer code. It exposes reads from an approved peer's own bridge. Peer inference uses the caller's router and receives only the approved question. NaviBoat passes an empty private context to peers. The map, marketplace session, and visitor credentials stay outside the peer invocation.

## Publisher inference and BYOK

The publisher endpoint accepts `POST /api/agent/llm` and the runtime's OpenAI-compatible `POST /api/agent/llm/chat/completions`. Set `NAVIBOAT_AGENT_PROVIDER_KEY` in the backend environment for real publisher-funded inference. `NAVIBOAT_AGENT_PROVIDER_URL` and `NAVIBOAT_AGENT_PROVIDER_MODEL` configure the fixed upstream. Defaults target Otari and the model published by the manifest. The keyless fallback handles basic offer and voyage reads with deterministic tool calls. The publisher proxy obtains a bounded upstream completion and encodes it as SSE for the browser. Direct Otari BYOK uses the provider's stream.

The gateway reserves budget before contacting the provider. PostgreSQL and SQLite upserts keep reservations atomic. The limits reset on UTC minute or day boundaries. Defaults are 20 requests per IP per minute, 150 requests and 1.5 million reserved tokens per IP per day, and 1,000 requests and 10 million reserved tokens site-wide per day. Set `NAVIBOAT_AGENT_IP_MINUTE_REQUESTS`, `NAVIBOAT_AGENT_IP_DAY_REQUESTS`, `NAVIBOAT_AGENT_IP_DAY_TOKENS`, `NAVIBOAT_AGENT_DAY_REQUESTS`, and `NAVIBOAT_AGENT_DAY_TOKENS` to change the limits. Token reservations count the UTF-8 prompt and tool schema bytes, framing headroom, and the full 768-token output cap. A limit response includes a stable code, scope, and retry time. Use a trusted reverse proxy that overwrites forwarded IP headers, or let Uvicorn use the direct connection address.

The in-page settings keep the visitor key in tab memory and send it as authorization only to the fixed Otari endpoint. Saving settings starts a new assistant conversation, and reloading returns to publisher-funded inference. Both inference routes reject redirects. The browser checks a redirected Otari response without forwarding the visitor prompt. The publisher proxy rejects visitor authorization headers. NaviBoat's browser integration uses the vendored engine and SSE decoder without invoking its persistent BYOK profile interface.

## Section 6 evidence

| Check | Evidence |
| --- | --- |
| 1. Local multi-agent graph | Build checker and real browser execution show `naviboat_front` delegating to `offers_specialist`. |
| 2. Publisher-funded and BYOK routers | Browser uses the keyless local proxy, switches to Otari using a test credential, then returns to the publisher route after reload. Backend tests cover server-owned credentials. |
| 3. Grounded read and confirmed mutation | Browser reads live local API data. Cancelling sends no write. Approval sends one idempotent demo write and displays the receipt. An injected lost response stays unknown. A separate caller origin uses the exported read and opens NaviBoat's confirmation window for a Mode B demo. |
| 4. Exact named cross-origin composition | Chromium tests exercise both approved origins with CORS-enabled artifacts intercepted at their exact HTTPS URLs. The live checker passed against both partner repositories served locally. |
| 5. Router-only credential disclosure | Browser request capture verifies the synthetic key goes to Otari only, the partner router declaration is ignored, and the key is absent from cookies and browser storage. |
| 6. Private context filtering | Browser checks cover prior conversation, session storage, and explicit `slyData`. The peer model receives only the approved public question. |
| 7. Fail-closed behavior | Browser scenarios cover an invalid graph, a composition cycle, repeated peer calls over budget, unlisted origins, upstream failure, quota rejection, and an ambiguous booking response. |

The selected Cloud environment could not resolve `api.naviguide.fr` or `api.blueintelligence.online` (`EAI_AGAIN`). The HTTPS partner checks therefore remain unverified. Chromium uses a synthetic Otari key and controlled completions for deterministic BYOK testing. The backend publisher integration uses an HTTP provider test double. These checks do not require live provider credentials.

## Cloud results

| Check | Result |
| --- | --- |
| Alembic, Ruff, mypy | One migration head, `f83a91bc56d2`. The disposable PostgreSQL databases upgraded and backend lint, formatting, and typing passed. |
| `python -m pytest` | 139 passed on PostgreSQL/PostGIS, including the separately imported P4 performance catalogue. |
| Frontend | ESLint, TypeScript, 31 Vitest tests, and the Vite production build passed. |
| Playwright | 13 scenarios passed against the Vite production preview and real local NaviBoat API. |
| Network and CORS | `build_network --check` passed. `check_partner` passed for NaviBoat and the two locally served partner checkouts. GET and OPTIONS with wildcard CORS passed on FastAPI, Vite dev, and Vite preview. The upstream generated runtime bundle retains its original whitespace. |

## Reproduce

Use disposable PostgreSQL/PostGIS databases for pytest and the browser. Pytest resets its database. The existing P4 catalogue performance test uses a separate migrated database populated from the Blue Intelligence snapshot via `python -m app.ingest.blue_intelligence` and selected with `NAVIBOAT_P4_CATALOG_URL`.

```sh
cd backend
python -m alembic upgrade head
ruff check .
mypy app
python -m pytest
```

Seed a migrated browser-only database, then run FastAPI and Vite in separate terminals. A fresh database gives the two browser booking scenarios available demo berths.

```sh
cd backend
python -m alembic upgrade head
python -m app.seed.run_seed
python -m uvicorn app.main:app --host 127.0.0.1 --port 8020
```

```sh
cd frontend
npm ci
npm run lint
npm run typecheck
npm run test -- --run
npm run build
NAVIBOAT_API_TARGET=http://127.0.0.1:8020 npm run preview -- --host 127.0.0.1 --port 5183
```

```sh
cd frontend
P2_BASE_URL=http://127.0.0.1:5183 P2_CHROMIUM_PATH=/usr/bin/chromium \
  npm run test:e2e -- p8-agentic.spec.ts
```

Point `SKILL_DIR` at the pinned upstream `skills/agentify-website` directory. From the NaviBoat repository root, rebuild or verify the public files and check the peer bundles.

```sh
node "$SKILL_DIR/scripts/build_network.mjs" frontend/public/naviboat.hocon --manifest frontend/public/agent-manifest.json
node "$SKILL_DIR/scripts/build_network.mjs" frontend/public/naviboat.hocon --manifest frontend/public/agent-manifest.json --check
diff -qr "$SKILL_DIR/runtime" frontend/public/runtime
node "$SKILL_DIR/scripts/check_partner.mjs" http://127.0.0.1:5183/naviboat
node "$SKILL_DIR/scripts/check_partner.mjs" https://api.naviguide.fr/naviguide_partner --origin http://127.0.0.1:5183
node "$SKILL_DIR/scripts/check_partner.mjs" https://api.blueintelligence.online/blue_intelligence_partner --origin http://127.0.0.1:5183
```

Local Vite dev, Vite preview, and FastAPI serve the manifest, links, action module, network JSON, bridge and runtime with `Access-Control-Allow-Origin: *` and preflight support. A separate static host must serve these headers for the same public paths, route `/api` to FastAPI, and let cooperating sites frame `/bridge/action-bridge.html`.
