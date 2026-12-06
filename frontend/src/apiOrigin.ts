export const PRODUCTION_API_ORIGIN = "https://naviboat-api.onrender.com";

/** Public API origin. Empty in local dev so Vite can proxy relative `/api` calls. */
export function naviboatApiOrigin(): string {
  const configured = import.meta.env.VITE_NAVIBOAT_API_ORIGIN?.trim() ?? "";
  if (configured) return configured.replace(/\/$/, "");
  return import.meta.env.PROD ? PRODUCTION_API_ORIGIN : "";
}

export function naviboatApiUrl(path: string): string {
  return `${naviboatApiOrigin()}${path}`;
}
