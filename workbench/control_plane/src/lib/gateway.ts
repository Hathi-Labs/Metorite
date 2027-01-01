// ── The single door from the BFF to the gateway ────────────────────────────
//
// Every /api/** route forwards to the FastAPI gateway with the internal bearer
// token plus the signed-in member's identity. This module is the only place
// that may mint that token; `gateway.test.ts` fails if a route file reads
// GATEWAY_INTERNAL_TOKEN again.
//
// WHY IT IS THE ONLY PLACE
// ------------------------
// The header block used to be copy-pasted into ~70 route files, each shaped
// like this:
//
//     const h = { Authorization: `Bearer ${INTERNAL_TOKEN}` };
//     const session = await auth();
//     if (session?.user?.email) h["X-User-Email"] = session.user.email;
//     return h;                      // ← no session: the bearer travels alone
//
// and this module's own predecessor carried the comment "an unauthenticated
// forward is resolved to no-access by the gateway, which is the correct
// outcome." That premise was false, and everything downstream rested on it.
// `acb_auth/deps.py` §1b reads a bearer-matched call WITHOUT identity headers
// as the platform acting as ITSELF and grants SERVICE_ACCESS — `*`, every
// permission there is. Omitting the identity did not degrade the caller to
// anonymous; it PROMOTED them past every check, including the
// `require_permission` guards on /admin that `api/admin/[...path]` explicitly
// delegates to.
//
// The distinction that matters is between ASSERTING an identity and OMITTING
// one. Asserting is fine — a token holder could assert anything anyway, which
// is what makes §1b defensible. Omitting has to fail closed, because that is
// what an unauthenticated HTTP request to Next.js looks like by the time it
// arrives here. This is the same bug that was fixed twice in /memory: once at
// the scope guard, once in lib/memory.ts. Fixing it per route is how it came
// back a second time; one door is what stops the third.
//
// Note that `proxy.ts`'s public-path list is NOT the boundary and never was.
// Next's own guidance is that Proxy "should not be used as a full session
// management or authorization solution" — it is an optimistic redirect for
// page navigations. Authorization belongs here, next to the fetch.
//
// THE RULE
// --------
//   gatewayHeaders()  needs a person, and throws NoIdentityError without one.
//   serviceHeaders()  is bearer-only, and is the sole way to obtain that. It
//                     takes a written reason, so every identity-free call is
//                     an argument someone made on purpose.
//
// The role header only feeds the gateway's LEGACY require_role() checks. Real
// authorization is resolved server-side from the org tables keyed on the email
// (packages/acb_auth/acb_auth/access.py), so a stale role header cannot grant
// access the member does not have.

import { createHmac } from "node:crypto";
import { headers as requestHeaders } from "next/headers";
import { NextResponse } from "next/server";
import { auth, isAuthEnabled } from "@/auth";
import { gatewayFetch } from "@/lib/gatewayFetch";
import { fileHeaders } from "@/lib/fileHeaders";
import {
  oneId,
  PAGE_MARK,
  PAGE_MARK_HEADER,
  PAGE_MEMBER_HEADER,
  PAGE_ORG_HEADER,
} from "@/lib/pageAccountHeaders";

// The one fetch to the gateway (H-194). It lives in its own module so that it
// imports nothing from `@/auth`, and its tests need no session.
export { gatewayFetch } from "@/lib/gatewayFetch";

export const GATEWAY_URL = process.env.GATEWAY_BASE_URL ?? "http://127.0.0.1:8000";

// GATEWAY_INTERNAL_TOKEN only (WS-24b, 2026-11-06). The gateway does not
// accept LITELLM_MASTER_KEY as service identity, so a fallback to it would
// send a token that the gateway refuses. Unset sends an empty bearer, and the
// gateway fails closed outside ACB_ENV=dev.
const INTERNAL_TOKEN = process.env.GATEWAY_INTERNAL_TOKEN ?? "";

/**
 * Bootstrap admin list. Retained because a deployment whose access tables have
 * not been migrated yet still needs someone to be an admin — see spec §7. Once
 * roles are assigned in /settings/organization, the database is the source of truth
 * and the gateway upgrades the role itself.
 */
const EXECUTIVE_EMAILS = new Set(
  (process.env.EXECUTIVE_EMAILS ?? "")
    .split(",")
    .map((e) => e.trim().toLowerCase())
    .filter(Boolean)
);

export interface Identity {
  email: string;
  role: "executive" | "employee";
}

