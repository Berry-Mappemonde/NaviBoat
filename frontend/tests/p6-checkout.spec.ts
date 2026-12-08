import { randomInt } from "node:crypto";
import { expect, test, type Locator, type Page } from "@playwright/test";
import { guardLiveApi } from "./live-guard";

const modeAForbidden = /deposit|caution|invoice|factur|\bVAT\b|\bTVA\b|contract|contrat/i;

async function openCheckout(page: Page, offer: string, guest = "Playwright guest") {
  await page.goto(`/?offer=${offer}`);
  const details = page.getByTestId("offer-details");
  await details.getByTestId("open-checkout-button").click();
  const checkout = details.getByTestId("checkout-panel");
  await expect(checkout.getByTestId("checkout-simulation-banner")).toBeVisible();
  await checkout.getByTestId("checkout-guest-name").fill(guest);
  return checkout;
}

function bookingWrites(page: Page) {
  const writes: string[] = [];
  page.on("request", request => {
    const { pathname } = new URL(request.url());
    if (request.method() !== "GET" && pathname.startsWith("/api/bookings")) writes.push(pathname);
  });
  return writes;
}

const bookingResponse = (page: Page) => page.waitForResponse(response =>
  response.request().method() === "POST" && new URL(response.url()).pathname.startsWith("/api/bookings"));

// Every irreversible step: Go back sends nothing and refocuses the trigger, Confirm sends exactly one write.
async function confirmStep(page: Page, scope: Locator, writes: string[], name: string, title = `Confirm: ${name}`) {
  const before = writes.length;
  const trigger = scope.getByRole("button", { name, exact: true });
  await trigger.click();
  const dialog = page.getByRole("dialog", { name: title });
  await expect(dialog.getByTestId("confirm-dialog-simulation")).toBeVisible();
  await dialog.getByTestId("confirm-dialog-go-back").click();
  await expect(dialog).toHaveCount(0);
  await expect(trigger).toBeFocused();
  expect(writes).toHaveLength(before);
  await trigger.click();
  const response = bookingResponse(page);
  await dialog.getByTestId("confirm-dialog-confirm").click();
  await response;
  await expect(page.getByTestId("confirm-dialog")).toHaveCount(0);
  expect(writes).toHaveLength(before + 1);
}

async function submitAndConfirm(page: Page, checkout: Locator) {
  await checkout.getByTestId("checkout-submit").click();
  const response = bookingResponse(page);
  await page.getByTestId("confirm-dialog-confirm").click();
  return response;
}

guardLiveApi();

