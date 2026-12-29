// The gateway operator-door client — SERVER-SIDE ONLY. (CP-2g)
//
// ⚠️ This module holds `GATEWAY_OPERATOR_TOKEN`, the credential for the
// gateway's `/internal/operator/*` door — the `console.ts` rule applies
// verbatim: the token goes on the OUTGOING request's `Authorization` header
// and nowhere else, and no client component may import this file (the same
// source scan in `console.test.ts` fences it).
//
// This is the operator console's ONLY road to the tenant plane. It serves
// seven acts, and no others:
//
//   1. `purgeTenantOrg` destroys an organization's tenant data after the
//      Console (the lifecycle authority) already holds it at `deleted`.
//   2. `removeTenantMember` removes one member, or deletes them permanently.
//      The owner asked for it on 2026-10-15, so an operator can take a person
//      out of a customer's organization (invited or signed in).
//   3. `renameTenantOrg` sets the organization's display name. The owner
//      asked for it on 2026-10-27 (`customer_console.md` CP-8 "Rename an
//      organization"), so one rename changes the name on both planes.
//
//   4. `findTenantForm` and `closeTenantForm` take ONE public form off the
//      shared forms host (`crm_conversational.md` CRM-M10 "WF-4 build notes",
//      "The takedown", task 5900). One bad page harms every customer.
//
//   5. `addTenantMember` makes one person an active member, when an operator
//      seats them by email (task 6348, Ishaan, 2026-12-15). A seat with no
//      membership left the person at the no-company screen of the app.
//
//   6. `makeTenantOwner` adds the `owner` role to one member (task 6438,
//      AROH-OPS "Make owner"). The member keeps the roles they hold.
//      `checkTenantOwner` asks the same door, in its no-write check mode,
//      whether the act can run. The BFF asks it before any write.
//
//   7. `provisionTenantOrg` makes the company of ONE Console org, with its
//      owner (SGN-8, task 6621, `signin_and_joining.md` §4.6). Before it, a
//      customer that an operator made had no company in the app, and its owner
//      could not get in (task 6592). `checkTenantProvision` asks the same
//      door, in its no-write check mode, before the Console write.
//
// Everything else the console does stays Console-only (CP-8's "no
// per-deployment round trip" rule). An eighth gateway act added here is a
// defect until a spec says otherwise.

import type { ConsoleResult, FetchLike } from "./console";
import type { MemberRemoveMode } from "./memberRemove";

export type TenantDoorEnv = {
  url?: string;
  /** The gateway's ordinary machine bearer — clears the APP-LEVEL auth gate. */
  internalToken?: string;
  /** The door's own credential, sent as X-Operator-Token. */
  operatorToken?: string;
};

export type DoorDeps = {
  env?: TenantDoorEnv;
  fetchImpl?: FetchLike;
  /** The ticket of this one try, from `operatorTicket.ts`. Each write of the
   *  door takes one, and it goes in its own header. */
  ticket?: string;
};

const ticketOf = (deps: DoorDeps): Record<string, string> =>
  deps.ticket ? { "X-Operator-Ticket": deps.ticket } : {};

export class TenantDoorUnconfigured extends Error {}

/** Are all three values set? The member route asks this BEFORE any upstream
 *  call, so an unconfigured door refuses with nothing touched. */
export function tenantDoorConfigured(
  env: TenantDoorEnv = readTenantDoorEnv(),
): boolean {
  return Boolean(env.url && env.internalToken && env.operatorToken);
}

const envTrim = (v: string | undefined): string | undefined => {
  const t = (v ?? "").trim();
  return t.length > 0 ? t : undefined;
};

export function readTenantDoorEnv(
  env: Record<string, string | undefined> = process.env,
): TenantDoorEnv {
  return {
    url: envTrim(env.GATEWAY_INTERNAL_URL),
    internalToken: envTrim(env.GATEWAY_INTERNAL_TOKEN),
    operatorToken: envTrim(env.GATEWAY_OPERATOR_TOKEN),
  };
}

