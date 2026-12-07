import { useState } from "react";
import { ConfirmDialog, type ConfirmRequest } from "./ConfirmAction";

// Holds one pending confirmation; render `dialog` once inside the component.
export function useConfirm() {
  const [request, setRequest] = useState<ConfirmRequest | null>(null);
  return {
    ask: setRequest,
    dialog: request && <ConfirmDialog request={request} onDismiss={() => setRequest(null)} />,
  };
}
