import { ApiError, NetworkError } from "./api";
import { currentLocale, describeError, isMessageKey, TimeoutError, translate } from "./i18n/core";
import { useEffect, useState } from "react";

// API details stay verbatim; client-side leads follow the active language.
export function messageFor(error: unknown) {
  const locale = currentLocale();
  if (error instanceof ApiError) return error.detail ?? describeError(locale, error);
  if (error instanceof Error && isMessageKey(error.message)) return translate(locale, error.message);
  if (error instanceof Error && !(error instanceof NetworkError || error instanceof TypeError || error instanceof TimeoutError)) {
    return error.message;
  }
  return describeError(locale, error);
}

export function useWorkspaceData<T>(load: (signal: AbortSignal) => Promise<T>, dataVersion?: string) {
  const [data, setData] = useState<T>();
  const [error, setError] = useState("");
  const [loading, setLoading] = useState(true);
  const [revision, setRevision] = useState(0);

  useEffect(() => {
    const controller = new AbortController();
    void load(controller.signal).then(
      value => {
        if (controller.signal.aborted) return;
        setData(value);
        setError("");
        setLoading(false);
      },
      error => {
        if (controller.signal.aborted) return;
        setError(messageFor(error));
        setLoading(false);
      },
    );
    return () => controller.abort();
  }, [load, revision, dataVersion]);

  return { data, error, loading, reload: () => setRevision(value => value + 1) };
}
