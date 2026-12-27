// Reading the minted organization key out of a provision response.
//
// 🔴 **A customer with no `cc_live_` key cannot be served AT ALL.** Their
// deployment presents it to the Router on every AI call. `hathi-labs-llp` was
// provisioned and ran for weeks with zero keys, because minting one was a
// separate thing an operator had to remember. Measured 2026-09-21.
//
// `POST /orgs/provision` now mints it on the operator arm, so the key arrives
// in the create response — **once**. Only its hash is stored, so if this
// screen does not show it, it is gone.

// SGN-8 (task 6621, `signin_and_joining.md` §4.6) added the second half: one
// create writes the billing registry AND the company in the app. The rules of
// that act are here, and `api/operator/provision/route.ts` runs them.
//
// ⚠️ Pure, and safe for a client file to import. It holds no credential.

import type { MemberRow } from "./format";
import { isSeated } from "./format";
import { operatorRank } from "./memberRemove";
import { slugProblem } from "./slug";
import type { Whoami } from "./whoami";

/** The half of a provision response this module cares about. */
export type MintedKey = { prefix: string; token: string };

/** Pull the minted key out of a provision response body.
 *
 * ⚠️ **Returns null rather than throwing, on every unhappy shape** — bad JSON,
 * no `key` at all, a `key` missing either half. The caller renders a success
 * panel around this, and an exception there would replace a created customer
 * with a blank screen.
 *
 * ⚠️ **A missing `key` is NORMAL and is not an error.** A re-provision of an
 * organization that already holds a live key answers without one, on purpose:
 * that guard is what stops a retried form issuing a pile of credentials. So
 * the caller shows the key panel when this returns a key, and says nothing at
 * all when it does not.
 *
 * ⚠️ Both halves are required. A `token` with no `prefix` cannot be named in
 * the key list, the revoke call or the audit trail, so half a key is treated
 * as no key rather than shown as one.
 */
export function mintedKeyFrom(text: string): MintedKey | null {
  let body: unknown;
  try {
    body = JSON.parse(text);
  } catch {
    return null;
  }
  if (typeof body !== "object" || body === null) return null;
  const key = (body as { key?: unknown }).key;
  if (typeof key !== "object" || key === null) return null;
  const { prefix, token } = key as { prefix?: unknown; token?: unknown };
  if (typeof prefix !== "string" || prefix.length === 0) return null;
  if (typeof token !== "string" || token.length === 0) return null;
  return { prefix, token };
}

// ── One create, both planes (SGN-8) ─────────────────────────────────────────

/** The flag of this app. OFF by default: the create then writes the billing
 *  registry only, as it did before SGN-8. */
export const PROVISION_BOTH_PLANES_FLAG = "OPERATOR_PROVISION_BOTH_PLANES";

//: The words that turn a flag of this app on (`identity.ts`, `otp.ts`).
const TRUTHY = new Set(["1", "true", "yes", "on"]);

type Env = Record<string, string | undefined>;

export function provisionBothPlanes(env: Env = process.env): boolean {
  return TRUTHY.has((env[PROVISION_BOTH_PLANES_FLAG] ?? "").trim().toLowerCase());
}

/** The deployment whose gateway this console's tenant door reaches. */
export function homeDeployment(env: Env = process.env): string {
  return (env.OPERATOR_CONSOLE_DEFAULT_DEPLOYMENT_LABEL ?? "").trim();
}

export type ProvisionForm = {
  slug: string;
  name: string;
  owner_email: string;
  deployment_label: string;
};

/** Read the four fields that BOTH planes need. The Console stays the
 *  authority on the rest of the body, which goes there as it came. */
export function readProvisionForm(
  body: unknown,
): { ok: true; form: ProvisionForm } | { ok: false; error: string } {
  const b = (typeof body === "object" && body !== null ? body : {}) as Record<
    string,
    unknown
  >;
  const str = (v: unknown) => (typeof v === "string" ? v.trim() : "");
  const form = {
    slug: str(b.slug),
    name: str(b.name),
    owner_email: str(b.owner_email),
    deployment_label: str(b.deployment_label),
  };
  if (!form.slug) return { ok: false, error: "slug is required" };
  // The slug goes into a URL PATH here, so a bad one stops before any call.
  const issue = slugProblem(form.slug);
  if (issue !== null) return { ok: false, error: issue };
  if (!form.name) return { ok: false, error: "name is required" };
  if (!form.owner_email.includes("@")) {
    return { ok: false, error: "owner_email is required" };
  }
  if (!form.deployment_label) {
    return { ok: false, error: "deployment_label is required" };
  }
  return { ok: true, form };
}

