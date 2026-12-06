import type { LegalMode } from "../api";
import { useI18n } from "../i18n/core";

export function LegalModeBadge({ mode }: { mode: LegalMode }) {
  const { t } = useI18n();
  return <span className={`mode-badge ${mode}`} data-testid="legal-mode-badge">{t(`legalMode.${mode}`)}</span>;
}

export function LegalModeNotice({ mode }: { mode: LegalMode }) {
  const { t } = useI18n();
  return <p className="meta" data-testid="legal-mode-notice">{t(`legalNotice.${mode}`)}</p>;
}
