import type { CredentialType, EvidenceKind, LegalMode, Offer, OfferType, PriceBreakdown } from "./api";

export const offerTypeLabels: Record<OfferType, string> = {
  bareboat: "Bareboat",
  skippered_charter: "Skippered charter",
  cabin: "Cabin",
  voyage_leg: "Voyage leg",
};

export const legalModeLabels: Record<LegalMode, string> = {
  co_navigation: "Mode A · Co-navigation",
  commercial_charter: "Mode B · Commercial charter",
};

export function baseLabel(mode: LegalMode) {
  return mode === "co_navigation" ? "Cost share" : "Offer amount";
}

export function isMoneyAmount(cents: unknown): cents is number {
  return typeof cents === "number" && Number.isSafeInteger(cents) && cents >= 0;
}

export function formatCents(cents: number | null, currency: string) {
  if (!isMoneyAmount(cents) || !/^[A-Z]{3}$/.test(currency)) return "Unknown";
  return new Intl.NumberFormat("en-IE", { style: "currency", currency }).format(cents / 100);
}

export function calendarDate(source: string | null) {
  const day = source?.match(/^(\d{4}-\d{2}-\d{2})(?:T|$)/)?.[1];
  if (!day || day.startsWith("0000")) return null;
  const date = new Date(`${day}T00:00:00Z`);
  return Number.isFinite(date.getTime()) && date.toISOString().slice(0, 10) === day
    ? day
    : null;
}

export function formatDate(source: string | null) {
  const day = calendarDate(source);
  if (!day) return "Unknown";
  return new Intl.DateTimeFormat("en-GB", { dateStyle: "long", timeZone: "UTC" })
    .format(new Date(`${day}T00:00:00Z`));
}

export function formatCount(value: number | null) {
  return value == null ? "Unknown" : value.toLocaleString("en-GB");
}

export const credentialLabels: Record<CredentialType, string> = {
  capitaine_200: "Capitaine 200",
  bacpn: "BACPN",
  titre_etranger: "Recognized foreign title",
};

export const evidenceLabels: Record<EvidenceKind, string> = {
  vessel_nuc: "Vessel NUC",
  skipper_license: "Skipper licence",
  passenger_liability: "Passenger liability insurance",
  identity: "Identity",
  nautical_cv: "Nautical CV",
};

export function validPreview(price: PriceBreakdown, offer: Pick<Offer, "base_amount_cents" | "currency">) {
  const { base_amount_cents: base, psp_fee_cents: psp, naviboat_fee_cents: navi,
    total_amount_cents: total, currency } = price;
  return [base, psp, navi, total].every(isMoneyAmount) && base > 0 &&
    base === offer.base_amount_cents && currency === "EUR" && currency === offer.currency &&
    navi === 1 && total === base + psp + navi;
}
