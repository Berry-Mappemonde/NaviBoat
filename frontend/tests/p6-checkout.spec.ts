import { randomInt } from "node:crypto";
import { expect, test, type Page } from "@playwright/test";

async function openCheckout(page: Page, offer: string) {
  await page.goto(`/?offer=${offer}`);
  const details = page.getByRole("region", { name: "Offer details" });
  await details.getByRole("button", { name: "Open booking simulation" }).click();
  const checkout = details.getByRole("region", { name: "Booking simulation" });
  await expect(checkout.getByText("Demonstration simulation — no real payment or card charge occurs"))
    .toBeVisible();
  await checkout.getByLabel("Guest name").fill("Playwright guest");
  return checkout;
}

test.beforeEach(async ({ page }) => {
  if (process.env.P2_UNAVAILABLE_TILES === "1") {
    await page.route(/https:\/\/(?:[abc]\.)?tile\.openstreetmap\.org\//, route => route.abort());
    await page.route("https://unpkg.com/leaflet@1.9.4/dist/**", route => route.abort());
  }
});

test("mobile co-navigation checkout reconciles the ship’s cash box", async ({ page }) => {
  await page.setViewportSize({ width: 390, height: 844 });
  const checkout = await openCheckout(page, process.env.P6_MODE_A_OFFER || "offer-berry-leg-03");
  const quote = page.waitForResponse(response => response.url().includes(
    "/api/pricing/preview?base_amount_cents=8400",
  ) && response.ok());
  await checkout.getByLabel("Seats").fill("2");
  await quote;
  await expect(checkout.getByText("€84.00", { exact: true })).toBeVisible();

  await page.route("**/api/bookings", async route => {
    await route.fetch();
    await route.abort("failed");
  }, { times: 1 });
  const bookingPost = () => page.waitForRequest(request =>
    new URL(request.url()).pathname === "/api/bookings" && request.method() === "POST");
  const post = bookingPost();
  await checkout.getByRole("button", { name: "Submit simulated booking" }).click();
  const request = await post;
  const key = request.headers()["idempotency-key"];
  expect(key).toMatch(/^[a-f0-9]{32}$/);
  expect(request.postDataJSON()).toMatchObject({ seats_requested: 2 });
  await expect(checkout.getByRole("alert")).toBeVisible();
  const retry = bookingPost();
  await checkout.getByRole("button", { name: "Submit simulated booking" }).click();
  expect((await retry).headers()["idempotency-key"]).toBe(key);

  const timeline = checkout.getByRole("region", { name: "Escrow timeline" });
  await expect(timeline.getByRole("status")).toContainText("Authorized");
  const cash = checkout.getByRole("region", { name: "Ship’s Cash Box" });
  await expect(cash.getByText("Daily cap per person")).toBeVisible();
  await expect(checkout.getByRole("region", { name: "VAT invoice summary" })).toHaveCount(0);

  await checkout.getByRole("button", { name: "Schedule capture" }).click();
  await expect(timeline.getByRole("status")).toContainText("Capture scheduled");
  await checkout.getByRole("button", { name: "Simulate capture" }).click();
  await expect(timeline.getByRole("status")).toContainText("Captured");
  await checkout.getByRole("button", { name: "Simulate arrival" }).click();
  await expect(timeline.getByRole("status")).toContainText("Payout pending");
  await expect(cash.getByText("Skipper’s equal share")).toBeVisible();
  await expect(cash.getByText("Guest regularization refund")).toBeVisible();
  await expect(cash.getByText("€84.00", { exact: true })).toBeVisible();
  await checkout.getByRole("button", { name: "Simulate payout" }).click();
  await expect(timeline.getByRole("status")).toContainText("Paid out");
  expect(await page.evaluate(() => document.documentElement.scrollWidth <= innerWidth)).toBe(true);
});

test("commercial checkout uses dates, releases the deposit, and issues a VAT invoice", async ({ page }) => {
  const checkout = await openCheckout(page, "offer-bareboat-split");
  const year = randomInt(2100, 9999);
  await checkout.getByLabel("Start date").fill(`${year}-06-12`);
  await checkout.getByLabel("End date").fill(`${year}-06-14`);
  await expect(checkout.getByText("Selected dates are available.")).toBeVisible();
  await checkout.getByRole("button", { name: "Submit simulated booking" }).click();

  const invoice = checkout.getByRole("region", { name: "VAT invoice summary" });
  await expect(invoice.getByText(/SIM-CONTRACT-bkg_/)).toBeVisible();
  await expect(invoice.getByText("Simulated VAT (20%)")).toBeVisible();
  await expect(checkout.getByText(/Separate simulated deposit hold/)).toBeVisible();
  await expect(checkout.getByRole("region", { name: "Ship’s Cash Box" })).toHaveCount(0);

  for (const action of ["Schedule capture", "Simulate capture", "Simulate arrival", "Simulate payout"]) {
    await checkout.getByRole("button", { name: action }).click();
  }
  await expect(checkout.getByText(/Simulated deposit released/)).toBeVisible();
  await checkout.getByRole("button", { name: "Generate simulated VAT invoice" }).click();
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
  const checkout = await openCheckout(page, "offer-cabin-caribbean");
  await expect(checkout.getByLabel("Seats")).toHaveAttribute("max", "2");
  await checkout.getByLabel("Seats").fill("2");
  await checkout.getByRole("button", { name: "Submit simulated booking" }).click();
  await expect(checkout.getByRole("region", { name: "Escrow timeline" })).toBeVisible();
  await checkout.getByRole("button", { name: "Cancel simulation" }).click();
  await expect(checkout.getByRole("region", { name: "Escrow timeline" }).getByRole("status"))
    .toContainText("Voided");
  const offers = await (await page.request.get("/api/voyages/voyage-caribbean-cabin")).json();
  expect(offers.legs[0].berths_left).toBe(2);
});