test.beforeEach(async ({ page }) => {
  if (process.env.P2_UNAVAILABLE_TILES === "1") {
    await page.route(/https:\/\/(?:[abc]\.)?tile\.openstreetmap\.org\//, route => route.abort());
    await page.route("https://unpkg.com/leaflet@1.9.4/dist/**", route => route.abort());
  }
});

test("mobile co-navigation checkout reconciles the ship’s cash box", async ({ page }) => {
  await page.setViewportSize({ width: 390, height: 844 });
  const writes = bookingWrites(page);
  const checkout = await openCheckout(page, process.env.P6_MODE_A_OFFER || "offer-leg-med-modea");
  const quote = page.waitForResponse(response => response.url().includes(
    "/api/pricing/preview?base_amount_cents=7600",
  ) && response.ok());
  await checkout.getByLabel("Seats").fill("2");
  await quote;
  await expect(checkout.getByText("€76.00", { exact: true })).toBeVisible();

  await page.route("**/api/bookings", async route => {
    await route.fetch();
    await route.abort("failed");
  }, { times: 1 });
  const bookingPost = () => page.waitForRequest(request =>
    new URL(request.url()).pathname === "/api/bookings" && request.method() === "POST");
  const post = bookingPost();
  await checkout.getByRole("button", { name: "Submit simulated booking" }).click();
  await page.getByRole("dialog", { name: "Confirm simulated booking" }).getByTestId("confirm-dialog-confirm").click();
  const request = await post;
  const key = request.headers()["idempotency-key"];
  expect(key).toMatch(/^[a-f0-9]{32}$/);
  expect(request.postDataJSON()).toMatchObject({ seats_requested: 2, simulation: true });
  await expect(checkout.getByRole("alert")).toBeVisible();
  const retry = bookingPost();
  await checkout.getByRole("button", { name: "Submit simulated booking" }).click();
  await page.getByTestId("confirm-dialog-confirm").click();
  expect((await retry).headers()["idempotency-key"]).toBe(key);

  const timeline = checkout.getByRole("region", { name: "Escrow timeline" });
  await expect(timeline.getByRole("status")).toContainText("Authorized");
  const cash = checkout.getByRole("region", { name: "Ship’s Cash Box" });
  await expect(cash.getByText("Daily cap per person")).toBeVisible();
  await expect(checkout.getByRole("region", { name: "VAT invoice summary" })).toHaveCount(0);

  await confirmStep(page, checkout, writes, "Schedule capture");
  await expect(timeline.getByRole("status")).toContainText("Capture scheduled");
  await confirmStep(page, checkout, writes, "Simulate capture");
  await expect(timeline.getByRole("status")).toContainText("Captured");
  await confirmStep(page, checkout, writes, "Simulate arrival");
  await expect(timeline.getByRole("status")).toContainText("Payout pending");
  await expect(cash.getByText("Skipper’s equal share")).toBeVisible();
  await expect(cash.getByText("Guest regularization refund")).toBeVisible();
  await expect(cash.getByText("€76.00", { exact: true })).toBeVisible();
  await confirmStep(page, checkout, writes, "Simulate payout");
  await expect(timeline.getByRole("status")).toContainText("Paid out");
  await expect(checkout.getByTestId("escrow-invoice-button")).toHaveCount(0);
  expect(await checkout.textContent()).not.toMatch(modeAForbidden);
  expect(await page.evaluate(() => document.documentElement.scrollWidth <= innerWidth)).toBe(true);
});

test("commercial checkout uses dates, releases the deposit, and issues a VAT invoice", async ({ page }) => {
  const writes = bookingWrites(page);
  const checkout = await openCheckout(page, "offer-bareboat-split");
  const year = randomInt(2100, 9999);
  await checkout.getByLabel("Start date").fill(`${year}-06-12`);
  await checkout.getByLabel("End date").fill(`${year}-06-14`);
  await expect(checkout.getByText("Selected dates are available.")).toBeVisible();
  await checkout.getByRole("button", { name: "Submit simulated booking" }).click();
  const dialog = page.getByRole("dialog", { name: "Confirm simulated booking" });
  await expect(dialog.getByTestId("confirm-dialog-mode")).toHaveText("Mode B · Commercial charter");
  await expect(dialog.getByText("Separate simulated deposit hold")).toBeVisible();
  await expect(dialog.getByText(`12 June ${year} → 14 June ${year}`)).toBeVisible();
  await dialog.getByTestId("confirm-dialog-confirm").click();

  const invoice = checkout.getByRole("region", { name: "VAT invoice summary" });
  await expect(invoice.getByText(/SIM-CONTRACT-bkg_/)).toBeVisible();
  await expect(invoice.getByText("Simulated VAT (20%)")).toBeVisible();
  await expect(checkout.getByText(/Separate simulated deposit hold/)).toBeVisible();
  await expect(checkout.getByRole("region", { name: "Ship’s Cash Box" })).toHaveCount(0);
  expect(writes).toHaveLength(1);

  for (const action of ["Schedule capture", "Simulate capture", "Simulate arrival"]) {
    await confirmStep(page, checkout, writes, action);
  }
  await confirmStep(page, checkout, writes, "Simulate payout");
  await expect(checkout.getByText(/Simulated deposit released/)).toBeVisible();
  await confirmStep(page, checkout, writes, "Generate simulated VAT invoice");
  await expect(invoice.getByText(/Simulated invoice SIM-bkg_/)).toBeVisible();

  await page.reload();
  const second = page.getByRole("region", { name: "Offer details" });
  await second.getByRole("button", { name: "Open booking simulation" }).click();
  await second.getByLabel("Guest name").fill("Next guest");
  await second.getByLabel("Start date").fill(`${year}-06-13`);
  await second.getByLabel("End date").fill(`${year}-06-15`);
  await expect(second.getByText("The selected dates are already reserved.")).toBeVisible();
  const submit = second.getByRole("button", { name: "Submit simulated booking" });
  await expect(submit).toBeDisabled();
  await second.getByLabel("Start date").fill(`${year}-06-14`);
  await expect(second.getByText("Selected dates are available.")).toBeVisible();
  await expect(submit).toBeEnabled();
});

test("cabin checkout reflects berth inventory and restores it after a void", async ({ page }) => {
  const writes = bookingWrites(page);
  const checkout = await openCheckout(page, "offer-cabin-caribbean");
  await expect(checkout.getByLabel("Seats")).toHaveAttribute("max", "2");
  await checkout.getByLabel("Seats").fill("2");
  await submitAndConfirm(page, checkout);
  await expect(checkout.getByRole("region", { name: "Escrow timeline" })).toBeVisible();
  await confirmStep(page, checkout, writes, "Cancel simulation");
  await expect(checkout.getByRole("region", { name: "Escrow timeline" }).getByRole("status"))
    .toContainText("Voided");
  const offers = await (await page.request.get("/api/voyages/voyage-caribbean-cabin")).json();
  expect(offers.legs[0].berths_left).toBe(2);
});

test("booking confirmation: Go back and Escape send nothing, a double-click confirms once", async ({ page }) => {
  const writes = bookingWrites(page);
  const checkout = await openCheckout(page, "offer-leg-med-modea");
  const offer = await (await page.request.get("/api/offers/offer-leg-med-modea")).json();
  const { total_amount_cents: total } = await (await page.request.get(
    `/api/pricing/preview?base_amount_cents=${offer.checkout_base_amount_cents}`)).json();
  const submit = checkout.getByTestId("checkout-submit");
  await expect(submit).toBeEnabled();

  await submit.click();
  const dialog = page.getByRole("dialog", { name: "Confirm simulated booking" });
  await expect(dialog.getByTestId("confirm-dialog-offer")).toHaveText("Co-navigation Lorient → Cádiz");
  await expect(dialog.getByTestId("confirm-dialog-mode")).toHaveText("Mode A · Co-navigation");
  await expect(dialog.getByTestId("confirm-dialog-amount")).toHaveText(`€${(total / 100).toFixed(2)}`);
  await expect(dialog.getByTestId("confirm-dialog-simulation")).toHaveText("Simulation — no real payment");
  await expect(dialog.getByText("Seats")).toBeVisible();
  expect(await dialog.textContent()).not.toMatch(modeAForbidden);
  await expect(dialog.getByRole("button").first()).toBeFocused();
  const box = await dialog.boundingBox();
  expect(box && box.y >= 0 && box.y + box.height <= 900).toBe(true);
  await dialog.getByTestId("confirm-dialog-go-back").click();
  await expect(dialog).toHaveCount(0);
  await expect(submit).toBeFocused();

  await submit.click();
  await expect(dialog).toBeVisible();
  await page.keyboard.press("Escape");
  await expect(dialog).toHaveCount(0);
  await expect(submit).toBeFocused();
  expect(writes).toEqual([]);

  await submit.click();
  const post = page.waitForRequest(request => request.method() === "POST" && new URL(request.url()).pathname === "/api/bookings");
  await dialog.getByTestId("confirm-dialog-confirm").dblclick();
  expect((await post).postDataJSON()).toMatchObject({ simulation: true, seats_requested: 1, expected_total_amount_cents: total });
  await expect(checkout.getByTestId("checkout-booking-reference")).toHaveText(/^bkg_/);
  await expect(checkout.getByTestId("checkout-simulation-banner")).toBeVisible();
  await page.waitForTimeout(500);
  expect(writes).toEqual(["/api/bookings"]);
  expect(await checkout.textContent()).not.toMatch(modeAForbidden);

  await confirmStep(page, checkout, writes, "Schedule capture");
  await confirmStep(page, checkout, writes, "Simulate capture");
  await confirmStep(page, checkout, writes, "Simulate dispute");
  await expect(checkout.getByTestId("escrow-status")).toContainText("Disputed");
  await expect(checkout.getByTestId("escrow-invoice-button")).toHaveCount(0);
  await confirmStep(page, checkout, writes, "Cancel simulation");
  await expect(checkout.getByTestId("escrow-status")).toContainText("Refunded");
  expect(writes).toHaveLength(5);
});

test("FR: Mode A/B wording, my simulated bookings, reload, new tab, confirmed cancel and token privacy", async ({ page, context }) => {
  await page.addInitScript(() => {
    if (!localStorage.getItem("naviboat.locale")) localStorage.setItem("naviboat.locale", "fr");
  });
  const consoleText: string[] = [];
  page.on("console", message => consoleText.push(message.text()));
  const urls: string[] = [];
  page.on("request", request => urls.push(request.url()));
  const writes = bookingWrites(page);
  const berths = async () => (await (await page.request.get("/api/voyages/voyage-med-hop")).json()).legs[0].berths_left;
  const before = await berths();

  const modeA = await openCheckout(page, "offer-leg-med-modea", "Invitée A");
  await expect(page.locator("html")).toHaveAttribute("lang", "fr");
  await expect(page.getByTestId("offer-details").getByTestId("legal-mode-notice")).toContainText("zéro profit");
  await modeA.getByTestId("checkout-submit").click();
  let dialog = page.getByRole("dialog", { name: "Confirmer la réservation simulée" });
  await expect(dialog.getByTestId("confirm-dialog-mode")).toHaveText("Mode A · Co-navigation");
  await expect(dialog.getByText("Simulation — aucun paiement réel")).toBeVisible();
  await expect(dialog.getByTestId("confirm-dialog-amount")).toHaveText(/^\d+,\d{2}\s€$/);
  expect(await dialog.textContent()).not.toMatch(modeAForbidden);
  await dialog.getByTestId("confirm-dialog-confirm").click();
  await expect(modeA.getByTestId("checkout-booking-reference")).toBeVisible();
  await expect(modeA.getByText("Caisse de bord", { exact: true })).toBeVisible();
  expect(await page.getByTestId("offer-details").textContent()).not.toMatch(modeAForbidden);

  const modeB = await openCheckout(page, "offer-cabin-caribbean", "Invitée B");
  await modeB.getByTestId("checkout-submit").click();
  dialog = page.getByRole("dialog", { name: "Confirmer la réservation simulée" });
  await expect(dialog.getByTestId("confirm-dialog-mode")).toHaveText("Mode B · Location commerciale");
  await expect(dialog.getByText("Caution simulée bloquée séparément")).toBeVisible();
  await dialog.getByTestId("confirm-dialog-confirm").click();
  await expect(modeB.getByTestId("checkout-booking-reference")).toBeVisible();
  expect(writes).toHaveLength(2);
  expect(await berths()).toBe(before - 1);

  const stored: { booking_id: string; booking_token: string }[] =
    await page.evaluate(() => JSON.parse(sessionStorage.getItem("naviboat.guestBookings.v1") || "[]"));
  expect(stored).toHaveLength(2);
  const tokens = stored.map(entry => entry.booking_token);
  for (const token of tokens) {
    expect(page.url()).not.toContain(token);
    expect(JSON.stringify(await page.evaluate(() => ({ ...localStorage })))).not.toContain(token);
    expect(urls.some(url => url.includes(token))).toBe(false);
    expect(consoleText.some(text => text.includes(token))).toBe(false);
  }

  await page.goto("/?offer=offer-leg-med-modea");
  await page.reload();
  const berthsLeft = page.getByTestId("offer-details").getByTestId("offer-details-berths-left");
  await expect(berthsLeft).toHaveText(String(before - 1));
  await page.getByTestId("nav-my-bookings").click();
  const panel = page.getByTestId("tab-bookings-panel");
  await expect(panel.locator(".tab-booking")).toHaveCount(2);
  for (const { booking_id, booking_token } of stored) {
    const view = await (await page.request.get(`/api/bookings/${booking_id}`, { headers: { "Booking-Token": booking_token } })).json();
    const item = panel.getByTestId(`tab-booking-${booking_id}`);
    await expect(item.getByTestId("tab-booking-status")).toHaveText("Confirmée");
    const cents = view.escrow.authorized_amount_cents as number;
    await expect(item.getByTestId("tab-booking-total")).toHaveText(
      new RegExp(`^${Math.floor(cents / 100)},${String(cents % 100).padStart(2, "0")}\\s€$`));
  }
  const legItem = panel.getByTestId(`tab-booking-${stored[1].booking_id}`);
  await expect(legItem).toContainText("Mode A · Co-navigation");
  await expect(panel.getByTestId(`tab-booking-${stored[0].booking_id}`)).toContainText("Mode B · Location commerciale");
  expect(await legItem.textContent()).not.toMatch(modeAForbidden);

  const other = await context.newPage();
  await other.goto("/");
  await other.getByTestId("nav-my-bookings").click();
  await expect(other.getByTestId("tab-bookings-empty")).toHaveText("Aucune réservation simulée dans cet onglet pour l'instant");
  await other.close();

  await confirmStep(page, legItem, writes, "Annuler la réservation", "Confirmer : Annuler la réservation");
  expect(writes.at(-1)).toMatch(/^\/api\/bookings\/escrow\/esc_bkg_.+\/cancel$/);
  await expect(legItem.getByTestId("tab-booking-status")).toHaveText("Annulée");
  await expect(legItem.getByTestId("tab-booking-escrow")).toHaveText("Annulé");
  await expect(legItem.getByTestId("tab-booking-cancel")).toHaveCount(0);
  expect(await berths()).toBe(before);
  await page.keyboard.press("Escape");
  await expect(berthsLeft).toHaveText(String(before));
  for (const token of tokens) expect(urls.some(url => url.includes(token))).toBe(false);
});

test("a tab booking that is gone from the server can be removed", async ({ page }) => {
  await page.addInitScript(() => {
    if (sessionStorage.getItem("naviboat.guestBookings.v1")) return;
    sessionStorage.setItem("naviboat.guestBookings.v1", JSON.stringify([{
      booking_id: "bkg_missing", booking_token: "not-a-real-token", offer_id: "offer-leg-med-modea",
      created_at: "2026-12-01T10:00:00Z",
    }]));
  });
  await page.goto("/");
  await expect(page.getByTestId("nav-my-bookings-count")).toContainText("1");
  await page.getByTestId("nav-my-bookings").click();
  const item = page.getByTestId("tab-booking-bkg_missing");
  await expect(item.getByTestId("tab-booking-gone")).toHaveText("No longer on the server");
  await page.getByTestId("lang-switch-fr").evaluate(button => (button as HTMLButtonElement).click());
  await expect(item.getByTestId("tab-booking-gone")).toHaveText("N'existe plus sur le serveur");
  await item.getByTestId("tab-booking-remove").click();
  await expect(page.getByTestId("tab-bookings-empty")).toBeVisible();
  expect(await page.evaluate(() => sessionStorage.getItem("naviboat.guestBookings.v1"))).toBe("[]");
});

test("a failed quote keeps booking disabled until Retry price preview recovers it", async ({ page }) => {
  await page.addInitScript(() => localStorage.setItem("naviboat.locale", "fr"));
  const pricing = /\/api\/pricing\/preview\?/;
  await page.route(pricing, route => route.fulfill({ status: 503, json: { detail: "Pricing is warming up." } }));
  const checkout = await openCheckout(page, "offer-leg-med-modea");
  await expect(checkout.getByTestId("checkout-quote-error")).toHaveText(/HTTP 503\)\. .*Pricing is warming up\.$/);
  const retry = checkout.getByRole("button", { name: "Réessayer l'estimation" });
  await expect(retry).toBeVisible();
  await expect(checkout.getByTestId("checkout-submit")).toBeDisabled();
  await page.unroute(pricing);
  await retry.click();
  await expect(checkout.getByTestId("price-total")).toHaveText(/\d,\d{2}\s€/);
  await expect(checkout.getByTestId("checkout-submit")).toBeEnabled();
});

