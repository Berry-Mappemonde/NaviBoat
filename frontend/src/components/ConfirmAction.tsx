import { Fragment, useRef } from "react";
import type { LegalMode } from "../api";
import { useI18n, type I18n, type MessageKey } from "../i18n/core";
import { Dialog } from "./Dialog";
import { LegalModeBadge } from "./LegalModeBadge";

export interface ConfirmRequest {
  action: MessageKey;
  offerTitle?: string;
  mode?: LegalMode;
  target?: string;
  // Booking and escrow steps are simulations; account and compliance actions are real local writes.
  simulation?: boolean;
  amount?: { label: MessageKey; cents: number; currency: string };
  // Rendered with the active locale so a language switch keeps the open dialog current.
  details?: [MessageKey, (i18n: I18n) => string][];
  onConfirm: () => void;
}

export function ConfirmDialog({ request, onDismiss }: { request: ConfirmRequest; onDismiss: () => void }) {
  const i18n = useI18n();
  const { t, money } = i18n;
  const confirmed = useRef(false);
  const title = request.action === "action.book" ? t("confirm.bookTitle") : t("confirm.title", { action: t(request.action) });

  function confirm() {
    if (confirmed.current) return;
    confirmed.current = true;
    onDismiss();
    request.onConfirm();
  }

  return (
    <Dialog title={title} onDismiss={onDismiss}>
      <div className="confirm-body" data-testid="confirm-dialog">
        {request.simulation !== false &&
          <p className="simulation-banner" data-testid="confirm-dialog-simulation"><strong>{t("confirm.simulation")}</strong></p>}
        <dl className="facts">
          <dt>{t("confirm.action")}</dt><dd data-testid="confirm-dialog-action">{t(request.action)}</dd>
          {request.target !== undefined && <><dt>{t("Target")}</dt><dd data-testid="confirm-dialog-target">{request.target}</dd></>}
          {request.offerTitle !== undefined &&
            <><dt>{t("confirm.offer")}</dt><dd data-testid="confirm-dialog-offer">{request.offerTitle}</dd></>}
          {request.mode && <><dt>{t("confirm.mode")}</dt><dd data-testid="confirm-dialog-mode"><LegalModeBadge mode={request.mode} /></dd></>}
          {request.details?.map(([label, value]) => (
            <Fragment key={label}><dt>{t(label)}</dt><dd>{value(i18n)}</dd></Fragment>
          ))}
          {request.amount && <>
            <dt>{t(request.amount.label)}</dt>
            <dd data-testid="confirm-dialog-amount"><strong>{money(request.amount.cents, request.amount.currency)}</strong></dd>
          </>}
        </dl>
        <div className="actions confirm-actions">
          <button type="button" className="secondary" data-testid="confirm-dialog-go-back" onClick={onDismiss}>
            {t("common.goBack")}
          </button>
          <button type="button" data-testid="confirm-dialog-confirm" onClick={confirm}>{t("common.confirm")}</button>
        </div>
      </div>
    </Dialog>
  );
}
