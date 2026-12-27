import { appendFile } from "node:fs/promises";
import { expect, test, type BrowserContext, type Request } from "@playwright/test";

// Fails a test if the page (or any page it opens) sends a request to the live NaviBoat API.
export const liveApi = /^https?:\/\/naviboat-api\.onrender\.com(?=[/:?#]|$)/;

interface Guard {
  hits: string[];
  rerouted: string[];
  seen: Request[];
  handled: Set<Request>;
}

async function watch(context: BrowserContext, guard: Guard, local?: string) {
  if (local) {
    // The bundle's API origin is the local copy; cross-origin partner callers need CORS headers from it.
    await context.route(`${local}/api/**`, async route => {
      const origin = route.request().headers().origin;
      if (!origin || origin === local) return route.fallback();
      const cors = { "access-control-allow-origin": origin, "access-control-allow-headers": "*", "access-control-allow-methods": "GET, POST, OPTIONS" };
      if (route.request().method() === "OPTIONS") return route.fulfill({ status: 204, headers: cors });
      const response = await route.fetch();
      return route.fulfill({ response, headers: { ...response.headers(), ...cors } });
    });
  }
  context.on("request", request => {
    if (liveApi.test(request.url())) guard.seen.push(request);
  });
  await context.route(liveApi, async route => {
    const request = route.request();
    guard.handled.add(request);
    if (!local) {
      guard.hits.push(request.url());
      return route.abort("blockedbyclient");
    }
    // Test-only: serve the hard-coded live publisher URL from the LOCAL API copy instead.
    const cors = {
      "access-control-allow-origin": request.headers().origin || "*",
      "access-control-allow-headers": "*",
      "access-control-allow-methods": "GET, POST, OPTIONS",
    };
    if (request.method() === "OPTIONS") return route.fulfill({ status: 204, headers: cors });
    guard.rerouted.push(request.url());
    const response = await route.fetch({ url: request.url().replace(liveApi, local) });
    return route.fulfill({ response, headers: { ...response.headers(), ...cors } });
  });
}

// Live requests that reached the network: a real server address, or a failure the guard did not cause.
async function networkHits(guard: Guard) {
  const hits = [...guard.hits];
  for (const request of guard.seen) {
    if (guard.handled.has(request)) continue;
    const response = await request.response().catch(() => null);
    if (response ? await response.serverAddr() : request.failure()) hits.push(request.url());
  }
  return hits;
}

export function guardLiveApi(options: { serveFromLocal?: boolean } = {}) {
  const base = new URL(process.env.P2_BASE_URL || "http://127.0.0.1:5173");
  if (!["localhost", "127.0.0.1", "[::1]"].includes(base.hostname)) {
    throw new Error("Use a loopback test server with disposable storage for browser simulations.");
  }
  const local = options.serveFromLocal ? base.origin : undefined;
  const guard: Guard = { hits: [], rerouted: [], seen: [], handled: new Set() };
  test.beforeEach(async ({ context }) => {
    guard.hits = [];
    guard.rerouted = [];
    guard.seen = [];
    guard.handled = new Set();
    await watch(context, guard, local);
  });
  test.afterEach(async () => {
    const hits = await networkHits(guard);
    if (process.env.LIVE_GUARD_LOG) {
      const title = test.info().titlePath.join(" › ");
      await appendFile(process.env.LIVE_GUARD_LOG, `${title}\tlive=${hits.length}\tserved-locally=${guard.rerouted.length}\n`);
    }
    expect(hits, "requests sent to https://naviboat-api.onrender.com").toEqual([]);
  });
  return (context: BrowserContext) => watch(context, guard, local);
}
