// The Customer Console operator-API client — SERVER-SIDE ONLY.
//
// ⚠️ This module holds `CUSTOMER_CONSOLE_OPERATOR_TOKEN`. That token is a
// cross-organization staff credential (customer_console.md §6, the `Operator`
// scheme) and it MUST NEVER reach the browser — the same rule as the deployment
// key. Every call to the Console goes through `callConsole`, which puts the
// token in the OUTGOING request's `Authorization` header and nowhere else; the
// BFF routes return only the Console's own JSON body to the browser. No client
// component imports this file (fenced by `console.test.ts`'s source scan), so
// the token cannot be bundled into client output.
//
// CP-8 done-when: the console "renders from the Customer Console alone with no
// per-deployment round trip on the request path" — this client talks to
// `CUSTOMER_CONSOLE_URL` (the operator API) only, never to a tenant deployment.

export type ConsoleEnv = {
  url?: string;
  operatorToken?: string;
};

export class ConsoleUnconfigured extends Error {}

export type FetchResponse = {
  status: number;
  text: () => Promise<string>;
  headers?: { get: (name: string) => string | null };
};
export type FetchLike = (
  url: string,
  init: { method: string; headers: Record<string, string>; body?: string },
) => Promise<FetchResponse>;

/** `retryAfter`: the seconds of a 429. Absent when the Console sent none. */
export type ConsoleResult = { status: number; body: string; retryAfter?: string };

const envTrim = (v: string | undefined): string | undefined => {
  const t = (v ?? "").trim();
  return t.length > 0 ? t : undefined;
};

export function readConsoleEnv(
  env: Record<string, string | undefined> = process.env,
): ConsoleEnv {
  return {
    url: envTrim(env.CUSTOMER_CONSOLE_URL),
    operatorToken: envTrim(env.CUSTOMER_CONSOLE_OPERATOR_TOKEN),
  };
}

// The token lives ONLY here, on the request to the Console. Fails CLOSED when
// unconfigured — a dark deployment with no token refuses rather than issuing an
// unauthenticated cross-org call.
export function operatorHeaders(env: ConsoleEnv): Record<string, string> {
  if (!env.url || !env.operatorToken) {
    throw new ConsoleUnconfigured(
      "CUSTOMER_CONSOLE_URL and CUSTOMER_CONSOLE_OPERATOR_TOKEN must both be " +
        "set server-side before the operator console can reach the Console",
    );
  }
  return {
    Authorization: `Bearer ${env.operatorToken}`,
    "Content-Type": "application/json",
  };
}

// The operator's OWN session on the wire (CP-12g). The Console URL still has
// to be configured — an unconfigured box refuses rather than guessing a host —
// but the shared operator token is deliberately NOT required here. A console
// that demanded it would keep a cross-org master credential on disk for no
// reason once real sessions exist.
export function sessionHeaders(
  env: ConsoleEnv,
  token: string,
): Record<string, string> {
  if (!env.url) {
    throw new ConsoleUnconfigured(
      "CUSTOMER_CONSOLE_URL must be set server-side before the operator " +
        "console can reach the Console",
    );
  }
  return {
    Authorization: `Bearer ${token}`,
    "Content-Type": "application/json",
  };
}

// The sign-in exchange's headers: NO credential of ours at all. The token in
// the BODY is the whole proof, and the Console's exchange route ignores an
// Authorization header. Requiring the shared operator token here once made
// the documented end-state (H-56 deletes that token) a total lockout — every
// sign-in would 503 on a box configured exactly as the runbook says.
function bareHeaders(env: ConsoleEnv): Record<string, string> {
  if (!env.url) {
    throw new ConsoleUnconfigured(
      "CUSTOMER_CONSOLE_URL must be set server-side before the operator " +
        "console can reach the Console",
    );
  }
  return { "Content-Type": "application/json" };
}

