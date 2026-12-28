// ── API connections in the console (API-5) ────────────────────────────────
//
// Spec: project-docs/specs/api_connections.md §2.9 and §2.11, and
// integrations_console.md §3.7 (IN-9, IN-10, IN-11).
//
// "Add API" becomes "Connect an API". The first-party templates (T1) come
// first. They are the `api:` rows of the one connector list (IN-11). Zoho
// Books is the only one today. The gateway route `GET
// /integrations/api/zoho_books` is the switch: it answers 404 for an org that
// `API_CONNECTIONS_ORGS` does not hold. So the browser reads no public flag,
// and a dark org sees the old "Add API" only.
//
// ⚠️ "Connected" shows ONLY when the gateway says so. The gateway writes the
// row only after its test read worked, so this file never guesses a state.
// Nothing here holds a token: the status carries none.

import { chatReads, connector, connectorRows, type Connector } from "@/lib/connectors";

import { BOOKS_PROVIDER, SALESFORCE_PROVIDER, hasConsent, parseAttention, plainLabel, type AttentionKeys } from "./connectionActs";
import type { Connection } from "./connections";
import { productName } from "@/lib/brand";


export { ASK_ADMIN_LINE, BOOKS_PROVIDER, RECONNECT_LABEL, SALESFORCE_PROVIDER, hasConsent } from "./connectionActs";

/** The T1 API templates: the `api:` rows of the connector list, in file order. */
export function t1Apis(): readonly Connector[] {
  return connectorRows().filter((r) => r.id.startsWith("api:"));
}

// ── The status that the gateway sends ─────────────────────────────────────

/** The result card of IN-9, as `acb_common.connector_result_card` makes it. */
export interface ResultCard {
  provider: string;
  label: string;
  works_now: { unlocks: string; owning_app: string; apps: string[]; mira: string };
  templates: string[];
  build_offer: boolean;
  /** API-5: false while no chat tool reads the connection (`chat_reads`). Absent reads as false. */
  chat_reads: boolean;
}

export interface BooksChoice {
  id: string;
  name: string;
}

/** `StatusOut` of `routes/integrations_api_connect.py`. No token, no blob. */
export interface BooksStatus extends Required<AttentionKeys> {
  connected: boolean;
  status: string | null;
  organization_id: string | null;
  connected_by: string | null;
  choices: BooksChoice[];
  /**
   * FLOW-4: with a pending pick, the id of the organization that the
   * connection holds. The gateway keeps no name of it. Null while
   * `API_RECONNECT_ORGS` does not hold the org.
   */
  previous_organization_id: string | null;
  card: ResultCard | null;
}

const BOOKS_ID = /^[0-9]{1,20}$/;

function text(v: unknown): string | null {
  return typeof v === "string" && v ? v : null;
}

function texts(v: unknown): string[] {
  return Array.isArray(v) ? v.filter((x): x is string => typeof x === "string" && x !== "") : [];
}

function parseCard(v: unknown): ResultCard | null {
  if (!v || typeof v !== "object") return null;
  const c = v as Record<string, unknown>;
  const w = (c.works_now && typeof c.works_now === "object" ? c.works_now : {}) as Record<string, unknown>;
  const label = text(c.label);
  if (!label) return null;
  return {
    provider: text(c.provider) ?? "",
    label,
    works_now: {
      unlocks: text(w.unlocks) ?? "",
      owning_app: text(w.owning_app) ?? "",
      apps: texts(w.apps),
      mira: text(w.mira) ?? "",
    },
    templates: texts(c.templates),
    build_offer: c.build_offer === true,
    chat_reads: c.chat_reads === true,
  };
}

