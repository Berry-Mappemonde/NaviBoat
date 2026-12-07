import { createContext, useContext } from "react";
import { ApiError, NetworkError } from "../api";
import { formatCents, formatCount, formatDate, formatDateTime, type Locale } from "../format";
import { en, type MessageKey as DictionaryKey } from "./en";
import { fr } from "./fr";
import { enPhrases, frPhrases, type Phrase } from "./phrases";

export type MessageKey = DictionaryKey | Phrase;
export type { Locale, Phrase };
export type Params = Record<string, string | number>;
type PluralBase = "explore.count" | "map.zoomPorts";

export const dictionaries: Record<Locale, Record<MessageKey, string>> = {
  en: { ...en, ...enPhrases },
  fr: { ...fr, ...frPhrases },
};

export function isMessageKey(value: string): value is MessageKey {
  return Object.prototype.hasOwnProperty.call(dictionaries.en, value);
}

export function currentLocale(): Locale {
  return typeof document !== "undefined" && document.documentElement.lang === "fr" ? "fr" : "en";
}
export const locales: readonly Locale[] = ["en", "fr"];
export const localeStorageKey = "naviboat.locale";

export class TimeoutError extends Error {
  constructor() {
    super("The NaviBoat server did not answer within 90 seconds.");
    this.name = "TimeoutError";
  }
}

export function translate(locale: Locale, key: MessageKey, params?: Params) {
  const template: string = dictionaries[locale][key];
  if (!params) return template;
  return template.replace(/\{(\w+)\}/g, (match, name: string) => name in params ? String(params[name]) : match);
}

export function readSavedLocale(): Locale {
  try {
    return localStorage.getItem(localeStorageKey) === "fr" ? "fr" : "en";
  } catch {
    return "en";
  }
}

export function saveLocale(locale: Locale) {
  try {
    localStorage.setItem(localeStorageKey, locale);
  } catch {
    // Storage can be disabled; the choice still applies to this page.
  }
}

export function createI18n(locale: Locale, setLocale: (locale: Locale) => void = () => {}) {
  const t = (key: MessageKey, params?: Params) => translate(locale, key, params);
  const plurals = new Intl.PluralRules(locale);
  return {
    locale,
    setLocale,
    t,
    plural: (base: PluralBase, count: number, params?: Params) =>
      t(`${base}.${plurals.select(count) === "one" ? "one" : "other"}`, { ...params, count: formatCount(count, locale) }),
    money: (cents: number | null, currency: string) => formatCents(cents, currency, locale),
    date: (source: string | null) => formatDate(source, locale),
    dateTime: (source: string) => formatDateTime(source, locale),
    count: (value: number | null) => formatCount(value, locale),
    error: (reason: unknown) => describeError(locale, reason),
  };
}

export type I18n = ReturnType<typeof createI18n>;

export const I18nContext = createContext<I18n>(createI18n("en"));

export function useI18n() {
  return useContext(I18nContext);
}

// Translated lead message per failure class; the API's own detail is appended exactly as returned.
export function describeError(locale: Locale, reason: unknown): string {
  const t = (key: MessageKey, params?: Params) => translate(locale, key, params);
  if (reason instanceof TimeoutError) return t("error.timeout");
  if (reason instanceof NetworkError || reason instanceof TypeError) return t("error.network");
  if (!(reason instanceof ApiError)) return t("error.generic");
  const { status, detail, retryAfterSeconds } = reason;
  const lead = status === 404 ? t("error.notFound")
    : status === 409 ? t("error.conflict")
      : status === 422 ? t("error.invalid")
        : status === 429 ? (retryAfterSeconds
          ? t("error.rateLimited", { seconds: formatCount(retryAfterSeconds, locale) })
          : t("error.rateLimitedNoTime"))
          : status >= 500 ? t("error.server", { status })
            : t("error.http", { status });
  return detail ? `${lead} ${detail}` : lead;
}
