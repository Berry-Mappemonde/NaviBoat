import { mkdir, writeFile } from "node:fs/promises";
import { join } from "node:path";
import { expect, test, type Page, type TestInfo } from "@playwright/test";
import { guardLiveApi } from "./live-guard";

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

guardLiveApi();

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
    await expect(showcase.getByText("The Berry-Mappemonde expedition plans 17 stopovers over approximately 39,300 nautical miles. No vessel has been acquired yet. The expedition will depart after a vessel is acquired. No date has been set. Crew berths and cabins are priced on request.")).toBeVisible();
    await expect(showcase.getByRole("heading", { name: "NAVIGUIDE · illustrative planning route" })).toBeVisible();
    const legs = showcase.getByRole("button", { name: /^Leg \d+ ·/ });
    await expect(legs).toHaveCount(16);
    await expect(legs.first()).toContainText("La Rochelle");
    await expect(legs.first()).toContainText("On request");
    await expect(showcase.getByText(/berths left/i)).toHaveCount(0);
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
  await expect(list.getByRole("button")).toHaveCount(38);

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
  await expect(details(page).getByTestId("price-on-request")).toHaveText("On request");
  await expect(details(page).getByText("Daily cost cap per person")).toHaveCount(0);
  await expect(details(page).getByText("€42.00", { exact: true })).toHaveCount(0);
  await expect(details(page).getByText(/No date has been set/)).toBeVisible();
  await expect(details(page).getByTestId("offer-details-berths-left")).toHaveCount(0);
  await expect(details(page).getByTestId("open-checkout-button")).toHaveCount(0);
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
  await expect(details(page).getByTestId("price-on-request")).toHaveText("On request");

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
  await page.getByLabel("Start date").fill("2027-05-17");
  await page.getByLabel("End date").fill("2027-05-17");
  await apply.click();
  await expect(list.getByText("No offers match these filters.")).toBeVisible();
  await page.getByLabel("Start date").clear();
  await page.getByLabel("End date").clear();
  await page.getByLabel("Minimum available berths").fill("1");
  await apply.click();
  await expect(list.getByText("No offers match these filters.")).toBeVisible();
  await expect(page.locator(".nb-port-cluster, .nb-port-marker").first()).toBeVisible();
  await evidence(page, "desktop-empty.png", info);
  await list.getByRole("button", { name: "Clear filters" }).click();
  await expect(list.getByRole("button")).toHaveCount(38);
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
  const leg1 = page.getByRole("button", { name: /Leg 1 · La Rochelle/ });
  // At world scale a cluster can obscure the whole first line. Zoom there with a real
  // wheel event, then click only an exposed pixel of that line.
  await expect(async () => {
    const position = await page.evaluate(() => {
      const line = document.querySelector<SVGPathElement>(".leaflet-overlay-pane path.voyage-route");
      if (!line || line.closest(".leaflet-zoom-anim, .leaflet-pan-anim")) return null;
      const matrix = line.getScreenCTM();
      if (!matrix) return null;
      const length = line.getTotalLength();
      const at = (distance: number) => {
        const point = line.getPointAtLength(distance).matrixTransform(matrix);
        return { x: Math.round(point.x), y: Math.round(point.y) };
      };
      for (let distance = 1; distance < length; distance += 2) {
        const { x, y } = at(distance);
        if (document.elementFromPoint(x, y) === line) return { x, y, exposed: true };
      }
      return { ...at(length / 2), exposed: false };
    });
    expect(position, "first visible route line").not.toBeNull();
    if (!position!.exposed) {
      await page.mouse.move(position!.x, position!.y);
      await page.mouse.wheel(0, -180);
      throw new Error("Zooming in to expose the first route line");
    }
    await page.mouse.click(position!.x, position!.y);
    await expect(leg1).toHaveAttribute("aria-pressed", "true", { timeout: 1_500 });
  }).toPass({ timeout: 20_000 });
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

const nbsp = (text: string | null) => (text ?? "").replace(/[\u00a0\u202f]/g, " ");

async function apiOffers(page: Page, query = "") {
  const response = await page.request.get(`/api/offers${query}`);
  return (await response.json()) as { id: string; title: string }[];
}

