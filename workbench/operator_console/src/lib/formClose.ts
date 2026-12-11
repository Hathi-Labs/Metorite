// Take one public form off the forms host — the pure rules (task 5900,
// `crm_conversational.md` CRM-M10 "WF-4 build notes", "The takedown").
//
// ⚠️ Pure, and safe for a client file to import. It holds no credential. The
// two BFF routes under `api/operator/forms` and the page `/forms` read it.

import { operatorRank } from "./memberRemove";
import type { Whoami } from "./whoami";

/** The form that a public link opens, as the gateway door answers it. */
export type FoundForm = {
  slug: string;
  organization: string;
  form_id: string;
  form: string;
  status: string;
};

/** The gateway cleans the reason and refuses fewer letters (`forms.clean_reason`). */
export const REASON_MIN = 3;
export const REASON_MAX = 300;

export type CloseRequest = { slug: string; formId: string; form: string; reason: string };

const text = (v: unknown): string => (typeof v === "string" ? v.trim() : "");
const record = (v: unknown): Record<string, unknown> =>
  (typeof v === "object" && v !== null ? v : {}) as Record<string, unknown>;

/** A body we can show: the parsed JSON, or the raw text. */
export function parseBody(body: string): unknown {
  try {
    return JSON.parse(body);
  } catch {
    return body;
  }
}

/** Read the body of the close route. The reason is required: the audit row
 *  holds it, and the company reads it. */
export function readCloseRequest(
  body: unknown,
): { ok: true; req: CloseRequest } | { ok: false; error: string } {
  const b = record(body);
  const req = {
    slug: text(b.org_slug),
    formId: text(b.form_id),
    form: text(b.form).slice(0, 200),
    reason: text(b.reason).split(/\s+/).join(" "),
  };
  if (!req.slug) return { ok: false, error: "org_slug is required" };
  if (!req.formId) return { ok: false, error: "form_id is required" };
  if (req.reason.length < REASON_MIN) {
    return { ok: false, error: "say why, in a few words: the company reads it" };
  }
  if (req.reason.length > REASON_MAX) {
    return { ok: false, error: `the reason is ${REASON_MAX} letters at most` };
  }
  return { ok: true, req };
}

/** Read the body of the find route: one link. */
export function readLink(body: unknown): string | null {
  return text(record(body).link) || null;
}

/** The answer of the gateway door, or null when it is another shape. */
export function readFound(body: unknown): FoundForm | null {
  const b = record(body);
  const found = {
    slug: text(b.slug),
    organization: text(b.organization),
    form_id: text(b.form_id),
    form: text(b.form),
    status: text(b.status),
  };
  return found.slug && found.form_id ? found : null;
}

/**
 * May this caller close a form? Null means yes, and a string is the reason for
 * the 403.
 *
 * 🔴 **The BFF decides this before the tenant act.** The gateway door trusts
 * its operator token, and this console holds that token for every caller. The
 * Console's matrix row is EDITOR, and `test_operator_role_matrix_source.py`
 * pins it. Break-glass is admitted, as at the rename.
 */
export function mayCloseForm(who: Whoami): string | null {
  if (who.method === "breakglass") return null;
  return operatorRank(who.role) < operatorRank("editor")
    ? "closing a form needs the editor role or higher"
    : null;
}

/** Why the Close button is off, or null when it is on. */
export function closeBlocked(reason: string): string | null {
  return reason.trim().length < REASON_MIN ? "Say why first. The company reads it." : null;
}

/** The answer when the form closed and the Console did not record it. */
export function recordFailure(status: number | null): string {
  const what = status === null ? "did not answer" : `answered ${status}`;
  return (
    `the form is closed, but the Console ${what}, so no record names you yet. ` +
    `Close it again to write the record. A repeat is safe.`
  );
}
