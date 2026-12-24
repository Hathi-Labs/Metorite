import { productName } from "@/lib/brand";

/**
 * The consent page of an outside agent, as pure decisions (WS-55 EA-4a).
 *
 * Spec: `project-docs/specs/external_agent_access.md` §10.5. The page
 * (`ConsentScreen.tsx`) only draws what this module decides, so
 * `consent.test.ts` can run every rule in the node-env vitest.
 *
 * ⚠️ The approval must send the SAME request that `check` saw. The consent
 * ticket binds `client_id`, `redirect_uri`, `code_challenge`, `state`,
 * `resource` and `scope`, and the gateway refuses an approval that differs.
 * So `approveBody` spreads the one parsed request, and adds only the
 * member's choices and the ticket.
 */

/** The OAuth parameters of an authorize request that the page passes on. */
export const AUTHORIZE_KEYS = [
  "client_id",
  "redirect_uri",
  "response_type",
  "code_challenge",
  "code_challenge_method",
  "resource",
  "scope",
  "state",
] as const;

export type AuthorizeKey = (typeof AUTHORIZE_KEYS)[number];
export type AuthorizeRequest = Partial<Record<AuthorizeKey, string>>;

export type SearchParams = Record<string, string | string[] | undefined>;

export type ParsedRequest =
  | { ok: true; request: AuthorizeRequest }
  | { ok: false; message: string };

/** The longest value the page reads. The gateway caps each one lower. */
const MAX_VALUE = 4096;

/**
 * The authorize request in the URL, or why the page cannot use it.
 *
 * A key sent twice is refused (RFC 6749 §3.1), because the page cannot know
 * which value the agent meant. A key outside `AUTHORIZE_KEYS` is dropped.
 */
export function parseAuthorizeRequest(params: SearchParams): ParsedRequest {
  const request: AuthorizeRequest = {};
  for (const name of AUTHORIZE_KEYS) {
    const value = params[name];
    if (value === undefined) continue;
    if (Array.isArray(value)) {
      return { ok: false, message: `The agent sent "${name}" more than once.` };
    }
    if (value.length > MAX_VALUE) {
      return { ok: false, message: `The agent sent a "${name}" that is too long.` };
    }
    request[name] = value;
  }
  if (!request.client_id || !request.redirect_uri) {
    return {
      ok: false,
      message: "This link from the agent is not complete. Start again from the agent.",
    };
  }
  return { ok: true, request };
}

/** What the gateway's `check` answers (`AuthorizeView`). */
export interface CheckView {
  /**
   * `host` is the VERIFIED host the document came from, and the headline
   * names it. `name` is the document's own `client_name`, a CLAIM, or null
   * (fix round 1, P2).
   */
  client: { client_id: string; host: string; name: string | null; origin: string };
  redirect_uri: string;
  redirect_display: string;
  redirect_app: boolean;
  consent_ticket: string;
  scopes: string[];
  resource: string;
  state: string | null;
  issuer: string;
  deny_redirect_to: string;
}

export function isCheckView(value: unknown): value is CheckView {
  const v = value as Partial<CheckView> | null;
  return (
    !!v &&
    typeof v.consent_ticket === "string" &&
    typeof v.deny_redirect_to === "string" &&
    typeof v.redirect_display === "string" &&
    typeof v.redirect_app === "boolean" &&
    Array.isArray(v.scopes) &&
    !!v.client &&
    typeof v.client.host === "string" &&
    v.client.host.length > 0 &&
    (v.client.name === null || typeof v.client.name === "string") &&
    typeof v.client.origin === "string"
  );
}

/**
 * What `check` answers for a first-party client that the member already
 * approved for these scopes (D-EA-11, spec §10.7). The gateway minted a code
 * on the member's live connection, so the page shows no screen and goes on.
 *
 * ⚠️ Only the gateway decides this. The page never trusts a client by its
 * name or host. An answer that is not this exact shape is not a pass: the
 * page then reads it as a `CheckView`, or as a refusal. The redirect must be
 * `https`, because the gateway sends a code without a click only there.
 */
