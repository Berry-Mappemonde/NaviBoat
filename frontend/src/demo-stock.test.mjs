import { afterEach, expect, it, vi } from "vitest";
import { reviewDemo } from "../public/site-actions.js";

const offer = {
  id: "offer-leg-med-modea", title: "Co-navigation", catalog_kind: "example",
  legal_mode: "co_navigation", offer_type: "voyage_leg", has_host: false,
  is_active: true, price_on_request: false, checkout_base_amount_cents: 3800,
};
const args = {
  offer_id: offer.id, legal_mode: offer.legal_mode, seats_requested: 1, expected_total_amount_cents: 3936,
};

afterEach(() => vi.unstubAllGlobals());

it("labels the Mode A example and only reads data during review", async () => {
  const fetch = vi.fn().mockResolvedValueOnce(Response.json(offer))
    .mockResolvedValueOnce(Response.json({
      base_amount_cents: 3800, psp_fee_cents: 135, naviboat_fee_cents: 1, total_amount_cents: 3936,
    }));
  vi.stubGlobal("fetch", fetch);
  const review = await reviewDemo(args);
  expect(review.description).toMatch(/Example .*Simulated reservation. No payment. Mode A .*Shared seats/);
  expect(fetch.mock.calls.map(([url]) => url)).toEqual([
    "/api/offers/offer-leg-med-modea", "/api/pricing/preview?base_amount_cents=3800",
  ]);
});

it.each([
  { change: { catalog_kind: "expedition", price_on_request: true } },
  { change: { has_host: true } }, { change: { is_active: false } },
  { change: { legal_mode: "commercial_charter" } }, { change: {}, seats: 4 },
])("refuses invalid Mode A simulations before requesting a quote %#", async ({ change, seats }) => {
  const fetch = vi.fn().mockResolvedValueOnce(Response.json({ ...offer, ...change }));
  vi.stubGlobal("fetch", fetch);
  expect(await reviewDemo({ ...args, seats_requested: seats ?? 1 })).toMatchObject({ ok: false });
  expect(fetch).toHaveBeenCalledTimes(1);
});