/**
 * The identity used when SSO is not configured at all, so the app still works
 * on a laptop.
 *
 * Gated on `isAuthEnabled`, which since D33.1 is false **only** when there is no
 * provider AND `NODE_ENV !== "production"`. The old gate was "no client id set",
 * which meant a production deployment that lost its auth env handed this
 * identity — a real, privileged member — to every anonymous caller. A
 * misconfigured production box now gets `null` here (and a 503 at `proxy.ts`),
 * so the failure is a refusal rather than a silent grant.
 */
const DEV_IDENTITY: Identity = { email: "dev@fracktal.in", role: "employee" };

/**
 * The laptop's identity. `scripts/dev_up.sh --data prod --as <email>` sets
 * `DEV_SIGNED_IN_EMAIL` to a real member of the production copy (LD-8b), and
 * the role follows the same rule as a session. With no variable it is
 * `DEV_IDENTITY`. Only the `!isAuthEnabled` branch of `currentIdentity` calls
 * this, so a production box with the variable set still gets `null`.
 */
function devIdentity(): Identity {
  const email = (process.env.DEV_SIGNED_IN_EMAIL ?? "").trim();
  if (!email) return DEV_IDENTITY;
  return {
    email,
    role: EXECUTIVE_EMAILS.has(email.toLowerCase()) ? "executive" : "employee",
  };
}

/**
 * Thrown when a call needs a person and there is nobody signed in.
 *
 * Deliberately an exception rather than a null return: the previous helper
 * returned usable headers either way, so forgetting to check was both silent
 * and privilege-granting. A throw cannot be forgotten — the route either
 * handles it or 500s, and 500 is a safe wrong answer where 200 was not.
 */
export class NoIdentityError extends Error {
  constructor() {
    super("No signed-in member to act as");
    this.name = "NoIdentityError";
  }
}

/** The signed-in member, or null when there is nobody to act as. */
export async function currentIdentity(): Promise<Identity | null> {
  try {
    const session = await auth();
    const email = session?.user?.email;
    if (email) {
      return {
        email,
        role: EXECUTIVE_EMAILS.has(email.toLowerCase()) ? "executive" : "employee",
      };
    }
  } catch {
    // auth() throws outside a request context (build-time evaluation, tests).
    // Fall through: no session is no session, however we failed to find one.
  }
  return isAuthEnabled ? null : devIdentity();
}

/**
 * Internal bearer + identity headers for an ALREADY-VERIFIED member.
 *
 * For library code that was handed an email by a route which established it
 * (`lib/memory.ts`). Routes themselves want {@link gatewayHeaders}, which
 * resolves the session rather than trusting an argument.
 *
 * @throws {NoIdentityError} on a blank email — the case that has to fail
 * closed, since a blank one previously produced a bearer travelling alone.
 */
export function headersActingAs(
  email: string,
  extra: Record<string, string> = {}
): Record<string, string> {
  const who = (email ?? "").trim();
  if (!who) throw new NoIdentityError();
  return {
    ...extra,
    // AFTER the spread, deliberately. `extra` exists so a route can set
    // Content-Type; it must not become a second answer to "who is asking",
    // which is settled here and nowhere else.
    Authorization: `Bearer ${INTERNAL_TOKEN}`,
    "X-User-Email": who,
    "X-User-Role": EXECUTIVE_EMAILS.has(who.toLowerCase()) ? "executive" : "employee",
  };
}

const PAGE_NAMES = new Set(
  [PAGE_MARK_HEADER, PAGE_ORG_HEADER, PAGE_MEMBER_HEADER].map((n) => n.toLowerCase())
);

/**
 * The page mark, and the organization and the member that the PAGE sent (MT-1k).
 *
 * The mark is a constant of this server, and no request header decides it. A
 * value passes only as one plain UUID. Each other value is dropped here, because
 * `fetch` throws on some of them. ⚠️ Never fill a missing value in from the
 * session. The gateway compares the values with the session, so a value from the
 * session says nothing about the page.
 *
 * Code that runs with no incoming request gets nothing, and so no mark. An error
 * here never breaks a call: a value that cannot be read is left out, as a
 * missing one.
 */
async function pageHeaders(): Promise<Record<string, string>> {
  let incoming: { get(name: string): string | null };
  try {
    incoming = await requestHeaders();
  } catch {
    return {};
  }
  const out: Record<string, string> = { [PAGE_MARK_HEADER]: PAGE_MARK };
  for (const name of [PAGE_ORG_HEADER, PAGE_MEMBER_HEADER]) {
    try {
      const id = oneId(incoming.get(name));
      if (id) out[name] = id;
    } catch {
      // The value stays out. The gateway reads it as missing.
    }
  }
  return out;
}