/** A safe copy of the gateway's answer. A field of the wrong type reads as absent. */
export function parseBooksStatus(body: unknown): BooksStatus {
  const b = (body && typeof body === "object" ? body : {}) as Record<string, unknown>;
  const choices = Array.isArray(b.choices)
    ? b.choices.flatMap((c) => {
        const o = (c && typeof c === "object" ? c : {}) as Record<string, unknown>;
        const id = text(o.id);
        return id && BOOKS_ID.test(id) ? [{ id, name: text(o.name) ?? id }] : [];
      })
    : [];
  const previous = text(b.previous_organization_id);
  return {
    connected: b.connected === true,
    status: text(b.status),
    organization_id: text(b.organization_id),
    connected_by: text(b.connected_by),
    choices,
    previous_organization_id: previous && BOOKS_ID.test(previous) ? previous : null,
    card: b.connected === true ? parseCard(b.card) : null,
    ...parseAttention(b),
  };
}

// ── The row of one T1 API ─────────────────────────────────────────────────

/**
 * The line of a T1 API that no chat tool reads yet, or "" (API-5). The
 * dialog draws it under the row. It reads the ONE switch, `chat_reads`.
 */
export function chatLaterLine(c: Pick<Connector, "label" | "chat_reads">): string {
  return chatReads(c) ? "" : `The chat cannot read ${c.label} yet. That comes in a later release.`;
}

/** The tile of the API keys view: "Connect an API" when a T1 API is open. */
export function addApiLabel(connectApis: boolean): string {
  return connectApis ? "Connect an API" : "Add API";
}

/** The line of the old custom path, under the T1 list. */
export const CUSTOM_API_LINE = "Another API? Add it with its keys. The chat cannot use a custom API yet.";

// ── The words of each failure ─────────────────────────────────────────────

/**
 * The text of `code` in `table`, from an OWN key only, else null. A code from
 * a URL such as `__proto__` must never read the prototype (review of #1023).
 */
function ownText(table: Record<string, string>, code: string | null | undefined): string | null {
  if (typeof code !== "string" || !Object.prototype.hasOwnProperty.call(table, code)) return null;
  return table[code];
}

const START_TEXT: Record<string, string> = {
  zoho_not_configured: `${productName()} has no Zoho sign-in on this server. Ask your ${productName()} contact to set it up.`,
  signing_unavailable: `${productName()} cannot start a sign-in now. Try again in a few minutes.`,
  pending_unavailable: `${productName()} cannot start a sign-in now. Try again in a few minutes.`,
  not_available: "Zoho Books is not on for your organization.",
};

/** A refused start: what is wrong, and what to do. */
export function startErrorText(code: string | null | undefined): string {
  return ownText(START_TEXT, code) ?? `${productName()} cannot start the Zoho sign-in. Try again.`;
}

const RETURN_TEXT: Record<string, string> = {
  access_denied: "You cancelled the sign-in at Zoho. Nothing was saved. Connect again when you are ready.",
  invalid_state: "The sign-in expired or came from another session. Nothing was saved. Connect again.",
  untrusted_host: `Zoho sent the sign-in from a server that ${productName()} does not trust. Nothing was saved.`,
  zoho_not_configured: `${productName()} has no Zoho sign-in on this server. Ask your ${productName()} contact to set it up.`,
  pending_unavailable: `${productName()} cannot keep the sign-in now. Nothing was saved. Try again in a few minutes.`,
  no_books_organization: "Your Zoho account has no Zoho Books organization. Sign in with an account that uses Zoho Books.",
  context_unreadable: `${productName()} cannot read your Zoho Books organizations. Nothing was saved. Try again.`,
  test_read_failed: `${productName()} cannot read invoices with this sign-in, so nothing was saved. Check your Zoho Books role and connect again.`,
  no_code: "Zoho sent no sign-in code. Nothing was saved. Connect again.",
};

/** The toast after a failed return from Zoho. An unknown code still says what to do. */
export function connectErrorText(code: string | null | undefined): string {
  return ownText(RETURN_TEXT, code) ?? "The Zoho sign-in did not finish. Nothing was saved. Connect again.";
}

