import type { LegalMode } from "../api";
import { legalModeLabels } from "../format";

export function LegalModeBadge({ mode }: { mode: LegalMode }) {
  return <span className={`mode-badge ${mode}`}>{legalModeLabels[mode]}</span>;
}

export function LegalModeNotice({ mode }: { mode: LegalMode }) {
  return (
    <p className="meta">
      {mode === "co_navigation"
        ? "Strict sharing of trip costs, including the skipper’s equal share, with zero profit. Receipt auditing is a separate step."
        : "Commercial charter requires a contract and commercial billing. Documentary verification is a separate step."}
    </p>
  );
}