/** `extra` without the three page names, in any case. {@link pageHeaders} alone sets them. */
function withoutPageNames(extra: Record<string, string>): Record<string, string> {
  return Object.fromEntries(Object.entries(extra).filter(([n]) => !PAGE_NAMES.has(n.toLowerCase())));
}

/**
 * Internal bearer + the signed-in member's identity headers, and the page
 * headers of the incoming request.
 *
 * @throws {NoIdentityError} when nobody is signed in. A caller that genuinely
 * has no person behind it wants {@link serviceHeaders} and has to say so.
 */
export async function gatewayHeaders(
  extra: Record<string, string> = {}
): Promise<Record<string, string>> {
  const me = await currentIdentity();
  if (!me) throw new NoIdentityError();
  return headersActingAs(me.email, { ...withoutPageNames(extra), ...(await pageHeaders()) });
}

/**
 * The platform acting as ITSELF — no person, and therefore SERVICE_ACCESS at
 * the gateway. The only way to obtain a bearer without an identity.
 *
 * `reason` is unused at runtime and required at the type level: it exists so
 * every identity-free call carries, at the call site, the argument for why
 * this request is on behalf of nobody. Reviewing a diff that adds one should
 * mean reading that sentence and disagreeing with it if it is wrong.
 *
 * Legitimate uses are calls whose answer is identical for everyone and which
 * disclose nothing about any member — the model catalogue's "which providers
 * have keys configured" check, health probes. Anything scoped to a person, and
 * anything that writes, is not one of these.
 */
export function serviceHeaders(
  reason: string,
  extra: Record<string, string> = {}
): Record<string, string> {
  void reason;
  return { Authorization: `Bearer ${INTERNAL_TOKEN}`, ...extra };
}

// ── The direct proof of a Studio write (STU-B2c-1) ──────────────────────────
//
// A member's own Save, edit or move is the approval of that write. This server
// is the one party that holds the member's session, so it signs a header that
// the gateway action door checks (`acb_auth/direct_proof.py`). This file is the
// ONLY reader of STUDIO_DIRECT_KEY in the workbench. The Python signer and this
// one sign one string, and `tests/fixtures/studio_direct_proof_vector.json`
// holds them equal.

/** The header that carries the proof. */
export const STUDIO_DIRECT_HEADER = "X-Studio-Direct";

/**
 * STU-E3-2a. The header that carries the view id of a form submit. The browser sends it, and this
 * server signs it into a `v2` proof and sends it on. No other header of the browser reaches the
 * action door.
 */
export const STUDIO_VIEW_HEADER = "X-Studio-View";

/** The view id grammar of the manifest (`studio_manifest._DASHED`, `direct_proof.VIEW_PATTERN`). */
const STUDIO_VIEW_ID = /^[a-z][a-z0-9_-]{0,47}$/;

const MIN_DIRECT_KEY_BYTES = 32;
const STUDIO_APP_ID = /^[0-9a-fA-F-]{36}$/;
const STUDIO_ACTION_ID = /^[a-z][a-z0-9_]{0,47}$/;

/**
 * The key, or null when it counts as unset: under 32 bytes, or equal to the
 * gateway token or the LiteLLM master key. Read at call time, so a test can set
 * it.
 */
function studioDirectKey(): string | null {
  const key = (process.env.STUDIO_DIRECT_KEY ?? "").trim();
  if (Buffer.byteLength(key, "utf8") < MIN_DIRECT_KEY_BYTES) return null;
  if (key === INTERNAL_TOKEN || key === (process.env.LITELLM_MASTER_KEY ?? "").trim()) {
    return null;
  }
  return key;
}

/**
 * The gateway path of a call that needs the proof, or null for any other path.
 * Two paths: an action call, `/studio/apps/<id>/actions/<action>`, and the CSV
 * import of an object, `/studio/packages/<id>/objects/<name>/import` (STU-C11b).
 * The preview of an import is no write, so it is not signed. The segments are
 * matched strictly, so the signed path is byte-for-byte the path that the
 * gateway receives.
 */
export function studioActionPath(path: string[]): string | null {
  if (path.length === 4 && path[0] === "apps" && path[2] === "actions") {
    if (!STUDIO_APP_ID.test(path[1]) || !STUDIO_ACTION_ID.test(path[3])) return null;
    return `/studio/${path.join("/")}`;
  }
  if (path.length === 5 && path[0] === "packages" && path[2] === "objects" && path[4] === "import") {
    if (!STUDIO_APP_ID.test(path[1]) || !STUDIO_ACTION_ID.test(path[3])) return null;
    return `/studio/${path.join("/")}`;
  }
  return null;
}

