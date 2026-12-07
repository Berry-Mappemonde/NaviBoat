import { randomUUID } from "node:crypto";
import { expect, test, type APIRequestContext, type Browser, type Locator, type Page, type Request } from "@playwright/test";
import { guardLiveApi } from "./live-guard";

const run = process.env.P7_FIXTURE_RUN;
const hostPassword = process.env.P7_HOST_PASSWORD;
const pixel = Buffer.from(
  "iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAQAAAC1HAwCAAAAC0lEQVR42mP8/x8AAwMCAO+jE2EAAAAASUVORK5CYII=", "base64",
);

const guardContext = guardLiveApi();

test.beforeEach(async ({ page }) => {
  test.skip(!run || !hostPassword, "Seed the disposable P7 browser database and set the P7 fixture variables.");
  if (process.env.P2_UNAVAILABLE_TILES === "1") {
    await page.route(/https:\/\/(?:[abc]\.)?tile\.openstreetmap\.org\//, route => route.abort());
    await page.route("https://unpkg.com/leaflet@1.9.4/dist/**", route => route.abort());
  }
});

async function registerGuest(page: Page) {
  await page.goto("/");
  await page.getByRole("button", { name: "Account", exact: true }).click();
  await page.getByRole("button", { name: "Register as a guest" }).click();
  await page.getByLabel("Full name").fill("P7 Test Guest");
  await page.getByLabel("Email").fill(`p7-guest-${randomUUID()}@example.com`);
  await page.getByLabel("Password").fill("P7-Test-Guest-Password");
  await page.getByRole("button", { name: "Create account" }).click();
  await expect(page.getByRole("heading", { name: "P7 Test Guest" })).toBeVisible();
}

async function openOffer(page: Page, offer: "leg" | "cabin" | "bareboat") {
  await page.goto(`/?offer=offer-p7-${offer}-${run}`);
  return page.getByRole("region", { name: "Offer details" });
}

async function book(details: Locator, page: Page, dates?: [string, string]) {
  await details.getByRole("button", { name: "Open booking simulation" }).click();
  const checkout = details.getByRole("region", { name: "Booking simulation" });
  await checkout.getByLabel("Guest name").fill("P7 Test Guest");
  if (dates) {
    await checkout.getByLabel("Start date").fill(dates[0]);
    await checkout.getByLabel("End date").fill(dates[1]);
  }
  const posted = page.waitForResponse(response =>
    new URL(response.url()).pathname === "/api/bookings" && response.request().method() === "POST");
  await checkout.getByRole("button", { name: "Submit simulated booking" }).click();
  await page.getByRole("dialog", { name: "Confirm simulated booking" }).getByRole("button", { name: "Confirm" }).click();
  const response = await posted;
  expect(response.ok(), await response.text()).toBeTruthy();
  const booking = await response.json();
  await expect(checkout.getByText("Awaiting confirmation from the offer manager.")).toBeVisible();
  return { checkout, id: booking.booking.id as string, escrowId: booking.escrow.id as string };
}

async function hostPage(browser: Browser) {
  const host = await browser.newPage({ baseURL: process.env.P2_BASE_URL || "http://127.0.0.1:5173" });
  await guardContext(host.context());
  if (process.env.P2_UNAVAILABLE_TILES === "1") {
    await host.route(/https:\/\/(?:[abc]\.)?tile\.openstreetmap\.org\//, route => route.abort());
  }
  await host.goto("/");
  await host.getByRole("button", { name: "Account", exact: true }).click();
  await host.getByLabel("Email").fill(`p7-host-${run}@example.com`);
  await host.getByLabel("Password").fill(hostPassword!);
  await host.getByRole("button", { name: "Sign in", exact: true }).click();
  await expect(host.getByRole("heading", { name: "P7 Test Host" })).toBeVisible();
  return host;
}

async function selectBooking(page: Page, id: string) {
  await page.getByRole("button", { name: "Account", exact: true }).click();
  await page.getByRole("button", { name: "Bookings", exact: true }).click();
  const bookings = page.getByRole("region", { name: "Your bookings" });
  await bookings.getByRole("button", { name: new RegExp(id) }).click();
  return bookings;
}

async function captureAsHost(page: Page, escrowId: string) {
  const token = await page.evaluate(() => sessionStorage.getItem("naviboat.session"));
  for (const status of ["capture_scheduled", "captured"]) {
    const response = await page.request.post(`/api/bookings/escrow/${escrowId}/departure`, {
      headers: { Authorization: `Bearer ${token}`, "Idempotency-Key": randomUUID() },
    });
    expect(response.ok(), await response.text()).toBeTruthy();
    expect((await response.json()).status).toBe(status);
  }
}

async function sendMessage(dialog: Locator, message: string) {
  await expect(dialog.getByText(/Keep messages, agreements, and payments on NaviBoat/)).toBeVisible();
  await dialog.getByLabel("Message", { exact: true }).fill(message);
  await dialog.getByRole("button", { name: "Send message" }).click();
  await expect(dialog.getByText(message, { exact: true })).toBeVisible();
}

// Go back must send no write; Confirm must send exactly one.
async function confirmWrite(trigger: Locator, title: string, path: RegExp) {
  const page = trigger.page();
  const writes: string[] = [];
  const track = (request: Request) => {
    if (request.method() !== "GET" && path.test(new URL(request.url()).pathname)) writes.push(request.url());
  };
  page.on("request", track);
  try {
    const dialog = page.getByRole("dialog", { name: `Confirm: ${title}` });
    await trigger.click();
    await dialog.getByTestId("confirm-dialog-go-back").click();
    await expect(dialog).toHaveCount(0);
    expect(writes, `${title}: Go back sends nothing`).toEqual([]);
    await trigger.click();
    await dialog.getByTestId("confirm-dialog-confirm").click();
    await expect.poll(() => writes.length, { message: `${title}: Confirm sends one write` }).toBe(1);
  } finally {
    page.off("request", track);
  }
}

async function condition(dialog: Locator, phase: "check-in" | "check-out") {
  await dialog.getByLabel("Hull and deck").check();
  await dialog.getByLabel("Safety equipment").check();
  await dialog.getByLabel("Condition photos").setInputFiles({
    name: "condition.png", mimeType: "image/png", buffer: pixel,
  });
  await dialog.getByLabel("Condition notes").fill(`Vessel photographed at ${phase}.`);
  await confirmWrite(dialog.getByRole("button", { name: `Record ${phase}`, exact: true }), `Record ${phase}`, /\/check-events$/);
  await expect(dialog.getByRole("status")).toContainText(`${phase} recorded.`.replace(/^c/, "C"));
}

async function rate(dialog: Locator, value: string, comment: string) {
  await dialog.getByLabel("Rating").selectOption(value);
  await dialog.getByLabel("Review comment").fill(comment);
  await confirmWrite(dialog.getByRole("button", { name: "Submit review" }), "Submit review", /\/reviews$/);
  await expect(dialog.getByRole("status")).toContainText("Review saved.");
  await expect(dialog.getByText(comment)).toBeVisible();
}

async function sign(card: Locator, role: "Guest" | "Host") {
  await card.getByText("Read contract terms", { exact: true }).click();
  await expect(card.getByText(/NaviBoat Mode B charter agreement/)).toBeVisible();
  await card.getByLabel("I agree to these charter terms.").check();
  await confirmWrite(card.getByRole("button", { name: "Sign contract" }), "Sign contract", /\/contract\/sign$/);
  await expect(card.getByRole("status")).toHaveText("Contract signed.");
  await expect(card.locator(`dt:text-is("${role} signature") + dd`))
    .toContainText("Signed");
}

async function assertBeacon(api: APIRequestContext, page: Page, tracker: Locator) {
  const sent = page.waitForResponse(response =>
    response.url().includes("/emergency") && response.request().method() === "POST");
  await confirmWrite(tracker.getByRole("button", { name: "Record demo emergency" }), "Record emergency alert", /\/emergency$/);
  const alert = await sent;
  expect(alert.status()).toBe(201);
  const body = await alert.json();
  expect(body).toMatchObject({ demo_mode: true, contacts_notified_json: [] });
  const route = await api.get(`/api/voyages/${body.voyage_id}/tracking?leg_index=${body.leg_index}`);
  expect(await route.json()).toMatchObject({ source: "naviguide", demo_mode: true });
  await expect(tracker.getByRole("status")).toContainText("Demo emergency logged");
}

test("book a Mode A leg", async ({ page, browser }) => {
  await page.setViewportSize({ width: 393, height: 850 });
  await registerGuest(page);
  const details = await openOffer(page, "leg");
  await details.getByRole("button", { name: "Message host" }).click();
  const drawer = page.getByRole("dialog", { name: "Messages" });
  await sendMessage(drawer, "Where do we board?");
  await page.keyboard.press("Escape");
  await expect(details.getByRole("button", { name: "Message host" })).toBeFocused();

  const { checkout, id, escrowId } = await book(details, page);
  const host = await hostPage(browser);
  try {
    await host.getByRole("button", { name: "Messages", exact: true }).click();
    const hostDrawer = host.getByRole("dialog", { name: "Messages" });
    await hostDrawer.getByRole("button", { name: /Where do we board/ }).click();
    await sendMessage(hostDrawer, "Board at the marina office.");
    await hostDrawer.getByRole("button", { name: "Close", exact: true }).click();
    const enquiry = page.waitForResponse(response => {
      const url = new URL(response.url());
      return url.pathname === "/api/messages" && url.searchParams.get("offer_id") === `offer-p7-leg-${run}`;
    });
    await details.getByRole("button", { name: "Message host" }).click();
    expect((await enquiry).ok()).toBeTruthy();
    await expect(drawer.getByRole("list", { name: "Conversation messages" }))
      .toContainText("Board at the marina office.");
    await drawer.getByRole("button", { name: "Close", exact: true }).click();
    const bookings = await selectBooking(host, id);
    await confirmWrite(bookings.getByRole("button", { name: "Confirm booking" }), "Confirm booking request", /\/confirm$/);
    await expect(bookings.getByText("Booking status · confirmed")).toBeVisible();
    await checkout.getByRole("button", { name: "Refresh booking" }).click();
    const trust = checkout.getByRole("region", { name: "Booking trust and safety" });
    await expect(trust.getByRole("region", { name: "Mode B contract and weather clause" })).toHaveCount(0);
    await trust.getByRole("button", { name: "Message booking participant" }).click();
    await sendMessage(drawer, "I will bring a life jacket.");
    await expect(drawer.getByText("Where do we board?", { exact: true })).toHaveCount(0);
    await drawer.getByRole("button", { name: "Close", exact: true }).click();

    await trust.getByRole("button", { name: "Check-in, check-out and reviews" }).click();
    const dialog = page.getByRole("dialog", { name: "Check-in, check-out and reviews" });
    await expect(dialog.getByRole("button", { name: "Submit review" })).toHaveCount(0);
    await condition(dialog, "check-in");
    await condition(dialog, "check-out");
    await dialog.getByText("Check-in · You", { exact: true }).click();
    await dialog.getByRole("button", { name: "View condition photo 1" }).click();
    await expect(dialog.getByRole("img", { name: "condition photo 1" })).toBeVisible();
    await dialog.getByRole("button", { name: "Close", exact: true }).click();
    await captureAsHost(host, escrowId);
    await checkout.getByRole("button", { name: "Refresh booking" }).click();
    await expect(checkout.getByRole("region", { name: "Escrow timeline" }).getByRole("status"))
      .toContainText("Captured");
    await trust.getByRole("button", { name: "Check-in, check-out and reviews" }).click();
    await rate(dialog, "5", "Clear boarding instructions.");
    await dialog.getByRole("button", { name: "Close", exact: true }).click();

    await host.reload();
    const refreshed = await selectBooking(host, id);
    await refreshed.getByRole("button", { name: "Check-in, check-out and reviews" }).click();
    const hostReview = host.getByRole("dialog", { name: "Check-in, check-out and reviews" });
    await rate(hostReview, "4", "Excellent preparation.");
    await expect(hostReview.getByText("Guest · 5 / 5")).toBeVisible();
    await expect(hostReview.getByText("Skipper or owner · 4 / 5")).toBeVisible();

    await page.getByRole("button", { name: "Berry-Mappemonde", exact: true }).click();
    const tracker = page.getByRole("region", { name: "Live leg tracker" });
    await expect(tracker.getByText("Demo mode — no real maritime distress alert transmitted")).toBeVisible();
    await expect(page.locator(".nb-track-marker")).toBeVisible();
    await assertBeacon(page.request, page, tracker);
    expect(await page.evaluate(() => document.documentElement.scrollWidth <= innerWidth)).toBe(true);
  } finally {
    await host.close();
  }
});

test("book a Mode B cabin", async ({ page, browser }) => {
  await registerGuest(page);
  const details = await openOffer(page, "cabin");
  const { checkout, id } = await book(details, page);
  const guestContract = checkout.getByRole("region", { name: "Mode B contract and weather clause" });
  await expect(guestContract.locator("code")).toHaveText(/^[a-f0-9]{64}$/);
  const hash = await guestContract.locator("code").textContent();
  await sign(guestContract, "Guest");

  const host = await hostPage(browser);
  try {
    const bookings = await selectBooking(host, id);
    await confirmWrite(bookings.getByRole("button", { name: "Confirm booking" }), "Confirm booking request", /\/confirm$/);
    await expect(bookings.getByText("Booking status · confirmed")).toBeVisible();
    const hostContract = bookings.getByRole("region", { name: "Mode B contract and weather clause" });
    await expect(hostContract.locator("code")).toHaveText(hash!);
    await sign(hostContract, "Host");
    await hostContract.getByText("Record an official weather notice", { exact: true }).click();
    await hostContract.getByLabel("Weather trigger").selectOption("bms");
    await hostContract.getByLabel("Official notice reference").fill("TEST-BMS-01");
    await confirmWrite(hostContract.getByRole("button", { name: "Apply weather clause" }), "Apply weather clause", /\/weather-clause$/);
    await expect(hostContract.getByRole("status")).toContainText("authorization was voided");
    await expect(hostContract.getByText(/Triggered · BMS/)).toBeVisible();
    await checkout.getByRole("button", { name: "Refresh booking" }).click();
    await expect(checkout.getByRole("region", { name: "Escrow timeline" }).getByRole("status"))
      .toContainText("Voided");
    await expect(guestContract.getByText("TEST-BMS-01")).toBeVisible();
    await expect(checkout.getByText(/Simulated deposit released/)).toBeVisible();
  } finally {
    await host.close();
  }
});

test("rent a bareboat", async ({ page, browser }) => {
  await registerGuest(page);
  const details = await openOffer(page, "bareboat");
  const { checkout, id, escrowId } = await book(details, page, ["2099-06-12", "2099-06-14"]);
  const guestContract = checkout.getByRole("region", { name: "Mode B contract and weather clause" });
  await sign(guestContract, "Guest");
  await expect(guestContract.getByText("2099-06-12 to 2099-06-14", { exact: false })).toBeVisible();
  const host = await hostPage(browser);
  try {
    const bookings = await selectBooking(host, id);
    await confirmWrite(bookings.getByRole("button", { name: "Confirm booking" }), "Confirm booking request", /\/confirm$/);
    await expect(bookings.getByText("Booking status · confirmed")).toBeVisible();
    const hostContract = bookings.getByRole("region", { name: "Mode B contract and weather clause" });
    await sign(hostContract, "Host");
    await captureAsHost(host, escrowId);
    await hostContract.getByText("Record an official weather notice", { exact: true }).click();
    await hostContract.getByLabel("Weather trigger").selectOption("government_warning");
    await hostContract.getByLabel("Official notice reference").fill("TEST-GOV-02");
    await confirmWrite(hostContract.getByRole("button", { name: "Apply weather clause" }), "Apply weather clause", /\/weather-clause$/);
    await expect(hostContract.getByRole("status")).toContainText("captured funds were refunded");
    await expect(hostContract.getByText("Triggered · Government warning")).toBeVisible();
    await checkout.getByRole("button", { name: "Refresh booking" }).click();
    await expect(checkout.getByRole("region", { name: "Escrow timeline" }).getByRole("status"))
      .toContainText("Refunded");
    await expect(checkout.getByText(/Simulated deposit released/)).toBeVisible();
  } finally {
    await host.close();
  }
});
