import { createRequire } from "node:module";
import { describe, expect, it, vi } from "vitest";

const load = createRequire(import.meta.url);
const { readActions, demoAction } = load("../public/site-actions.js");
const { registerActions: registerBridge } = load("../public/bridge/bridge-actions.js");
const { selectTopRouter, selectPeerRouter } = load("../public/runtime/engine.js");
const manifest = load("../public/agent-manifest.json");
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
    expect(publisher).toMatchObject({ baseUrl: "/api/agent/llm", publisherFunded: true });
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
});
