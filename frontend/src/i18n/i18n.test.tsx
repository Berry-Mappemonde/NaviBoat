import { act, fireEvent, render, screen, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, beforeAll, describe, expect, it, vi } from "vitest";
import App from "../App";
import { ApiError, NetworkError, type BookingReceipt, type Offer } from "../api";
import { CheckoutPanel } from "../components/CheckoutPanel";
import { GuestBookingsDrawer } from "../components/GuestBookingsPanel";
import { OfferDetails } from "../components/OfferDetails";
import { formatCents, formatCount, formatDate, legalModeLabels, offerTypeLabels } from "../format";
import { addGuestBooking, guestBookingsKey, listGuestBookings, removeGuestBooking } from "../guestBookings";
import { bareboat, leg, legOffer, ports, price, stats } from "../test/fixtures";
import { createI18n, describeError, I18nContext, localeStorageKey, TimeoutError, type Locale } from "./core";
import { en } from "./en";
import { fr } from "./fr";
import type { ReactNode } from "react";

vi.mock("../MapView", () => ({ MapView: () => <div aria-label="Map stub" /> }));

const spaces = (text: string) => text.replace(/[\u00a0\u202f]/g, " ");
const placeholders = (text: string) => [...text.matchAll(/\{(\w+)\}/g)].map(match => match[1]).sort();
const modeAForbidden = /deposit|caution|invoice|factur|\bVAT\b|\bTVA\b|charter (?:contract|agreement)|contrat de location/i;

beforeAll(() => {
  HTMLDialogElement.prototype.showModal ??= function showModal(this: HTMLDialogElement) { this.open = true; };
  HTMLDialogElement.prototype.close ??= function close(this: HTMLDialogElement) { this.open = false; };
});

afterEach(() => {
  localStorage.clear();
  sessionStorage.clear();
  document.documentElement.lang = "en";
});

function inLocale(locale: Locale, node: ReactNode) {
  return <I18nContext.Provider value={createI18n(locale)}>{node}</I18nContext.Provider>;
}

describe("dictionaries", () => {
  it("have identical key sets, no empty values and matching placeholders", () => {
    expect(Object.keys(fr).sort()).toEqual(Object.keys(en).sort());
    for (const [key, value] of Object.entries(en)) {
      const french = fr[key as keyof typeof en];
      expect(value.trim(), key).not.toBe("");
      expect(french.trim(), key).not.toBe("");
      expect(placeholders(french), key).toEqual(placeholders(value));
    }
  });

  it("use the FR glossary and keep the existing English label exports", () => {
    expect(fr["legalMode.co_navigation"]).toBe("Mode A · Co-navigation");
    expect(fr["legalMode.commercial_charter"]).toBe("Mode B · Location commerciale");
    expect(fr["offerType.bareboat"]).toBe("Location coque nue");
    expect(fr["offerType.skippered_charter"]).toBe("Location avec skipper");
    expect(fr["offerType.voyage_leg"]).toBe("Étape de voyage");
    expect(fr["cash.region"]).toBe("Caisse de bord");
    expect(fr["details.deposit"]).toMatch(/^Caution/);
    expect(fr["escrow.region"]).toMatch(/séquestre simulé/i);
    expect(legalModeLabels.commercial_charter).toBe("Mode B · Commercial charter");
    expect(offerTypeLabels.cabin).toBe("Cabin");
  });

  it("never mention deposits, invoices or charter contracts in Mode A copy", () => {
    for (const dictionary of [en, fr]) {
      expect(dictionary["legalNotice.co_navigation"]).not.toMatch(modeAForbidden);
      expect(dictionary["legalMode.co_navigation"]).not.toMatch(modeAForbidden);
      expect(dictionary["confirm.simulation"]).not.toMatch(modeAForbidden);
    }
  });
});