// ⚠️ **CP-12g: whose credential goes on the wire.**
//
// `authToken` is the SIGNED-IN OPERATOR's `cc_sess_` session. When it is
// present it replaces the shared operator token entirely, and that is the
// whole point of CP-12: the audit row then names a person instead of reading
// `breakglass`, and the §5 role matrix applies to them.
//
// Falling back to the env token for a user-driven call would be worse than
// doing nothing. CP-12e made the shared token BYPASS every role and elevation
// check, and log a WARNING on each use. A console that proxied through it
// would turn ordinary work into a stream of break-glass alerts, and hand every
// signed-in person admin rights. `route.ts` therefore REFUSES rather than
// falls back whenever the session path is on.
export async function callConsole(
  path: string,
  init: { method: string; body?: unknown },
  deps: {
    env?: ConsoleEnv;
    fetchImpl?: FetchLike;
    authToken?: string;
    /** The sign-in exchange only: no credential of ours at all. */
    bare?: boolean;
    /** More headers. They never replace the credential. */
    headers?: Record<string, string>;
  } = {},
): Promise<ConsoleResult> {
  const env = deps.env ?? readConsoleEnv();
  const headers = deps.bare
    ? bareHeaders(env)
    : deps.authToken
      ? sessionHeaders(env, deps.authToken)
      : operatorHeaders(env);
  const fetchImpl = deps.fetchImpl ?? (globalThis.fetch as unknown as FetchLike);
  const res = await fetchImpl(`${env.url}${path}`, {
    method: init.method,
    headers: { ...deps.headers, ...headers },
    body: init.body === undefined ? undefined : JSON.stringify(init.body),
  });
  const wait = res.status === 429 ? res.headers?.get("retry-after") : null;
  return { status: res.status, body: await res.text(), ...(wait ? { retryAfter: wait } : {}) };
}

// A multipart call: the body is a `FormData`, and `fetch` writes the
// `Content-Type` with its boundary. The JSON content type is therefore
// removed, and the rest of the headers are the ones `callConsole` sends.
// ⚠️ The same credential rule as `callConsole`: the caller's session replaces
// the shared token, and nothing here puts either in a response.
export type FormFetchLike = (
  url: string,
  init: { method: string; headers: Record<string, string>; body: FormData },
) => Promise<FetchResponse>;

export async function callConsoleForm(
  path: string,
  form: FormData,
  deps: { env?: ConsoleEnv; fetchImpl?: FetchLike; authToken?: string } = {},
): Promise<ConsoleResult> {
  const env = deps.env ?? readConsoleEnv();
  const headers = deps.authToken
    ? sessionHeaders(env, deps.authToken)
    : operatorHeaders(env);
  delete headers["Content-Type"];
  // `FetchLike` carries a string body for every JSON call. A multipart call
  // sends the same shape of request with a `FormData`, so the type is widened
  // here and nowhere else.
  const fetchImpl = (deps.fetchImpl ??
    (globalThis.fetch as unknown)) as unknown as FormFetchLike;
  const res = await fetchImpl(`${env.url}${path}`, {
    method: "POST",
    headers,
    body: form,
  });
  return { status: res.status, body: await res.text() };
}

// ── The operator API surface the console consumes ───────────────────────────
//
// Reuse the Console routes that already exist and are PROVEN LIVE — never a
// reimplementation (customer_console.md §6).
//
// ⚠️ Every helper takes `authToken`. One that could not carry the caller's
// session would silently fall back to the shared token, which is the exact
// mistake `callConsole`'s comment above describes.

export type Deps = {
  env?: ConsoleEnv;
  fetchImpl?: FetchLike;
  authToken?: string;
};

export const listOrganizations = (d?: Deps) =>
  callConsole("/orgs", { method: "GET" }, d ?? {});

export const billingSummary = (orgSlug: string, d?: Deps) =>
  callConsole(
    `/billing/summary?org_slug=${encodeURIComponent(orgSlug)}`,
    { method: "GET" },
    d ?? {},
  );

// ── Operator usage (WS-31, `specs/ai_metering_and_analytics.md` §5) ────────
// ⚠️ Both cross tenants. The Console gates them on the operator role, so the
// caller's OWN token must be passed — a shared token reaches the Console as
// `breakglass` and bypasses the role matrix.