export interface ContinueView {
  first_party: true;
  redirect_to: string;
}

export function isContinueView(value: unknown): value is ContinueView {
  if (!value || typeof value !== "object") return false;
  const v = value as Partial<ContinueView>;
  return (
    v.first_party === true &&
    typeof v.redirect_to === "string" &&
    v.redirect_to.startsWith("https://") &&
    !("consent_ticket" in (v as object))
  );
}

export const OFFLINE_ACCESS = "offline_access";
export const READ_SCOPE = "projects:read";

/** The words of each scope. A scope the page does not know shows its name. */
export const SCOPE_COPY: Record<string, { label: string; detail: string }> = {
  "projects:read": {
    label: "Read your projects and tasks",
    detail: `Needed for everything below. Only what you can see in ${productName()}.`,
  },
  "projects:write": {
    label: "Change your projects and tasks",
    detail: "As you, where you may change them.",
  },
  // STU-ONE-5 (ai_studio.md §6.5 rule 11): the three Studio folder tools.
  // No other scope gives it, and it never publishes an app: `studio:release` does.
  "studio:write": {
    label: "Build your Studio apps",
    detail: "Read and save the drafts of your Studio apps. This switch never publishes one.",
  },
  // STU-MCP S1 and S3a (ai_studio.md §6.9): `studio_publish` and `studio_export_data`.
  // An older grant never gives it. The words name the data also while
  // STUDIO_DATA_HANDOVER_ORGS is off, so no grant from before that flip hides it.
  "studio:release": {
    label: "Publish your Studio apps",
    detail: "Make a draft the live version when you ask for it. People you share the app with get it at once. The agent can also read the records and files of your apps.",
  },
  "context:read": {
    label: "Read company context",
    // EA-5 (D-EA-6): the tool get_company_context returns these two and no more.
    detail: "The organization name and its slug.",
  },
  [OFFLINE_ACCESS]: {
    label: "Stay connected",
    detail: "The agent keeps access until you or an admin revoke it.",
  },
};

export interface ScopeRow {
  scope: string;
  label: string;
  detail: string;
  /** `offline_access` has no box. The member can narrow the others only. */
  fixed: boolean;
}

export function scopeRows(scopes: readonly string[]): ScopeRow[] {
  return scopes.map((scope) => {
    const copy = SCOPE_COPY[scope] ?? { label: scope, detail: "" };
    return { scope, ...copy, fixed: scope === OFFLINE_ACCESS };
  });
}

/**
 * The scopes that start OFF on a new screen, even when the agent asked for
 * them. STU-ONE-5 and STU-MCP S1: the member turns each Studio switch on by hand.
 */
export const OPT_IN_SCOPES: readonly string[] = ["studio:write", "studio:release"];

/** The scopes a new screen starts with: every requested scope but the opt-in ones. */
export function initialChoice(view: CheckView): Set<string> {
  return new Set(view.scopes.filter((s) => s !== OFFLINE_ACCESS && !OPT_IN_SCOPES.includes(s)));
}

/**
 * The scopes the approval sends: the chosen ones that the agent asked for,
 * and `offline_access` when the agent asked for it. Never a scope the agent
 * did not ask for, so a narrowing can never widen.
 */
export function grantedScopes(view: CheckView, chosen: ReadonlySet<string>): string[] {
  return view.scopes.filter((s) => s === OFFLINE_ACCESS || chosen.has(s));
}

/** Approve needs one resource scope at least. `offline_access` alone grants nothing. */
export function canApprove(view: CheckView, chosen: ReadonlySet<string>): boolean {
  return grantedScopes(view, chosen).some((s) => s !== OFFLINE_ACCESS);
}

/**
 * STU-MCP S1: a publish names a draft that the agent read, so "Publish your
 * Studio apps" needs "Build your Studio apps". A turn-off of the second one
 * turns the first one off.
 */
