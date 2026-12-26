import { expect, test, type Page } from "@playwright/test";
import { guardLiveApi } from "./live-guard";

// Even the production bundle must send simulated bookings and inference to the local copy.
guardLiveApi({ serveFromLocal: true });

const naviguide = "https://api.naviguide.fr";
const expeditionOffer = "offer-berry-leg-01";
const demoOffer = "offer-leg-med-modea";
const pixel = Buffer.from(
  "iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAQAAAC1HAwCAAAAC0lEQVR42mP8/x8AAwMCAO+jE2EAAAAASUVORK5CYII=", "base64",
);

async function send(page: Page, text: string) {
  await page.getByRole("textbox", { name: "Message", exact: true }).fill(text);
  await page.getByRole("button", { name: "Send", exact: true }).click();
}

test("production CSP permits the map, keyless runtime, consent, quote and confirmed demo booking", async ({ page, context, request }) => {
  test.setTimeout(120_000);
  const origin = new URL(process.env.P2_BASE_URL || "http://127.0.0.1:5173");
  expect(["localhost", "127.0.0.1", "[::1]"]).toContain(origin.hostname);
  const policy = (await request.get("/")).headers()["content-security-policy"];
  expect(policy).toContain("script-src 'self';");
  expect(policy).not.toContain("unsafe-eval");
  expect((await request.get("/runtime/sandbox-worker.js")).headers()["content-security-policy"])
    .toContain("script-src blob:; connect-src 'none'; worker-src 'none'");
  expect((await request.get("/bridge/action-bridge.html")).headers()["content-security-policy"])
    .toContain("frame-ancestors http: https:");

  const violations: string[] = [];
  await context.exposeBinding("p9CspViolation", (_, directive: string) => violations.push(directive));
  await context.addInitScript(() => {
    const report = (window as Window & { p9CspViolation?: (directive: string) => void }).p9CspViolation;
    window.addEventListener("securitypolicyviolation", event => report?.(event.violatedDirective));
  });
  page.on("console", message => {
    if (/content security policy/i.test(message.text())) violations.push(message.text());
  });

  let tileRequests = 0;
  const partnerPaths: string[] = [];
  const partnerSummaries: unknown[] = [];
  const modelAuth: (string | undefined)[] = [];
  let unlistedRequests = 0;
  let bookings = 0;
  page.on("request", outgoing => {
    const url = new URL(outgoing.url());
    if (url.origin === naviguide) partnerPaths.push(url.pathname);
    if (url.hostname === "unlisted.example") unlistedRequests++;
    if (url.pathname.startsWith("/api/agent/llm") && outgoing.method() === "POST") {
      modelAuth.push(outgoing.headers().authorization);
      for (const message of outgoing.postDataJSON().messages) {
        if (message.role === "tool" && message.name === "website_get_voyage_summary") {
          partnerSummaries.push(JSON.parse(message.content).result);
        }
      }
    }
    if (url.pathname === "/api/bookings/demo") bookings++;
  });
  if (process.env.P2_UNAVAILABLE_TILES === "1") {
    await context.route(/https:\/\/(?:[abc]\.)?tile\.openstreetmap\.org\//, route => {
      tileRequests++;
      return route.fulfill({ contentType: "image/png", body: pixel });
    });
  }
  const partner = process.env.P9_NAVIGUIDE_LOCAL_URL;
  if (partner) {
    // Keep the exact browser origin and policy, with the checked-out peer serving its real files and API.
    await context.route(`${naviguide}/**`, async route => {
      const url = new URL(route.request().url());
      const response = await route.fetch({
        url: new URL(url.pathname + url.search, partner).href,
        maxRedirects: 0,
      });
      await route.fulfill({ response });
    });
  }

  const loadedTile = page.waitForResponse(response =>
    /(?:[abc]\.)?tile\.openstreetmap\.org/.test(new URL(response.url()).hostname) && response.ok());
  await page.goto("/");
  await expect(page.locator(".leaflet-container")).toBeVisible();
  await loadedTile;
  await expect(page.locator(".leaflet-tile-loaded").first()).toBeVisible();
  if (process.env.P2_UNAVAILABLE_TILES === "1") expect(tileRequests).toBeGreaterThan(0);
  await page.getByLabel("Offer type").selectOption("voyage_leg");
  await page.getByLabel("Legal mode").selectOption("co_navigation");
  await page.getByRole("button", { name: "Apply filters" }).click();
  await expect(page.getByRole("region", { name: "Explore offers" }).getByText(/Berry-Mappemonde — leg 1 crew berth/))
    .toBeVisible();

  await page.getByRole("button", { name: "Agentic Assistant", exact: true }).click();
  await expect(page.getByText("NaviBoat-funded inference", { exact: true })).toBeVisible();
  const log = page.getByRole("log", { name: "Assistant messages" });
  const localCompletion = page.waitForResponse(response =>
    response.url().endsWith("/api/agent/llm/chat/completions"));
  await send(page, "Search Mode A voyage legs");
  expect((await localCompletion).headers()["x-nsdeploy-llm-route"]).toBe("rules");
  await expect(log.getByText(expeditionOffer, { exact: false })).toBeVisible();

  await send(page, "Ask NAVIGUIDE for the published expedition summary");
  const contact = page.getByRole("dialog", { name: "Contact NAVIGUIDE?" });
  await expect(contact).toContainText("Read the published Berry-Mappemonde expedition summary.");
  expect(partnerPaths).toEqual([]);
  await contact.getByRole("button", { name: "Decline contact" }).click();
  await expect(log.getByText(/declined to contact/)).toBeVisible();
  expect(partnerPaths).toEqual([]);

  await send(page, `Quote ${demoOffer} for 1 seat`);
  await expect(log.getByText(/estimated PSP fee \+ EUR 0\.01 NaviBoat fee/)).toBeVisible();
  await send(page, `Reserve demo ${demoOffer} for 1 seat`);
  const review = page.getByRole("dialog").filter({ hasText: "Review demo reservation" });
  await expect(review).toContainText("No payment");
  expect(bookings).toBe(0);
  const booking = page.waitForResponse(response => response.url().endsWith("/api/bookings/demo"));
  await review.getByRole("button", { name: "Confirm actions" }).click();
  expect(await (await booking).json()).toMatchObject({
    offer_id: demoOffer, legal_mode: "co_navigation", simulation: true, status: "confirmed",
  });
  await expect(log.getByText(/Demo reservation confirmed/)).toBeVisible();
  await expect(log.getByText(/Demo booking receipt/)).toBeVisible();
  expect(bookings).toBe(1);

  await send(page, "Ask NAVIGUIDE for the published expedition summary");
  await expect(contact).toBeVisible();
  expect(partnerPaths).toEqual([]);
  await contact.getByRole("button", { name: "Allow this contact" }).click();
  await expect(log.getByText(/NAVIGUIDE · illustrative planning route.*17 stopovers over approximately 39,300 nautical miles/)).toBeVisible();
  expect(partnerSummaries).toContainEqual({
    planned_route_note: "illustrative planning route", routed_distance_nm: expect.any(Number),
    naviboat_expedition_summary: expect.stringContaining("after a vessel is acquired"),
    planned_stopovers: 17,
  });
  expect(partnerPaths).toEqual(expect.arrayContaining([
    "/agent-manifest.json", "/naviguide_partner.network.json", "/api/voyage/summary",
  ]));

  await send(page, "Ask https://unlisted.example/other about the route");
  await expect(log.getByText(/Peer policy refused this destination/)).toBeVisible();
  expect(unlistedRequests).toBe(0);
  expect(modelAuth.length).toBeGreaterThan(0);
  expect(modelAuth.length).toBeLessThanOrEqual(20);
  expect(modelAuth.every(value => value === undefined)).toBe(true);
  expect(violations).toEqual([]);
});