/** `rangeQ` is `lib/range.ts`'s `consoleQuery`: "days=N" or "from=…&to=…".
 *  It replaces the `days` query when given (WS-50 slice 7). */
export const orgUsage = (days: number, d?: Deps, rangeQ?: string) =>
  callConsole(
    `/admin/usage/orgs?${rangeQ ?? `days=${encodeURIComponent(String(days))}`}`,
    { method: "GET" },
    d ?? {},
  );

export const usageDaily = (days: number, orgSlug?: string, d?: Deps, rangeQ?: string) =>
  callConsole(
    `/admin/usage/daily?${rangeQ ?? `days=${encodeURIComponent(String(days))}`}` +
      (orgSlug ? `&org_slug=${encodeURIComponent(orgSlug)}` : ""),
    { method: "GET" },
    d ?? {},
  );

/** One customer's spend by app, agent and person, with OUR cost. Usage
 *  slice 2. `admin`-door (VIEWER), like the two usage reads above it. */
export const usageBreakdown = (days: number, orgSlug: string, d?: Deps, rangeQ?: string) =>
  callConsole(
    `/admin/usage/breakdown?${rangeQ ?? `days=${encodeURIComponent(String(days))}`}` +
      `&org_slug=${encodeURIComponent(orgSlug)}`,
    { method: "GET" },
    d ?? {},
  );

/** Each model call of one customer, with its tier and its vendor model (task 156). */
export const usageCalls = (orgSlug: string, d: Deps, query: string) =>
  callConsole(`/admin/usage/calls?${query}&org_slug=${encodeURIComponent(orgSlug)}`, { method: "GET" }, d);

// How many people of one customer used AI, in counts only (USG-1). Both answer
// 404 with `usage_off` while `OPERATOR_USAGE` is off on the Console. The status
// runs no SQL, so each tab may ask. The counts are for the Usage tab only.
export const usageStatus = (d: Deps) => callConsole("/admin/usage/status", { method: "GET" }, d);

export const usagePeople = (orgSlug: string, d: Deps, rangeQ: string) =>
  callConsole(`/admin/usage/people?${rangeQ}&org_slug=${encodeURIComponent(orgSlug)}`, { method: "GET" }, d);

// How the people of one customer used the platform, in counts only (USG-3).
// `activeUsePath` of activeUse.ts makes the path. The same 404 as above.
export const usageActive = (path: string, d: Deps) => callConsole(path, { method: "GET" }, d);

export const catalog = (d?: Deps) =>
  callConsole("/billing/catalog", { method: "GET" }, d ?? {});

export const activateSubscription = (body: unknown, d?: Deps) =>
  callConsole(
    "/billing/subscriptions/activate",
    { method: "POST", body },
    d ?? {},
  );

export const assignSeat = (body: unknown, d?: Deps) =>
  callConsole("/billing/seats", { method: "POST", body }, d ?? {});

export const setSeatCount = (body: unknown, d?: Deps) =>
  callConsole("/billing/seats/count", { method: "POST", body }, d ?? {});

export const releaseSeat = (body: unknown, d?: Deps) =>
  callConsole("/billing/seats/release", { method: "POST", body }, d ?? {});

// PLN-5b: move one member to another seat tier, and cancel a change that waits.
// The customer's own admin uses the same two Console doors, so the rules live
// there once. The operator names the org, and the audit row names the operator.
export const changeSeatTier = (body: unknown, d?: Deps) =>
  callConsole("/registry/seats/tier", { method: "POST", body }, d ?? {});

export const cancelSeatTierChange = (body: unknown, d?: Deps) =>
  callConsole("/registry/seats/tier/cancel", { method: "POST", body }, d ?? {});

export const grantCredits = (body: unknown, d?: Deps) =>
  callConsole("/credits/grant", { method: "POST", body }, d ?? {});

export const setLifecycle = (body: unknown, d?: Deps) =>
  callConsole("/orgs/lifecycle", { method: "POST", body }, d ?? {});