const PICK_TEXT: Record<string, string> = {
  invalid_pick: "This choice expired or belongs to another session. Connect Zoho Books again.",
  unknown_organization: "That organization is not in your Zoho account. Connect Zoho Books again.",
  // P1-A of the API-5 review: the gateway took the pending entry and revoked
  // its token before it answered, so no second pick can work.
  test_read_failed:
    `${productName()} cannot read invoices with this sign-in, so nothing was saved. ` +
    "Connect Zoho Books again with an account that can read invoices.",
  untrusted_host: `Zoho sent the sign-in from a server that ${productName()} does not trust. Nothing was saved.`,
  pending_unavailable: `${productName()} cannot finish the connection now. Try again in a few minutes.`,
};

/** The line under the pick sheet after a refused pick. */
export function pickErrorText(code: string | null | undefined): string {
  return ownText(PICK_TEXT, code) ?? `${productName()} cannot save this choice. Try again.`;
}

/** The words of the pick sheet, and the choice that it marks. */
export interface PickCopy {
  /** The line above the list. */
  line: string;
  /** Why the sheet asks on a reconnect, or null. */
  note: string | null;
  /** The id of the choice that the connection holds, or null. */
  marked: string | null;
  /** The words of the mark. A working connection uses it now. */
  markLabel: string;
}

/**
 * FLOW-4: what the sheet says about the organization that the connection used
 * before. The gateway connects that one with no sheet when the row needs
 * attention. So an open sheet that still lists it means one of two things:
 * the row works and the admin may change the organization, or the test read of
 * that organization failed. A short fault at Zoho fails that read too, so the
 * sheet offers the same one again first. A row that asks for more access still
 * runs, so it counts as in use.
 */
export function pickCopy(
  status: Pick<BooksStatus, "choices" | "previous_organization_id" | "attention">,
): PickCopy {
  const n = status.choices.length;
  const line =
    n === 1
      ? "Your Zoho account has 1 Zoho Books organization. The chat reads it after you pick it."
      : `Your Zoho account has ${n} Zoho Books organizations. Pick the one that the chat reads.`;
  const previous = status.previous_organization_id;
  const inUse = status.attention === "none" || status.attention === "more_access";
  const markLabel = inUse ? "In use now" : "Used before";
  if (previous === null) return { line, note: null, marked: null, markLabel };
  if (!status.choices.some((c) => c.id === previous)) {
    return {
      line,
      note:
        `This connection ${inUse ? "uses" : "used"} the organization with ID ${previous}, and this Zoho account does not have it. ` +
        (inUse
          ? "To keep that one, close this. Nothing changes."
          : "To keep that one, close this and sign in with the Zoho account that has it."),
      marked: null,
      markLabel,
    };
  }
  return {
    line,
    note:
      status.attention === "none" || status.attention === null
        ? null
        : `${productName()} could not read invoices in the organization marked "${markLabel}". ` +
          "Try it again, or close this and sign in with an account that can read them. " +
          "If you pick another one, the chat reads that one.",
    marked: previous,
    markLabel,
  };
}

/** True when a refused pick ends the pick: the sheet then offers a new connect. */
export function pickIsOver(code: string | null | undefined): boolean {
  // Each refusal of the gateway's pick comes AFTER it took the pending entry
  // (GETDEL), except a fault before the read. A failed test read also revokes
  // the token. So only a new connect can go on.
  return (
    code === "invalid_pick" ||
    code === "unknown_organization" ||
    code === "untrusted_host" ||
    code === "test_read_failed"
  );
}

// ── The return from Zoho ──────────────────────────────────────────────────

export type ApiReturn =
  | { kind: "connected"; provider: typeof BOOKS_PROVIDER | typeof SALESFORCE_PROVIDER }
  | { kind: "error"; code: string }
  | { kind: "pick"; pick: string }
  | null;

/** The keys of the return. The page removes them once it reads them. */
export const API_RETURN_KEYS = ["api_connected", "api_connect_error", "api_pick"] as const;

const PICK_HANDLE = /^[A-Za-z0-9_-]{16,64}$/;
const CODE = /^[a-z0-9_]{1,40}$/;

/**
 * What the address says after Zoho: the three shapes that the BFF callback
 * lets through. Anybody can write such a link, so the caller acts on it
 * only after the gateway status answers (the route is dark otherwise).
 */
