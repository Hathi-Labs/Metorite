// ── Org access control — client-side types and helpers ───────────────────
//
// Spec: project-docs/specs/org_access_control.md
//
// The gateway resolves permissions and returns *outcomes* — a list of allowed
// feature slugs and runnable agent names. This module deliberately does NOT
// re-implement the wildcard matching rule: two implementations of an
// authorization rule is one too many, and the one in the browser is the one
// that drifts. Everything here is a lookup against the server's answer.
//
// Nothing here is a security boundary. Hiding a nav item is a courtesy; the
// gateway's require_permission() is what actually refuses the request.

import { CENTERS } from "@/lib/centers";
import { GENERATED_ALWAYS_ALLOWED, GENERATED_HREF_FEATURES } from "@/lib/shell/gates.generated";

export type Access = {
  email: string;
  user_id: string;
  authenticated: boolean;
  is_active: boolean;
  /**
   * True only when the directory says that this person is a member of no
   * organization (task 6025). An empty `organization` can also be a read that
   * failed. Absent from a gateway that predates it. Read it by `isOrgless`.
   */
  no_membership?: boolean;
  /**
   * Why no company opens for this person (SGN-2, `signin_and_joining.md`
   * §3.5). Null for an active member, and while `SIGNIN_LANDING_ENABLED` is
   * off on the gateway. Absent from a gateway that predates it.
   */
  membership_state?: "none" | "invited" | "suspended" | "removed" | null;
  /** The display name of the company of that state, or null when unknown. */
  membership_company?: string | null;
  organization: {
    id?: string;
    slug?: string;
    display_name?: string;
    /**
     * What the REGISTRY last said about this organization — `trial`, `active`,
     * `past_due`, `suspended`, `cancelled` — or absent when this deployment has
     * never asked (CP-2j, migrations 177 + 199).
     *
     * ⚠️ **DISPLAY ONLY. Never gate on it.** Access is `features` /
     * `capabilities` / `is_admin`, resolved per call. This is a cached word,
     * and a surface that hid a pane on a stale cache would lock out a paying
     * customer the gateway would have admitted.
     */
    registry_status?: string | null;
    /** ISO-8601 trial deadline, or absent/null when there is none to show. */
    trial_ends_at?: string | null;
  };
  /**
   * True when this deployment hides the free-trial notice (task 6959). The
   * workbench server adds it from `TRIAL_NOTICE_HIDDEN`, never the gateway.
   * Absent on Metorite. Display only: it changes no state and no access.
   */
  trial_notice_hidden?: boolean;
  roles: string[];
  legacy_role: string;
  /** Feature slugs this member may reach, e.g. ["chat", "email"]. */
  features: string[];
  /**
   * Feature slugs this member may NOT reach, each with the permission it
   * needs. The half that makes a hidden pane explainable: without it, "you
   * lack the grant", "the slug was never registered" and "the gateway is
   * down" all render as the same nothing, and the only way to tell them apart
   * is to ask somebody with database access.
   */
  features_denied: Array<{ slug: string; permission: string }>;
  /** Agent names this member may run. */
  agents: string[];
  /** Raw granted patterns (admin screens display these verbatim). */
  permissions: string[];
  /**
   * Concrete capabilities the server RESOLVED to yes for this member, e.g.
   * ["apps:publish", "workflows:publish"]. Use this — not `permissions` —
   * for "may they do X": an owner holds "*", never the literal string.
   */
  capabilities: string[];
  denied: string[];
  is_admin: boolean;
  /**
   * When the member joined this organization (ISO 8601), or absent/null.
   * THEME-1 keys the default colour mode on it (`lib/theme/defaultMode.ts`).
   * Display data only. Never gate on it.
   */
  joined_at?: string | null;
};

/** What an unresolved / signed-out viewer gets: nothing. */
export const NO_ACCESS: Access = {
  email: "",
  user_id: "",
  authenticated: false,
  is_active: false,
  organization: {},
  roles: [],
  legacy_role: "employee",
  features: [],
  features_denied: [],
  agents: [],
  permissions: [],
  capabilities: [],
  denied: [],
  is_admin: false,
};