test("a second tab gets a translated conflict with the API reason and no second booking", async ({ page, context }) => {
  const year = randomInt(2100, 9999);
  const tabB = await context.newPage();
  const writesB = bookingWrites(tabB);
  const checkoutB = await openCheckout(tabB, "offer-bareboat-split", "Tab B");
  await checkoutB.getByTestId("checkout-start-date").fill(`${year}-07-01`);
  await checkoutB.getByTestId("checkout-end-date").fill(`${year}-07-03`);
  await expect(checkoutB.getByTestId("checkout-availability")).toHaveText("Selected dates are available.");

  const checkoutA = await openCheckout(page, "offer-bareboat-split", "Tab A");
  await checkoutA.getByTestId("checkout-start-date").fill(`${year}-07-01`);
  await checkoutA.getByTestId("checkout-end-date").fill(`${year}-07-03`);
  await expect(checkoutA.getByTestId("checkout-availability")).toHaveText("Selected dates are available.");
  expect((await submitAndConfirm(page, checkoutA)).ok()).toBe(true);

  const conflict = await submitAndConfirm(tabB, checkoutB);
  expect(conflict.status()).toBe(409);
  const { detail } = await conflict.json();
  await expect(checkoutB.getByTestId("checkout-error")).toHaveText(`These dates or berths are no longer available. ${detail}`);
  await expect(checkoutB.getByTestId("checkout-availability")).toHaveText("The selected dates are already reserved.");
  await expect(checkoutB.getByTestId("checkout-submit")).toBeDisabled();
  expect(writesB).toEqual(["/api/bookings"]);
  await tabB.close();
});