// OPC-8 (task 7048) — put a list of customers on a free trial with a given
// balance. `dry_run` is true unless the body says false. The Console answers 404
// `clean_start_off` while `OPERATOR_CLEAN_START` is off.
export const cleanStart = (body: unknown, d?: Deps) =>
  callConsole("/orgs/clean-start", { method: "POST", body }, d ?? {});

// CP-2g — the registry half of destroying an organization. The Console refuses
// unless the org is already `deleted` (terminal on the lifecycle graph), strips
// personal data + live secrets, tombstone-renames the slug, and keeps the
// financial record. Body {org_slug, confirm, reason?} where confirm must echo the slug.
export const purgeOrgRegistry = (body: unknown, d?: Deps) =>
  callConsole("/orgs/purge", { method: "POST", body }, d ?? {});

// The registry half of removing one member (owner request, 2026-10-15). Body
// {org_slug, member_email, mode?}. The Console marks the membership removed and
// releases the person's seats. It is idempotent: a second call answers
// {found: false} or the same row again, so a retry after a half-failure is
// safe. The BFF calls it only AFTER the tenant plane took access away.
export const removeRegistryMember = (body: unknown, d?: Deps) =>
  callConsole("/registry/members/remove", { method: "POST", body }, d ?? {});

// The registry half of adding one member (task 6348). Body {org_slug,
// member_email}, the operator arm of the CP-2f door. The Console writes an
// `invited` membership, so its roster shows the person. It writes no seat
// and no role. A repeat answers {created: false}, so a retry is safe. The BFF
// calls it only AFTER the seat and the tenant plane answered 200.
export const addRegistryMember = (body: unknown, d?: Deps) =>
  callConsole("/registry/members", { method: "POST", body }, d ?? {});

// The registry half of making an owner (task 6438). Body {org_slug,
// member_email}. The Console sets the person's registry role to `owner` and
// demotes nobody. A repeat answers {changed: false}, so a retry is safe. The
// BFF calls it FIRST, and calls the tenant door only after a 200.
export const makeRegistryOwner = (body: unknown, d?: Deps) =>
  callConsole("/registry/members/make-owner", { method: "POST", body }, d ?? {});

// The registry half of renaming an organization (CP-8, 2026-10-27). Body
// {org_slug, name}. The Console writes `organization.name`, the only name it
// stores, and never the slug. A repeat with the same name writes the same
// value, so a retry is safe. The BFF calls it only AFTER the tenant plane
// answered 200.
export const renameRegistryOrg = (body: unknown, d?: Deps) =>
  callConsole("/registry/orgs/rename", { method: "POST", body }, d ?? {});

// One step of taking a public form down (task 5900). Body {org_slug, form_id,
// form, reason, step}. It writes one audit row, with the person and the reason,
// and nothing else. The BFF calls it with `asked` BEFORE the tenant act, and
// then with what came of it.
export const recordFormTakedown = (body: unknown, d?: Deps) =>
  callConsole("/orgs/forms/takedown", { method: "POST", body }, d ?? {});

// The ticket of ONE act at the gateway door (OPC-ID-6). The Console checks the
// role and writes `asked`. The answer holds the only copy of the ticket. The
// close says what came of the act. Only `lib/operatorTicket.ts` calls these.
export const askOperatorTicket = (body: unknown, d?: Deps) =>
  callConsole("/orgs/tickets", { method: "POST", body }, d ?? {});
export const closeOperatorTicket = (body: unknown, d?: Deps) =>
  callConsole("/orgs/tickets/close", { method: "POST", body }, d ?? {});

// Provision a new organization (create-only): the Console POST /orgs/provision
// under the `Operator` scheme creates the org + its owner + Core seats, PLACES
// it on the named deployment and starts a trial subscription in one idempotent
// call. `deployment_label` is REQUIRED under the operator scheme (a cross-org
// staff credential carries no deployment identity); the Console answers 400 when
// it is missing, 404 for an unknown label and 409 when the org is already placed
// on a different deployment — this client relays each status verbatim.
export const provisionOrg = (body: unknown, d?: Deps) =>
  callConsole("/orgs/provision", { method: "POST", body }, d ?? {});

