import { expect, test } from "@playwright/test";
import { guardLiveApi } from "./live-guard";

guardLiveApi();

const showcasePath = "**/api/voyages/showcase/berry-mappemonde";

test.beforeEach(async ({ page }) => {
  if (process.env.P2_UNAVAILABLE_TILES === "1") {
    await page.route(/https:\/\/(?:[abc]\.)?tile\.openstreetmap\.org\//, route => route.abort());
  }
});

for (const width of [1440, 390]) {
  test(`NAVIGUIDE illustrative planning route and on-request listings at ${width}px`, async ({ page }, info) => {
    await page.setViewportSize({ width, height: 900 });
    const invalidReads: string[] = [];
    page.on("request", request => {
      const { hostname, pathname } = new URL(request.url());
      if (hostname === "api.naviguide.fr" || (pathname.startsWith("/api/") && request.method() !== "GET")) {
        invalidReads.push(request.url());
      }
    });
    await page.goto("/?view=berry");
    const showcase = page.getByRole("region", { name: "Berry-Mappemonde showcase" });
    await expect(showcase.getByRole("button", { name: /^Leg \d+ ·/ })).toHaveCount(16);
    await expect(showcase.getByRole("button", { name: "Cabin on this stage" })).toHaveCount(16);
    await expect(showcase.getByText(/17 stopovers over approximately 39,300 nautical miles/)).toBeVisible();
    await expect(showcase.getByText(/Availability is unconfirmed/)).toBeVisible();
    await expect(showcase.getByText("NAVIGUIDE degraded mode")).toBeVisible();
    await expect(page.locator("path.voyage-route")).toHaveCount(16);
    await expect(page.locator("path.voyage-route-fallback")).toHaveCount(0);
    const leg = showcase.getByRole("button", { name: /Leg 11 · Mata-Utu/ });
    const [response] = await Promise.all([
      page.waitForResponse(/\/api\/voyages\/voyage-berry-mappemonde\/legs\/10$/),
      leg.click(),
    ]);
    expect(response.ok()).toBe(true);
    expect((await response.json()).route.coordinates.length).toBeGreaterThan(20);
    const detail = showcase.getByRole("region", { name: "Leg detail" });
    await expect(detail.getByText("Weather window")).toBeVisible();
    await expect(detail.getByText("Port-entry formalities")).toBeVisible();
    await expect(detail.getByText("Unavailable from NAVIGUIDE")).toHaveCount(2);
    const alerts = (await response.json()).mpa_eez_alerts;
    if (alerts.eez_source) await expect(detail.getByText(alerts.eez_source)).toBeVisible();
    else await expect(detail.getByText("Crossing data unavailable").first()).toBeVisible();
    await expect(detail.getByText("MPA alerts")).toBeVisible();
    await expect(detail.getByText("No linked offer")).toHaveCount(0);
    await expect(showcase.getByTestId("price-on-request")).toHaveText("On request");
    await expect(showcase.getByTestId("open-checkout-button")).toHaveCount(0);
    await expect(leg).toHaveAttribute("aria-pressed", "true");
    await expect(page).toHaveURL(/leg=leg-berry-11/);
    await showcase.getByTestId("berry-cabin-10").click();
    await expect(page).toHaveURL(/offer=offer-berry-cabin-11/);
    await page.getByTestId("lang-switch-fr").click();
    const french = page.getByRole("region", { name: "Vitrine Berry-Mappemonde" });
    await expect(french.getByRole("heading", { name: "NAVIGUIDE · tracé de planification illustratif" })).toBeVisible();
    const cabin = french.getByTestId("offer-details");
    await expect(cabin.getByText("L'expédition Berry-Mappemonde prévoit 17 escales sur environ 39 300 milles marins. Aucun bateau n'a encore été acquis. Le départ aura lieu après l'acquisition du bateau. Aucune date n'est fixée. Places d'équipier et cabines sur demande, sans tarif publié.")).toBeVisible();
    await expect(cabin.getByText(/Aucune disponibilité n’est confirmée/)).toBeVisible();
    await expect(cabin.getByTestId("price-on-request")).toHaveText("Sur demande");
    await expect(cabin.getByTestId("open-checkout-button")).toHaveCount(0);
    expect(invalidReads).toEqual([]);
    expect(await page.evaluate(() => document.documentElement.scrollWidth <= innerWidth)).toBe(true);
    await info.attach(`p5-leg-${width}`, { body: await page.screenshot(), contentType: "image/png" });
  });
}

test("a null route renders a labelled dashed fallback", async ({ page }) => {
  await page.route(showcasePath, async route => {
    const response = await route.fetch();
    const voyage = await response.json();
    voyage.legs[0].route = null;
    await route.fulfill({ response, json: voyage });
  });
  await page.goto("/?view=berry");
  await expect(page.getByText("Dashed lines show straight port-to-port estimates.")).toBeVisible();
  const fallback = page.locator("path.voyage-route-fallback");
  await expect(fallback).toHaveCount(1);
  await expect(fallback).toHaveAttribute("stroke-dasharray", "6 6");
  await expect(page.locator("path.voyage-route")).toHaveCount(15);
});