test("EN by default, then FR for the explore path, persisted across reloads and kept state", async ({ page }) => {
  await page.setViewportSize(dimensions.desktop);
  await page.goto("/");
  const list = page.getByTestId("explore-offers");
  const titles = (await apiOffers(page)).map(offer => offer.title).sort();
  await expect(list.locator(".offer-card")).toHaveCount(titles.length);
  expect(titles).toHaveLength(38);
  expect((await list.locator(".card-title").allTextContents()).sort()).toEqual(titles);
  await expect(page.locator("html")).toHaveAttribute("lang", "en");
  await expect(page.getByRole("group", { name: "Language" })).toBeVisible();
  await expect(page.getByTestId("lang-switch-en")).toHaveAttribute("aria-pressed", "true");

  await page.getByLabel("Offer type").selectOption("voyage_leg");
  await page.getByLabel("Legal mode").selectOption("co_navigation");
  await page.getByRole("button", { name: "Apply filters" }).click();
  await list.getByRole("button", { name: /Co-navigation Lorient → Cádiz/ }).click();
  await page.getByTestId("lang-switch-fr").click();
  await expect(page.locator("html")).toHaveAttribute("lang", "fr");
  await expect(page).toHaveURL(/type=voyage_leg&mode=co_navigation.*offer=offer-leg-med-modea|offer=offer-leg-med-modea.*type=voyage_leg/);
  await expect(page.getByLabel("Type d’offre")).toHaveValue("voyage_leg");
  await expect(page.getByLabel("Mode juridique")).toHaveValue("co_navigation");
  await expect(page.getByRole("navigation", { name: "Navigation principale" }).getByRole("button", { name: "Explorer" })).toBeVisible();
  await expect(page.getByRole("button", { name: "Appliquer les filtres" })).toBeVisible();
  const detail = page.getByTestId("offer-details");
  await expect(detail.getByTestId("offer-details-title")).toHaveText("Co-navigation Lorient → Cádiz");
  await expect(detail.locator("p.meta").first()).toContainText("Étape de voyage");
  await expect(detail.getByTestId("legal-mode-notice")).toContainText("zéro profit");
  await expect(detail.getByRole("region", { name: "Détail du prix" })).toBeVisible();
  expect(nbsp(await detail.getByTestId("price-total").textContent())).toMatch(/^\d{1,3}(?: \d{3})*,\d{2} €$/);
  await expect(list.getByTestId("explore-count")).toHaveText(/^\d+ offres?$/);
  const leg = await (await page.request.get("/api/offers/offer-leg-med-modea")).json();
  expect(await detail.textContent()).toContain(leg.title);

  await page.reload();
  await expect(page.locator("html")).toHaveAttribute("lang", "fr");
  await expect(page.getByTestId("lang-switch-fr")).toHaveAttribute("aria-pressed", "true");
  await expect(page.getByTestId("offer-details-title")).toHaveText("Co-navigation Lorient → Cádiz");
  await page.getByTestId("lang-switch-en").click();
  await page.reload();
  await expect(page.locator("html")).toHaveAttribute("lang", "en");
  await expect(page.getByRole("button", { name: "Apply filters" })).toBeVisible();
});

test("FR offer details use French formatting and keep API content verbatim", async ({ page }) => {
  await page.addInitScript(() => localStorage.setItem("naviboat.locale", "fr"));
  await page.setViewportSize(dimensions.desktop);
  await page.goto("/?offer=offer-bareboat-split");
  const detail = page.getByTestId("offer-details");
  const offer = await (await page.request.get("/api/offers/offer-bareboat-split")).json();
  await expect(detail.getByTestId("offer-details-title")).toHaveText(offer.title);
  await expect(detail.getByText("Mode B · Location commerciale").first()).toBeVisible();
  await expect(detail.locator("p.meta").first()).toContainText("Location coque nue");
  await expect(detail.getByText("Caution hors total estimé")).toBeVisible();
  expect(nbsp(await detail.textContent())).toContain("2 500,00 €");
  expect(nbsp(await detail.getByTestId("price-total").textContent())).toBe("916,07 €");
  for (const english of ["Price breakdown", "Offer amount", "Open booking simulation", "Close details", "Home port"]) {
    await expect(page.getByText(english, { exact: true })).toHaveCount(0);
  }
});

