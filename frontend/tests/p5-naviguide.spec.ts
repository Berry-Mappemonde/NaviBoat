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
  test(`NAVIGUIDE voyage and unlisted leg detail at ${width}px`, async ({ page }, info) => {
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
    const distances = showcase.getByLabel("Expedition distances");
    for (const value of ["38,747 nm", "38,624 nm", "123 nm"]) {
      await expect(distances.getByText(value, { exact: true })).toBeVisible();
    }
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
    await expect(detail.getByText(/Marine Regions Maritime Boundaries v12/)).toBeVisible();
    await expect(detail.getByText("MPA alerts")).toBeVisible();
    await expect(detail.getByText("No linked offer")).toBeVisible();
    await expect(leg).toHaveAttribute("aria-pressed", "true");
    await expect(page).toHaveURL(/leg=leg-berry-11/);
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