// DELETE the organization's tenant plane. TWO tokens, deliberately: the
// gateway's app-level `require_authenticated` consumes `Authorization` (the
// door is NOT in its public-routes exemption list), and the door itself then
// demands `X-Operator-Token`. Neither credential alone reaches the purge —
// the internal token has an unprovisioned-box fallback agents hold, and the
// operator token must not bypass the gateway's ordinary gate.
//
// Fails CLOSED when unconfigured — a dark deployment refuses rather than
// skipping the tenant half silently (a "purge" that only stripped the
// registry would report success while the customer's data survived).
export async function purgeTenantOrg(
  slug: string,
  deps: DoorDeps = {},
): Promise<ConsoleResult> {
  const env = deps.env ?? readTenantDoorEnv();
  if (!env.url || !env.internalToken || !env.operatorToken) {
    throw new TenantDoorUnconfigured(
      "the gateway URL, internal token and operator-door token must all be " +
        "set server-side before the operator console can purge tenant data",
    );
  }
  const fetchImpl = deps.fetchImpl ?? (globalThis.fetch as unknown as FetchLike);
  const res = await fetchImpl(
    `${env.url}/internal/operator/organizations/${encodeURIComponent(slug)}` +
      `?confirm=${encodeURIComponent(slug)}`,
    {
      method: "DELETE",
      headers: {
        Authorization: `Bearer ${env.internalToken}`,
        "X-Operator-Token": env.operatorToken,
        ...ticketOf(deps),
      },
    },
  );
  return { status: res.status, body: await res.text() };
}

// DELETE one member on the tenant plane. The same two tokens as the org purge
// above, for the same reason. The address goes in the path, and again as
// `confirm`, verbatim: the gateway door re-checks the pair itself.
//
// Fails CLOSED when unconfigured, before any request. A Console-only removal
// would report success while the person kept their access to the tenant.
export async function removeTenantMember(
  slug: string,
  email: string,
  mode: MemberRemoveMode,
  deps: DoorDeps = {},
): Promise<ConsoleResult> {
  const env = deps.env ?? readTenantDoorEnv();
  if (!env.url || !env.internalToken || !env.operatorToken) {
    throw new TenantDoorUnconfigured(
      "the gateway URL, internal token and operator-door token must all be " +
        "set server-side before the operator console can remove a member",
    );
  }
  const fetchImpl = deps.fetchImpl ?? (globalThis.fetch as unknown as FetchLike);
  const res = await fetchImpl(
    `${env.url}/internal/operator/organizations/${encodeURIComponent(slug)}` +
      `/members/${encodeURIComponent(email)}` +
      `?mode=${encodeURIComponent(mode)}&confirm=${encodeURIComponent(email)}`,
    {
      method: "DELETE",
      headers: {
        Authorization: `Bearer ${env.internalToken}`,
        "X-Operator-Token": env.operatorToken,
        ...ticketOf(deps),
      },
    },
  );
  return { status: res.status, body: await res.text() };
}

// POST one member onto the tenant plane (task 6348). The same two tokens as
// the acts above. The slug goes in the PATH, because the gateway takes the
// tenant from the path. The body names the person and nothing else: the
// gateway writes the `member` role and the `active` status, through the one
// member writer of the in-app invite. A repeat answers `already_member`, so a
// retry is safe. A removed or suspended person answers 409.
//
// Fails CLOSED when unconfigured, before any request.
export async function addTenantMember(
  slug: string,
  email: string,
  deps: DoorDeps = {},
): Promise<ConsoleResult> {
  const env = deps.env ?? readTenantDoorEnv();
  if (!env.url || !env.internalToken || !env.operatorToken) {
    throw new TenantDoorUnconfigured(
      "the gateway URL, internal token and operator-door token must all be " +
        "set server-side before the operator console can add a member",
    );
  }
  const fetchImpl = deps.fetchImpl ?? (globalThis.fetch as unknown as FetchLike);
  const res = await fetchImpl(
    `${env.url}/internal/operator/organizations/${encodeURIComponent(slug)}/members`,
    {
      method: "POST",
      headers: {
        Authorization: `Bearer ${env.internalToken}`,
        "X-Operator-Token": env.operatorToken,
        ...ticketOf(deps),
        "Content-Type": "application/json",
      },
      body: JSON.stringify({ email }),
    },
  );
  return { status: res.status, body: await res.text() };
}