describe("locale formatting", () => {
  it("formats server cents, dates and counts without recomputing them", () => {
    expect(formatCents(123456, "EUR")).toBe("€1,234.56");
    expect(spaces(formatCents(123456, "EUR", "fr"))).toBe("1 234,56 €");
    expect(spaces(formatCents(145000, "EUR", "fr"))).toBe("1 450,00 €");
    expect(formatCents(null, "EUR", "fr")).toBe("Inconnu");
    expect(formatDate("2027-05-15T00:25:00+08:00")).toBe("15 May 2027");
    expect(formatDate("2027-05-15", "fr")).toBe("15 mai 2027");
    expect(formatCount(31780)).toBe("31,780");
    expect(spaces(formatCount(31780, "fr"))).toBe("31 780");
  });

  it("translates error leads and appends the API detail exactly", () => {
    expect(describeError("fr", new ApiError(409, "x", "The selected dates are already reserved.")))
      .toBe("Conflit (HTTP 409). The selected dates are already reserved.");
    expect(describeError("en", new ApiError(429, "x", undefined, 30))).toContain("Retry in 30 s");
    expect(describeError("fr", new ApiError(503, "x"))).toContain("HTTP 503");
    expect(describeError("en", new ApiError(404, "x", "Offer not found"))).toBe("Not found (HTTP 404). Offer not found");
    expect(describeError("fr", new NetworkError("offline"))).toMatch(/^Impossible de joindre/);
    expect(describeError("en", new TimeoutError())).toMatch(/90 seconds/);
  });
});

function reply(input: RequestInfo | URL) {
  const { pathname } = new URL(String(input), "http://localhost");
  if (pathname === "/api/ports") return Response.json(ports);
  if (pathname === "/api/ports/catalog/stats") return Response.json(stats);
  if (pathname === "/api/voyages") return Response.json([]);
  if (pathname === "/api/offers") return Response.json([bareboat, legOffer]);
  return Response.json({ detail: "Not found" }, { status: 404 });
}

describe("language choice", () => {
  it("defaults to English, persists French across reloads and keeps the filters", async () => {
    vi.stubGlobal("fetch", vi.fn(async (input: RequestInfo | URL) => reply(input)));
    const user = userEvent.setup();
    const first = render(<App />);
    expect(await screen.findByText("2 offers")).toBeVisible();
    expect(document.documentElement.lang).toBe("en");
    expect(screen.getByRole("button", { name: "Explore" })).toBeVisible();
    await user.type(screen.getByLabelText("Area"), "Cádiz");

    await user.click(screen.getByRole("button", { name: "FR" }));
    expect(document.documentElement.lang).toBe("fr");
    expect(localStorage.getItem(localeStorageKey)).toBe("fr");
    expect(screen.getByRole("button", { name: "Explorer" })).toHaveAttribute("aria-current", "page");
    expect(screen.getByText("2 offres")).toBeVisible();
    expect(screen.getByLabelText("Zone")).toHaveValue("Cádiz");
    expect(screen.getByRole("button", { name: "FR" })).toHaveAttribute("aria-pressed", "true");

    first.unmount();
    render(<App />);
    expect(await screen.findByText("2 offres")).toBeVisible();
    expect(document.documentElement.lang).toBe("fr");
    await user.click(screen.getByRole("button", { name: "EN" }));
    expect(localStorage.getItem(localeStorageKey)).toBe("en");
    expect(screen.getByText("2 offers")).toBeVisible();
  });
});

const receipt: BookingReceipt = {
  booking: {
    id: "bkg_tab", offer_id: legOffer.id, status: "confirmed", simulation: true,
    start_date: null, end_date: null, seats_reserved: 1, contract_reference: null,
  },
  escrow: {
    id: "esc_bkg_tab", status: "authorized", capture_trigger: "leg_departure", authorized_amount_cents: 4657,
    deposit_amount_cents: null, deposit_released_at: null, capture_scheduled_at: null, captured_at: null,
    payout_pending_at: null, released_at: null,
  },
  cash_box: {
    items: [], days: 1, daily_cap_per_person_cents: 4200, people: null, actual_cost_cents: 0,
    actual_daily_share_per_person_cents: null, skipper_equal_share_cents: null, skipper_contribution_cents: null,
    guest_refund_cents: 0, settled_at: null,
  },
  invoice: null,
  pricing: { ...price, base_amount_cents: 4500, psp_fee_cents: 156, total_amount_cents: 4657 },
  booking_token: "secret-booking-token",
};

