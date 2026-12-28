import { readFileSync } from "node:fs";
import { createRequire } from "node:module";
import { describe, expect, it, vi } from "vitest";

const load = createRequire(import.meta.url);
const { readActions, demoAction, planningSummary } = load("../public/site-actions.js");
const { registerActions: registerBridge } = load("../public/bridge/bridge-actions.js");
const { selectTopRouter, selectPeerRouter } = load("../public/runtime/engine.js");
const { visibleRouterError } = load("../public/router-error.js");
const { PRODUCTION_API_ORIGIN, bakeSiteActions, SITE_ACTIONS_ORIGIN_MARKER } = load("../api-origin.mjs");
const manifest = load("../public/agent-manifest.json");
const policy = load("../http-policy.json");
const links = load("../public/links.json");

const booking = { offer_id: "demo-offer", legal_mode: "co_navigation", seats_requested: 2,
  expected_total_amount_cents: 1980 };
const context = { requestId: "runtime-unique-id:0" };

describe("NaviBoat agent publication", () => {
  it("publishes one exact front agent with three specialists and two peer addresses", () => {
    const network = load("../public/naviboat.network.json");
    expect(network.tools.map(agent => agent.name)).toEqual([
      "naviboat_front", "offers_specialist", "voyages_specialist", "compliance_specialist",
    ]);
    expect(network.tools[0].tools).toContain("offers_specialist");
    expect(manifest.peer_policy.mode).toBe("closed");
    expect(manifest.peer_policy.allowed_peers).toEqual(links.networks.naviboat);
    expect(JSON.stringify(network)).not.toContain("${");
  });

  it("uses publisher inference until an Otari key is supplied, including for peers", () => {
    const publisher = selectTopRouter(manifest, "", "");
    expect(publisher).toMatchObject({
      baseUrl: "https://naviboat-api.onrender.com/api/agent/llm", publisherFunded: true,
    });
    expect(manifest.llm_router.base_url).not.toBe(manifest.llm_router.byok_router);
    const byok = selectTopRouter(manifest, "", "visitor-key");
    expect(byok).toMatchObject({ baseUrl: "https://api.otari.ai/api/v1", publisherFunded: false });
    expect(selectPeerRouter(publisher)).toMatchObject({ baseUrl: publisher.baseUrl });
    expect(selectPeerRouter(byok)).toMatchObject({ baseUrl: byok.baseUrl });
  });

  it("exports the six public reads and restricts cross-site demo reservations", () => {
    expect(readActions.map(action => action.name)).toEqual([
      "search_offers", "get_offer", "check_compliance", "list_voyage_legs", "quote_price", "get_port_context",
    ]);
    const register = vi.fn();
    registerBridge({ register });
    for (const [action] of register.mock.calls.slice(0, 6)) {
      expect(action).toMatchObject({ effect: "read", callerOrigins: ["*"], availability: "bridge" });
    }
    expect(register.mock.calls[6][0]).toMatchObject({
      effect: "irreversible",
      availability: "bridge",
      callerOrigins: manifest.allowed_peers,
      confirmsInWindow: true,
    });
  });

  it("keeps expedition enquiries out of quotes and demo availability", async () => {
    const enquiry = { id: "offer-berry-leg-01", catalog_kind: "expedition", has_host: false,
      price_on_request: true, base_amount_cents: 0, checkout_base_amount_cents: 0 };
    const fetch = vi.fn(async () => Response.json(enquiry));
    vi.stubGlobal("fetch", fetch);
    try {
      const get = readActions.find(action => action.name === "get_offer");
      const quote = readActions.find(action => action.name === "quote_price");
      const args = { offer_id: enquiry.id, seats_requested: 1 };
      expect(await get.execute(args, context)).toMatchObject({
        price_on_request: true, demo_eligible: false, base_amount_cents: null, checkout_base_amount_cents: null,
      });
      await expect(quote.execute(args, context)).rejects.toThrow("Price on request");
      expect(fetch.mock.calls).toHaveLength(2);
    } finally {
      vi.unstubAllGlobals();
    }
  });

  it("keeps the planning distance separate from expedition facts in model requests", async () => {
    const voyage = { planned_route_note: "illustrative planning route", planned_stopovers: 17,
      expedition_summary: "No date has been set." };
    vi.stubGlobal("fetch", vi.fn(async () => Response.json(voyage)));
    try {
      const summary = await planningSummary({
        computedRouteNm: 38624, officialTotalNm: 100, officialDeparture: "2030-01-01", crewSize: 8,
      });
      expect(summary).toEqual({
        planned_route_note: voyage.planned_route_note, routed_distance_nm: 38624,
        routed_distance_nm_label: "Length of the illustrative route on the map, in nautical miles",
        naviboat_expedition_summary: voyage.expedition_summary, planned_stopovers: 17,
      });
    } finally {
      vi.unstubAllGlobals();
    }
  });

  it("uses API cents and the checkout price basis for the requested number of seats", async () => {
    const fetch = vi.fn()
      .mockResolvedValueOnce(Response.json({ offer_type: "voyage_leg", legal_mode: "co_navigation",
        checkout_base_amount_cents: 950, currency: "EUR" }))
      .mockResolvedValueOnce(Response.json({ base_amount_cents: 1900,
        psp_fee_cents: 79, naviboat_fee_cents: 1, total_amount_cents: 1980 }));
    vi.stubGlobal("fetch", fetch);
    try {
      const quote = readActions.find(action => action.name === "quote_price");
      expect(await quote.execute({ offer_id: booking.offer_id, seats_requested: 2 }, context))
        .toMatchObject({ total_amount_cents: 1980, naviboat_fee_cents: 1, legal_mode: "co_navigation" });
      expect(fetch.mock.calls.map(call => call[0])).toEqual([
        "/api/offers/demo-offer", "/api/pricing/preview?base_amount_cents=1900",
      ]);
    } finally {
      vi.unstubAllGlobals();
    }
  });

  it("attaches an idempotency key, reports refusal and never retries ambiguous writes", async () => {
    const fetch = vi.fn().mockResolvedValueOnce(Response.json({ detail: "Quote changed." }, { status: 409 }))
      .mockRejectedValueOnce(new TypeError("Lost connection"));
    vi.stubGlobal("fetch", fetch);
    try {
      expect(demoAction.effect).toBe("irreversible");
      expect(await demoAction.execute(booking, context)).toEqual({ ok: false, reason: "Quote changed." });
      await expect(demoAction.execute(booking, context)).rejects.toThrow("outcome unknown");
      expect(fetch).toHaveBeenCalledTimes(2);
      expect(fetch).toHaveBeenLastCalledWith("/api/bookings/demo", expect.objectContaining({
        credentials: "omit", method: "POST", headers: expect.objectContaining({ "Idempotency-Key": context.requestId }),
      }));
    } finally {
      vi.unstubAllGlobals();
    }
  });

  it("prefixes site actions with the public API origin and shows a plain-text allowance", async () => {
    expect(manifest.llm_router.byok_router).toBe("https://api.otari.ai/api/v1");
    expect(manifest.llm_router.base_url).toBe(`${PRODUCTION_API_ORIGIN}/api/agent/llm`);
    expect(policy.page).toContain(PRODUCTION_API_ORIGIN);
    expect(policy.page).toContain("https://api.otari.ai");
    expect(policy.page).toContain("https://eu.api.otari.ai");
    expect(policy.bridge).toContain(PRODUCTION_API_ORIGIN);
    expect(policy.worker).toContain("connect-src 'none'");
    const source = readFileSync(load.resolve("../public/site-actions.js"), "utf8");
    expect(source).toContain(SITE_ACTIONS_ORIGIN_MARKER);
    const baked = bakeSiteActions(source, PRODUCTION_API_ORIGIN);
    expect(baked).toContain(`const BAKED_API_ORIGIN = ${JSON.stringify(PRODUCTION_API_ORIGIN)};`);
    expect(baked).not.toContain(SITE_ACTIONS_ORIGIN_MARKER);
    globalThis.NAVIBOAT_API_ORIGIN = "https://api.example.test/";
    const fetch = vi.fn().mockResolvedValue(Response.json([]));
    vi.stubGlobal("fetch", fetch);
    try {
      const search = readActions.find(action => action.name === "search_offers");
      await search.execute({}, {});
      expect(fetch.mock.calls[0][0]).toBe("https://api.example.test/api/offers?");
    } finally {
      delete globalThis.NAVIBOAT_API_ORIGIN;
      vi.unstubAllGlobals();
    }
    const allowance = "Today's free allowance is used up. Add your own Otari key.";
    expect(visibleRouterError(true, "text/plain; charset=utf-8", allowance, 429)).toBe(allowance);
    expect(visibleRouterError(true, "application/json", JSON.stringify({
      error: { code: "quota_exceeded" },
    }), 429)).toBe("quota_exceeded");
  });
});
