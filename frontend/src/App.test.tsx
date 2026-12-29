import { act, render, screen, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { expect, it, vi } from "vitest";
import App from "./App";
import type { Offer } from "./api";
import { bareboat, berry, leg, legOffer, ports, price, stats } from "./test/fixtures";

vi.mock("./MapView", () => ({
  MapView: ({ offers, onSelectOffer }: { offers: Offer[]; onSelectOffer: (id: string) => void }) =>
    <div aria-label="Map stub">{offers.map(offer =>
      <button key={offer.id} onClick={() => onSelectOffer(offer.id)}>Map marker {offer.title}</button>
    )}</div>,
}));

function deferred() {
  let resolve!: (response: Response) => void;
  const promise = new Promise<Response>(done => { resolve = done; });
  return { promise, resolve };
}

function reply(input: RequestInfo | URL) {
  const { pathname, searchParams } = new URL(String(input), "http://localhost");
  switch (pathname) {
    case "/api/ports":
      return Response.json(ports);
    case "/api/ports/catalog/stats":
      return Response.json(stats);
    case "/api/voyages":
      return Response.json([berry]);
    case "/api/voyages/showcase/berry-mappemonde":
      return Response.json(berry);
    case "/api/voyages/voyage-berry/legs/0":
      return Response.json({ ...leg, weather_window: null, formalities: "Contact the port",
        mpa_eez_alerts: null, degraded: true, degraded_reason: "Serving partner snapshot" });
    case "/api/offers": {
      const type = searchParams.get("offer_type");
      const mode = searchParams.get("legal_mode");
      return Response.json([bareboat, legOffer].filter(offer =>
        (!type || offer.offer_type === type) && (!mode || offer.legal_mode === mode)
      ));
    }
    case "/api/offers/offer-boat":
      return Response.json(bareboat);
    case "/api/offers/offer-leg":
      return Response.json(legOffer);
    case "/api/offers/offer-boat/compliance":
    case "/api/offers/offer-leg/compliance":
      return Response.json({ valid: true, errors: [] });
    case "/api/pricing/preview":
      return Response.json(searchParams.get("base_amount_cents") === "5000" ? price : {
        ...price, base_amount_cents: 4500, psp_fee_cents: 156, total_amount_cents: 4657,
      });
    default:
      return Response.json({ detail: "Offer not found" }, { status: 404 });
  }
}

function startApp(handler = async (input: RequestInfo | URL) => reply(input)) {
  const fetcher = vi.fn(handler);
  vi.stubGlobal("fetch", fetcher);
  render(<App />);
  return { fetcher, user: userEvent.setup() };
}

function details() {
  return within(screen.getByRole("region", { name: "Offer details" }));
}

it("keeps detail reads independent of catalogue filters when selecting a Berry leg", async () => {
  const { user, fetcher } = startApp();
  await user.selectOptions(screen.getByLabelText("Offer type"), "bareboat");
  expect(within(screen.getByLabelText("Legal mode")).getByRole("option", { name: /Mode A/ })).toBeDisabled();
  await user.click(screen.getByRole("button", { name: "Apply filters" }));
  const list = within(await screen.findByRole("region", { name: "Explore offers" }));
  expect(await list.findByRole("button", { name: /Test bareboat/ })).toBeVisible();
  expect(list.queryByRole("button", { name: /Test co-navigation leg/ })).toBeNull();
  expect(fetcher.mock.calls.some(([path]) => path === "/api/offers?offer_type=bareboat")).toBe(true);

  await user.click(screen.getByRole("button", { name: "Berry-Mappemonde" }));
  await user.click(await screen.findByRole("button", { name: /Leg 1 · Cádiz → Lorient/ }));
  const legDetail = within(await screen.findByRole("region", { name: "Leg detail" }));
  expect(legDetail.getByText("Contact the port")).toBeVisible();
  expect(legDetail.getByText("Unavailable from NAVIGUIDE")).toBeVisible();
  expect(screen.getByText(berry.expedition_summary!)).toBeVisible();
  expect(screen.getByRole("heading", { name: "NAVIGUIDE · illustrative planning route" })).toBeVisible();
  expect(legDetail.queryByText(/berths left/i)).toBeNull();
  expect(screen.getByText("NAVIGUIDE degraded mode")).toBeVisible();
  expect(await details().findByRole("heading", { name: "Test co-navigation leg" })).toBeVisible();
  expect(await details().findByText("€46.57")).toBeVisible();
  expect(details().getByText("Daily cost cap per person")).toBeVisible();
  expect(details().queryByText(/deposit|invoice/i)).toBeNull();
  expect(window.location.search).toContain("offer=offer-leg");
  expect(window.location.search).toContain("type=bareboat");
});

it("validates schedule filters and leaves unknown dates and availability out of confirmed matches", async () => {
  const { user } = startApp();
  await user.click(screen.getByText("Scheduled dates and berths"));
  const berthInput = screen.getByLabelText("Minimum available berths");
  await user.type(berthInput, "2.5");
  expect(screen.getByRole("alert")).toHaveTextContent("positive whole number");
  await user.click(screen.getByRole("button", { name: "Apply filters" }));
  expect(window.location.search).toBe("");
  await user.clear(berthInput);
  await user.type(berthInput, "6");
  await user.click(screen.getByRole("button", { name: "Apply filters" }));
  expect(await screen.findByText("No offers match these filters.")).toBeVisible();
  await user.click(within(screen.getByRole("region", { name: "Explore offers" }))
    .getByRole("button", { name: "Clear filters" }));
  expect(await screen.findByText("2 offers")).toBeVisible();
});

it("loads direct URLs, shows network and 404 errors, and retries by resource", async () => {
  window.history.replaceState(null, "", "/?offer=missing");
  let attempts = 0;
  const { user } = startApp(async input => {
    if (input === "/api/offers/missing" && attempts++ === 0) throw new TypeError("Offline");
    return reply(input);
  });
  expect(await details().findByRole("alert")).toHaveTextContent("Check your connection");
  await user.click(details().getByRole("button", { name: "Retry offer details" }));
  expect(await details().findByRole("alert")).toHaveTextContent("HTTP 404");
  expect(details().queryByRole("region", { name: "Price breakdown" })).toBeNull();
});

it("ignores out-of-order offer list and detail responses even when fetch ignores the abort signal", async () => {
  const oldCatalogue = deferred();
  const oldDetail = deferred();
  const { user } = startApp(async input => {
    if (input === "/api/offers?offer_type=bareboat") return oldCatalogue.promise;
    if (input === "/api/offers/offer-boat") return oldDetail.promise;
    return reply(input);
  });
  const list = within(await screen.findByRole("region", { name: "Explore offers" }));
  await user.click(await list.findByRole("button", { name: /Test bareboat/ }));
  expect(details().getByRole("status")).toHaveTextContent("Loading offer details");
  await user.click(screen.getByRole("button", { name: "Map marker Test co-navigation leg" }));
  expect(await details().findByText("€46.57")).toBeVisible();
  await act(() => { oldDetail.resolve(Response.json(bareboat)); });
  expect(details().getByRole("heading", { name: "Test co-navigation leg" })).toBeVisible();

  await user.selectOptions(screen.getByLabelText("Offer type"), "bareboat");
  await user.click(screen.getByRole("button", { name: "Apply filters" }));
  expect(screen.getByText("Loading offers…")).toBeVisible();
  await user.selectOptions(screen.getByLabelText("Offer type"), "voyage_leg");
  await user.click(screen.getByRole("button", { name: "Apply filters" }));
  expect(await screen.findByText("1 offer")).toBeVisible();
  await act(() => { oldCatalogue.resolve(Response.json([bareboat])); });
  expect(screen.getByRole("button", { name: "Map marker Test co-navigation leg" })).toBeVisible();
  expect(screen.queryByRole("button", { name: /Map marker Test bareboat/ })).toBeNull();
});

it("clears the old preview immediately when switching offers and ignores its late resolution", async () => {
  const delayed = deferred();
  const { user } = startApp(async input => {
    if (input === "/api/pricing/preview?base_amount_cents=5000") return delayed.promise;
    return reply(input);
  });
  await user.click(await screen.findByRole("button", { name: "Map marker Test bareboat" }));
  expect(await details().findByText("Loading price preview…")).toBeVisible();
  expect(details().getByText("No skipper is supplied with this offer.", { exact: false })).toBeVisible();
  expect(details().queryByText("Test certificate")).toBeNull();
  await user.click(screen.getByRole("button", { name: "Map marker Test co-navigation leg" }));
  expect(await details().findByText("€46.57")).toBeVisible();
  await act(() => { delayed.resolve(Response.json(price)); });
  expect(details().getByText("€46.57")).toBeVisible();
  expect(details().queryByText("€51.71")).toBeNull();
});

it("shows the NaviBoat logo next to its name, which screen readers hear once", async () => {
  startApp();
  const title = await screen.findByRole("heading", { level: 1, name: "NaviBoat" });
  const logo = title.closest("header")?.querySelector("img");
  expect(logo).toHaveAttribute("src", "/naviboat-logo.svg");
  expect(logo).toHaveAttribute("alt", "");
});
