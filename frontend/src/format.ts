import { en } from "./i18n/en";
import { fr } from "./i18n/fr";
import type { CredentialType, EvidenceKind, LegalMode, Offer, OfferType, PriceBreakdown } from "./api";

export type Locale = "en" | "fr";

const intlLocales: Record<Locale, { money: string; date: string; count: string }> = {
  en: { money: "en-IE", date: "en-GB", count: "en-GB" },
  fr: { money: "fr-FR", date: "fr-FR", count: "fr-FR" },
};
const dictionaries = { en, fr };
const unknownLabel = (locale: Locale) => dictionaries[locale]["common.unknown"];
const offerTypes: OfferType[] = ["bareboat", "skippered_charter", "cabin", "voyage_leg"];
const legalModes: LegalMode[] = ["co_navigation", "commercial_charter"];

export function offerTypeLabelsFor(locale: Locale = "en") {
  return Object.fromEntries(offerTypes.map(type =>
    [type, dictionaries[locale][`offerType.${type}`]])) as Record<OfferType, string>;
}

export function legalModeLabelsFor(locale: Locale = "en") {
  return Object.fromEntries(legalModes.map(mode =>
    [mode, dictionaries[locale][`legalMode.${mode}`]])) as Record<LegalMode, string>;
}

export const offerTypeLabels: Record<OfferType, string> = offerTypeLabelsFor("en");
export const legalModeLabels: Record<LegalMode, string> = legalModeLabelsFor("en");

export function baseLabel(mode: LegalMode, locale: Locale = "en") {
  return dictionaries[locale][`base.${mode}`];
}

export function isMoneyAmount(cents: unknown): cents is number {
  return typeof cents === "number" && Number.isSafeInteger(cents) && cents >= 0;
}

// Display only: the integer cents value comes from the API and is never recomputed here.
export function formatCents(cents: number | null, currency: string, locale: Locale = "en") {
  if (!isMoneyAmount(cents) || !/^[A-Z]{3}$/.test(currency)) return unknownLabel(locale);
  return new Intl.NumberFormat(intlLocales[locale].money, { style: "currency", currency }).format(cents / 100);
}

export function calendarDate(source: string | null) {
  const day = source?.match(/^(\d{4}-\d{2}-\d{2})(?:T|$)/)?.[1];
  if (!day || day.startsWith("0000")) return null;
  const date = new Date(`${day}T00:00:00Z`);
  return Number.isFinite(date.getTime()) && date.toISOString().slice(0, 10) === day
    ? day
    : null;
}

export function formatDate(source: string | null, locale: Locale = "en") {
  const day = calendarDate(source);
  if (!day) return unknownLabel(locale);
  return new Intl.DateTimeFormat(intlLocales[locale].date, { dateStyle: "long", timeZone: "UTC" })
    .format(new Date(`${day}T00:00:00Z`));
}

export function formatDateTime(source: string, locale: Locale = "en") {
  const date = new Date(source);
  if (!Number.isFinite(date.getTime())) return unknownLabel(locale);
  return new Intl.DateTimeFormat(intlLocales[locale].date, { dateStyle: "medium", timeStyle: "short" }).format(date);
}

export function formatCount(value: number | null, locale: Locale = "en") {
  return value == null ? unknownLabel(locale) : value.toLocaleString(intlLocales[locale].count);
}

export const credentialLabels = {
  capitaine_200: "Capitaine 200",
  bacpn: "BACPN",
  titre_etranger: "Recognized foreign title",
} as const satisfies Record<CredentialType, string>;

export const evidenceLabels = {
  vessel_nuc: "Vessel NUC",
  skipper_license: "Skipper licence",
  passenger_liability: "Passenger liability insurance",
  identity: "Identity",
  nautical_cv: "Nautical CV",
} as const satisfies Record<EvidenceKind, string>;

export function validPreview(price: PriceBreakdown, offer: Pick<Offer, "base_amount_cents" | "currency">) {
  const { base_amount_cents: base, psp_fee_cents: psp, naviboat_fee_cents: navi,
    total_amount_cents: total, currency } = price;
  return [base, psp, navi, total].every(isMoneyAmount) && base > 0 &&
    base === offer.base_amount_cents && currency === "EUR" && currency === offer.currency &&
    navi === 1 && total === base + psp + navi;
}