test("filters reflect the API and the URL, and browser back restores them", async ({ page }) => {
  await page.setViewportSize(dimensions.desktop);
  await page.goto("/");
  const list = page.getByTestId("explore-offers");
  await page.getByLabel("Offer type").selectOption("voyage_leg");
  await page.getByLabel("Legal mode").selectOption("co_navigation");
  await page.getByRole("button", { name: "Apply filters" }).click();
  await expect(page).toHaveURL(/type=voyage_leg&mode=co_navigation/);
  const legs = await apiOffers(page, "?offer_type=voyage_leg&legal_mode=co_navigation");
  await expect(list.locator(".offer-card")).toHaveCount(legs.length);
  await page.getByLabel("Area", { exact: true }).fill("Split");
  await page.getByLabel("Offer type").selectOption("");
  await page.getByLabel("Legal mode").selectOption("");
  await page.getByRole("button", { name: "Apply filters" }).click();
  await expect(page).toHaveURL(/area=Split/);
  await expect(list.locator(".offer-card")).toHaveCount(1);
  await expect(list.locator(".card-title")).toHaveText("42′ Catamaran — Split bareboat");
  await page.goBack();
  await expect(page).toHaveURL(/type=voyage_leg&mode=co_navigation/);
  await expect(list.locator(".offer-card")).toHaveCount(legs.length);
  await expect(page.getByLabel("Offer type")).toHaveValue("voyage_leg");
});

test("empty results show a translated empty state with Clear filters and never placeholder offers", async ({ page }) => {
  await page.setViewportSize(dimensions.desktop);
  await page.goto("/?area=Zzzz");
  const list = page.getByTestId("explore-offers");
  await expect(list.getByTestId("explore-empty")).toContainText("No offers match these filters.");
  await expect(list.locator(".offer-card")).toHaveCount(0);
  await page.getByTestId("lang-switch-fr").click();
  await expect(list.getByTestId("explore-empty")).toContainText("Aucune offre ne correspond à ces filtres.");
  await list.getByRole("button", { name: "Effacer les filtres" }).click();
  await expect(list.locator(".offer-card")).toHaveCount(38);
  await expect(page).not.toHaveURL(/area=/);

  await page.route(/\/api\/offers(?:\?|$)/, route => route.fulfill({ json: [] }));
  await page.reload();
  await expect(list.getByTestId("explore-empty")).toContainText("Aucune offre ne correspond à ces filtres.");
  await expect(page.locator(".offer-card")).toHaveCount(0);
  await expect(page.locator(".offer-cluster, .leaflet-marker-icon[alt^='Offer:'], .leaflet-marker-icon[alt^='Offre :']")).toHaveCount(0);
});

test("a cold start shows the waking notice after 4 s, and a failure offers Retry with zero cards", async ({ page }) => {
  await page.addInitScript(() => localStorage.setItem("naviboat.locale", "fr"));
  await page.setViewportSize(dimensions.desktop);
  const offers = /\/api\/offers(?:\?|$)/;
  await page.route(offers, async route => {
    await new Promise(resolve => setTimeout(resolve, 6_000));
    await route.continue();
  }, { times: 1 });
  const started = Date.now();
  await page.goto("/");
  const banner = page.getByTestId("waking-banner");
  await expect(banner).toHaveText("Réveil du serveur NaviBoat… cela peut prendre jusqu'à une minute.", { timeout: 8_000 });
  expect(Date.now() - started).toBeGreaterThanOrEqual(3_900);
  await expect(page.getByTestId("explore-offers").locator(".offer-card")).toHaveCount(38, { timeout: 10_000 });
  await expect(banner).toHaveCount(0);

  await page.route(offers, route => route.abort("connectionrefused"));
  await page.reload();
  const alert = page.getByRole("alert").filter({ hasText: "Impossible de joindre le serveur NaviBoat" });
  await expect(alert).toBeVisible();
  await expect(page.locator(".offer-card")).toHaveCount(0);
  await page.unroute(offers);
  await page.getByRole("button", { name: "Réessayer (offres)" }).click();
  await expect(page.getByTestId("explore-offers").locator(".offer-card")).toHaveCount(38);
});