export function apiReturn(params: { get(name: string): string | null }): ApiReturn {
  const connected = params.get("api_connected");
  if (connected === "zoho_books") return { kind: "connected", provider: BOOKS_PROVIDER };
  if (connected === "salesforce") return { kind: "connected", provider: SALESFORCE_PROVIDER };
  const pick = params.get("api_pick");
  if (pick !== null && PICK_HANDLE.test(pick)) return { kind: "pick", pick };
  const code = params.get("api_connect_error");
  if (code !== null) return { kind: "error", code: CODE.test(code) ? code : "failed" };
  return null;
}

/** The address with no key of the return. */
export function withoutApiReturn(pathname: string, search: URLSearchParams): string {
  const rest = new URLSearchParams(search);
  for (const k of API_RETURN_KEYS) rest.delete(k);
  const qs = rest.toString();
  return qs ? `${pathname}?${qs}` : pathname;
}

// ── The result card (IN-9) ────────────────────────────────────────────────

export interface CardView {
  title: string;
  lines: string[];
  /** The one next step, a link. Never a modal, and never a build that starts by itself. */
  next: { label: string; href: string } | null;
}

/** Where the next step of a card goes: AI Studio. */
export const STUDIO_HREF = "/studio";

/**
 * The words of the card, in the order of the model: what works now, then a
 * template, then "Build an app". It says the same as `chat_line` in Python.
 */
export function resultCardView(card: ResultCard): CardView {
  const w = card.works_now;
  const lines = [w.unlocks];
  // No "nothing uses it" line: it contradicted the Mira line, and the chat line has none.
  if (w.apps.length > 0) lines.push(`These use it now: ${w.apps.join(", ")}.`);
  lines.push(w.mira);
  let next: CardView["next"] = null;
  // API-5: while no chat tool reads the connection, an app cannot read it
  // either, so the card offers no next step.
  if (!card.chat_reads) {
    // No step: the card says when the chat comes.
  } else if (card.templates.length > 0) {
    next = { label: `Start from the template ${card.templates[0]}`, href: STUDIO_HREF };
  } else if (card.build_offer) {
    next = { label: `Build an app on ${card.label}`, href: STUDIO_HREF };
  }
  return { title: `${card.label} is connected.`, lines: lines.filter(Boolean), next };
}

// ── Used by, and the disconnect preview (IN-10) ───────────────────────────

export interface UsedBy {
  names: string[];
  line: string;
  /** IN-10a: the count of the items that the member cannot open. */
  more?: string | null;
}

/** True when a chat tool reads the API of the row (`chat_reads` of the connector list). */
function chatReadsRow(provider: string): boolean {
  const known = connector(provider);
  return known !== undefined && chatReads(known);
}

/**
 * What uses an API connection, while the used-by route does not answer. `null`
 * for a row that is not an API connection: the console shows no list there.
 */
export function usedBy(row: Pick<Connection, "provider" | "attention">): UsedBy | null {
  if (!row.provider.startsWith("api:")) return null;
  // The chat reads only a connection that works, in full or in part.
  const works = row.attention === "none" || row.attention === "more_access";
  if (!works && chatReadsRow(row.provider)) return null;
  return {
    names: [],
    line: chatReadsRow(row.provider)
      ? "The chat can read this connection."
      : "No app, workflow or chat tool uses this connection yet.",
  };
}

/**
 * The confirm words of the disconnect of an API connection. It asks once.
 * IN-10a: `usersText` is what the used-by route says stops. Absent (the route
 * is dark), the words stay as before.
 */
export function apiDisconnectCopy(
  row: Pick<Connection, "provider" | "label">,
  usersText?: string | null,
): {
  title: string;
  body: string;
  confirmLabel: string;
} {
  const stops =
    usersText ||
    (chatReadsRow(row.provider)
      ? `The chat then cannot read ${plainLabel(row)}.`
      : "Nothing uses this connection now, so nothing stops.");
  const at = row.provider.startsWith("api:zoho")
    ? "Zoho"
    : row.provider === SALESFORCE_PROVIDER
      ? "Salesforce"
      : "the provider";
  return {
    title: `Disconnect ${plainLabel(row)}?`,
    body:
      `${productName()} revokes the sign-in at ${at} and deletes it. ${stops} ` +
      "To use it again, connect it again in Integrations.",
    confirmLabel: "Disconnect",
  };
}

