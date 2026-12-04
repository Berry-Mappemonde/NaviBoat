import { useEffect, useId, useRef, type ReactNode } from "react";

export function Dialog({ title, onDismiss, children, drawer = false }: {
  title: string;
  onDismiss: () => void;
  children: ReactNode;
  drawer?: boolean;
}) {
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
      onCancel={event => { event.preventDefault(); onDismiss(); }}>
      <div className="p7-dialog-header">
        <h2 id={titleId}>{title}</h2>
        <button type="button" className="secondary" onClick={onDismiss}>Close</button>
      </div>
      {children}
    </dialog>
  );
}
