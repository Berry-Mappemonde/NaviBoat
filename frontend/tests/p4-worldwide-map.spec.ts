import { expect, test, type Page } from "@playwright/test";
import { guardLiveApi } from "./live-guard";

guardLiveApi();

const viewportRead = (response: { url(): string; ok(): boolean }, zoom?: number) => {
  const url = new URL(response.url());
  return response.ok() && url.pathname === "/api/geo/ports" &&
    (zoom === undefined || url.searchParams.get("zoom") === String(zoom));
};

async function largestVisibleCluster(page: Page) {
  const index = await page.waitForFunction(() => {
    const markers = Array.from(document.querySelectorAll(".nb-port-cluster"));
    const clickable = markers.map((marker, index) => {
      const rect = marker.getBoundingClientRect();
      const hit = document.elementFromPoint(rect.x + rect.width / 2, rect.y + rect.height / 2);
      return hit === marker ? { index, count: Number(marker.textContent) } : null;
    }).filter(marker => marker !== null);
    return clickable.sort((a, b) => b.count - a.count)[0] ?? null;
  });
  return page.locator(".nb-port-cluster").nth((await index.jsonValue())!.index);
}

for (const viewport of [{ width: 1440, height: 900 }, { width: 390, height: 844 }]) {
  test(`worldwide map and port context at ${viewport.width}px`, async ({ page }, info) => {
    await page.setViewportSize(viewport);
    if (process.env.P2_UNAVAILABLE_TILES === "1") {
      await page.route(/https:\/\/(?:[abc]\.)?tile\.openstreetmap\.org\//, route => route.abort());
    }
    const failures: string[] = [];
    page.on("pageerror", error => failures.push(error.message));
    const legacyReads: string[] = [];
    page.on("request", request => {
      const url = new URL(request.url());
      if (url.pathname === "/api/ports" && !url.searchParams.has("ids") && !url.searchParams.has("q")) {
        legacyReads.push(request.url());
      }
    });

    const [first] = await Promise.all([
      page.waitForResponse(response => viewportRead(response)),
      page.goto("/?area=nonexistent-p4-area"),
    ]);
    await expect(page.getByText("No offers match these filters.")).toBeVisible();
    const map = page.locator(".map-pane");
    await map.scrollIntoViewIfNeeded();
    await expect(map.locator(".nb-port-cluster").first()).toBeVisible();
    expect((await first.body()).length).toBeLessThan(200_000);
    let zoom = Number(new URL(first.url()).searchParams.get("zoom"));

    const eez = page.getByRole("checkbox", { name: "EEZs" });
    const mpa = page.getByRole("checkbox", { name: "MPAs" });
    await expect(eez).toBeChecked();
    await eez.uncheck();
    await expect(map.locator(".nb-eezs-tiles")).toHaveCount(0);
    await eez.focus();
    const [eezTile] = await Promise.all([
      page.waitForResponse(response => response.url().includes("/api/geo/tiles/eezs/") &&
        response.ok() && Number(response.headers()["content-length"]) > 0),
      page.keyboard.press("Space"),
    ]);
    expect(eezTile.headers()["content-type"]).toBe("application/vnd.mapbox-vector-tile");
    await expect.poll(() => map.locator(".nb-eezs-tiles canvas").evaluateAll(tiles =>
      tiles.some(tile => {
        const canvas = tile as HTMLCanvasElement;
        const rgba = canvas.getContext("2d")?.getImageData(0, 0, canvas.width, canvas.height).data;
        return rgba?.some((byte, index) => index % 4 === 3 && byte > 0);
      }),
    )).toBe(true);

    const [mpaTile] = await Promise.all([
      page.waitForResponse(response => response.url().includes("/api/geo/tiles/mpas/") && response.ok()),
      mpa.check(),
    ]);
    expect(mpaTile.headers()["content-type"]).toBe("application/vnd.mapbox-vector-tile");
    await expect(page.getByRole("link", { name: "ProtectedSeas Navigator" })).toBeVisible();

    while (zoom < 8) {
      const cluster = await largestVisibleCluster(page);
      zoom = Math.min(zoom + 2, 8);
      await Promise.all([
        page.waitForResponse(response => viewportRead(response, zoom)),
        cluster.click(),
      ]);
    }

    const points = map.locator(".nb-port-marker");
    await expect(points.first()).toBeVisible();
    const point = await page.waitForFunction(() => {
      const markers = [...document.querySelectorAll(".nb-port-marker")];
      const index = markers.findIndex(marker => {
        const rect = marker.getBoundingClientRect();
        return document.elementFromPoint(rect.x + rect.width / 2, rect.y + rect.height / 2) === marker;
      });
      return index < 0 ? null : { index };
    });
    const marker = points.nth((await point.jsonValue())!.index);
    const [contextRead] = await Promise.all([
      page.waitForResponse(response => response.url().endsWith("/context") && response.ok()),
      marker.click(),
    ]);
    const context = page.getByRole("region", { name: /Port context ·/ });
    await expect(context.getByText("Marine protected areas")).toBeVisible();
    await expect(context.getByText("Exclusive economic zones")).toBeVisible();
    await expect(context.getByText("31,780 marinas · 0 MPAs · 285 EEZs")).toBeVisible();
    await expect(context.getByText("31,780 marinas · 4,195 MPAs · 285 EEZs")).toBeVisible();
    const contextBody = await contextRead.json();
    expect(Array.isArray(contextBody.mpas)).toBe(true);
    for (const area of contextBody.mpas) {
      expect(["protectedseas", "unesco"]).toContain(area.source);
    }
    expect(contextBody.mpa_catalog.natura2000).toBe(0);
    expect(await page.evaluate(() => document.documentElement.scrollWidth)).toBe(viewport.width);
    await page.screenshot({ path: info.outputPath("port-context.png"), animations: "disabled" });
    await context.getByRole("button", { name: "Close" }).press("Enter");
    await expect(context).toHaveCount(0);
    expect(legacyReads).toEqual([]);
    expect(failures).toEqual([]);
  });
}
