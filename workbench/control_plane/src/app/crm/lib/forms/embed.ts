// ── Embed snippets for a lead capture form (CRM-FORMS-UI, task 4934) ──
//
// Pure functions. No React, no browser global. The Embed tab and the editor
// call them. Spec: `project-docs/specs/crm_conversational.md` CRM-M10, CRM-M11.
//
// Four ways to place a form: a script line, iframe code, a link and a QR code.
// The token in each is PUBLIC, not a secret. The hosted page lives on its own
// cookie-free host (`FormsHost`).
//
// Brand rule: no text made here names a product brand. Every string comes from
// the form and the host, so each build shows its own brand. `embed.test.ts` fences it.
//
// The embed script (`public/embed/form.js`) runs on the customer's page. Its
// rules, fenced by `embedScript.test.ts`:
//   - plain ES5, one IIFE, no global, under 3072 bytes
//   - the only trusted origin is the origin of its own `src`
//   - it takes a message only from that origin AND from its own iframe window
//     AND with its own token
//   - `form:resize` sets the height (120..6000). `form:done` fires a window event
//   - no cookie, no storage, no network call, no eval, no innerHTML

import QRCode from "qrcode";
import type { FormDef, FormsHost } from "./types";

const TOKEN_PATTERN = /^[A-Za-z0-9_-]{8,64}$/;

/** A source tag: 1 to 40 characters of letters, digits, `_` and `-`. */
export const EMBED_SOURCE_PATTERN = /^[A-Za-z0-9_-]{1,40}$/;

export function isFormToken(value: string): boolean {
  return TOKEN_PATTERN.test(value);
}

function checkedOrigin(origin: string): string {
  let url: URL;
  try {
    url = new URL(origin);
  } catch {
    throw new Error("The form host origin is not a valid URL.");
  }
  const local = url.hostname === "localhost" || url.hostname === "127.0.0.1";
  if (url.protocol !== "https:" && !(url.protocol === "http:" && local)) {
    throw new Error("The form host origin must use https.");
  }
  return url.origin;
}

const SCRIPT_PATH_PATTERN = /^\/[A-Za-z0-9._\/-]{1,100}$/;
const PAGE_PATH_PATTERN = /^\/[A-Za-z0-9_\/-]{0,40}$/;

function checkedToken(token: string): string {
  if (!isFormToken(token)) throw new Error("The form token is not valid.");
  return token;
}

export function formUrl(form: Pick<FormDef, "token">, host: FormsHost, source?: string): string {
  const origin = checkedOrigin(host.origin);
  const token = checkedToken(form.token);
  if (!PAGE_PATH_PATTERN.test(host.page_path)) throw new Error("The form page path is not valid.");
  let url = `${origin}${host.page_path}/${token}`;
  if (source !== undefined) {
    if (!EMBED_SOURCE_PATTERN.test(source)) {
      throw new Error("A source tag has 1 to 40 letters, digits, _ or -.");
    }
    url += `?src=${encodeURIComponent(source)}`;
  }
  return url;
}

function escapeHtml(text: string): string {
  return text
    .replace(/&/g, "&amp;")
    .replace(/</g, "&lt;")
    .replace(/>/g, "&gt;")
    .replace(/"/g, "&quot;")
    .replace(/'/g, "&#39;");
}

export function scriptSnippet(form: Pick<FormDef, "token">, host: FormsHost): string {
  const origin = checkedOrigin(host.origin);
  const token = checkedToken(form.token);
  if (!SCRIPT_PATH_PATTERN.test(host.script_path)) throw new Error("The form script path is not valid.");
  const src = escapeHtml(`${origin}${host.script_path}`);
  return `<script async src="${src}" data-form="${token}"></script>`;
}

export function iframeSnippet(form: Pick<FormDef, "token" | "name">, host: FormsHost, source?: string): string {
  const src = escapeHtml(formUrl(form, host, source));
  const title = escapeHtml(form.name);
  return `<iframe src="${src}" title="${title}" width="100%" height="560" style="border:0;max-width:100%" loading="lazy"></iframe>`;
}

export function linkSnippet(form: Pick<FormDef, "token">, host: FormsHost, source?: string): string {
  return formUrl(form, host, source);
}

// QR colour: fixed black on white, not `currentColor`. A camera needs strong
// contrast, and a page theme (dark mode, a light accent) can break it. The
// white square also keeps the quiet zone (margin 2) white on a dark page.
// Error correction "M" (about 15% repair) fits a printed poster or a screen.
const QR_OPTIONS = {
  errorCorrectionLevel: "M" as const,
  margin: 2,
  color: { dark: "#000000", light: "#ffffff" },
};

/** The PNG is at least 512 px wide, so it prints sharp. The SVG on screen scales by itself. */
export const QR_PNG_WIDTH = 512;

export async function qrSvg(text: string): Promise<string> {
  return QRCode.toString(text, { ...QR_OPTIONS, type: "svg" });
}

export async function qrDataUrl(text: string): Promise<string> {
  return QRCode.toDataURL(text, { ...QR_OPTIONS, type: "image/png", width: QR_PNG_WIDTH });
}

// A host name only: lower case letters, digits, `.` and `-`. An optional port.
// One leading `*.` wildcard. At least two labels, so a bare TLD ("com") fails.
// `localhost` stays legal for local development.
const PORT = "(?:[1-9]\\d{0,3}|[1-5]\\d{4}|6[0-4]\\d{3}|65[0-4]\\d{2}|655[0-2]\\d|6553[0-5])";
const LABEL = "[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?";
const DOMAIN_PATTERN = new RegExp(`^(?:\\*\\.)?${LABEL}(?:\\.${LABEL})+(?::${PORT})?$`);

export function isAllowedDomain(value: string): boolean {
  if (value === "localhost" || new RegExp(`^localhost:${PORT}$`).test(value)) return true;
  if (value.length === 0 || value.length > 260) return false;
  return DOMAIN_PATTERN.test(value);
}

export function normaliseDomain(value: string): string {
  let out = value.trim().toLowerCase();
  out = out.replace(/^https?:\/\//, "");
  out = out.replace(/[/?#].*$/, "");
  return out;
}
