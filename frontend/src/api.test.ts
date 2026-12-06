import { expect, it, vi } from "vitest";
import { fetchOffer, fetchOfferCompliance, fetchOffers, fetchPricing, fetchPricingCents } from "./api";
import { PRODUCTION_API_ORIGIN } from "./apiOrigin";
import { price } from "./test/fixtures";

it("keeps EUR and cents requests distinct and passes the caller's signal", async () => {
  const fetcher = vi.fn<typeof fetch>().mockImplementation(async () => Response.json(price));
  vi.stubGlobal("fetch", fetcher);
  const { signal } = new AbortController();
  await expect(fetchPricing(50, signal)).resolves.toEqual(price);
  await expect(fetchPricingCents(5000, signal)).resolves.toEqual(price);
  expect(fetcher.mock.calls).toEqual([
    ["/api/pricing/preview?base_amount_eur=50", { signal }],
    ["/api/pricing/preview?base_amount_cents=5000", { signal }],
  ]);
});

it("encodes offer IDs and query parameters", async () => {
  const fetcher = vi.fn<typeof fetch>().mockImplementation(async () => Response.json({}));
  vi.stubGlobal("fetch", fetcher);
  await fetchOffer("one & #");
  await fetchOfferCompliance("one & #");
  await fetchOffers({ offer_type: "bareboat", search: "Cádiz & sea" });
  expect(fetcher.mock.calls.map(([path]) => path)).toEqual([
    "/api/offers/one%20%26%20%23",
    "/api/offers/one%20%26%20%23/compliance",
    "/api/offers?offer_type=bareboat&search=C%C3%A1diz+%26+sea",
  ]);
});

it("reports HTTP and network failures", async () => {
  const fetcher = vi.fn()
    .mockResolvedValueOnce(Response.json({ detail: "Offer not found" }, { status: 404 }))
    .mockRejectedValueOnce(new TypeError("Failed to fetch"));
  vi.stubGlobal("fetch", fetcher);
  await expect(fetchOffer("missing")).rejects.toMatchObject({ status: 404, message: expect.stringContaining("Offer not found") });
  await expect(fetchPricingCents(5000)).rejects.toThrow("Check your connection and retry.");
});

it("uses the configured public API origin", async () => {
  const fetcher = vi.fn<typeof fetch>().mockImplementation(async () => Response.json([]));
  vi.stubGlobal("fetch", fetcher);
  vi.stubEnv("VITE_NAVIBOAT_API_ORIGIN", "https://naviboat-api.onrender.com/");
  try {
    await fetchOffers({});
    expect(fetcher.mock.calls[0][0]).toBe(`${PRODUCTION_API_ORIGIN}/api/offers`);
  } finally {
    vi.unstubAllEnvs();
    vi.unstubAllGlobals();
  }
});
