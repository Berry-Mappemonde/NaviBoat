import { locales, useI18n } from "../i18n/core";

export function LanguageSwitch() {
  const { locale, setLocale, t } = useI18n();
  return (
    <div className="lang-switch" role="group" aria-label={t("lang.label")}>
      {locales.map(code => (
        <button key={code} type="button" lang={code} title={t(`lang.${code}`)}
          className={locale === code ? "" : "secondary"} aria-pressed={locale === code}
          data-testid={`lang-switch-${code}`} onClick={() => setLocale(code)}>
          {code.toUpperCase()}
        </button>
      ))}
    </div>
  );
}