export const SCOPE_NEEDS: Readonly<Record<string, string>> = { "studio:release": "studio:write" };

/**
 * Turn one scope on or off.
 *
 * "Read your projects and tasks" is needed for everything below it, so turning
 * it off clears the others, and turning another one on also turns it on (when
 * the agent asked for it). `offline_access` has no box and never changes.
 */
export function toggleScope(view: CheckView, chosen: ReadonlySet<string>, scope: string): Set<string> {
  const next = new Set(chosen);
  if (scope === OFFLINE_ACCESS) return next;
  if (next.has(scope)) {
    next.delete(scope);
    if (scope === READ_SCOPE) next.clear();
    for (const [s, need] of Object.entries(SCOPE_NEEDS)) if (need === scope) next.delete(s);
    return next;
  }
  next.add(scope);
  if (view.scopes.includes(SCOPE_NEEDS[scope])) next.add(SCOPE_NEEDS[scope]);
  if (view.scopes.includes(READ_SCOPE)) next.add(READ_SCOPE);
  return next;
}

/**
 * A read scope (SW-34b): `projects:read`, `context:read` or `<app>:read`.
 * The same rule as `agent_oauth.READ_SCOPES` on the server.
 */
export function isReadScope(scope: string): boolean {
  return scope.endsWith(":read");
}

/**
 * True when the "Read only" choice can change something: the agent asked for
 * a read scope and for a scope that is not a read scope.
 */
export function offersReadOnly(view: CheckView): boolean {
  const asked = view.scopes.filter((s) => s !== OFFLINE_ACCESS);
  return asked.some(isReadScope) && asked.some((s) => !isReadScope(s));
}

/**
 * The "Read only" choice (SW-34b): each read scope that the agent asked for,
 * and no other. `grantedScopes` adds `offline_access` when it was asked for.
 */
export function readOnlyChoice(view: CheckView): Set<string> {
  return new Set(view.scopes.filter((s) => s !== OFFLINE_ACCESS && isReadScope(s)));
}

/** True when the choice holds one scope or more, and each is a read scope. */
export function isReadOnly(chosen: ReadonlySet<string>): boolean {
  return chosen.size > 0 && [...chosen].every(isReadScope);
}

export interface Choice {
  scopes: ReadonlySet<string>;
  pins: readonly string[];
  /** The left-out list of D-EA-12. The gateway reads it next to the pins. */
  leftOut: readonly string[];
  includePersonal: boolean;
}

/** The body of `approve`: the SAME request, the ticket, and the choices. */
export function approveBody(request: AuthorizeRequest, view: CheckView, choice: Choice) {
  return {
    ...request,
    consent_ticket: view.consent_ticket,
    scopes: grantedScopes(view, choice.scopes),
    pinned_projects: [...choice.pins],
    left_out_projects: [...choice.leftOut],
    include_personal: choice.includePersonal,
  };
}

/** The name of the organization that approve binds (EA3-25), or null. */
export function organizationName(org: { display_name?: string; slug?: string } | undefined): string | null {
  const name = (org?.display_name || org?.slug || "").trim();
  return name || null;
}

/** The gateway's error when the organization is not on the allowlist (EA-10p). */
export const ORG_NOT_ENABLED = "org_not_enabled";
export const ORG_NOT_ENABLED_MESSAGE = "Your organization has not turned on agent connections yet.";

export interface Refusal {
  message: string;
  /** Where "Return to the agent" goes: the agent's own error redirect. */
  redirectTo: string | null;
}