// ── href → feature slug ───────────────────────────────────────────────────
//
// Longest-prefix match, so "/settings/models" resolves to `models` rather
// than being swallowed by a shorter "/settings" entry. Kept in sync with the
// feature_catalog table (infra/postgres/130_org_access_control.sql).

const HREF_FEATURES: ReadonlyArray<readonly [string, string]> = [
  // Departmental Centers — each landing page is gated by its own feature
  // (feature_catalog rows seeded in 140_center_features.sql). Kept in code (D49).
  ...CENTERS.map((c): [string, string] => [`/centers/${c.slug}`, c.feature]),
  // Every other route comes from the shell manifests (WS-PKG PKG-3b): a nav
  // entry's `feature`, or a `gates` entry for a route that is not a pane.
  // Notes that stood here, now kept in this comment:
  //  - `/calendar` is gated on `tasks`, NOT a slug of its own (D54): minting
  //    `feature:calendar` would ship the app dark to every `tasks` holder.
  //  - `/crm`, `/projects` and `/knowledge` use their own slugs, not
  //    `center.*`. A Center is a projection and its modules carry their own
  //    grants. The API grant model is the real boundary.
  //  - ⚠️ A route with no entry is UNGUARDED (`featureForPath` returns null).
  //    `navAccessAgreement.test.ts` fences the gap against `nav.ts`.
  ...GENERATED_HREF_FEATURES,
];

/**
 * The feature slug guarding a route, or null when the route is unguarded.
 *
 * An always-allowed route answers `null` even when a shorter prefix would
 * match it: `/people/me` sits under `/people`, and the whole point of D-PC-15
 * is that the directory's grant does not reach a person's own row.
 */
export function featureForPath(pathname: string): string | null {
  if (isAlwaysAllowed(pathname)) return null;
  let best: string | null = null;
  let bestLength = 0;
  for (const [prefix, slug] of HREF_FEATURES) {
    if (
      (pathname === prefix || pathname.startsWith(prefix + "/")) &&
      prefix.length > bestLength
    ) {
      best = slug;
      bestLength = prefix.length;
    }
  }
  return best;
}

/**
 * Routes every signed-in member may reach regardless of feature grants —
 * the sign-in page, the access-denied page itself (a redirect loop is worse
 * than an over-permissive 200 on a page that renders "no access"), and the
 * personal settings a member needs to manage their own account.
 *
 * The list comes from the shell manifests (`always_allowed`, PKG-3b) and the
 * match is EXACT, never a prefix: `/people/access` and `/people/me` sit under
 * `/people`, whose `people` slug would otherwise reach them (D-PC-15), and
 * `/integrations` is open to every member while a sub-route stays gated
 * (D-EA-9). `/access` only redirects to `/people/access`.
 */
const ALWAYS_ALLOWED: readonly string[] = [...GENERATED_ALWAYS_ALLOWED];

export function isAlwaysAllowed(pathname: string): boolean {
  return ALWAYS_ALLOWED.includes(pathname);
}

// ── Lookups ───────────────────────────────────────────────────────────────

export function canUseFeature(access: Access, slug: string): boolean {
  return access.features.includes(slug);
}

export function canRunAgent(access: Access, name: string): boolean {
  return access.agents.includes(name);
}

/**
 * Whether the member holds a concrete capability, e.g. "workflows:publish".
 * A lookup against the server's resolved answer — hiding the control is a
 * courtesy, require_permission() on the route is the actual boundary.
 */
export function hasCapability(access: Access, name: string): boolean {
  return access.capabilities.includes(name);
}

/** The states with a screen of their own (`MembershipStateScreen`, SGN-2). */
export type ClosedState = "invited" | "suspended" | "removed";

/**
 * The state of a person whose company is closed to them, or null. A word this
 * build does not know is null, so the older screens stay.
 */
export function closedState(access: Access): ClosedState | null {
  const state = access.membership_state;
  return access.authenticated && (state === "invited" || state === "suspended" || state === "removed") ? state : null;
}

