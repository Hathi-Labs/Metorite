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

export type CloseRequest = { slug: string; formId: string; reason: string };

/** One form as the gateway reads it now. `up`: its public link opens it. */
export type FormState = { form: string; status: string; up: boolean };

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

/** The company and the form of a body, for a read of the state. */
export function readTarget(body: unknown): { slug: string; formId: string } | null {
  const b = record(body);
  const target = { slug: text(b.org_slug), formId: text(b.form_id) };
  return target.slug && target.formId ? target : null;
}

/** The state that the gateway door answers, or null when it is another shape.
 *  A state with no clear `up` is no state: the page must not guess. */
export function readState(body: unknown): FormState | null {
  const b = record(body);
  return typeof b.up === "boolean"
    ? { form: text(b.form).slice(0, 200), status: text(b.status), up: b.up }
    : null;
}

/**
 * May this caller close a form? Null means yes, and a string is the reason for
 * the 403.
 *
 * 🔴 **The BFF decides this before the tenant act.** The gateway door trusts
 * its operator token, and this console holds that token for every caller. The
 * Console's matrix row is ADMIN, the role of a suspend, because nothing opens
 * the form again. `test_operator_role_matrix_source.py` pins it. Break-glass is
 * admitted, as at the rename.
 */
export function mayCloseForm(who: Whoami): string | null {
  if (who.method === "breakglass") return null;
  return operatorRank(who.role) < operatorRank("admin")
    ? "closing a form needs the admin role"
    : null;
}

/** Why the Close button is off, or null when it is on. */
export function closeBlocked(reason: string): string | null {
  return reason.trim().length < REASON_MIN ? "Say why first. The company reads it." : null;
}

/** The words of each end that is not "closed". */
export const NOT_RECORDED =
  "the Console could not write who asks for this, so nothing was changed. Try again.";
export const STILL_UP = "the gateway did not close it: the form is still up. Try again.";
export const UNCONFIRMED =
  "We could not confirm it. The form can be down or up. Open its link to see, or try again.";

/** An answer of the BFF. `status` null: the network dropped, so nobody knows. */
export type Answer = { status: number | null; body: unknown };

/** True when the answer does not say what the form is now, so the page must
 *  read the state before it says anything. */
export function answerLost(a: Answer): boolean {
  if (a.status === null || record(a.body).unconfirmed === true) return true;
  return a.status >= 500 && !text(record(a.body).error);
}

/**
 * What the page says after a close.
 *
 * 🔴 **"Not done" only when that is known.** After a lost answer, `state` is
 * the form as it is now, or null when nobody could read it.
 */
export function closeSays(
  found: FoundForm,
  a: Answer,
  state: FormState | null,
): { ok: boolean; text: string } {
  const name = `“${found.form || "A form with no name"}” of ${found.organization}`;
  const body = record(a.body);
  if (answerLost(a)) {
    if (state === null) return { ok: false, text: UNCONFIRMED };
    return state.up
      ? { ok: false, text: `${name} is still up. Close it again.` }
      : { ok: true, text: `${name} is down.` };
  }
  if (a.status === 200) {
    if (body.already_closed === true) return { ok: true, text: `${name} was down already.` };
    const note =
      body.recorded === false ? " The Console did not record the end. It holds your request." : "";
    return { ok: true, text: `${name} is down.${note}` };
  }
  const error = text(body.error) || text(a.body) || `the answer was ${a.status}`;
  return { ok: false, text: `Not done: ${error}` };
}