/**
 * The proof for one call: `v1.<seconds>.<hex HMAC-SHA256>`. With a `view` it is the `v2` proof of
 * STU-E3-2a, and the HMAC also covers the view id: `v2.<seconds>.<hex>`.
 */
export function signStudioDirect(
  key: string,
  email: string,
  method: string,
  gatewayPath: string,
  nowSeconds: number = Math.floor(Date.now() / 1000),
  view?: string
): string {
  const head = `${nowSeconds}\n${email.trim().toLowerCase()}\n${method.toUpperCase()}\n${gatewayPath}`;
  const tag = view === undefined ? "v1" : "v2";
  const msg = view === undefined ? `v1\n${head}` : `v2\n${head}\n${view}`;
  return `${tag}.${nowSeconds}.${createHmac("sha256", key).update(msg, "utf8").digest("hex")}`;
}

/** STU-E3-2a. True for a view id of the manifest grammar. */
export function isStudioViewId(value: unknown): value is string {
  return typeof value === "string" && STUDIO_VIEW_ID.test(value);
}

/**
 * The proof header for a call, or an empty object. It signs a POST to the
 * action route and to the import route of an object only, for a member, and only with a usable key. With no key the
 * gateway refuses every direct write, so this slice stays dark.
 *
 * STU-E3-2a: `view` is the browser's `X-Studio-View`. For a POST to `apps/<id>/actions/<action>`
 * with a view id of the manifest grammar, it signs `v2` and sends the view on. In each other case it
 * signs `v1` as before and sends no view.
 */
export function studioDirectHeaders(
  email: string,
  method: string,
  path: string[],
  nowSeconds?: number,
  view?: string | null
): Record<string, string> {
  const key = studioDirectKey();
  const where = studioActionPath(path);
  const who = (email ?? "").trim();
  if (!key || !where || !who || method.toUpperCase() !== "POST") return {};
  const action = path.length === 4 && path[0] === "apps" && path[2] === "actions";
  if (action && isStudioViewId(view)) {
    return {
      [STUDIO_DIRECT_HEADER]: signStudioDirect(key, who, "POST", where, nowSeconds, view),
      [STUDIO_VIEW_HEADER]: view,
    };
  }
  return { [STUDIO_DIRECT_HEADER]: signStudioDirect(key, who, "POST", where, nowSeconds) };
}

/** 401 body shared by every route, so the client can branch on one shape. */
export const UNAUTHENTICATED = { error: "Sign in to continue" } as const;
export type Unauthenticated = typeof UNAUTHENTICATED;

export function unauthenticated(): NextResponse<Unauthenticated> {
  return NextResponse.json(UNAUTHENTICATED, { status: 401 });
}

/**
 * The signed-in member, or a 401 to return directly:
 *
 *     const me = await requireIdentity();
 *     if (me instanceof NextResponse) return me;
 *     // me.email is now a real person
 *
 * For handlers that need the email itself. Handlers that only forward should
 * use {@link proxyToGateway}, which does this internally.
 */
export async function requireIdentity(): Promise<
  Identity | NextResponse<Unauthenticated>
> {
  const me = await currentIdentity();
  return me ?? unauthenticated();
}

/**
 * Forward a request to the gateway as the signed-in member and pass the
 * response straight through. 401s when there is nobody signed in.
 *
 * Errors reaching the gateway are the caller's to handle — a route that knows
 * what its own unavailability means to the UI can answer better than a shared
 * helper guessing at 502.
 */
export async function proxyToGateway(
  path: string,
  init: RequestInit = {}
): Promise<Response> {
  let headers: Record<string, string>;
  try {
    headers = await gatewayHeaders({
      "Content-Type": "application/json",
      ...((init.headers as Record<string, string>) ?? {}),
    });
  } catch (err) {
    if (err instanceof NoIdentityError) return unauthenticated();
    throw err;
  }
  const upstream = `${GATEWAY_URL}${path.startsWith("/") ? path : `/${path}`}`;
  const res = await gatewayFetch(upstream, { ...init, headers, cache: "no-store" });
  const body = await res.text();
  return new Response(body, {
    status: res.status,
    headers: fileHeaders({
      "Content-Type": res.headers.get("content-type") ?? "application/json",
    }),
  });
}