function checkoutServer() {
  const writes: { path: string; init?: RequestInit }[] = [];
  const fetcher = vi.fn(async (input: RequestInfo | URL, init?: RequestInit) => {
    const { pathname } = new URL(String(input), "http://localhost");
    if (init?.method === "POST") {
      writes.push({ path: pathname, init });
      if (pathname === "/api/bookings") return Response.json(receipt);
      if (pathname.endsWith("/cancel")) return Response.json({ ...receipt.escrow, status: "voided" });
      return Response.json({ ...receipt.escrow, status: "capture_scheduled", capture_scheduled_at: "2027-05-15" });
    }
    if (pathname === "/api/pricing/preview") return Response.json(receipt.pricing);
    if (pathname === "/api/bookings/bkg_tab") return Response.json(receipt);
    if (pathname === `/api/offers/${legOffer.id}`) return Response.json(legOffer);
    return Response.json({ detail: "Booking not found." }, { status: 404 });
  });
  vi.stubGlobal("fetch", fetcher);
  return writes;
}

async function fillCheckout(locale: Locale = "en") {
  const user = userEvent.setup();
  render(inLocale(locale, <CheckoutPanel offer={legOffer} leg={leg} token={null} onMessage={() => {}} />));
  await user.type(screen.getByTestId("checkout-guest-name"), "Tab guest");
  const submit = screen.getByTestId("checkout-submit");
  await vi.waitFor(() => expect(submit).toBeEnabled());
  return { user, submit };
}

describe("confirmation dialogs", () => {
  it("sends nothing on Go back or Escape and exactly one idempotent request on Confirm", async () => {
    const writes = checkoutServer();
    const { user, submit } = await fillCheckout();

    await user.click(submit);
    const dialog = within(screen.getByTestId("confirm-dialog"));
    expect(dialog.getByText("Simulation — no real payment")).toBeVisible();
    expect(dialog.getByText(legOffer.title)).toBeVisible();
    expect(dialog.getByText("Mode A · Co-navigation")).toBeVisible();
    expect(dialog.getByTestId("confirm-dialog-amount")).toHaveTextContent("€46.57");
    expect(screen.getByTestId("confirm-dialog").closest("dialog")!.textContent).not.toMatch(modeAForbidden);
    await user.click(dialog.getByRole("button", { name: "Go back" }));
    expect(screen.queryByTestId("confirm-dialog")).toBeNull();
    expect(writes).toHaveLength(0);

    await user.click(submit);
    fireEvent(screen.getByTestId("confirm-dialog").closest("dialog")!, new Event("cancel", { cancelable: true }));
    expect(screen.queryByTestId("confirm-dialog")).toBeNull();
    expect(writes).toHaveLength(0);

    await user.click(submit);
    const confirm = screen.getByTestId("confirm-dialog-confirm");
    fireEvent.click(confirm);
    fireEvent.click(confirm);
    expect(await screen.findByTestId("checkout-booking-reference")).toHaveTextContent("bkg_tab");
    expect(writes).toHaveLength(1);
    expect(new Headers(writes[0].init?.headers).get("Idempotency-Key")).toMatch(/^[a-f0-9]{32}$/);
    expect(JSON.parse(String(writes[0].init?.body))).toMatchObject({ simulation: true, seats_requested: 1 });

    await user.click(screen.getByTestId("escrow-scheduleCapture-button"));
    expect(screen.getByRole("heading", { name: "Confirm: Schedule capture" })).toBeVisible();
    await user.click(screen.getByRole("button", { name: "Go back" }));
    expect(writes).toHaveLength(1);
    await user.click(screen.getByTestId("escrow-scheduleCapture-button"));
    await user.click(screen.getByTestId("confirm-dialog-confirm"));
    await vi.waitFor(() => expect(writes).toHaveLength(2));
    expect(writes[1].path).toBe("/api/bookings/escrow/esc_bkg_tab/departure");
  });

  it("keeps Mode A checkout, dialog and receipt free of deposit, invoice and contract wording in FR", async () => {
    checkoutServer();
    const { user, submit } = await fillCheckout("fr");
    await user.click(submit);
    const dialog = screen.getByTestId("confirm-dialog").closest("dialog")!;
    expect(dialog).toHaveTextContent("Simulation — aucun paiement réel");
    expect(dialog.textContent).not.toMatch(modeAForbidden);
    await user.click(screen.getByTestId("confirm-dialog-confirm"));
    const panel = await screen.findByTestId("checkout-panel");
    await within(panel).findByText("Caisse de bord");
    expect(panel.textContent).not.toMatch(modeAForbidden);
    expect(screen.queryByTestId("escrow-invoice-button")).toBeNull();
  });

  it("shows the Mode B deposit only because the API provides it", () => {
    const details = (offer: Offer) => render(inLocale("fr", <OfferDetails offer={offer} ports={new Map()} compliance={null}
      price={null} token={null} onMessage={() => {}} />));
    const modeB = details(bareboat);
    expect(modeB.container).toHaveTextContent("Mode B · Location commerciale");
    expect(modeB.container).toHaveTextContent(/Caution hors total estimé\s*120,00\s€/);
    modeB.unmount();
    const modeA = details(legOffer);
    expect(modeA.container).toHaveTextContent("Mode A · Co-navigation");
    expect(modeA.container).toHaveTextContent("zéro profit");
    expect(modeA.container.textContent).not.toMatch(modeAForbidden);
  });
});