// POST the owner role onto one member of the tenant plane (task 6438). The
// same two tokens as the acts above. The slug and the address go in the
// PATH, because the gateway takes the tenant from the path. There is no body,
// so no role comes from this console: the gateway adds `owner` and keeps the
// roles the member holds. A repeat answers `changed: false`, so a retry is
// safe. An unset `GATEWAY_OPERATOR_ACTS` keeps the act off (403).
//
// Fails CLOSED when unconfigured, before any request.
export const makeTenantOwner = (
  slug: string,
  email: string,
  deps: DoorDeps = {},
): Promise<ConsoleResult> => callMakeOwner(slug, email, false, deps);

// The same door in its check mode (`?check=true`, review P1). It runs the
// same gate and the same member rules, and gives the same 403, 404 or 409.
// It writes nothing. A 200 carries `{eligible, already_owner}`.
export const checkTenantOwner = (
  slug: string,
  email: string,
  deps: DoorDeps = {},
): Promise<ConsoleResult> => callMakeOwner(slug, email, true, deps);

async function callMakeOwner(
  slug: string,
  email: string,
  check: boolean,
  deps: DoorDeps,
): Promise<ConsoleResult> {
  const env = deps.env ?? readTenantDoorEnv();
  if (!env.url || !env.internalToken || !env.operatorToken) {
    throw new TenantDoorUnconfigured(
      "the gateway URL, internal token and operator-door token must all be " +
        "set server-side before the operator console can make an owner",
    );
  }
  const fetchImpl = deps.fetchImpl ?? (globalThis.fetch as unknown as FetchLike);
  const res = await fetchImpl(
    `${env.url}/internal/operator/organizations/${encodeURIComponent(slug)}` +
      `/members/${encodeURIComponent(email)}/make-owner` +
      (check ? "?check=true" : ""),
    {
      method: "POST",
      headers: {
        Authorization: `Bearer ${env.internalToken}`,
        "X-Operator-Token": env.operatorToken,
        ...ticketOf(deps),
      },
    },
  );
  return { status: res.status, body: await res.text() };
}

// POST the company of ONE Console org onto the tenant plane (SGN-8). The same
// two tokens as the acts above. The slug goes in the PATH, and the write sends
// NO body: the gateway reads the name and the owner from the Console with its
// own key. So this console names no person to the app. A repeat answers
// `created: false` and writes nothing, so a retry is safe.
//
// Fails CLOSED when unconfigured, before any request.
export const provisionTenantOrg = (
  slug: string,
  deps: DoorDeps = {},
): Promise<ConsoleResult> => callProvision(slug, undefined, deps);

// The same door in its check mode (`?check=true`). The Console org does not
// exist yet, so this call says the name and the owner that the create will
// use. It writes nothing. Only a 200 means that the create may go on.
export const checkTenantProvision = (
  slug: string,
  form: { name: string; owner_email: string },
  deps: DoorDeps = {},
): Promise<ConsoleResult> =>
  callProvision(slug, { name: form.name, owner_email: form.owner_email }, deps);

async function callProvision(
  slug: string,
  check: { name: string; owner_email: string } | undefined,
  deps: DoorDeps,
): Promise<ConsoleResult> {
  const env = deps.env ?? readTenantDoorEnv();
  if (!env.url || !env.internalToken || !env.operatorToken) {
    throw new TenantDoorUnconfigured(
      "the gateway URL, internal token and operator-door token must all be " +
        "set server-side before the operator console can make a company",
    );
  }
  const fetchImpl = deps.fetchImpl ?? (globalThis.fetch as unknown as FetchLike);
  const res = await fetchImpl(
    `${env.url}/internal/operator/organizations/${encodeURIComponent(slug)}` +
      `/provision${check ? "?check=true" : ""}`,
    {
      method: "POST",
      headers: {
        Authorization: `Bearer ${env.internalToken}`,
        "X-Operator-Token": env.operatorToken,
        ...ticketOf(deps),
        ...(check ? { "Content-Type": "application/json" } : {}),
      },
      ...(check ? { body: JSON.stringify(check) } : {}),
    },
  );
  return { status: res.status, body: await res.text() };
}

