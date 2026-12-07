import { randomUUID } from "node:crypto";
import { expect, test, type Page } from "@playwright/test";
import { guardLiveApi } from "./live-guard";

// Publishing asks first: Go back sends no publish request, Confirm sends exactly one.
async function publish(page: Page) {
  const publishes: string[] = [];
  const listener = (request: { method(): string; url(): string }) => {
    if (request.method() === "POST" && /\/api\/offers\/[^/]+\/publish$/.test(new URL(request.url()).pathname)) publishes.push(request.url());
  };
  page.on("request", listener);
  const trigger = page.getByRole("button", { name: "Publish offer", exact: true });
  const dialog = page.getByRole("dialog", { name: "Confirm: Publish offer" });
  await trigger.click();
  await dialog.getByTestId("confirm-dialog-go-back").click();
  await expect(dialog).toHaveCount(0);
  expect(publishes).toHaveLength(0);
  await trigger.click();
  await dialog.getByTestId("confirm-dialog-confirm").click();
  await expect.poll(() => publishes.length).toBe(1);
  page.off("request", listener);
}

const accounts = {
  captain: [process.env.P3_CAPTAIN_EMAIL, process.env.P3_CAPTAIN_PASSWORD],
  owner: [process.env.P3_OWNER_EMAIL, process.env.P3_OWNER_PASSWORD],
  reviewer: [process.env.P3_REVIEWER_EMAIL, process.env.P3_REVIEWER_PASSWORD],
};

async function signIn(page: Page, role: keyof typeof accounts) {
  const [email, password] = accounts[role];
  if (!email || !password) throw new Error(`Provide disposable P3 ${role} account credentials.`);
  await page.goto("/");
  await page.getByRole("button", { name: "Account", exact: true }).click();
  await page.getByLabel("Email").fill(email);
  await page.getByLabel("Password").fill(password);
  await page.getByRole("button", { name: "Sign in", exact: true }).click();
  await expect(page.getByRole("button", { name: "Sign out", exact: true })).toBeVisible();
}

guardLiveApi();

