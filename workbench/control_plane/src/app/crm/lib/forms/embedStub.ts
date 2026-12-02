// ── STUB of the embed library (CRM-FORMS-UI, task 4934) ────────────────────
//
// Slice A writes the real `embed.ts` in another worktree (branch
// `crm-forms-embed`). This file has the SAME names and signatures, so the
// merge is one change: `embedBridge.ts` re-exports from `./embed` and this file
// goes. The QR here is a placeholder grid that no camera can read.

import type { FormDef, FormsHost } from "./types";

export const EMBED_SOURCE_PATTERN = /^[A-Za-z0-9_-]{1,40}$/;

export function isFormToken(value: string): boolean {
  return /^[A-Za-z0-9_-]{8,64}$/.test(value);
}

export function formUrl(form: Pick<FormDef, "token">, host: FormsHost, source?: string): string {
  if (!isFormToken(form.token)) throw new Error("The form token is not valid.");
  const base = `${host.origin}${host.page_path}/${form.token}`;
  if (source !== undefined) {
    if (!EMBED_SOURCE_PATTERN.test(source)) throw new Error("A source tag has 1 to 40 letters, digits, _ or -.");
    return `${base}?src=${encodeURIComponent(source)}`;
  }
  return base;
}

export function scriptSnippet(form: Pick<FormDef, "token">, host: FormsHost): string {
  if (!isFormToken(form.token)) throw new Error("The form token is not valid.");
  return `<script async src="${host.origin}${host.script_path}" data-form="${form.token}"></script>`;
}

export function iframeSnippet(form: Pick<FormDef, "token" | "name">, host: FormsHost, source?: string): string {
  const title = form.name.replace(/"/g, "&quot;");
  return `<iframe src="${formUrl(form, host, source)}" title="${title}" width="100%" height="560" style="border:0;max-width:100%" loading="lazy"></iframe>`;
}

export function linkSnippet(form: Pick<FormDef, "token">, host: FormsHost, source?: string): string {
  return formUrl(form, host, source);
}

function cells(text: string): boolean[][] {
  let h = 2166136261;
  for (const ch of text) h = Math.imul(h ^ ch.charCodeAt(0), 16777619);
  const n = 25;
  return Array.from({ length: n }, (_, y) =>
    Array.from({ length: n }, (_, x) => {
      h = Math.imul(h ^ (x * 31 + y), 2654435761) >>> 0;
      return (h & 8) !== 0;
    }),
  );
}

export async function qrSvg(text: string): Promise<string> {
  const grid = cells(text);
  const rects = grid
    .flatMap((row, y) => row.map((on, x) => (on ? `<rect x="${x + 2}" y="${y + 2}" width="1" height="1"/>` : "")))
    .join("");
  return `<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 29 29" shape-rendering="crispEdges"><rect width="29" height="29" fill="white"/><g fill="black">${rects}</g></svg>`;
}

export async function qrDataUrl(text: string): Promise<string> {
  return `data:image/svg+xml;utf8,${encodeURIComponent(await qrSvg(text))}`;
}

const LABEL = "[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?";
const DOMAIN_PATTERN = new RegExp(`^(?:\\*\\.)?${LABEL}(?:\\.${LABEL})+(?::\\d{1,5})?$`);

export function isAllowedDomain(value: string): boolean {
  if (value === "localhost" || /^localhost:\d{1,5}$/.test(value)) return true;
  if (value.length === 0 || value.length > 260) return false;
  return DOMAIN_PATTERN.test(value);
}

export function normaliseDomain(value: string): string {
  let out = value.trim().toLowerCase();
  out = out.replace(/^https?:\/\//, "");
  out = out.replace(/[/?#].*$/, "");
  return out;
}
