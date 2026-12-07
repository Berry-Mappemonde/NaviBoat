import { fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, beforeAll, describe, expect, it, vi } from "vitest";
import type { AccountApi, ReviewDocument } from "../api";
import { Dialog } from "../components/Dialog";
import { PublishWizard } from "../components/PublishWizard";
import { ReviewQueue } from "../components/ReviewQueue";
import { createI18n, dictionaries, I18nContext, type Locale } from "./core";
import { enPhrases, frPhrases } from "./phrases";
import type { ReactNode } from "react";

const placeholders = (text: string) => [...text.matchAll(/\{(\w+)\}/g)].map(match => match[1]).sort();
const modeAForbidden = /deposit|caution|invoice|factur|\bVAT\b|\bTVA\b|charter (?:contract|agreement)|contrat de location/i;

beforeAll(() => {
  HTMLDialogElement.prototype.showModal ??= function showModal(this: HTMLDialogElement) { this.open = true; };
  HTMLDialogElement.prototype.close ??= function close(this: HTMLDialogElement) { this.open = false; };
});

afterEach(() => {
  document.documentElement.lang = "en";
});

function inLocale(locale: Locale, node: ReactNode) {
  document.documentElement.lang = locale;
  return <I18nContext.Provider value={createI18n(locale)}>{node}</I18nContext.Provider>;
}

const doc: ReviewDocument = {
  id: "doc-1", owner_user_id: "owner-1", status: "pending", sha256: "ab".repeat(32), rejection_reason: null,
  uploaded_at: "2026-05-01T10:00:00Z", entity_type: "vessel", entity_id: "vessel-1", doc_kind: "vessel_nuc",
  stale: false, subject: null,
};

function reviewApi() {
  return {
    queue: vi.fn().mockResolvedValue([doc]),
    audit: vi.fn().mockResolvedValue([]),
    review: vi.fn().mockResolvedValue(undefined),
    download: vi.fn(),
  } as unknown as AccountApi & { review: ReturnType<typeof vi.fn> };
}

describe("phase 2 phrases", () => {
  it("translate every phrase into non-empty French with the same placeholders", () => {
    for (const [key, french] of Object.entries(frPhrases)) {
      expect(french.trim(), key).not.toBe("");
      expect(enPhrases[key as keyof typeof enPhrases].trim(), key).not.toBe("");
      expect(placeholders(french), key).toEqual(placeholders(enPhrases[key as keyof typeof enPhrases]));
    }
    expect(Object.keys(dictionaries.fr).sort()).toEqual(Object.keys(dictionaries.en).sort());
  });

  it("keep Mode A guidance free of deposit, invoice and charter-contract wording", () => {
    const key = "Mode A is strict cost sharing with zero profit. For an unscheduled leg, the participation amount is limited to one daily cap.";
    expect(dictionaries.en[key]).not.toMatch(modeAForbidden);
    expect(dictionaries.fr[key]).not.toMatch(modeAForbidden);
  });
});

describe("compliance review confirmation", () => {
  it("sends nothing on Go back or Escape and exactly one review on a double-clicked Confirm (FR)", async () => {
    const api = reviewApi();
    const user = userEvent.setup();
    render(inLocale("fr", <ReviewQueue api={api} />));
    const card = await screen.findByRole("article");
    await user.type(within(card).getByLabelText("Motif de la vérification"), "Certificat lisible");

    await user.click(within(card).getByRole("button", { name: "Approuver" }));
    const dialog = await screen.findByRole("dialog", { name: "Confirmer : Approuver le justificatif" });
    expect(within(dialog).queryByTestId("confirm-dialog-simulation")).toBeNull();
    expect(within(dialog).getByText("Certificat lisible")).toBeTruthy();
    await user.click(within(dialog).getByTestId("confirm-dialog-go-back"));
    expect(api.review).not.toHaveBeenCalled();

    await user.click(within(card).getByRole("button", { name: "Approuver" }));
    fireEvent.keyDown(await screen.findByRole("dialog"), { key: "Escape" });
    fireEvent(screen.getByRole("dialog"), new Event("cancel"));
    await waitFor(() => expect(screen.queryByRole("dialog")).toBeNull());
    expect(api.review).not.toHaveBeenCalled();

    await user.click(within(card).getByRole("button", { name: "Approuver" }));
    const confirm = within(await screen.findByRole("dialog")).getByTestId("confirm-dialog-confirm");
    fireEvent.click(confirm);
    fireEvent.click(confirm);
    await waitFor(() => expect(api.review).toHaveBeenCalledTimes(1));
    expect(api.review).toHaveBeenCalledWith("doc-1", "approved", "Certificat lisible");
    expect(await screen.findByText("Justificatif approuvé.")).toBeTruthy();
  });
});

describe("publish wizard in French", () => {
  it("renders the Mode A editor without deposit, invoice or charter-contract wording", async () => {
    const api = {
      offers: vi.fn().mockResolvedValue([]),
      vessels: { list: vi.fn().mockResolvedValue([]) },
      availableCredentials: vi.fn().mockResolvedValue([]),
      policies: { list: vi.fn().mockResolvedValue([]) },
    } as unknown as AccountApi;
    const { container } = render(inLocale("fr", (
      <PublishWizard api={api} ports={[]} voyages={[]} onPublished={vi.fn()} onChange={vi.fn()} onFleet={vi.fn()} />
    )));
    expect(await screen.findByRole("heading", { name: "Vos offres" })).toBeTruthy();
    await screen.findByRole("button", { name: "Publier l’offre" });
    const mode = container.querySelector<HTMLSelectElement>("select[name='mode']");
    if (mode) expect(mode.value).toBe("co_navigation");
    expect(container.textContent).not.toMatch(modeAForbidden);
    expect(container.textContent).not.toMatch(/\bSave draft\b|\bPublish offer\b/);
  });
});

describe("nested dialogs", () => {
  it("close only the inner dialog on Escape", () => {
    const outer = vi.fn();
    const inner = vi.fn();
    render(inLocale("en", <Dialog title="Trust" onDismiss={outer}><Dialog title="Confirm: Record check-in" onDismiss={inner}><p>body</p></Dialog></Dialog>));
    fireEvent(screen.getByRole("dialog", { name: "Confirm: Record check-in" }), new Event("cancel", { bubbles: false, cancelable: true }));
    expect(inner).toHaveBeenCalledTimes(1);
    expect(outer).not.toHaveBeenCalled();
  });
});