test("switching language keeps the checkout inputs and the server quote", async ({ page }) => {
  const checkout = await openCheckout(page, "offer-leg-med-modea", "Marin Test");
  const quote = page.waitForResponse(response => response.url().includes("/api/pricing/preview") && response.ok());
  await checkout.getByTestId("checkout-seats").fill("2");
  const { total_amount_cents: total } = await (await quote).json();
  const euros = `${Math.floor(total / 100)}`;
  await expect(checkout.getByTestId("price-total")).toHaveText(`€${euros}.${String(total % 100).padStart(2, "0")}`);
  await page.getByTestId("lang-switch-fr").click();
  await expect(checkout.getByTestId("checkout-guest-name")).toHaveValue("Marin Test");
  await expect(checkout.getByTestId("checkout-seats")).toHaveValue("2");
  await expect(checkout.getByTestId("price-total")).toHaveText(new RegExp(`^${euros},${String(total % 100).padStart(2, "0")}\\s€$`));
  await expect(checkout.getByRole("button", { name: "Envoyer la réservation simulée" })).toBeEnabled();
  await page.getByTestId("lang-switch-en").click();
  await expect(checkout.getByTestId("checkout-guest-name")).toHaveValue("Marin Test");
  await expect(page).toHaveURL(/offer=offer-leg-med-modea/);
});