/**
 * A signed-in person who belongs to NO organization (D51 / WS-35).
 *
 * ⚠️ **AccessGate must check this BEFORE `canSeePath`.** The home page and the
 * floor routes (`/`, `/people/me`, `/people/access`, `/settings/appearance`) are
 * visible to every authenticated member, so an org-less sign-in that is only
 * gated on `canSeePath` falls straight through onto a working-looking
 * dashboard — the live defect the owner hit on 2026-08-24 ("nothing to
 * intimate me that I am not part of any organization"). Org-less takes over
 * every in-shell route; `/signin` and `/signup` stay reachable because the
 * chromeless branch returns before AccessGate mounts. The ordering itself
 * lives in a component and is fenced only by `access.test.ts`'s named
 * leak-path case (advisory, R7).
 *
 * ⚠️ **The gateway's own word wins** (`no_membership`, task 6025). The screen
 * of this state replaces the whole app, so a failed read of the organization
 * must never show it. The slug rule is for a gateway that sends no such word.
 *
 * A person in a `closedState` has no open company either (SGN-2). With
 * `IDENTITY_CUTOVER` off the gateway still names the company of that person,
 * so `no_membership` is false, and the state decides.
 */
export function isOrgless(access: Access): boolean {
  if (!access.authenticated) return false;
  if (closedState(access)) return true;
  return access.no_membership ?? !access.organization?.slug;
}

/**
 * May the shell POLL a tenant-scoped endpoint yet?
 *
 * ⚠️ **Hiding a component does not stop its effects, and that cost us nine
 * hours of production 500s.** `Sidebar` returns `null` for an org-less person —
 * correctly, and deliberately *after* every hook, because the Rules of Hooks
 * leave no other place to put it. Its two `setInterval(…, 60_000)` polls
 * (`/api/agent/list`, `/api/apps/pins`) therefore kept firing behind the
 * join-vs-create chooser, at a tenant-scoped API, for a person with no tenant.
 *
 * Measured on the box 2026-09-18 — :23 seconds past every minute, 60 an hour
 * for nine hours overnight, each one a 500 with a full traceback in the
 * production log. It was read at the time as scattered user traffic, and it was
 * one hidden sidebar in one open tab.
 *
 * ⚠️ **It gates on ORG-LESS, not on `authenticated`.** An unauthenticated
 * viewer never mounts this shell — `/signin` takes AppShell's chromeless
 * branch — and widening the test to cover them would also stop polling during
 * a non-authoritative resolve (LS-5), which is a working session.
 *
 * ⚠️ **While `loading`, the answer is YES.** The predicate is *"not KNOWN to be
 * org-less"*, not *"known to be in an org"*. Before the first resolve lands
 * nobody knows, and stopping there would cost every ordinary member their
 * first minute of badge updates to a state that is about to say "yes". One
 * request against an empty resolve is a request; a 60-second interval against
 * a settled one is the defect.
 *
 * This is also exactly the condition on which `Sidebar` renders at all, so the
 * two cannot drift into "hidden but still polling" again — which is the shape
 * the bug had.
 */
export function shouldPollWorkspace(access: Access, loading: boolean): boolean {
  return loading || !isOrgless(access);
}

export function canSeePath(access: Access, pathname: string): boolean {
  if (isAlwaysAllowed(pathname)) return true;
  // Admin surfaces are gated on the resolved admin flag, not a feature slug —
  // they have no nav pane of their own.
  if (
    // `/settings/organization` is the admin destination under D49 — members &
    // roles, seat assignments and branding as tabs. `/settings/members` keeps
    // its entry because the member-detail route lives under it and old links
    // point at it.
    pathname.startsWith("/settings/organization") ||
    pathname.startsWith("/settings/members") ||
    pathname.startsWith("/settings/roles") ||
    pathname.startsWith("/settings/groups")
  ) {
    return access.is_admin;
  }
  const slug = featureForPath(pathname);
  if (!slug) return true;
  return canUseFeature(access, slug);
}