/** What the page says when `check` or `approve` does not answer 200. */
export function refusalFor(status: number, body: unknown): Refusal {
  const detail = (body as { detail?: unknown } | null)?.detail;
  const d = detail && typeof detail === "object" ? (detail as Record<string, unknown>) : null;
  const redirectTo = d && typeof d.redirect_to === "string" ? d.redirect_to : null;
  const description = d && typeof d.error_description === "string" ? d.error_description : null;
  if (status === 400 && d?.error === "invalid_request" && !redirectTo &&
      description?.startsWith("The consent ticket")) {
    return {
      message: "This approval has expired or was already used. Start again from the agent.",
      redirectTo: null,
    };
  }
  if (status === 400) {
    return {
      message: `${productName()} refused the agent's request. ${description ?? ""}`.trim(),
      redirectTo,
    };
  }
  if (status === 401) return { message: "Sign in again to continue.", redirectTo: null };
  if (status === 403 && d?.error === ORG_NOT_ENABLED) {
    // EA-10p (spec §10.6): the organization is not on AGENT_ACCESS_ORGS.
    return { message: ORG_NOT_ENABLED_MESSAGE, redirectTo: null };
  }
  if (status === 403) {
    return { message: "Only an active member of an organization can approve an agent.", redirectTo: null };
  }
  if (status === 404) {
    return { message: `Outside agents cannot connect to ${productName()} yet.`, redirectTo: null };
  }
  if (status === 422) {
    return { message: "The agent's request is not valid. Start again from the agent.", redirectTo: null };
  }
  if (status === 503) {
    return { message: `${productName()} is busy. Try again in a moment.`, redirectTo: null };
  }
  return { message: `${productName()} could not answer. Try again in a moment.`, redirectTo: null };
}

/**
 * True when a fresh `check` shows the member the same screen (fix round 1).
 *
 * After a 503 on approve, the page asks `check` again for a fresh ticket,
 * because Redis may have spent the old one before its reply timed out. The
 * page uses the fresh ticket only when every fact on the screen is the same.
 * Anything else ends the flow, so the member never approves a screen that
 * they did not see.
 */
export function sameScreen(shown: CheckView, fresh: CheckView): boolean {
  return (
    shown.client.client_id === fresh.client.client_id &&
    shown.client.host === fresh.client.host &&
    shown.client.origin === fresh.client.origin &&
    shown.client.name === fresh.client.name &&
    shown.redirect_uri === fresh.redirect_uri &&
    shown.redirect_display === fresh.redirect_display &&
    shown.redirect_app === fresh.redirect_app &&
    shown.deny_redirect_to === fresh.deny_redirect_to &&
    shown.scopes.length === fresh.scopes.length &&
    shown.scopes.every((s, i) => s === fresh.scopes[i])
  );
}

// ── The approve gate (fix round 1, P1: double-clickjacking) ──────────────────
//
// The attack: a page of the attacker says "double-click to continue". On the
// first mousedown it moves its opener to `/connect/authorize`, so the second
// click lands on Approve in a top-level window. The frame headers cannot see
// this, because nothing is framed.
//
// The rule: Approve stays off until the page is VISIBLE and has FOCUS, and
// then for 500 ms more. A blur, or a change to hidden, starts the wait again.
// The page also checks the gate when the click arrives, not only when it
// draws. Fence: `consent.test.ts` and `e2e/connect-authorize.spec.ts`.

/** How long the page must be visible and focused before Approve works. */
export const APPROVE_GATE_MS = 500;

export interface Attention {
  visible: boolean;
  focused: boolean;
}

/**
 * When the current spell of attention began, or null when there is none.
 *
 * `prev` is the start of the spell before this event. A spell goes on while
 * the page stays visible and focused, and a blur or a hide ends it.
 */
export function gateStart(prev: number | null, attention: Attention, now: number): number | null {
  if (!attention.visible || !attention.focused) return null;
  return prev ?? now;
}

/** True when Approve may act: one spell of attention, 500 ms old or more. */
export function gateOpen(start: number | null, now: number): boolean {
  return start !== null && now - start >= APPROVE_GATE_MS;
}

/** How long until the gate opens, 0 when it is open, or null with no spell. */
export function gateWaitMs(start: number | null, now: number): number | null {
  if (start === null) return null;
  return Math.max(0, start + APPROVE_GATE_MS - now);
}
