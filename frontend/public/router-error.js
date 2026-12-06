/** Message the publisher-funded chat shows for a non-OK router response. */
export function visibleRouterError(publisherFunded, contentType, body, status) {
  const text = typeof body === "string" ? body : "";
  const type = contentType || "";
  if (publisherFunded && text.trim() && type.startsWith("text/plain")) {
    return text.trim().slice(0, 300);
  }
  let code = null;
  if (publisherFunded && text) {
    try {
      code = JSON.parse(text)?.error?.code ?? null;
    } catch {
      code = null;
    }
  }
  if (code === "quota_exceeded" || code === "upstream_unavailable") return code;
  return `AI router returned HTTP ${status}.`;
}