// ── CP-11 slice 1 — the ORGANIZATION key (`cc_live_`) ───────────────────────
//
// ⚠️ **Not the provider credential.** `customer_console.md` §6B.2 tabulates the
// pair because they are the most confusable in the system:
//
//   provider_credential  OURS   — the DeepSeek/Anthropic secret, Fernet at
//                                 rest, presented BY the Router TO the vendor.
//   llm_api_key          THEIRS — one customer's `cc_live_` key, stored as a
//                                 HASH, presented BY their box TO the Router.
//
// A leak of the first is our whole vendor bill. A leak of the second is one
// organization's AI spend. They are not interchangeable and must not be merged.
//
// ⚠️ **`issueKey` returns the token EXACTLY ONCE.** The Console stores only the
// hash, so the response is the only moment the secret exists anywhere. It is not
// recoverable — a lost key is replaced, never looked up. Any caller that
// discards this response has destroyed the key.
// The ledger history behind the balance — what an operator verifies a bank
// transfer against before granting (the dedupe fence's read half).
export const creditLedger = (orgSlug: string, d?: Deps) =>
  callConsole(
    `/credits/ledger?org_slug=${encodeURIComponent(orgSlug)}`,
    { method: "GET" },
    d ?? {},
  );

export const listKeys = (orgSlug: string, d?: Deps) =>
  callConsole(
    `/keys?org_slug=${encodeURIComponent(orgSlug)}`,
    { method: "GET" },
    d ?? {},
  );

export const issueKey = (body: unknown, d?: Deps) =>
  callConsole("/keys", { method: "POST", body }, d ?? {});

export const revokeKey = (body: unknown, d?: Deps) =>
  callConsole("/keys/revoke", { method: "POST", body }, d ?? {});

// ── CP-12: operator identity ────────────────────────────────────────────────

// The sign-in exchange (CP-12f2). ⚠️ This one carries NO credential of ours —
// `bare`, so it neither requires nor transmits the shared operator token.
// The Supabase access token in the body is the whole of the proof, and the
// Console verifies it with the issuer before it mints anything.
export const exchangeSession = (accessToken: string, d?: Deps) =>
  callConsole(
    "/operators/session",
    { method: "POST", body: { access_token: accessToken } },
    { ...(d ?? {}), bare: true },
  );

export const revokeSession = (d?: Deps) =>
  callConsole("/operators/session", { method: "DELETE" }, d ?? {});

/** The sign-ins that found no customer (task 711). */
export const listUnroutedSignins = (d?: Deps) =>
  callConsole("/signins/unrouted", { method: "GET" }, d ?? {});

export const listOperators = (d?: Deps) =>
  callConsole("/operators", { method: "GET" }, d ?? {});

export const addOperator = (body: unknown, d?: Deps) =>
  callConsole("/operators", { method: "POST", body }, d ?? {});

export const updateOperator = (id: string, body: unknown, d?: Deps) =>
  callConsole(
    `/operators/${encodeURIComponent(id)}`,
    { method: "PATCH", body },
    d ?? {},
  );

/** The passkeys of the person who calls, and of nobody else (OPC-PK-2b). */
export const listMyPasskeys = (d?: Deps) =>
  callConsole("/operators/me/passkeys", { method: "GET" }, d ?? {});

export const removeMyPasskey = (id: string, d?: Deps) =>
  callConsole(`/operators/me/passkeys/${encodeURIComponent(id)}`, { method: "DELETE" }, d ?? {});

/** Another admin ends each way in of a person who lost the device. */
export const resetPasskeys = (id: string, body: unknown, d?: Deps) =>
  callConsole(`/operators/${encodeURIComponent(id)}/passkeys/reset`, { method: "POST", body }, d ?? {});

// The elevation window (CP-12e). Opening one is always for the CALLER, so
// there is no operator id to pass — the Console reads it from the session.
// Who am I signed in as (GET /operators/session). Viewer-level; the
// break-glass token answers method:"breakglass" with no name to show.
export const readOperatorSession = (d?: Deps) =>
  callConsole("/operators/session", { method: "GET" }, d ?? {});