// ── The decision of a return (API-5 review, P3) ──────────────────────────

export type ReturnDecision =
  | { kind: "nothing" }
  | { kind: "pick"; choices: BooksChoice[]; copy: PickCopy }
  | { kind: "card"; card: ResultCard }
  | { kind: "toast"; text: string };

/**
 * What the Connections view does with a return, given the gateway status.
 * A `null` status (the route is dark, or no right) does nothing at all. The
 * card shows only when the status says `connected` and carries a card.
 */
export function returnDecision(
  ret: ApiReturn,
  status:
    | (Pick<BooksStatus, "connected" | "choices" | "card" | "attention"> &
        Partial<Pick<BooksStatus, "previous_organization_id">>)
    | null,
): ReturnDecision {
  if (ret === null || status === null) return { kind: "nothing" };
  if (ret.kind === "pick") {
    return status.choices.length > 0
      ? {
          kind: "pick",
          choices: status.choices,
          copy: pickCopy({ ...status, previous_organization_id: status.previous_organization_id ?? null }),
        }
      : { kind: "toast", text: pickErrorText("invalid_pick") };
  }
  if (ret.kind === "connected" && status.connected === true && status.card) {
    return { kind: "card", card: status.card };
  }
  return { kind: "toast", text: connectErrorText(ret.kind === "error" ? ret.code : null) };
}

// ── Salesforce, a host for each customer (API-11) ─────────────────────────
//
// Spec: api_connections.md §2.13. The admin makes an External Client App in
// the Salesforce org, turns on the client credentials flow, and gives the My
// Domain, the consumer key and the consumer secret here. The gateway route
// `GET /integrations/api/salesforce` is the switch: while it answers 404 or
// 403, the dialog does not list Salesforce, so no form shows.

/** `SalesforceStatusOut` of `routes/integrations_api_connect.py`. No token, no secret. */
export interface SalesforceStatus extends Required<AttentionKeys> {
  connected: boolean;
  status: string | null;
  domain: string | null;
  connected_by: string | null;
  card: ResultCard | null;
  /** The form of the dialog has no pick. The return reads this as empty. */
  choices: BooksChoice[];
}

/** A safe copy of the gateway's answer. A field of the wrong type reads as absent. */
export function parseSalesforceStatus(body: unknown): SalesforceStatus {
  const b = (body && typeof body === "object" ? body : {}) as Record<string, unknown>;
  return {
    connected: b.connected === true,
    status: text(b.status),
    domain: text(b.domain),
    connected_by: text(b.connected_by),
    card: b.connected === true ? parseCard(b.card) : null,
    ...parseAttention(b),
    choices: [],
  };
}

/**
 * The T1 APIs that the dialog lists. Salesforce shows only when its status
 * route answered (`salesforce` is not null). Each other row stays.
 */
export function listedApis(apis: readonly Connector[], salesforce: SalesforceStatus | null): Connector[] {
  return apis.filter((c) => c.id !== SALESFORCE_PROVIDER || salesforce !== null);
}

/** The values of the Salesforce form. The secret lives only in this state. */
export interface SalesforceForm {
  domain: string;
  clientId: string;
  clientSecret: string;
}

export const EMPTY_SALESFORCE_FORM: SalesforceForm = { domain: "", clientId: "", clientSecret: "" };

/** The steps in Salesforce, before the admin fills the form. */
export const SALESFORCE_STEPS: readonly string[] = [
  "In Salesforce Setup, open External Client App Manager and make a new app.",
  "Turn on OAuth. Give it any callback URL, and add the scope that manages user data by API (api).",
  "Turn on the Client Credentials Flow, and pick a Run As user. The connection reads what that user can read.",
  "Copy the consumer key and the consumer secret of the app.",
  "Copy your My Domain from Setup, My Domain. It ends in .my.salesforce.com.",
];