/**
 * The outcome of one resolve attempt — **authoritative or not**.
 *
 * Spec: `project-docs/specs/launch_surface.md` §8.2 / LS-5.
 *
 * This used to be a bare `Promise<Access>` that mapped *every* failure to
 * `NO_ACCESS`: a 502 from a restarting gateway, a dropped connection, a
 * timeout, an aborted fetch. `AccessProvider` re-resolves every 120 seconds, so
 * one blip on a long-lived tab emptied the sidebar and the member concluded
 * they had been signed out. They had not been — nobody had said anything about
 * their access at all.
 *
 * The distinction is the fix, and it belongs here rather than at the call site,
 * because the call site cannot see the status code:
 *
 * - `ok`           — the server answered. This is the truth, including when the
 *                    truth is "you hold nothing".
 * - `unauthorized` — the server said **no** (401/403). Also authoritative:
 *                    clear the access.
 * - `unavailable`  — nobody said anything. Network error, 5xx, malformed body.
 *                    **Keep whatever was last known** and try again later.
 *
 * `aborted` is separate from all three: it is *our own* teardown (a React
 * effect cleanup, a navigation), so it must not be reported as a failure or a
 * StrictMode double-mount would look like an outage.
 */
export type AccessResult =
  | { kind: "ok"; access: Access }
  | { kind: "unauthorized" }
  | { kind: "unavailable"; reason: string }
  | { kind: "aborted" };

/** Normalize a payload: a gateway predating a list field means "nothing", not undefined. */
function normalize(raw: Partial<Access>): Access {
  return {
    ...NO_ACCESS,
    ...raw,
    features: raw.features ?? [],
    features_denied: raw.features_denied ?? [],
    agents: raw.agents ?? [],
    permissions: raw.permissions ?? [],
    capabilities: raw.capabilities ?? [],
    denied: raw.denied ?? [],
  };
}

/**
 * Resolve the caller's access, reporting WHETHER the answer is authoritative.
 *
 * Never throws. See {@link AccessResult} for why the three outcomes are not
 * collapsed into one.
 */
export async function resolveAccess(signal?: AbortSignal): Promise<AccessResult> {
  let res: Response;
  try {
    res = await fetch("/api/auth/me", { signal, cache: "no-store" });
  } catch (err) {
    if (signal?.aborted || (err as { name?: string })?.name === "AbortError") {
      return { kind: "aborted" };
    }
    return { kind: "unavailable", reason: "network" };
  }
  if (res.status === 401 || res.status === 403) return { kind: "unauthorized" };
  // Everything else that is not ok is the SERVER being unable to answer, not an
  // answer of "no". A 500 from the gateway is not a revoked permission.
  if (!res.ok) return { kind: "unavailable", reason: `http_${res.status}` };
  try {
    return { kind: "ok", access: normalize((await res.json()) as Partial<Access>) };
  } catch {
    // A 200 we cannot parse tells us nothing either — same treatment as a 502.
    return { kind: "unavailable", reason: "malformed" };
  }
}

/**
 * The "Check again" of the no-company screen (task 6025). It throws when
 * nobody could answer, so the screen never reads an outage as "still no
 * access". `resolveAccess` and `refresh` both swallow that.
 */
export async function checkAccessAgain(refresh: () => Promise<void>): Promise<void> {
  const result = await resolveAccess();
  if (result.kind !== "ok") throw new Error(result.kind);
  await refresh();
}

/**
 * Fetch the caller's access. Never throws — failures resolve to NO_ACCESS.
 *
 * ⚠️ **Prefer {@link resolveAccess}** anywhere the answer will be held across
 * time. This wrapper throws away the distinction between "the server said no"
 * and "the server said nothing", which is exactly the information a re-resolve
 * needs (§8.2). Kept for one-shot callers that genuinely have no prior value to
 * preserve, where failing closed is the right default.
 */
export async function fetchAccess(signal?: AbortSignal): Promise<Access> {
  const result = await resolveAccess(signal);
  return result.kind === "ok" ? result.access : NO_ACCESS;
}