test("an API that never answers times out after 90 s with a translated error and Retry", async ({ page }) => {
  await page.setViewportSize(dimensions.desktop);
  await page.clock.install();
  const offers = /\/api\/offers(?:\?|$)/;
  await page.route(offers, () => {}, { times: 1 });
  await page.goto("/");
  await page.clock.fastForward(5_000);
  await expect(page.getByTestId("waking-banner")).toBeVisible();
  await page.clock.fastForward(86_000);
  // Other reads may also be in flight when the fake clock jumps; scope to the offers error.
  const offersError = page.locator(".resource-error").filter({ has: page.getByRole("button", { name: "Retry offers" }) });
  await expect(offersError.getByRole("alert").filter({ hasText: "did not answer within 90 seconds" })).toBeVisible();
  await expect(page.locator(".offer-card")).toHaveCount(0);
  await page.unroute(offers);
  await page.getByRole("button", { name: "Retry offers" }).click();
  await expect(page.getByTestId("explore-offers").locator(".offer-card")).toHaveCount(38);
});

test("an unknown offer shows a translated not-found state with a way back", async ({ page }) => {
  await page.setViewportSize(dimensions.desktop);
  await page.goto("/?offer=offer-does-not-exist");
  await page.getByTestId("lang-switch-fr").click();
  const missing = page.getByTestId("offer-not-found");
  await expect(missing.getByRole("alert")).toHaveText("Cette offre est introuvable (HTTP 404). Elle a peut-être été retirée.");
  await missing.getByRole("button", { name: "Retour à la liste des offres" }).click();
  await expect(page.getByTestId("offer-details")).toHaveCount(0);
  await expect(page).not.toHaveURL(/offer=/);
  await expect(page.getByTestId("explore-offers").locator(".offer-card")).toHaveCount(38);
});

for (const [size, viewport] of Object.entries(dimensions)) {
  for (const locale of ["en", "fr"] as const) {
    test(`${size} ${locale}: explore, details and the booking dialog fit without overflow`, async ({ page }, info) => {
      await page.addInitScript(value => localStorage.setItem("naviboat.locale", value), locale);
      await page.setViewportSize(viewport);
      const writes: string[] = [];
      page.on("request", request => { if (request.method() !== "GET") writes.push(request.url()); });
      await page.goto("/?offer=offer-leg-med-modea");
      await expect(page.getByTestId("explore-offers").locator(".offer-card")).toHaveCount(38);
      const overflow = () => page.evaluate(() => document.documentElement.scrollWidth - innerWidth);
      const clipped = () => page.evaluate(() => [...document.querySelectorAll<HTMLElement>("header button, .filters label, .filters button, .offer-details button")]
        .filter(element => element.offsetParent && element.scrollWidth > element.clientWidth + 1).map(element => element.textContent));
      expect(await overflow()).toBe(0);
      expect(await clipped()).toEqual([]);
      const detail = page.getByTestId("offer-details");
      await detail.getByTestId("open-checkout-button").click();
      await detail.getByTestId("checkout-guest-name").fill("Responsive guest");
      await expect(detail.getByTestId("checkout-submit")).toBeEnabled();
      await detail.getByTestId("checkout-submit").click();
      const dialog = page.locator("dialog[open]");
      await expect(dialog.getByTestId("confirm-dialog")).toBeVisible();
      const box = await dialog.boundingBox();
      expect(box).not.toBeNull();
      expect(box!.x).toBeGreaterThanOrEqual(0);
      expect(box!.y).toBeGreaterThanOrEqual(0);
      expect(box!.x + box!.width).toBeLessThanOrEqual(viewport.width);
      expect(box!.y + box!.height).toBeLessThanOrEqual(viewport.height);
      await evidence(page, `${size}-${locale}-confirm-dialog.png`, info);
      await page.keyboard.press("Escape");
      await expect(dialog).toHaveCount(0);
      expect(await overflow()).toBe(0);
      expect(await clipped()).toEqual([]);
      await evidence(page, `${size}-${locale}-checkout.png`, info);
      expect(writes).toEqual([]);
    });
  }
}
