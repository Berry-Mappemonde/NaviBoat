import { useEffect, useState } from "react";

export function messageFor(error: unknown) {
  return error instanceof Error ? error.message : "Request failed. Try again.";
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
