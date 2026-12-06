import { readFileSync, writeFileSync } from "node:fs";
import { resolve } from "node:path";
import { pathToFileURL } from "node:url";

export const PRODUCTION_API_ORIGIN = "https://naviboat-api.onrender.com";
export const SITE_ACTIONS_ORIGIN_MARKER = 'const BAKED_API_ORIGIN = "";';

export function resolveApiOrigin(env = process.env) {
  const configured = String(env.VITE_NAVIBOAT_API_ORIGIN || "").trim().replace(/\/$/, "");
  return configured || PRODUCTION_API_ORIGIN;
}

export function bakeSiteActions(source, origin) {
  if (!source.includes(SITE_ACTIONS_ORIGIN_MARKER)) {
    throw new Error("site-actions.js is missing the API origin marker.");
  }
  return source.replace(
    SITE_ACTIONS_ORIGIN_MARKER,
    `const BAKED_API_ORIGIN = ${JSON.stringify(origin)};`,
  );
}

function run() {
  const file = resolve("dist/site-actions.js");
  writeFileSync(file, bakeSiteActions(readFileSync(file, "utf8"), resolveApiOrigin()));
}

if (process.argv[1] && import.meta.url === pathToFileURL(resolve(process.argv[1])).href) {
  run();
}
