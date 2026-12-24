/**
 * The client of the ready apps (STU-K1b). One thin layer over
 * `/api/studio/templates` and `/api/studio/packages/from-template`, the
 * BFF proxy of the gateway routes of K1a.
 *
 * It sends no identity and no org. Every call answers a value and never
 * throws. The section hides when the list answers 404 (Studio is off for the
 * org) and when the list is empty.
 */
import { buildHref } from "@/lib/studio/packageDraft";
import { previewHref } from "@/lib/studio/packagePreview";

export interface AppTemplate {
  id: string;
  name: string;
  purpose: string;
}

export type TemplatesView =
  | { kind: "off" }
  | { kind: "ok"; templates: AppTemplate[] };

export type UseResult =
  | { ok: true; href: string }
  | { ok: false; message: string };

export const USE_FAILED_LINE = "The app did not start. Try again.";

function oneSentence(body: unknown, fallback: string): string {
  const b = body as { detail?: unknown; error?: unknown; message?: unknown } | null;
  const d = b?.detail;
  const raw =
    (d && typeof d === "object" ? (d as { message?: unknown }).message : d) ?? b?.message ?? b?.error;
  return typeof raw === "string" && raw ? raw : fallback;
}

/** The list. Any answer but a 200 hides the section, with no error. */
export async function loadTemplatesView(): Promise<TemplatesView> {
  try {
    const res = await fetch("/api/studio/templates", { cache: "no-store" });
    if (!res.ok) return { kind: "off" };
    const body = (await res.json().catch(() => null)) as { templates?: AppTemplate[] } | null;
    const templates = Array.isArray(body?.templates) ? body.templates : [];
    return templates.length > 0 ? { kind: "ok", templates } : { kind: "off" };
  } catch {
    return { kind: "off" };
  }
}

/**
 * The list for the app store (STORE-1). Null when Studio is off for the org
 * or the member (404 or 403). Any other failure throws, so the store can say
 * that the read failed and offer "Try again".
 */
export async function listTemplates(fetchImpl: typeof fetch = fetch): Promise<AppTemplate[] | null> {
  const res = await fetchImpl("/api/studio/templates", { cache: "no-store" });
  if (res.status === 404 || res.status === 403) return null;
  if (!res.ok) throw new Error("templates_failed");
  const body = (await res.json().catch(() => null)) as { templates?: unknown } | null;
  const raw: unknown[] = Array.isArray(body?.templates) ? body.templates : [];
  const out: AppTemplate[] = [];
  for (const t of raw) {
    const o = t as Partial<AppTemplate> | null;
    if (!o || typeof o.id !== "string" || typeof o.name !== "string") continue;
    out.push({ id: o.id, name: o.name, purpose: typeof o.purpose === "string" ? o.purpose : "" });
  }
  return out;
}

/**
 * Create, publish and install a ready app. A 409 opens the app that the member has.
 * `open` picks the page: the app page (the base, `ReadyApps` of `/studio`), or the
 * Studio IDE of the copy (the app store: "Use as a starting point" is a private draft
 * to build on, STORE-1 review P1-3).
 */
export async function startFromTemplate(template: string, open: "app" | "builder" = "app"): Promise<UseResult> {
  const hrefOf = (id: string) => (open === "builder" ? buildHref(id) : previewHref(id));
  let res: Response;
  try {
    res = await fetch("/api/studio/packages/from-template", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ template }),
      cache: "no-store",
    });
  } catch {
    return { ok: false, message: "The server did not answer. Try again." };
  }
  const body = (await res.json().catch(() => null)) as
    | { package?: { id?: string }; detail?: { code?: string; package_id?: string } }
    | null;
  if (res.ok && body?.package?.id) return { ok: true, href: hrefOf(body.package.id) };
  if (res.status === 409 && body?.detail?.code === "package_exists" && body.detail.package_id) {
    return { ok: true, href: hrefOf(body.detail.package_id) };
  }
  return { ok: false, message: oneSentence(body, USE_FAILED_LINE) };
}