export const readElevation = (d?: Deps) =>
  callConsole("/operators/elevate", { method: "GET" }, d ?? {});

export const openElevation = (body: unknown, d?: Deps) =>
  callConsole("/operators/elevate", { method: "POST", body }, d ?? {});

export const closeElevation = (d?: Deps) =>
  callConsole("/operators/elevate", { method: "DELETE" }, d ?? {});

// The MODEL catalog (CP-10 slice 3) — capabilities, tier bindings and rates.
//
// ⚠️ **Not the same catalog as `catalog()` above**, which is the priced PLAN
// ladder (`/billing/catalog`). The Console has carried both names since CP-6
// and this file inherits the ambiguity rather than inventing a third word for
// one of them. These four map to the Console's own `/catalog/*` paths.
//
// ⚠️ The two WRITES that matter are `admin` AND need a live elevation
// window (§5 matrix). The Console enforces that; nothing here does.
export const readModelCatalog = (d?: Deps) =>
  callConsole("/catalog/models", { method: "GET" }, d ?? {});

export const declareCapability = (body: unknown, d?: Deps) =>
  callConsole("/catalog/capabilities", { method: "POST", body }, d ?? {});

// Take a model back out of the catalog. Same gate as the declare it undoes:
// `editor`, no elevation window.
//
// ⚠️ The Console REFUSES while a tier serves from the model, and its 400 names
// the tiers. Relay that verbatim — the operator's next act is on /tiers, and a
// paraphrase here would be a second vocabulary for one refusal.
export const removeCapability = (body: unknown, d?: Deps) =>
  callConsole("/catalog/capabilities", { method: "DELETE", body }, d ?? {});

export const bindTier = (body: unknown, d?: Deps) =>
  callConsole("/catalog/bindings", { method: "POST", body }, d ?? {});

// Take a job OFF the air (H-178). An APPEND on the Console, never a delete —
// `tier_binding` is insert-only because a past invoice was computed against
// it, so this writes a tombstone the newest-set read then returns nothing for.
//
// ⚠️ A SEPARATE verb, and that is the safety of it. Letting `POST` accept an
// empty `models` list would mean a caller that simply forgot the field takes a
// tier off the air. A different verb cannot be reached by forgetting.
export const unbindTier = (body: unknown, d?: Deps) =>
  callConsole("/catalog/bindings", { method: "DELETE", body }, d ?? {});

export const setModelRate = (body: unknown, d?: Deps) =>
  callConsole("/catalog/rates", { method: "POST", body }, d ?? {});

// D67: what a CUSTOMER pays is keyed on the tier they picked. Admin plus an
// elevation window, same as the model-keyed card it replaces.
export const setTierRate = (body: unknown, d?: Deps) =>
  callConsole("/catalog/tier-rates", { method: "POST", body }, d ?? {});

// The margin we INTEND per tier, and the floor that alarms (029). Admin plus
// an elevation window, the same gate the price beside it takes.
//
// ⚠️ INSERT-only. A past suggestion stays readable against the numbers that
// produced it, so this never updates a row — it dates a new one.
export const setTierMargin = (body: unknown, d?: Deps) =>
  callConsole("/catalog/tier-margins", { method: "POST", body }, d ?? {});

// The credit's own rupee price (017) — the other half of H-42. Admin plus
// an elevation window; billing never reads what it writes.
export const setCreditPrice = (body: unknown, d?: Deps) =>
  callConsole("/catalog/credit-price", { method: "POST", body }, d ?? {});

// What a model IS (migration 012). ⚠️ The only catalog write that is an UPSERT
// rather than an insert, and the only one gated at `editor` without an
// elevation window — a context window is a fact about the world, not a
// commercial decision that owes an audit trail.
export const setModelProfile = (body: unknown, d?: Deps) =>
  callConsole("/catalog/profiles", { method: "POST", body }, d ?? {});

// "Try a decision" (CP-13b, §6A.14). Admin, no window. It spends the PLATFORM
// key on one vendor call, writes one audit row, and writes no usage row.
export const tryDecision = (body: unknown, d?: Deps) =>
  callConsole("/catalog/decide/try", { method: "POST", body }, d ?? {});

