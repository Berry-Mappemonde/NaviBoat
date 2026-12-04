import { mkdir, writeFile } from "node:fs/promises";
import { join } from "node:path";
import { expect, test, type Page, type TestInfo } from "@playwright/test";

const dimensions = {
  desktop: { width: 1440, height: 900 },
  mobile: { width: 390, height: 844 },
};

function details(page: Page) {
  return page.getByRole("region", { name: "Offer details", exact: true });
}

async function evidence(page: Page, name: string, info: TestInfo) {
  const parent = process.env.P2_EVIDENCE_DIR;
  const path = parent ? join(parent, name) : info.outputPath(name);
  if (parent) await mkdir(parent, { recursive: true });
  await page.screenshot({ path, fullPage: true, animations: "disabled" });
  await info.attach(name, { path, contentType: "image/png" });
}

test.beforeEach(async ({ page }) => {
  if (process.env.P2_UNAVAILABLE_TILES === "1") {
    // Keep external requests fast when the Cloud policy blocks these hosts. The API stays live.
    await page.route(/https:\/\/(?:[abc]\.)?tile\.openstreetmap\.org\//, route => route.abort());
    await page.route("https://unpkg.com/leaflet@1.9.4/dist/**", route => route.abort());
  }
});

for (const [size, viewport] of Object.entries(dimensions)) {
  test(`${size} visual comparison, keyboard focus and layout`, async ({ page }, info) => {
    await page.setViewportSize(viewport);
    const consoleErrors: string[] = [];
    const localErrors: string[] = [];
    const nonReads: string[] = [];
    page.on("pageerror", error => localErrors.push(error.message));
    page.on("console", event => {
      if (event.type() === "error") {
        consoleErrors.push(`${event.location().url} ${event.text()}`.trim());
      }
    });
    page.on("requestfailed", request => {
      const url = new URL(request.url());
      if (url.pathname.startsWith("/api/") && request.failure()?.errorText !== "net::ERR_ABORTED") {
        localErrors.push(request.failure()?.errorText ?? url.pathname);
      }
    });
    page.on("request", request => {
      if (new URL(request.url()).pathname.startsWith("/api/") && request.method() !== "GET") {
        nonReads.push(request.method());
      }
    });

    await page.goto("/");
    const offers = page.getByRole("region", { name: "Explore offers" });
    const card = offers.getByRole("button", { name: /42′ Catamaran/ });
    await expect(card).toBeVisible();
    await expect(page.locator(".nb-port-cluster, .nb-port-marker").first()).toBeVisible();
    await expect(page.getByText("31,780 marinas · 4,195 MPAs · 285 EEZs")).toBeVisible();
    const catalogue = page.getByRole("region", { name: "Map catalogue" });
    await expect(catalogue.getByText("Ingested in NaviBoat")).toBeVisible();
    await expect(catalogue.locator("dd").last()).toHaveText(/^[\d,]+ marinas · [\d,]+ MPAs · [\d,]+ EEZs$/);
    await evidence(page, `${size}-explore.png`, info);

    await page.keyboard.press("Tab");
    const explore = page.getByRole("button", { name: "Explore", exact: true });
    await expect(explore).toBeFocused();
    await expect(explore).toHaveCSS("outline-width", "2px");
    await expect(page.locator(".sidebar")).toHaveCSS("background-color", "rgb(19, 36, 51)");
    await expect(page.locator(".filters label").first()).toHaveCSS("color", "rgb(138, 164, 184)");
    const layout = await page.evaluate(() => {
      const pane = document.querySelector(".map-pane")!.getBoundingClientRect();
      const sidebar = document.querySelector(".sidebar")!.getBoundingClientRect();
      return {
        overflow: document.documentElement.scrollWidth - innerWidth,
        sidebarWidth: sidebar.width,
        sideBySide: pane.left === sidebar.right && pane.top === sidebar.top,
      };
    });
    expect(layout.overflow).toBe(0);
    expect(layout.sideBySide).toBe(size === "desktop");
    if (size === "desktop") expect(layout.sidebarWidth).toBe(380);

    await card.focus();
    await page.keyboard.press("Space");
    await expect(details(page).getByRole("heading", { name: /42′ Catamaran/ })).toBeVisible();
    await expect(card).toHaveAttribute("aria-pressed", "true");
    await expect(page.locator(".leaflet-marker-icon[title*='42′ Catamaran']")).toBeVisible();
    await expect(details(page).getByRole("region", { name: "Price breakdown" })).toBeVisible();
    await expect(details(page).getByText("€0.01", { exact: true })).toBeVisible();
    await expect(details(page).getByText("PSP fee (demo estimate)")).toBeVisible();
    await expect(details(page).getByText("€916.07")).toBeVisible();
    await expect(details(page).getByText("€2,500.00")).toBeVisible();
    await expect(details(page).getByText("Capitaine 200", { exact: true })).toHaveCount(0);
    if (size === "mobile") await evidence(page, "mobile-detail-overview.png", info);
    await details(page).getByText("€916.07").scrollIntoViewIfNeeded();
    await evidence(page, `${size}-detail.png`, info);

    await page.getByRole("button", { name: "Berry-Mappemonde", exact: true }).click();
    const showcase = page.getByRole("region", { name: "Berry-Mappemonde showcase" });
    await expect(showcase.getByText(/15 May 2027 · Crew of 6/)).toBeVisible();
    await expect(showcase.getByRole("heading", { name: "16 voyage legs" })).toBeVisible();
    const legs = showcase.getByRole("button", { name: /^Leg \d+ ·/ });
    await expect(legs).toHaveCount(16);
    await expect(legs.first()).toContainText("La Rochelle");
    await expect(legs.first()).toContainText("5 / 6 berths left");
    await evidence(page, `${size}-berry.png`, info);

    expect(nonReads).toEqual([]);
    expect(localErrors).toEqual([]);
    const logs = [...new Set(consoleErrors)].join("\n") || "No console errors recorded.";
    if (process.env.P2_EVIDENCE_DIR) {
      await writeFile(join(process.env.P2_EVIDENCE_DIR, `${size}-browser-console.txt`), logs);
    }
    await info.attach("console errors", { body: logs, contentType: "text/plain" });
  });
}

test("search filters and independent Berry details work with URL history", async ({ page }, info) => {
  await page.setViewportSize(dimensions.desktop);
  await page.goto("/");
  const list = page.getByRole("region", { name: "Explore offers" });
  const apply = page.getByRole("button", { name: "Apply filters" });
  await expect(list.getByRole("button")).toHaveCount(16);

  await page.getByLabel("Offer type").selectOption("bareboat");
  const mode = page.getByLabel("Legal mode");
  await expect(mode.locator("option[value=co_navigation]")).toHaveAttribute("disabled", "");
  await page.getByLabel("Area", { exact: true }).fill("SPLIT");
  await apply.click();
  await expect(list.getByRole("button")).toHaveCount(1);
  await expect(list.getByRole("button").first()).toContainText("Catamaran");
  await expect(page).toHaveURL(/type=bareboat&area=SPLIT/);

  await page.getByRole("button", { name: "Berry-Mappemonde", exact: true }).click();
  const leg = page.getByRole("button", { name: /Leg 1 · La Rochelle/ });
  await leg.focus();
  await page.keyboard.press("Enter");
  await expect(details(page).getByText("Daily cost cap per person")).toBeVisible();
  await expect(details(page).getByText("€42.00", { exact: true })).toBeVisible();
  await expect(details(page).getByText("15 May 2027", { exact: true })).toBeVisible();
  await expect(details(page).getByText(/deposit|invoice/i)).toHaveCount(0);
  await expect(page).toHaveURL(/view=berry&offer=offer-berry-leg-01/);
  await page.reload();
  await expect(details(page).getByRole("heading", { name: /Berry-Mappemonde — leg 1/ })).toBeVisible();
  await expect(leg).toHaveAttribute("aria-pressed", "true");
  await evidence(page, "desktop-mode-a.png", info);

  await page.goBack();
  await expect(page.getByRole("region", { name: "Berry-Mappemonde showcase" })).toBeVisible();
  await expect(details(page)).toHaveCount(0);
  await page.goBack();
  await expect(page).toHaveURL(/type=bareboat&area=SPLIT/);
  await expect(list.getByRole("button", { name: /Split bareboat/ })).toBeVisible({ timeout: 10_000 });
  await page.goForward();
  await expect(page.getByRole("region", { name: "Berry-Mappemonde showcase" })).toBeVisible();
  await page.goForward();
  await expect(details(page).getByText("Daily cost cap per person")).toBeVisible();

  await page.getByRole("button", { name: "Explore", exact: true }).click();
  await page.getByRole("button", { name: "Clear filters" }).click();
  await page.getByLabel("Skipper service").selectOption("skippered_charter");
  await apply.click();
  await expect(list.getByRole("button")).toHaveCount(1);
  await expect(list.getByRole("button").first()).toContainText("Cannes");
  await list.getByRole("button").first().click();
  await expect(details(page).getByText("Whole-boat charter with a professional skipper.")).toBeVisible();
  await expect(details(page).getByText("BACPN", { exact: true })).toBeVisible();
  await details(page).getByRole("button", { name: "Close details" }).click();
  await page.getByRole("button", { name: "Clear filters" }).click();
  await mode.selectOption("co_navigation");
  await page.getByText("Scheduled dates and berths", { exact: true }).click();
  await page.getByLabel("Start date").fill("2027-05-15");
  await page.getByLabel("End date").fill("2027-05-15");
  await page.getByLabel("Minimum available berths").fill("5");
  await apply.click();
  await expect(list.getByRole("button")).toHaveCount(1);
  await expect(list.getByRole("button").first()).toContainText("Berry-Mappemonde — leg 1");
  await evidence(page, "desktop-filtered.png", info);
  await page.getByLabel("Minimum available berths").fill("6");
  await apply.click();
  await expect(list.getByText("No offers match these filters.")).toBeVisible();
  await expect(page.locator(".nb-port-cluster, .nb-port-marker").first()).toBeVisible();
  await evidence(page, "desktop-empty.png", info);
  await page.getByRole("button", { name: "Clear filters" }).click();
  await expect(list.getByRole("button")).toHaveCount(16);
});

test("real Leaflet clusters count offers and handle coincident markers", async ({ page }) => {
  await page.setViewportSize(dimensions.desktop);
  await page.route("**/api/offers?offer_type=voyage_leg", async route => {
    const response = await route.fetch();
    const offers: { id: string; origin_port_id: string }[] = await response.json();
    const json = offers.map(offer => offer.id === "offer-berry-leg-02"
      ? { ...offer, origin_port_id: "port-las-palmas" } : offer);
    await route.fulfill({ response, json });
  });
  await page.goto("/?type=voyage_leg&area=Las+Palmas");
  const list = page.getByRole("region", { name: "Explore offers" });
  await expect(list.getByRole("button")).toHaveCount(2);
  const cluster = page.locator(".offer-cluster").filter({ hasText: /^2$/ });
  await expect(cluster).toBeVisible();
  await cluster.click();
  const commercial = page.locator(".leaflet-marker-icon[title='Commercial leg Las Palmas → La Palma']");
  await expect(commercial).toBeVisible();
  await commercial.click();
  await expect(details(page).getByRole("heading", { name: "Commercial leg Las Palmas → La Palma" })).toBeVisible();
  await expect(list.getByRole("button", { name: /Commercial leg Las Palmas/ })).toHaveAttribute("aria-pressed", "true");
  await expect(details(page).getByRole("region", { name: "Price breakdown" })).toBeVisible();
  await expect(page).toHaveURL(/offer=offer-leg-atlantic-modeb/);
});

test("a Leaflet voyage line selects its linked leg", async ({ page }) => {
  await page.setViewportSize(dimensions.desktop);
  await page.goto("/?view=berry&type=bareboat");
  const point = await page.waitForFunction(() => {
    const line = document.querySelector<SVGPathElement>(".leaflet-overlay-pane path.leaflet-interactive");
    if (!line || line.closest(".leaflet-zoom-anim, .leaflet-pan-anim")) return null;
    const matrix = line.getScreenCTM();
    if (!matrix) return null;
    for (const fraction of [0.2, 0.5, 0.65]) {
      const position = line.getPointAtLength(line.getTotalLength() * fraction).matrixTransform(matrix);
      const x = Math.round(position.x);
      const y = Math.round(position.y);
      if (document.elementFromPoint(x, y) === line) return { x, y };
    }
    return null;
  });
  const position = await point.jsonValue();
  if (!position) throw new Error("The first voyage segment has no exposed clickable stroke.");
  await page.mouse.click(position.x, position.y);
  await expect(page.getByRole("button", { name: /Leg 1 · La Rochelle/ })).toHaveAttribute("aria-pressed", "true");
  await expect(details(page).getByRole("heading", { name: /Berry-Mappemonde — leg 1/ })).toBeVisible();
  await expect(page).toHaveURL(/offer=offer-berry-leg-01/);
});

test("renders real 404 and recovers from browser network failure", async ({ page, context }, info) => {
  await page.setViewportSize(dimensions.desktop);
  await page.goto("/?offer=missing");
  await expect(details(page).getByRole("alert")).toContainText("HTTP 404");
  await expect(details(page).getByRole("region", { name: "Price breakdown" })).toHaveCount(0);
  await evidence(page, "desktop-404.png", info);

  const card = page.getByRole("region", { name: "Explore offers" }).getByRole("button", { name: /Double cabin/ });
  await expect(card).toBeVisible();
  await context.setOffline(true);
  await card.click();
  await expect(details(page).getByRole("alert")).toContainText("Check your connection");
  await evidence(page, "desktop-network-error.png", info);
  await context.setOffline(false);
  await details(page).getByRole("button", { name: "Retry offer details" }).click();
  await expect(details(page).getByRole("heading", { name: /Double cabin/ })).toBeVisible();
  await expect(details(page).getByText("Berths left")).toBeVisible();
  await expect(details(page).getByRole("region", { name: "Price breakdown" })).toBeVisible();
});