// PATCH the organization's display name on the tenant plane (CP-8). The same
// two tokens as the acts above. The slug goes in the PATH, because the
// gateway takes the tenant from the path. The body carries the name and
// nothing else. The gateway cleans and checks the name, and answers 422 for
// one it refuses.
//
// Fails CLOSED when unconfigured, before any request. A Console-only rename
// would report success while the customer's app kept the old name.
export async function renameTenantOrg(
  slug: string,
  name: string,
  deps: DoorDeps = {},
): Promise<ConsoleResult> {
  const env = deps.env ?? readTenantDoorEnv();
  if (!env.url || !env.internalToken || !env.operatorToken) {
    throw new TenantDoorUnconfigured(
      "the gateway URL, internal token and operator-door token must all be " +
        "set server-side before the operator console can rename an organization",
    );
  }
  const fetchImpl = deps.fetchImpl ?? (globalThis.fetch as unknown as FetchLike);
  const res = await fetchImpl(
    `${env.url}/internal/operator/organizations/${encodeURIComponent(slug)}`,
    {
      method: "PATCH",
      headers: {
        Authorization: `Bearer ${env.internalToken}`,
        "X-Operator-Token": env.operatorToken,
        ...ticketOf(deps),
        "Content-Type": "application/json",
      },
      body: JSON.stringify({ name }),
    },
  );
  return { status: res.status, body: await res.text() };
}

// One call of the gateway's operator door for a form. The two tokens of the
// acts above. Fails CLOSED when unconfigured, before any request.
async function formDoor(
  method: "GET" | "POST",
  path: string,
  body: unknown,
  deps: DoorDeps,
): Promise<ConsoleResult> {
  const env = deps.env ?? readTenantDoorEnv();
  if (!env.url || !env.internalToken || !env.operatorToken) {
    throw new TenantDoorUnconfigured(
      "the gateway URL, internal token and operator-door token must all be " +
        "set server-side before the operator console can close a form",
    );
  }
  const fetchImpl = deps.fetchImpl ?? (globalThis.fetch as unknown as FetchLike);
  const res = await fetchImpl(`${env.url}/internal/operator${path}`, {
    method,
    headers: {
      Authorization: `Bearer ${env.internalToken}`,
      "X-Operator-Token": env.operatorToken,
      ...ticketOf(deps),
      ...(body === undefined ? {} : { "Content-Type": "application/json" }),
    },
    ...(body === undefined ? {} : { body: JSON.stringify(body) }),
  });
  return { status: res.status, body: await res.text() };
}

const formPath = (slug: string, formId: string) =>
  `/organizations/${encodeURIComponent(slug)}/forms/${encodeURIComponent(formId)}`;

/** Whose form a public link opens (task 5900). It changes nothing. */
export const findTenantForm = (
  link: string,
  deps: DoorDeps = {},
): Promise<ConsoleResult> => formDoor("POST", "/forms/find", { link }, deps);

/** One form as it is now, with `up`: its link opens it (task 5900). */
export const readTenantForm = (
  slug: string,
  formId: string,
  deps: DoorDeps = {},
): Promise<ConsoleResult> => formDoor("GET", formPath(slug, formId), undefined, deps);

/** Take one form off the public host for good (task 5900). `staff` is the
 *  person, for our own records: the company never reads it. A repeat changes
 *  nothing, so a retry is safe. */
export const closeTenantForm = (
  slug: string,
  formId: string,
  reason: string,
  staff: string,
  deps: DoorDeps = {},
): Promise<ConsoleResult> =>
  formDoor("POST", `${formPath(slug, formId)}/close`, { reason, staff }, deps);