/** The hint under the My Domain field. */
export const SALESFORCE_DOMAIN_HINT = "Your My Domain, such as acme.my.salesforce.com. No path.";

/** The hint under the secret field. */
export const SALESFORCE_SECRET_HINT = `${productName()} keeps it sealed. It is never shown again.`;

const CLIENT_TEXT = /^[\x21-\x7e]{8,512}$/;

/**
 * The first problem of the form, before it goes, or null. The gateway checks
 * the host rule again. A message names the field and says what to do.
 */
export function salesforceFormError(form: SalesforceForm): { field: keyof SalesforceForm; text: string } | null {
  const domain = form.domain.trim();
  if (!domain) return { field: "domain", text: "Type your My Domain, such as acme.my.salesforce.com." };
  if (!/\.my\.salesforce\.com\/?$/.test(domain)) {
    return { field: "domain", text: "Your My Domain ends in .my.salesforce.com. Copy it from Setup, My Domain." };
  }
  if (!CLIENT_TEXT.test(form.clientId)) {
    return { field: "clientId", text: "Paste the consumer key of the app. It has no spaces." };
  }
  if (!CLIENT_TEXT.test(form.clientSecret)) {
    return { field: "clientSecret", text: "Paste the consumer secret of the app. It has no spaces." };
  }
  return null;
}

const SALESFORCE_TEXT: Record<string, string> = {
  bad_domain: "This is not a My Domain that ends in .my.salesforce.com. Copy it from Setup, My Domain.",
  bad_body: "Check the three fields. The key and the secret have no spaces.",
  sign_in_refused:
    "Salesforce refused the consumer key or the secret. Check them, and check that the Client Credentials Flow is on.",
  untrusted_host: "Salesforce answered from another host. Check your My Domain. Nothing was saved.",
  token_failed: `${productName()} cannot reach Salesforce now. Nothing was saved. Try again.`,
  test_read_failed:
    "The Run As user cannot read records, so nothing was saved. Give that user API access and try again.",
  not_available: "Salesforce is not on for your organization.",
};

/** The line under the form after a refused connect. An unknown code still says what to do. */
export function salesforceErrorText(code: string | null | undefined): string {
  return ownText(SALESFORCE_TEXT, code) ?? `${productName()} cannot connect Salesforce. Nothing was saved. Try again.`;
}

/** Where the dialog sends the admin after a connect: the result card. */
export const SALESFORCE_CONNECTED_HREF = "/integrations?api_connected=salesforce";

// ── The deep link (FLOW-5, integrations_console.md §3.11.4) ───────────────

/** `/integrations?view=apis&connect=zoho_books` opens the dialog on that API. */
export const CONNECT_PARAM = "connect";

/** The provider that the address asks to connect, or null. A value with no sign-in here does nothing. */
export function connectAsk(search: { get(name: string): string | null }): string | null {
  const provider = `api:${search.get(CONNECT_PARAM) ?? ""}`;
  return hasConsent(provider) ? provider : null;
}

/** The address with no ask, so a reload opens nothing. Each other key stays. */
export function withoutConnect(pathname: string, search: { toString(): string }): string {
  const rest = new URLSearchParams(search.toString());
  rest.delete(CONNECT_PARAM);
  const q = rest.toString();
  return q ? `${pathname}?${q}` : pathname;
}

export type ConnectStep = "wait" | "ask_admin" | "open" | "failed" | "nothing";

/**
 * What the link does for this member. It never starts a sign-in. A member who
 * cannot manage gets the words. `status` is null for a company that has no API
 * connections, and then nothing opens.
 */
export function connectStep(o: {
  accessLoading: boolean;
  canManage: boolean;
  status: object | null | undefined;
  failed: boolean;
}): ConnectStep {
  if (o.accessLoading) return "wait";
  if (!o.canManage) return "ask_admin";
  if (o.status === undefined) return o.failed ? "failed" : "wait";
  return o.status === null ? "nothing" : "open";
}