test.beforeEach(async ({ page }) => {
  if (process.env.P2_UNAVAILABLE_TILES === "1") {
    await page.route(/https:\/\/(?:[abc]\.)?tile\.openstreetmap\.org\//, route => route.abort());
    await page.route("https://unpkg.com/leaflet@1.9.4/dist/**", route => route.abort());
  }
});

test("publish a Mode A leg", async ({ page }) => {
  test.skip(accounts.captain.some(value => !value), "Requires a disposable captain account.");
  const title = `Playwright co-navigation ${randomUUID().slice(0, 8)}`;
  await page.setViewportSize({ width: 390, height: 844 });
  await signIn(page, "captain");
  await page.getByRole("button", { name: "Publish offers", exact: true }).click();
  await expect(page.getByRole("combobox", { name: "Offer type", exact: true })).toHaveValue("voyage_leg");
  await expect(page.getByRole("combobox", { name: "Legal mode", exact: true })).toHaveValue("co_navigation");
  await page.getByLabel("Offer title").fill(title);
  await page.getByRole("combobox", { name: "Voyage", exact: true }).selectOption("voyage-med-hop");
  await page.getByRole("combobox", { name: "Departure port", exact: true }).selectOption("port-lorient");
  await page.getByRole("combobox", { name: "Arrival port", exact: true }).selectOption("port-cadiz");
  await page.getByLabel("Participation amount (EUR cents)").fill("2000");
  await page.getByLabel("Daily cap per person (EUR cents)").fill("2500");
  await page.getByLabel("The skipper pays an equal share").check();
  await page.getByLabel("Participation covers shared costs with zero profit").check();
  await expect(page.getByLabel(/deposit/i)).toHaveCount(0);
  await page.getByRole("button", { name: "Save draft", exact: true }).click();
  await expect(page.getByText("Draft saved privately.", { exact: true })).toBeVisible();
  const catalogue = await (await page.request.get("/api/offers")).json();
  expect(catalogue.some((offer: { title: string }) => offer.title === title)).toBe(false);

  await publish(page);
  await expect(page.getByText("Offer published.", { exact: true })).toBeVisible();
  await page.getByRole("button", { name: "View published offer" }).click();
  const details = page.getByRole("region", { name: "Offer details", exact: true });
  await expect(details.getByRole("heading", { name: title })).toBeVisible();
  await expect(details.getByText("Daily cost cap per person")).toBeVisible();
  await expect(details.getByText("€25.00", { exact: true })).toBeVisible();
  await expect(details.getByText(/deposit|invoice/i)).toHaveCount(0);
  expect(await page.evaluate(() => document.documentElement.scrollWidth <= innerWidth)).toBe(true);
});

test("publish a Mode B cabin", async ({ page, browser }) => {
  test.skip([...accounts.owner, ...accounts.reviewer].some(value => !value),
    "Requires disposable owner and ops_compliance accounts.");
  test.setTimeout(90_000);
  const suffix = randomUUID().slice(0, 8);
  const title = `Playwright cabin ${suffix}`;
  const vessel = `Playwright Tern ${suffix}`;
  const credential = `CAP-${suffix}`;
  const policy = `POL-${suffix}`;
  const date = (offset: number) => new Date(Date.now() + offset * 86_400_000).toISOString().slice(0, 10);
  await signIn(page, "owner");
  await page.getByRole("button", { name: "Publish offers", exact: true }).click();
  await page.getByRole("combobox", { name: "Offer type", exact: true }).selectOption("cabin");
  await expect(page.getByRole("combobox", { name: "Legal mode", exact: true })).toHaveValue("commercial_charter");
  await expect(page.getByRole("combobox", { name: "Legal mode", exact: true })).toBeDisabled();
  await expect(page.getByText("Select a vessel with approved NUC evidence.")).toBeVisible();
  await expect(page.getByText("Select an approved, current professional skipper credential.")).toBeVisible();
  await expect(page.getByText("Select approved, active passenger liability insurance for this vessel.")).toBeVisible();
  await page.getByLabel("Offer title").fill(title);
  await page.getByRole("searchbox", { name: "Search home port by name" }).fill("Brest");
  await page.getByRole("combobox", { name: "Home port", exact: true }).selectOption("port-brest");
  await page.getByLabel("Base price (EUR cents)").fill("40000");
  await publish(page);
  await expect(page.getByRole("alert")).toContainText("approved NUC");

  await page.getByRole("button", { name: "Manage compliance evidence" }).click();
  await page.getByRole("button", { name: "Add vessel" }).click();
  await page.getByLabel("Vessel name").fill(vessel);
  await page.getByLabel("Registration number").fill(`FR-${suffix}`);
  await page.getByLabel("Flag state (two letters)").fill("FR");
  await page.getByLabel("Length in metres").fill("12.8");
  await page.getByLabel("Cabins", { exact: true }).fill("3");
  await page.getByLabel("Capacity (people)").fill("6");
  await page.getByRole("button", { name: "Save vessel" }).click();
  await expect(page.getByText(vessel, { exact: true })).toBeVisible();

  await page.getByRole("button", { name: "Add credential" }).click();
  await page.getByLabel("Credential reference").fill(credential);
  await page.getByLabel("Issue date").fill(date(-30));
  await page.getByLabel("Expiry date").fill(date(365));
  await page.getByRole("button", { name: "Save credential" }).click();
  await expect(page.getByText(credential, { exact: false }).first()).toBeVisible();

  await page.getByRole("button", { name: "Add policy" }).click();
  await page.getByRole("combobox", { name: "Insured vessel", exact: true }).selectOption({ label: vessel });
  await page.getByLabel("Insurer", { exact: true }).fill("Playwright Mutual");
  await page.getByLabel("Policy number").fill(policy);
  await page.getByLabel("Coverage starts").fill(date(-1));
  await page.getByLabel("Coverage ends").fill(date(365));
  await page.getByLabel("Passenger liability covered").check();
  await page.getByRole("button", { name: "Save policy" }).click();
  await expect(page.getByText(`Playwright Mutual · ${policy}`, { exact: true })).toBeVisible();

  for (const label of [`Vessel NUC · ${vessel}`, `Skipper licence · ${credential}`, `Passenger liability · ${policy}`]) {
    await page.getByRole("combobox", { name: "Evidence for", exact: true }).selectOption({ label });
    await page.getByLabel("Evidence file, up to 5 MiB").setInputFiles({
      name: "synthetic-evidence.txt", mimeType: "text/plain", buffer: Buffer.from(`Disposable test record for ${label}`),
    });
    await page.getByRole("button", { name: "Upload evidence" }).click();
    await expect(page.getByText("Evidence submitted for review.", { exact: true })).toBeVisible();
  }

  const context = await browser.newContext({ baseURL: new URL(page.url()).origin, acceptDownloads: true });
  try {
    const reviewer = await context.newPage();
    await signIn(reviewer, "reviewer");
    const reviews = [
      ["Vessel NUC", vessel],
      ["Skipper licence", credential],
      ["Passenger liability insurance", policy],
    ];
    for (const [kind, reference] of reviews) {
      const card = reviewer.getByRole("article", { name: kind, exact: true }).filter({ hasText: reference });
      await expect(card).toBeVisible();
      if (kind === "Vessel NUC") {
        const [download] = await Promise.all([
          reviewer.waitForEvent("download"),
          card.getByRole("button", { name: "Download evidence" }).click(),
        ]);
        expect(await download.failure()).toBeNull();
      }
      await card.getByLabel("Review reason").fill(`Verified disposable evidence ${reference}`);
      await card.getByRole("button", { name: "Approve", exact: true }).click();
      await reviewer.getByRole("dialog", { name: "Confirm: Approve evidence" }).getByTestId("confirm-dialog-confirm").click();
      await expect(card).toHaveCount(0);
      await expect(reviewer.getByText(`Verified disposable evidence ${reference}`, { exact: true })).toBeVisible();
    }
  } finally {
    await context.close();
  }

  await page.getByRole("button", { name: "Publish offers", exact: true }).click();
  await page.getByRole("button", { name: `${title} Draft` }).click();
  await page.getByRole("combobox", { name: "Vessel", exact: true }).selectOption({ label: `${vessel} · NUC verified` });
  await page.getByRole("combobox", { name: "Professional skipper credential", exact: true }).selectOption({ label: `Capitaine 200 · ${credential} · Current` });
  await page.getByRole("combobox", { name: "Passenger liability insurance", exact: true }).selectOption({ label: `Playwright Mutual · ${policy} · Active` });
  await expect(page.getByText("Before you can publish")).toHaveCount(0);
  await publish(page);
  await expect(page.getByText("Offer published.", { exact: true })).toBeVisible();
  await page.getByRole("button", { name: "View published offer" }).click();
  const details = page.getByRole("region", { name: "Offer details", exact: true });
  await expect(details.getByRole("heading", { name: title })).toBeVisible();
  await expect(details.getByText("12.8 m", { exact: true })).toBeVisible();
  await expect(details.getByText("6 people", { exact: true })).toBeVisible();
  const badges = details.getByRole("list", { name: "Commercial evidence" });
  await expect(badges.getByRole("listitem")).toHaveText([
    "Commercial-use vessel verified", "Passenger liability insurance verified",
    "Professional skipper credential verified",
  ]);
  await expect(details.getByText("Policy on file", { exact: true })).toBeVisible();
  await expect(details.getByText(/Mode B/).first()).toBeVisible();
});