// "Try speech to text" and "Try image analysis" (VOX-4, §31.5). Admin, no
// window, the same rule as "Try a decision": the PLATFORM key, one audit row,
// no usage row. The body is multipart: a `file`, and for vision a `question`.
export const tryTranscription = (form: FormData, d?: Deps) =>
  callConsoleForm("/catalog/transcribe/try", form, d ?? {});

export const tryVision = (form: FormData, d?: Deps) =>
  callConsoleForm("/catalog/vision/try", form, d ?? {});

// Pull the vendor feed (migration 014) — litellm's price map — into
// `vendor_price_feed` NOW. Reference data only: nothing billing reads moves.
export const syncVendorFeed = (d?: Deps) =>
  callConsole("/catalog/feed/sync", { method: "POST", body: {} }, d ?? {});

// The audit trail (CP-12f). Filters and the opaque page cursor ride as query
// parameters, and every one of them is optional.
export const readActivity = (query: string, d?: Deps) =>
  callConsole(
    `/activity${query ? `?${query}` : ""}`,
    { method: "GET" },
    d ?? {},
  );

/** The newest change of each target (`operator_signin_and_record.md` §6). */
export const lastChanges = (query: string, d?: Deps) =>
  callConsole(`/activity/last?${query}`, { method: "GET" }, d ?? {});

export const activityActions = (d?: Deps) =>
  callConsole("/activity/actions", { method: "GET" }, d ?? {});

// ── OUR provider accounts (CP-10 slice 4) ───────────────────────────────────
//
// ⚠️ **This is the `provider_credential` half of the pair tabulated above**,
// not `llm_api_key`. A leak here is our whole vendor bill.
//
// ⚠️ **The secret is WRITE-ONLY and the read proves it structurally.** The
// Console's list query does not select `secret_enc`, so `listProviderCreds`
// cannot return a key or a fragment of one — there is nothing to redact
// because there is nothing there.
//
// ⚠️ **Installing over a live credential ROTATES it**, in one transaction:
// the old row is revoked, the new one inserted, and there is never a moment
// with two live keys or none. That is the same POST, not a second route.
export const listProviderCreds = (includeRevoked: boolean, d?: Deps) =>
  callConsole(
    `/providers/credentials${includeRevoked ? "?include_revoked=true" : ""}`,
    { method: "GET" },
    d ?? {},
  );

/** What each vendor cost US over the window — the other half of the money.
 *
 * 🔴 **Not `usage_by_org`.** That answers what a CUSTOMER used. This answers
 * what we OWE, which is the number every margin is only meaningful against,
 * and which nothing in this console showed before.
 *
 * ⚠️ Read server-side with the caller's own token, like the credential list
 * beside it. It is an operator-wide money figure and belongs on no path the
 * browser can replay. */
export const providerSpend = (d?: Deps, rangeQ?: string) =>
  callConsole(`/providers/spend${rangeQ ? `?${rangeQ}` : ""}`, { method: "GET" }, d ?? {});

/** Can each vendor account serve? The balance each vendor reported, and the
 * refusals the Router saw (owner request, 2026-09-28). No secret in it: the
 * Console builds every row from `provider_health`, which holds none. */
export const providerHealth = (d?: Deps) =>
  callConsole("/providers/health", { method: "GET" }, d ?? {});

// `editor`. Spends one read-only request per vendor, and answers the same
// body `providerHealth` does.
export const checkProviderHealth = (d?: Deps) =>
  callConsole("/providers/health/check", { method: "POST" }, d ?? {});

// 🔴 `admin` AND a live elevation window. The Console enforces it; this does
// not. Installing the PLATFORM credential arms every AI call we serve.
export const installProviderCred = (body: unknown, d?: Deps) =>
  callConsole("/providers/credentials", { method: "POST", body }, d ?? {});

// 🔴 Revoking the PLATFORM credential stops every AI call that is not BYOK.
export const revokeProviderCred = (body: unknown, d?: Deps) =>
  callConsole("/providers/credentials/revoke", { method: "POST", body }, d ?? {});
