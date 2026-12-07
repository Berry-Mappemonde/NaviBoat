import { render, screen, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { beforeEach, expect, it, vi } from "vitest";
import { ApiError, type ExpeditionGearList } from "../api";
import { createI18n, I18nContext } from "../i18n/core";
import { openExternal } from "../openExternal";
import { ExpeditionGear } from "./ExpeditionGear";

vi.mock("../openExternal", () => ({ openExternal: vi.fn() }));

const jacketUrl = "https://buy.trychannel3.com/11111111-1111-1111-1111-111111111111";
const approveUrl = "https://www.sandbox.paypal.com/checkoutnow?token=SANDBOXORDER1234";

function payload(priced: boolean, funded = false): ExpeditionGearList {
  return {
    title: "Équipement de l'expédition",
    degraded: !priced || true,
    degraded_code: priced ? "channel3_key_missing" : "channel3_no_price",
    channel3_configured: false,
    affiliate_label: "lien affilié",
    association_spends_via_channel3: false,
    paypal_sandbox: true,
    items: [{
      id: priced ? "gear-c3-jacket" : null,
      query: "Helly Hansen Skagen Offshore jacket",
      title: priced ? "Skagen Offshore jacket" : null,
      merchant: priced ? "Helly Hansen" : null,
      merchant_domain: priced ? "hellyhansen.com" : null,
      price_amount_minor: priced ? 43000 : null,
      price_currency: priced ? "EUR" : null,
      price_source: priced ? "channel3" : null,
      affiliate: {
        label: "lien affilié",
        url: priced ? jacketUrl : null,
        attribution: "inactive",
      },
      donation: {
        target_amount_minor: priced ? 43000 : null,
        funded_amount_minor: funded ? 43000 : 0,
        funded_pct: priced ? (funded ? 100 : 0) : null,
        fully_funded: funded,
        donation_count: funded ? 1 : 0,
        buy_url: funded ? jacketUrl : null,
        buy_hidden: !funded,
      },
    }],
  };
}

function renderGear() {
  return render(
    <I18nContext.Provider value={createI18n("fr")}>
      <ExpeditionGear />
    </I18nContext.Provider>,
  );
}

beforeEach(() => {
  window.history.replaceState(null, "", "/");
  vi.mocked(openExternal).mockReset();
  vi.stubGlobal("fetch", vi.fn(async () => Response.json(payload(true))));
});

it("shows a Channel3 price, the merchant and a visible affiliate mention", async () => {
  renderGear();
  const affiliate = within(await screen.findByTestId("gear-affiliate"));
  expect(await affiliate.findByText("Skagen Offshore jacket")).toBeVisible();
  expect(affiliate.getByText(/Helly Hansen/)).toBeVisible();
  expect(affiliate.getByTestId("gear-price").textContent?.replace(/\s/g, "")).toMatch(/430,00/);
  const link = affiliate.getByTestId("gear-affiliate-link-0");
  expect(link).toHaveAttribute("href", jacketUrl);
  expect(link).toHaveAttribute("rel", "sponsored noopener noreferrer");
  expect(link).toHaveTextContent("lien affilié");
  expect(screen.getByTestId("gear-affiliate-badge")).toHaveTextContent("lien affilié");
  expect(screen.getByTestId("gear-key-missing")).toBeVisible();

  const donation = within(screen.getByTestId("gear-donation"));
  expect(donation.getByTestId("gear-buy-hidden-0")).toHaveTextContent(/masqué/);
  expect(donation.queryByTestId("gear-donation-link-0")).toBeNull();
  expect(donation.getByTestId("gear-no-spend")).toHaveTextContent(/ne dépense jamais/);
});

it("shows no price and no purchase link when Channel3 returned nothing", async () => {
  vi.stubGlobal("fetch", vi.fn(async () => Response.json(payload(false))));
  renderGear();
  expect(await screen.findByTestId("gear-no-price")).toBeVisible();
  expect(screen.queryByTestId("gear-price")).toBeNull();
  expect(screen.getAllByTestId("gear-price-unavailable").length).toBeGreaterThan(0);
  expect(screen.queryByRole("link", { name: "lien affilié" })).toBeNull();
  expect(document.body.textContent).not.toMatch(/430/);
});

it("reveals the donation purchase link only once the article is fully funded", async () => {
  vi.stubGlobal("fetch", vi.fn(async () => Response.json({
    ...payload(true, true),
    degraded_code: null,
    degraded: false,
    channel3_configured: true,
  })));
  renderGear();
  const donation = within(await screen.findByTestId("gear-donation"));
  expect(await donation.findByTestId("gear-donation-link-0")).toHaveAttribute("href", jacketUrl);
  expect(donation.queryByTestId("gear-donate-0")).toBeNull();
});

it("opens only a PayPal sandbox approval and explains a sandbox refusal", async () => {
  const user = userEvent.setup();
  const fetcher = vi.fn(async (_input: RequestInfo | URL, init?: RequestInit) => {
    if (init?.method === "POST") {
      return Response.json({ detail: "paypal_sandbox_unavailable" }, { status: 503 });
    }
    return Response.json(payload(true));
  });
  vi.stubGlobal("fetch", fetcher);
  renderGear();
  const donation = within(await screen.findByTestId("gear-donation"));
  await user.type(donation.getByRole("textbox", { name: "Montant sandbox" }), "10.00");
  await user.click(donation.getByRole("button", { name: "Donner via PayPal sandbox" }));
  expect(await screen.findByTestId("gear-action-error")).toHaveTextContent(/Aucun paiement/);
  expect(openExternal).not.toHaveBeenCalled();

  fetcher.mockImplementation(async (_input: RequestInfo | URL, init?: RequestInit) => {
    if (init?.method === "POST") {
      return Response.json({
        sandbox: true,
        order_id: "SANDBOXORDER1234",
        approve_url: "https://www.paypal.com/checkoutnow?token=LIVE",
        amount: "10.00",
        currency: "EUR",
        project_id: "gear-c3-jacket",
      });
    }
    return Response.json(payload(true));
  });
  await user.click(donation.getByRole("button", { name: "Donner via PayPal sandbox" }));
  expect(openExternal).not.toHaveBeenCalled();

  fetcher.mockImplementation(async (_input: RequestInfo | URL, init?: RequestInit) => {
    if (init?.method === "POST") {
      const body = JSON.parse(String(init.body));
      expect(body).toEqual({ amount: "10.00" });
      return Response.json({
        sandbox: true,
        order_id: "SANDBOXORDER1234",
        approve_url: approveUrl,
        amount: "10.00",
        currency: "EUR",
        project_id: "gear-c3-jacket",
      });
    }
    return Response.json(payload(true));
  });
  await user.click(donation.getByRole("button", { name: "Donner via PayPal sandbox" }));
  expect(openExternal).toHaveBeenCalledWith(approveUrl);
});

it("does not surface a secret when the donation request fails", async () => {
  vi.stubGlobal("fetch", vi.fn(async (_input: RequestInfo | URL, init?: RequestInit) => {
    if (init?.method === "POST") throw new ApiError(503, "hidden", "paypal_sandbox_unavailable");
    return Response.json(payload(true));
  }));
  const user = userEvent.setup();
  renderGear();
  const donation = within(await screen.findByTestId("gear-donation"));
  await user.type(donation.getByRole("textbox", { name: "Montant sandbox" }), "1");
  await user.click(donation.getByRole("button", { name: "Donner via PayPal sandbox" }));
  const alert = await screen.findByTestId("gear-action-error");
  expect(alert.textContent).not.toMatch(/CLIENT_SECRET|API_KEY/);
});
