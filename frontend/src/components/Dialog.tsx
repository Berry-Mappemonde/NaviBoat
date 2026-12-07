import { useEffect, useId, useRef, type ReactNode } from "react";
import { useI18n } from "../i18n/core";

export function Dialog({ title, onDismiss, children, drawer = false }: {
  title: string;
  onDismiss: () => void;
  children: ReactNode;
  drawer?: boolean;
}) {
  const { t } = useI18n();
  const dialog = useRef<HTMLDialogElement>(null);
  const titleId = useId();

  useEffect(() => {
    const element = dialog.current;
    const trigger = document.activeElement;
    element?.showModal();
    return () => {
      element?.close();
      if (trigger instanceof HTMLElement && trigger.isConnected) trigger.focus();
    };
  }, []);

  return (
    <dialog ref={dialog} className={drawer ? "p7-dialog p7-drawer" : "p7-dialog"} aria-labelledby={titleId}
      onCancel={event => {
        event.preventDefault();
        // A nested dialog's cancel bubbles through React; only the dialog that was cancelled closes.
        if (event.target === event.currentTarget) onDismiss();
      }}>
      <div className="p7-dialog-header">
        <h2 id={titleId}>{title}</h2>
        <button type="button" className="secondary" onClick={onDismiss}>{t("common.close")}</button>
      </div>
      {children}
    </dialog>
  );
}