describe("guest bookings in this tab", () => {
  const entry = { booking_id: "bkg_tab", booking_token: "secret-booking-token", offer_id: legOffer.id, created_at: "2026-12-01T10:00:00Z" };

  it("stores only valid entries in sessionStorage and never in localStorage", () => {
    expect(listGuestBookings()).toEqual([]);
    sessionStorage.setItem(guestBookingsKey, "not json");
    expect(listGuestBookings()).toEqual([]);
    addGuestBooking(entry);
    addGuestBooking(entry);
    expect(listGuestBookings()).toEqual([entry]);
    expect(JSON.stringify({ ...localStorage })).not.toContain("secret-booking-token");
    sessionStorage.setItem(guestBookingsKey, JSON.stringify([entry, { booking_id: "x" }]));
    expect(listGuestBookings()).toEqual([entry]);
    removeGuestBooking("bkg_tab");
    expect(listGuestBookings()).toEqual([]);
  });

  it("is stored on guest booking success and re-read with the token", async () => {
    checkoutServer();
    const { user, submit } = await fillCheckout();
    await user.click(submit);
    await user.click(screen.getByTestId("confirm-dialog-confirm"));
    await screen.findByTestId("checkout-booking-reference");
    expect(listGuestBookings()).toMatchObject([{ booking_id: "bkg_tab", booking_token: "secret-booking-token" }]);
    expect(document.body.textContent).not.toContain("secret-booking-token");
  });

  it("lists, cancels after confirmation, and flags bookings gone from the server", async () => {
    const writes = checkoutServer();
    addGuestBooking(entry);
    addGuestBooking({ ...entry, booking_id: "bkg_gone" });
    const user = userEvent.setup();
    render(<GuestBookingsDrawer onDismiss={() => {}} />);
    const gone = within(await screen.findByTestId("tab-booking-bkg_gone"));
    expect(await gone.findByText("No longer on the server")).toBeVisible();
    const item = within(screen.getByTestId("tab-booking-bkg_tab"));
    expect(await item.findByTestId("tab-booking-total")).toHaveTextContent("€46.57");
    expect(item.getByTestId("tab-booking-status")).toHaveTextContent("Confirmed");

    await user.click(item.getByRole("button", { name: "Cancel booking" }));
    await user.click(screen.getByRole("button", { name: "Go back" }));
    expect(writes).toHaveLength(0);
    await user.click(item.getByRole("button", { name: "Cancel booking" }));
    await user.click(screen.getByTestId("confirm-dialog-confirm"));
    await vi.waitFor(() => expect(writes).toHaveLength(1));
    expect(writes[0].path).toBe("/api/bookings/escrow/esc_bkg_tab/cancel");
    expect(new Headers(writes[0].init?.headers).get("Booking-Token")).toBe("secret-booking-token");

    await user.click(gone.getByRole("button", { name: "Remove" }));
    expect(screen.queryByTestId("tab-booking-bkg_gone")).toBeNull();
    expect(listGuestBookings().map(item => item.booking_id)).toEqual(["bkg_tab"]);
  });

  it("shows the empty state for a tab without bookings", async () => {
    render(inLocale("fr", <GuestBookingsDrawer onDismiss={() => {}} />));
    expect(screen.getByTestId("tab-bookings-empty")).toHaveTextContent(
      "Aucune réservation simulée dans cet onglet pour l'instant");
    await act(async () => {});
  });
});