/**
 * May this caller create a customer? Null means yes, and a string is the
 * reason for the 403. EDITOR, the rank that the Console asks for the same act.
 *
 * 🔴 The BFF decides this BEFORE the check of the app. That check says if an
 * address is in use, and the gateway door trusts this console's token for
 * every caller. The break-glass caller is admitted, as at `mayMakeOwner`.
 */
export function mayProvision(who: Whoami): string | null {
  if (who.method === "breakglass") return null;
  if (operatorRank(who.role) < operatorRank("editor")) {
    return "creating a customer needs the editor role or higher";
  }
  return null;
}

/**
 * What the act did in the app. It rides in the 200 answer beside the Console's
 * own body.
 *
 * - `made`: the company is in the app, and the owner can sign in.
 * - `pending`: the registry has the customer, and the app does not yet.
 * - `elsewhere`: the customer runs on a server that this console cannot reach.
 */
export type TenantOutcome = {
  state: "made" | "pending" | "elsewhere";
  reason?: string;
};

const STATES = new Set(["made", "pending", "elsewhere"]);

/** Read the app's half off a create answer. Null means that the answer says
 *  nothing about it: the flag is off, or the body is not readable. */
export function tenantOutcomeFrom(text: string): TenantOutcome | null {
  const tenant = (parse(text) as { tenant?: unknown } | null)?.tenant;
  if (typeof tenant !== "object" || tenant === null) return null;
  const { state, reason } = tenant as { state?: unknown; reason?: unknown };
  if (typeof state !== "string" || !STATES.has(state)) return null;
  return {
    state: state as TenantOutcome["state"],
    ...(typeof reason === "string" && reason ? { reason } : {}),
  };
}

/** Did the Console find the customer already there? Then the panel must not
 *  say "created", and the seats of the form were not used. */
export function alreadyThere(text: string): boolean {
  return (parse(text) as { created?: unknown } | null)?.created === false;
}

/** The words of a refusal: FastAPI's `detail`, or this app's `error`. */
export function refusalWords(body: unknown): string {
  if (typeof body === "string") return body || "no reason was given";
  const b = (body ?? {}) as { detail?: unknown; error?: unknown };
  const said = b.detail ?? b.error;
  if (typeof said === "string" && said) return said;
  // A 422 of FastAPI: a list, one row per bad field.
  if (Array.isArray(said)) {
    const first = (said[0] as { msg?: unknown } | undefined)?.msg;
    if (typeof first === "string" && first) return first;
  } else if (typeof said === "object" && said !== null) {
    const { message, reason } = said as { message?: unknown; reason?: unknown };
    if (typeof message === "string" && message) return message;
    if (reason === "seat_cap_exceeded") {
      return "Every seat of this customer is in use, so the owner cannot take one.";
    }
    if (typeof reason === "string" && reason) return reason;
  }
  return "no reason was given";
}

//: For an HTML page of a proxy, or any other body that is not JSON. The raw
//: text is never shown: it is not for the operator, and it can be a full page.
export const UNREADABLE = "The server gave an answer that this console cannot read.";

export const refusalWordsOf = (text: string): string => {
  const body = parse(text);
  return body === null ? UNREADABLE : refusalWords(body);
};

function parse(text: string): unknown {
  try {
    return JSON.parse(text);
  } catch {
    return null;
  }
}

// ── Who joined, and who waits (SGN-8, read-only) ────────────────────────────

export type WaitingRow = { email: string; why: string };
export type JoinSplit = { joined: string[]; waiting: WaitingRow[] };

/**
 * Split the roster of the billing registry into who joined and who waits.
 *
 * Joined: an `active` person with a seat. Waits: an `invited` person, or an
 * `active` one with no seat. A `removed` or `suspended` person is in neither
 * list, because no step of theirs is open. An unknown status is left out too.
 *
 * ⚠️ The registry marks an OWNER active at the create, before the first
 * sign-in. It can also keep a person `invited` after a sign-in, because on Aroh
 * no sign-in writes the registry. So the label never says "not signed in", and
 * the panel says both facts.
 */
export function joinSplit(members: MemberRow[]): JoinSplit {
  const joined: string[] = [];
  const waiting: WaitingRow[] = [];
  for (const m of members) {
    if (m.status === "invited") {
      waiting.push({ email: m.email, why: "Invited" });
    } else if (m.status === "active") {
      if (isSeated(m)) joined.push(m.email);
      else waiting.push({ email: m.email, why: "Member with no seat" });
    }
  }
  return { joined, waiting };
}
