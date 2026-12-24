// ── The allowed websites of a form (CRM-M10) ───────────────────────────────
//
// The server takes https origins with no path and no wildcard. A member types a
// host or pastes an address. `normaliseOrigin` makes the origin, or null.

const LABEL = /^[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?$/;

export function normaliseOrigin(raw: string): string | null {
  let text = raw.trim().toLowerCase();
  if (!text || /[\s*]/.test(text)) return null;
  if (!/^[a-z][a-z0-9+.-]*:\/\//.test(text)) text = `https://${text}`;
  let url: URL;
  try {
    url = new URL(text);
  } catch {
    return null;
  }
  if (url.protocol !== "https:" || url.username || url.password) return null;
  const host = url.hostname;
  if (host !== "localhost") {
    const labels = host.split(".");
    if (labels.length < 2 || !labels.every((l) => LABEL.test(l))) return null;
  }
  return url.origin;
}
