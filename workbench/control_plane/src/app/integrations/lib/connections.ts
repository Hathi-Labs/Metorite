// ── The Integrations console: the connection rows and the rules on them ────
//
// Spec: project-docs/specs/integrations_console.md §3 and §7.2 (IN-2).
//
// The gateway builds one row shape from three sources (`GET
// /integrations/connections`). This file holds everything the console decides
// about a row, as pure functions with tests: the filters, the words, the
// actions a row offers, and the copy of the confirm dialog.
//
// ⚠️ A row never holds a credential (spec §3.3 rule 4). Nothing here reads or
// stores a secret value. The MCP form below is write-only: it builds a body
// and forgets the header value.

import { providerLabel } from "./providerLabel";
import type { Access } from "@/lib/access";
import { hasCapability } from "@/lib/access";
import { safeStudioReturn } from "@/lib/studio/returnPath";
import { relativeTime } from "@/lib/taskCard";

import { OPS_CHANGED_CODE, apiDisconnectCopy, newReadsLine } from "./apiConnect";
import { KIND_FACT_LABEL, kindLabel } from "./connectorPairing";
import { ROLE_REFUSAL } from "./honest";
import {
  USERS_UNREAD_LINE,
  disconnectUsersText,
  hasUsersList,
  usersUnknown,
  type ConnectionUsers,
  type UsersStatus,
} from "./usedBy";
import { productName } from "@/lib/brand";
import { programName } from "./connectorPairing";

export type ConnectionKind = "oauth" | "mailbox" | "whatsapp" | "mcp" | "api_key";
/** WS-STU I8a: a calendar row and a Drive row name their own app (`_SETUP_HREF` of the gateway). */
export type OwningApp = "crm" | "email" | "whatsapp" | "calendar" | "knowledge" | "integrations";
export type ConnectionStatus =
  | "connected"
  | "needs_reconnect"
  | "disconnected"
  | "error"
  | "configured";

export interface Connection {
  id: string;
  kind: ConnectionKind;
  provider: string;
  label: string;
  owning_app: OwningApp;
  scope: "org" | "member";
  owner: string | null;
  status: ConnectionStatus;
  last_sync_at: string | null;
  /**
   * LCJ-1b (task 5826): the program polled, and the next run read saves the
   * row as `connected`. An ISO time on a `link` row that is `needs_reconnect`
   * in the store. Only the connect guide reads it.
   */
  link_first_poll_at?: string | null;
  /**
   * LCJ-5 (task 5879): a `link` row that needs an admin, by the one rule of the gateway
   * (`mcp.link_down_states`), which the bell reads too. Null on each other row, and for an
   * org off `CONNECT_GUIDE_ORGS`. The row then offers "Connect again".
   */
  link_attention?: "needs_pairing" | "not_polling" | null;
  last_error: string | null;
  setup_href: string | null;
  can_disconnect: boolean;
  detail: Record<string, string>;
  /**
   * WS-54 IN-8c (D98): the admin that an OAuth MCP connection acts as. The
   * gateway sends it only while `MCP_OAUTH_ENABLED` is on. It is member data,
   * so it is drawn as text and never as markup.
   */
  acts_as?: string | null;
  /** IN-8c: this member may start an OAuth consent for the row. */
  can_connect?: boolean;
  /**
   * INT-WALK-2 (task 5187): the last Test of an MCP row. `null` when no Test
   * ran since the last save. A short code, never a message.
   */
  last_test?: LastTest | null;
  /**
   * INT-WALK-2: `MCP_TEST_STATE_ORGS` holds the org. The gateway sends it on
   * each MCP row, so the flag comes in the same read as the rows.
   */
  test_state?: boolean;
  /**
   * CSY-12 (task 5300): the health of an MCP server, as the chat's turns saw it.
   * The gateway sends it only while `MCP_SERVER_HEALTH_ORGS` holds the org, and
   * only for a server that a turn reached. Times are epoch seconds.
   */
  health?: McpHealth | null;
}

/** CSY-12: the health of an MCP row (`HealthOut` of the gateway). */
export interface McpHealth {
  state: "up" | "down";
  since: number | null;
  reason: string | null;
  last_ok_at: number | null;
  fails_in_row: number;
  breaker_open: boolean;
}

export interface LastTest {
  ok: boolean;
  code: string | null;
  at: string;
}

// ── Words ─────────────────────────────────────────────────────────────────

export const APP_LABEL: Record<OwningApp, string> = {
  crm: "CRM",
  email: "Email",
  whatsapp: "WhatsApp",
  calendar: "Calendar",
  knowledge: "Knowledge",
  integrations: "Integrations",
};

export const STATUS_LABEL: Record<ConnectionStatus, string> = {
  connected: "Connected",
  needs_reconnect: "Needs reconnect",
  disconnected: "Disconnected",
  error: "Error",
  configured: "Key saved",
};

/** The colour NAME of each status. `statusAccent` turns it into classes. */
export const STATUS_COLOR: Record<ConnectionStatus, string> = {
  connected: "green",
  needs_reconnect: "amber",
  disconnected: "gray",
  error: "red",
  configured: "blue",
};

const ERROR_TEXT: Record<string, string> = {
  token_expired: "The sign-in expired. Connect again.",
  invalid_grant: "The sign-in was revoked. Connect again.",
  auth_failed: "The account refused the sign-in.",
  unauthorized: "The account refused the sign-in.",
  needs_signin: "This server asks for a sign-in. Connect it to start.",
  rate_limited: "The provider is slowing requests. It will retry.",
  unreachable: "The server did not answer.",
  timeout: "The server took too long to answer.",
  sync_failed: "The last sync failed.",
  number_retired: "This personal number is no longer connected. Connect a WhatsApp Business number.",
  template_unavailable: "This connection has no setup that can run. Nothing reads it.",
  // LNK-4b part (d): the codes of a local connector row (LNK-4c).
  link_source_down: `TallyPrime is closed on the computer of the ${programName()}.`,
  link_no_poll: `The ${programName()} has not polled in the last minute.`,
  link_revoked: `The ${programName()} is not connected, or its connection ended.`,
};

// ── The last Test of an MCP row (INT-WALK-2, task 5187) ──────────────────

/** What the last Test says about a connected MCP row. */
export type McpTestState = "passed" | "failed" | "untested";

/** The words of a row that no passed Test proves. "Not tested yet" is the word of `agents.ts`. */
export const TEST_STATE_LABEL: Record<Exclude<McpTestState, "passed">, string> = {
  untested: "Not tested yet",
  failed: "Test failed",
};

/** The colour NAME of each of the two states, from the one status vocabulary. */
export const TEST_STATE_COLOR: Record<Exclude<McpTestState, "passed">, string> = {
  untested: "amber",
  failed: "red",
};

/** The next step of a row that no Test reached yet. */
export const TEST_HINT = "Run Test to check this server.";

/**
 * The Test state of a row, or `null` when the status alone speaks. Only when
 * the row says that `MCP_TEST_STATE_ORGS` is on (`test_state`), only for a
 * connected MCP row, and never for a local connector row, whose link says
 * its state.
 */
export function mcpTestState(row: Connection): McpTestState | null {
  if (row.test_state !== true || row.kind !== "mcp" || row.status !== "connected") return null;
  if (row.detail?.transport === "link") return null;
  const last = row.last_test;
  if (!last) return "untested";
  return last.ok ? "passed" : "failed";
}

/** The reason of a failed Test, in the words of the Test toast. Empty otherwise. */
export function testStateLine(row: Connection): string {
  if (mcpTestState(row) !== "failed") return "";
  return testMessage({ ok: false, error: row.last_test?.code ?? null });
}

// ── The health of an MCP row (CSY-12, task 5300) ───────────────────────

/** The words of each reason code of the gateway (`mcp_health.REASONS`). */
export const HEALTH_REASON: Record<string, string> = {
  timeout: "timed out",
  connect_failed: "connection failed",
  server_error: "server error",
  no_answer: "no answer",
};

/** The chip word and its colour NAME of a server that stopped answering. */
export const NOT_ANSWERING_LABEL = "Not answering";
export const NOT_ANSWERING_COLOR = "red";

/**
 * A time as "14:05" in the member's local time, or "3 Dec, 14:05" when it is
 * not today. `timeZone` is for a test only. The browser's zone is the member's.
 */
export function clockLabel(epochS: number, nowMs = Date.now(), timeZone?: string): string {
  const at = new Date(epochS * 1000);
  const clock = at.toLocaleTimeString("en-GB", { hour: "2-digit", minute: "2-digit", hour12: false, timeZone });
  const day = (d: Date) => d.toLocaleDateString("en-GB", { day: "numeric", month: "short", timeZone });
  return day(at) === day(new Date(nowMs)) ? clock : `${day(at)}, ${clock}`;
}

/** True when the chat cannot reach this connected MCP row now. */
export function mcpDown(row: Connection): boolean {
  return row.kind === "mcp" && row.status === "connected" && row.health?.state === "down";
}

/**
 * The health line of an MCP row, or `null` when the gateway sent no health.
 * Down: "Not answering since 14:05 (timed out)". Up: "Answering. Last answer
 * at 14:05". A row that is not connected says its status, so it gets no line.
 */
export function healthLine(
  row: Connection,
  nowMs = Date.now(),
  timeZone?: string,
): { down: boolean; text: string } | null {
  const health = row.health;
  if (row.kind !== "mcp" || row.status !== "connected" || !health) return null;
  if (health.state === "down") {
    const since = health.since ? ` since ${clockLabel(health.since, nowMs, timeZone)}` : "";
    const why = HEALTH_REASON[health.reason ?? ""] ?? HEALTH_REASON.no_answer;
    return { down: true, text: `${NOT_ANSWERING_LABEL}${since} (${why})` };
  }
  if (!health.last_ok_at) return null;
  return { down: false, text: `Answering. Last answer at ${clockLabel(health.last_ok_at, nowMs, timeZone)}` };
}

/** A human line for a stored error code. Unknown codes still get a sentence. */
export function errorMessage(code: string | null | undefined): string {
  if (!code) return "";
  return ERROR_TEXT[code] ?? `The last sync failed (${code}).`;
}

/**
 * The muted line of an API row whose template gained ops, or "" (API-10a). It
 * takes the place of the error line, because nothing failed.
 */
export function approvalLine(row: Pick<Connection, "provider" | "label" | "last_error">): string {
  return row.provider.startsWith("api:") && row.last_error === OPS_CHANGED_CODE
    ? newReadsLine(row.label)
    : "";
}

/** "Company" for a shared connection, or the member's address. */
export function scopeLabel(row: Pick<Connection, "scope" | "owner">): string {
  if (row.scope === "org") return "Company";
  return row.owner || "Member";
}

/** The last sync, as "4m ago", or "Never". */
export function lastSyncLabel(iso: string | null, nowMs = Date.now()): string {
  return relativeTime(iso, nowMs) || "Never";
}

// ── Filters ───────────────────────────────────────────────────────────────

export type AppFilter = "all" | OwningApp;
/**
 * CSY-12: `not_answering` is the bucket of a connected MCP row whose chip says
 * "Not answering" (`mcpDown`). Such a row is in that bucket, not in
 * `connected`, so the pills count what the chips say. With no health on any
 * row, the bucket is empty and gets no pill.
 */
export const NOT_ANSWERING_FILTER = "not_answering";
export type StatusFilter = "all" | ConnectionStatus | typeof NOT_ANSWERING_FILTER;

export const APP_ORDER: OwningApp[] = ["crm", "email", "whatsapp", "calendar", "knowledge", "integrations"];
export const STATUS_ORDER: ConnectionStatus[] = [
  "connected",
  "configured",
  "needs_reconnect",
  "error",
  "disconnected",
];

/** The status bucket of a row: its status, or `not_answering` (CSY-12). */
export function statusBucket(row: Connection): Exclude<StatusFilter, "all"> {
  return mcpDown(row) ? NOT_ANSWERING_FILTER : row.status;
}

export function filterConnections(
  rows: readonly Connection[],
  app: AppFilter,
  status: StatusFilter,
): Connection[] {
  return rows.filter(
    (r) => (app === "all" || r.owning_app === app) && (status === "all" || statusBucket(r) === status),
  );
}

export interface PillItem {
  id: string;
  label: string;
  count: number;
}

/** App pills with counts. An app with no rows has no pill. */
export function appPills(rows: readonly Connection[]): PillItem[] {
  const pills: PillItem[] = [{ id: "all", label: "All apps", count: rows.length }];
  for (const app of APP_ORDER) {
    const count = rows.filter((r) => r.owning_app === app).length;
    if (count > 0) pills.push({ id: app, label: APP_LABEL[app], count });
  }
  return pills;
}

/** Status pills with counts, for the rows the app filter keeps. */
export function statusPills(rows: readonly Connection[], app: AppFilter): PillItem[] {
  const inApp = filterConnections(rows, app, "all");
  const pills: PillItem[] = [{ id: "all", label: "Any status", count: inApp.length }];
  for (const status of STATUS_ORDER) {
    const count = inApp.filter((r) => statusBucket(r) === status).length;
    if (count > 0) pills.push({ id: status, label: STATUS_LABEL[status], count });
    if (status !== "connected") continue;
    const down = inApp.filter((r) => statusBucket(r) === NOT_ANSWERING_FILTER).length;
    if (down > 0) pills.push({ id: NOT_ANSWERING_FILTER, label: NOT_ANSWERING_LABEL, count: down });
  }
  return pills;
}

/**
 * INT-SHAPE rung 2: the service whose key panel a row of Connected opens, or
 * null. The old Zoho key row keeps its own sheet, because its service is now
 * the CRM's own connection.
 */
export function keyPanelService(row: Pick<Connection, "id" | "kind" | "provider">): string | null {
  return row.kind === "api_key" && row.id === `key:${row.provider}` && row.provider !== "zoho-crm" ? row.provider : null;
}

/** Rows that need an admin: the shell's "needs" signal (spec §5). */
export function needsAttention(rows: readonly Connection[]): number {
  return rows.filter((r) => r.status === "needs_reconnect" || r.status === "error").length;
}

// ── Who may do what (spec §3.5) ───────────────────────────────────────────

export const READ_DENIED = "Only admins can see your company's connections.";

export interface ConsoleAccess {
  canRead: boolean;
  canManage: boolean;
}

/** The read floor is the admin test `/auth/me` reports as `is_admin`. */
export function consoleAccess(access: Access): ConsoleAccess {
  return {
    canRead: Boolean(access.is_admin) || hasCapability(access, "admin:members:read"),
    canManage: hasCapability(access, "integrations:manage"),
  };
}

// ── A company WhatsApp number that needs a new sign-in (WS-20 WA-C4b) ─────
//
// Spec: whatsapp_message_manager.md §12.4.2. The gateway asks for
// `feature:whatsapp` and `integrations:manage` on the reconnect route, so the
// button shows only to a person who holds both. A member row has no button
// here: its owner connects it in WhatsApp, Numbers. `numberAgainNote` says so.

/** The account id of the company number that this person may connect again, or null. */
export function companyNumberToReconnect(
  row: Pick<Connection, "id" | "kind" | "scope" | "status">,
  access: Access,
): string | null {
  const prefix = "whatsapp:";
  if (row.kind !== "whatsapp" || row.scope !== "org" || row.status !== "needs_reconnect") return null;
  if (!hasCapability(access, "integrations:manage") || !access.features.includes("whatsapp")) return null;
  return row.id.startsWith(prefix) ? row.id.slice(prefix.length) || null : null;
}

/** One line of the panel. `link` is a part of the line that the viewer may open. */
export interface NumberNote {
  before: string;
  link: { label: string; href: string | null };
  after: string;
}

/**
 * The way back of a marked number that has no button for this viewer. Without
 * it, the owner sees only "Disconnect in API keys", and that deletes the chats.
 * It takes the place of `memberNote`. Null for each other row.
 */
export function numberAgainNote(
  row: Pick<Connection, "id" | "kind" | "scope" | "status" | "owner" | "owning_app">,
  access: Access,
): NumberNote | null {
  if (row.kind !== "whatsapp" || row.status !== "needs_reconnect") return null;
  if (row.scope === "org") {
    if (companyNumberToReconnect(row, access)) return null;
    return {
      before: "An admin with the WhatsApp app can connect this number again.",
      link: { label: "", href: null },
      after: "",
    };
  }
  const label = "WhatsApp, Numbers";
  if (row.owner && row.owner.toLowerCase() === access.email.toLowerCase()) {
    return {
      before: `${managesLine(row, access.email)} Connect it again in `,
      link: { label, href: access.features.includes("whatsapp") ? "/whatsapp/numbers" : null },
      after: ". Your chats stay.",
    };
  }
  return { before: `${row.owner || "The owner"} connects it again in `, link: { label, href: null }, after: "." };
}

/** The words of the dialog and of its toast. */
export function companyNumberCopy(name: string) {
  return {
    title: `Connect ${name} again`,
    body: "Paste a new access token from Meta for this number. Chats and settings stay.",
    field: "Access token",
    cancel: "Cancel",
    confirm: "Connect again",
    done: `${name} is connected again.`,
  };
}

/** The token field of that dialog. The token lives here only: no URL, no storage, no cache. */
export interface TokenField {
  token: string;
  busy: boolean;
  error: string | null;
}
export type TokenEvent =
  | { type: "typed"; token: string }
  | { type: "sent" }
  | { type: "refused"; error: string }
  | { type: "saved" }
  | { type: "closed" };

export const EMPTY_TOKEN: TokenField = { token: "", busy: false, error: null };

/** A save and a close each empty the field. A refusal keeps the text, so the person can correct it. */
export function tokenStep(state: TokenField, event: TokenEvent): TokenField {
  switch (event.type) {
    case "typed":
      return { ...state, token: event.token, error: null };
    case "sent":
      return { ...state, busy: true, error: null };
    case "refused":
      return { ...state, busy: false, error: event.error };
    case "saved":
    case "closed":
      return EMPTY_TOKEN;
  }
}

// ── The side panel ────────────────────────────────────────────────────────

/**
 * The words of the button that opens a row's `setup_href`. No page sends a
 * member into the WhatsApp app (D241.18, QW-4). The gateway sends the owner of
 * a number to the panel of the numbers, so the button names that act.
 */
export function openAppLabel(app: OwningApp): string {
  return app === "whatsapp" ? "Manage this number" : `Open in ${APP_LABEL[app]}`;
}

/**
 * Who manages a member connection. A WhatsApp number names no app (D241.18).
 * The owner of a number, `viewer`, reads "You" and not the own address.
 */
export function managesLine(row: Pick<Connection, "owner" | "owning_app">, viewer = ""): string {
  const who = row.owner || "The owner";
  if (row.owning_app === "whatsapp") {
    const mine = Boolean(viewer) && row.owner?.toLowerCase() === viewer.toLowerCase();
    return mine ? "You manage this connection." : `${who} manages this connection.`;
  }
  return `${who} manages this connection in ${APP_LABEL[row.owning_app]}.`;
}

export interface PanelPlan {
  /** "Open in CRM". Null when the row has no `setup_href`, or the console owns it. */
  openLabel: string | null;
  href: string | null;
  /** "Connect again" for a row that needs it. The app owns the flow. */
  reconnect: boolean;
  /** Where "Connect again" goes. A mailbox names its address (`login_hint`). */
  reconnectHref: string | null;
  disconnect: boolean;
  test: boolean;
  /**
   * The H-300 switch of an MCP server: `"edit"` for a manager, `"view"` for
   * a reader, `null` on a row that is not an MCP server.
   */
  alwaysConfirm: "edit" | "view" | null;
  /**
   * MCP-C2: the read-only key of an MCP server, with the same rule. A row
   * that acts as an admin through OAuth gets `"view"`, because the gateway
   * refuses the key there (D98).
   */
  readOnlyKey: "edit" | "view" | null;
  /** The extra line under the read-only key on an OAuth row, or null. */
  readOnlyKeyNote: string | null;
  /**
   * IN-8c: the OAuth consent of an MCP server. `"connect"` for a server
   * with no consent yet, `"reconnect"` for one that has one or needs one,
   * `null` when the row offers none.
   */
  connect: "connect" | "reconnect" | null;
  /** IN-8c: "Acts as <admin> at <host>", or null. */
  actsAs: string | null;
  /** LNK-4: the row is a local connector. The sheet draws its state line. */
  link: boolean;
  /** For a member row: who manages it, and where. */
  memberNote: string | null;
}

/**
 * "Connect again" opens the owning app. For a mailbox the app gets the
 * address as `login_hint`, so the member sees no account picker (MB-1).
 */
export function reconnectHref(row: Connection): string | null {
  if (row.kind === "mailbox" && row.status === "needs_reconnect") {
    return `/email?connect=1&login_hint=${encodeURIComponent(row.label)}`;
  }
  return row.setup_href;
}

export function panelPlan(row: Connection, canManage: boolean, viewer = ""): PanelPlan {
  const connect = mcpConnect(row, canManage);
  // LNK-4 (§3.8.8): a local connector has no URL to test and no consent to
  // repeat, and its two switches are fixed in rung 2 (read only, never ask).
  const link = row.kind === "mcp" && row.detail?.transport === "link";
  const switches = row.kind === "mcp" && mcpName(row) !== null ? (canManage && !link ? "edit" : "view") : null;
  // MCP-C2 review (P2): the gateway refuses the key on an OAuth row, so the
  // tick there is disabled, with a line that says why.
  const oauth = switches !== null && mcpActsThroughOAuth(row);
  return {
    openLabel: row.setup_href && row.owning_app !== "integrations" ? openAppLabel(row.owning_app) : null,
    href: row.setup_href,
    // An MCP consent replaces the link: it would only open this page again.
    // A WhatsApp row offers no "Connect again" here (D241.18). Its link opens the
    // API keys view, which only disconnects. `companyNumberToReconnect` holds the
    // button of a company number, and `numberAgainNote` says the way back.
    // API-10a: only a manager can connect an API again.
    reconnect:
      !link && Boolean(row.setup_href) && row.status === "needs_reconnect" && connect === null && row.owning_app !== "whatsapp" &&
      (canManage || !row.provider.startsWith("api:")),
    reconnectHref: reconnectHref(row),
    disconnect: canManage && row.can_disconnect,
    test: canManage && row.kind === "mcp" && mcpName(row) !== null,
    alwaysConfirm: switches,
    readOnlyKey: oauth ? "view" : switches,
    readOnlyKeyNote: oauth ? READ_ONLY_KEY_OAUTH_NOTE : null,
    memberNote: row.scope === "member" ? managesLine(row, viewer) : null,
    connect,
    actsAs: actsAsLine(row),
    link,
  };
}

// ── MCP OAuth: Connect, Reconnect and the acts-as label (IN-8c, D98) ──────
//
// Spec: integrations_console.md §3.6.9. An admin connects an MCP server that
// asks for an OAuth consent. The connection then acts as that admin at the
// provider, for the agents of every member. The gateway decides who may
// connect (`can_connect`) and names the admin (`acts_as`). Both are absent
// while `MCP_OAUTH_ENABLED` is off, so nothing here draws then.

/** Where the consent acts: the host of the server, else its label. */
function actsAtHost(row: Pick<Connection, "detail" | "label">): string {
  return row.detail?.host || row.label;
}

/** "Acts as <admin> at <host>" for an OAuth MCP row, or null. */
export function actsAsLine(
  row: Pick<Connection, "kind" | "acts_as" | "detail" | "label">,
): string | null {
  const admin = (row.acts_as ?? "").trim();
  if (row.kind !== "mcp" || !admin) return null;
  return `Acts as ${admin} at ${actsAtHost(row)}`;
}

/**
 * The consent this row offers to this member. Both the gateway flag and the
 * console's own `integrations:manage` test must say yes, so a reader never
 * sees the button. An OAuth row and a row that needs a new consent read
 * "Reconnect".
 */
export function mcpConnect(row: Connection, canManage: boolean): "connect" | "reconnect" | null {
  if (!canManage || row.kind !== "mcp" || row.can_connect !== true || mcpName(row) === null) {
    return null;
  }
  // A row that the server asked to sign in has no consent yet: it offers Connect.
  if (row.status === "needs_reconnect" && row.last_error === "needs_signin" && !row.acts_as) {
    return "connect";
  }
  return row.acts_as || row.status === "needs_reconnect" ? "reconnect" : "connect";
}

/** The button words of each offer. */
export const CONNECT_LABEL: Record<"connect" | "reconnect", string> = {
  connect: "Connect",
  reconnect: "Reconnect",
};

/**
 * The words of the Connect dialog, before the consent (§3.6.9). They say
 * that every member's agents use the connection as this admin, and that each
 * tool runs with no card unless the server is set to always confirm (MCP-NC1).
 * `admin` is the member who clicks, who is the admin the connection will act as.
 */
export function connectDialogCopy(
  row: Pick<Connection, "acts_as" | "detail" | "label">,
  admin: string,
  mode: "connect" | "reconnect",
): ConfirmCopy & { note: string } {
  const host = actsAtHost(row);
  const who = admin.trim() || "you";
  const before = (row.acts_as ?? "").trim();
  const change =
    mode === "reconnect" && before && before.toLowerCase() !== who.toLowerCase()
      ? ` It acts as ${before} now. After your sign-in, it acts as you.`
      : "";
  const alwaysConfirm = row.detail?.always_confirm === "true";
  // MCP-C2: the gateway reads the read-only key as off on a connection that
  // acts as an admin (D98), so the words say that the switch stops.
  const keyStops =
    row.detail?.read_only_key === "true"
      ? `The switch "${READ_ONLY_KEY_LABEL}" does not apply to a connection that acts as ${who}, ` +
        "so it stops after your sign-in. "
      : "";
  return {
    title: `${CONNECT_LABEL[mode]} ${row.label}?`,
    body:
      // The provider's sign-in can sit on another host (GitHub, Slack), so
      // the words do not name a host for it.
      `${productName()} opens the provider's sign-in page for ${host}. Sign in there with your own account.\n\n` +
      `Then this connection acts as ${who} at ${host}. ` +
      `The assistant uses it as ${who} for every member in your organization.${change}`,
    note: alwaysConfirm
      ? "This server is set to always confirm, so each tool waits for a member to approve it. " +
        "If you turn that switch off, each tool runs with no approval."
      : keyStops +
        "Each tool runs with no approval. So every member can read and change, through the assistant, " +
        `what ${who} can read and change at ${host}.`,
    confirmLabel: "Open the sign-in",
  };
}

/** IN-8e: the refusals that mean this server needs the company's own app. */
export const OWN_APP_NEEDED = new Set(["no_registration", "registration_failed"]);

const START_ERROR_TEXT: Record<string, string> = {
  no_registration:
    `This server does not let ${productName()} register as a client. ` +
    "It needs your company's own app.",
  pkce_unsupported: "This server does not support a safe sign-in (PKCE S256).",
  discovery_failed: `${productName()} cannot find the sign-in of this server.`,
  no_auth_server: "This server names no sign-in server.",
  issuer_mismatch: "The sign-in server of this server does not give its own name.",
  resource_mismatch: "The sign-in data of this server names another server.",
  registration_failed:
    `This server refused the registration of ${productName()}. ` +
    "It needs your company's own app.",
  // IN-8e: the refusals of the admin's own client (§3.6.12).
  bad_client: "The client ID or the secret is not valid. Use printable characters with no space.",
  client_changed:
    "The sign-in of this server changed, so the stored app does not apply. Check the app, " +
    "or disconnect and connect again.",
  client_secret_required: "This server needs the client secret of your app.",
  refused: `${productName()} cannot reach this address. Use a public https URL.`,
  insecure_endpoint: "The sign-in of this server is not on https.",
  unreachable: "The server did not answer.",
  no_server: "This server is gone. Refresh the list.",
  signing_unavailable: `${productName()} cannot start a sign-in now. Try again later.`,
  pending_unavailable: `${productName()} cannot start a sign-in now. Try again later.`,
  not_available: "MCP sign-in is not on for your organization.",
};

/**
 * The text of `code` in `table`, from an OWN key only, else null.
 *
 * ⚠️ `table[code]` reads the object prototype. A code from a URL or a server
 * such as `__proto__` gives `Object.prototype`, and React throws on an
 * object child, so one crafted link crashed the page (review of #1023).
 * `constructor` and `toString` gave a function and a blank toast.
 */
function ownText(table: Record<string, string>, code: string | null | undefined): string | null {
  if (typeof code !== "string" || !Object.prototype.hasOwnProperty.call(table, code)) return null;
  return table[code];
}

// ── IN-8e: the admin's own client (§3.6.12) ──────────────────────────────
//
// A server that refuses registration, such as Salesforce, takes the client
// that the admin made there. The gateway answers the form only while
// `MCP_OAUTH_OWN_CLIENT_ORGS` holds the org, else 404 and nothing draws.

/** The form of the admin's own client, as the gateway answers it. Never a secret. */
export interface McpOAuthClient {
  redirectUri: string;
  clientId: string;
  hasSecret: boolean;
  tokenHost: string;
  error: string;
}

/** What the admin typed into the form. */
export interface OwnAppInput {
  clientId: string;
  secret: string;
}

/** The body of the start: the three keys that the gateway reads. */
export interface OwnClientBody {
  client_id: string;
  client_secret: string;
  token_host: string;
}

/** The form from a gateway answer, or null when the answer is not one. */
export function parseMcpOAuthClient(raw: unknown): McpOAuthClient | null {
  if (!raw || typeof raw !== "object") return null;
  const r = raw as Record<string, unknown>;
  if (typeof r.redirect_uri !== "string" || !r.redirect_uri.startsWith("https://")) return null;
  const text = (v: unknown) => (typeof v === "string" ? v : "");
  return {
    redirectUri: r.redirect_uri,
    clientId: text(r.client_id),
    hasSecret: r.has_secret === true,
    tokenHost: text(r.token_host),
    error: text(r.error),
  };
}

/**
 * The body of the start, or null for a start with no body. An empty client
 * ID sends no body: the gateway then uses the stored client, or registers.
 * The token host is the one the form named, so the admin sees where the
 * secret goes before it goes there.
 */
export function ownClientBody(form: McpOAuthClient | null, input: OwnAppInput): OwnClientBody | null {
  const clientId = input.clientId.trim();
  // Review of #3216: with no token host the form's discovery failed, and the
  // gateway would answer `client_changed`. So send no body: the start then
  // names the real fault of discovery.
  if (!form || !clientId || !form.tokenHost) return null;
  return { client_id: clientId, client_secret: input.secret.trim(), token_host: form.tokenHost };
}

/** The words of the "Use your own app" section of the Connect dialog. */
export function ownAppCopy(form: McpOAuthClient): {
  label: string;
  intro: string;
  secretPlaceholder: string;
  goesTo: string;
} {
  return {
    label: "Use your own app",
    intro:
      `Some servers, such as Salesforce, do not let ${productName()} register. ` +
      "Make an app at the provider, give it this redirect URI, then enter its client ID and secret here.",
    secretPlaceholder: form.hasSecret ? "Stored. Leave empty to keep it." : "Client secret",
    goesTo: form.tokenHost
      ? `The secret goes only to ${form.tokenHost}.`
      : `${productName()} cannot find the sign-in of this server now, so it does not send your app. ` +
        "Check the server URL, then try again.",
  };
}

/** A line for a refused start. An unknown code still gets a sentence. */
export function startErrorMessage(code: string | null | undefined): string {
  return ownText(START_ERROR_TEXT, code) ?? `${productName()} cannot start the sign-in.`;
}

const RETURN_ERROR_TEXT: Record<string, string> = {
  access_denied: "The sign-in was cancelled at the provider.",
  invalid_state: "The sign-in expired or came from another session. Try again.",
  invalid_issuer: `The sign-in came back from the wrong server, so ${productName()} refused it.`,
  server_gone: "The server changed during the sign-in. Nothing was saved.",
  exchange_failed: "The provider refused the sign-in code.",
};

/** The gateway's MCP server name rule (`connections/mcp.py` NAME_RE). */
const MCP_NAME = /^[a-z0-9][a-z0-9-]{0,48}[a-z0-9]$/;

/** True when the gateway serves MCP OAuth: a row carries its keys. */
export function mcpOAuthOn(rows: readonly Connection[] | null | undefined): boolean {
  return (rows ?? []).some(
    (r) => r.kind === "mcp" && (r.can_connect === true || Boolean((r.acts_as ?? "").trim())),
  );
}

/**
 * The toast after the consent: the gateway callback sends the browser to
 * `/integrations?mcp_connected=<name>` or `?mcp_connect_error=<code>` (the
 * BFF callback allows only these two shapes). `null` when neither is here.
 *
 * Review of #1023: anybody can send a link with these params. So the toast
 * shows only while the gateway serves MCP OAuth (`mcpOAuthOn`, which reads
 * the loaded rows). A success names a server of the loaded list by its row
 * label, and never echoes the name from the URL. An unknown name is the
 * generic failure. The caller waits until the list has loaded.
 */
export function consentReturn(
  params: { get(name: string): string | null },
  rows: readonly Connection[] | null | undefined,
): { ok: boolean; title: string } | null {
  const name = params.get("mcp_connected");
  const code = params.get("mcp_connect_error");
  if (name === null && code === null) return null;
  if (!mcpOAuthOn(rows)) return null;
  const row =
    name !== null && MCP_NAME.test(name)
      ? (rows ?? []).find((r) => r.kind === "mcp" && mcpName(r) === name)
      : undefined;
  if (row) return { ok: true, title: `${rowLabel(row)} is connected.` };
  return {
    ok: false,
    title: ownText(RETURN_ERROR_TEXT, code) ?? "The sign-in did not finish. Nothing was saved.",
  };
}

/** The `detail` fields as label and value pairs. Keys read as words. */
export function detailRows(row: Connection): { label: string; value: string }[] {
  // `key_names` shows in the Remove confirm only (spec: names show nowhere else).
  // `always_confirm` (H-300) and `read_only_key` (MCP-C2) are drawn as
  // switches, not as lines of text.
  return Object.entries(row.detail ?? {})
    .filter(
      ([key, value]) =>
        // INT-SHAPE: one assistant uses each server (D99), so the full scope says nothing.
        // A narrow scope of an older server still shows.
        !(key === "agent_scope" && String(value) === "*") &&
        key !== "transport" &&
        key !== "key_names" && key !== "always_confirm" && key !== "read_only_key" && key !== "description" && key !== "copy_at",
    )
    .map(([key, value]) =>
      // BC-OP-4a (BC-D3): the kind of a local connector, in words.
      key === "connector_kind"
        ? { label: KIND_FACT_LABEL, value: kindLabel(String(value)) }
        : {
            label: key === "agent_scope" ? "Limited to" : key.replace(/_/g, " ").replace(/^./, (c) => c.toUpperCase()),
            value: String(value),
          },
    );
}

export interface ConfirmCopy {
  title: string;
  body: string;
  confirmLabel: string;
}

/** Task 5189: the line of the confirm when the server has a rule of who can use it. */
export const RULE_GOES_TOO =
  "This also deletes its rule of who can use it. A new server with this name starts open to everyone.";

/** Task 5189: the line when the console cannot read the rules (no right, flag off, unreadable). */
export const RULE_MAY_GO =
  "If a rule limits who can use it, that rule is deleted too. A new server with this name starts open to everyone.";

/**
 * What the console knows of the rule of a server (task 5189). `ruled`: a rule
 * that is not Everyone. `none`: the rules are read and hold none for it.
 * `unknown`: the rules are not readable here, but the remove still deletes one.
 */
export type RuleKnown = "ruled" | "none" | "unknown";

/**
 * What Disconnect does, as it really happens. The caller shows these words.
 * IN-10a: `users` is the answer of the used-by route. When something uses the
 * connection, the body ends with the count and the names, so the one dialog
 * names them. `null` or absent (the route is dark, or nothing uses it) keeps
 * the words of each kind as they were.
 * Task 5189: `opts.rule` adds the line that the remove of an MCP server
 * deletes its access rule too. It comes before the users text.
 */
export function disconnectCopy(
  row: Connection,
  users?: ConnectionUsers | null,
  status?: UsersStatus,
  opts: { rule?: RuleKnown } = {},
): ConfirmCopy {
  // The read is loading or failed: an API row says so and never claims "nothing stops".
  const extra = usersUnknown(row, status)
    ? USERS_UNREAD_LINE
    : hasUsersList(row)
      ? disconnectUsersText(users ?? null)
      : null;
  // API-5 (IN-10): an API connection names what uses it in its own words, and asks once.
  if (row.provider.startsWith("api:") && row.kind !== "mcp") return apiDisconnectCopy(row, extra);
  const base = baseDisconnectCopy(row, opts.rule);
  return extra ? { ...base, body: `${base.body} ${extra}` } : base;
}

function baseDisconnectCopy(row: Connection, known?: RuleKnown): ConfirmCopy {
  // Task 5189: the remove of an MCP server deletes its access rule too.
  const line = known === "ruled" ? RULE_GOES_TOO : known === "unknown" ? RULE_MAY_GO : "";
  const rule = row.kind === "mcp" && line ? ` ${line}` : "";
  // LNK-4: a local connector ends its link. The computer must connect again.
  if (row.kind === "mcp" && row.detail?.transport === "link") {
    return {
      title: "Disconnect this connection?",
      body: `The ${programName()} stops getting calls. Connect the computer again to add it back.${rule}`,
      confirmLabel: "Disconnect",
    };
  }
  if (row.kind === "mcp") {
    return {
      title: "Remove this MCP server?",
      body: `Agents stop using it.${rule}`,
      confirmLabel: "Remove",
    };
  }
  if (row.kind === "api_key") {
    const names = (row.detail?.key_names ?? "").trim();
    return {
      title: "Remove this key?",
      body: names ? `These settings go: ${names}.` : "The assistant loses this key.",
      confirmLabel: "Remove",
    };
  }
  if (row.provider === "zoho") {
    return {
      title: "Disconnect Zoho?",
      body: "The synced records stay, read-only.",
      confirmLabel: "Disconnect",
    };
  }
  if (row.provider === "github") {
    // WS-54 GH-3 (GH-E10): Metorite unlinks and does not uninstall at GitHub.
    return {
      title: "Disconnect GitHub?",
      body:
        `${productName()} stops reading pull requests and checks. The links on tasks stay. ` +
        `If the ${productName()} App is installed, it stays installed at GitHub until you uninstall it there.`,
      confirmLabel: "Disconnect",
    };
  }
  const name = row.label || row.provider;
  return {
    title: `Disconnect ${name}?`,
    body: `The sign-in is removed. Connect it again in ${APP_LABEL[row.owning_app]}.`,
    confirmLabel: "Disconnect",
  };
}

/**
 * The MCP server name that the test route takes: `detail.name`, else the part
 * of an id `mcp:<name>`. Never the label, which can differ from the name.
 * `null` when the row names no server, and then Test is hidden.
 */
export function mcpName(row: Connection): string | null {
  if (row.detail?.name) return row.detail.name;
  if (row.id.startsWith("mcp:") && row.id.length > 4) return row.id.slice(4);
  return null;
}

/**
 * What the address `?server=<name>` opens: the row of that MCP server, and
 * whether the sign-in ask starts too. `null` while the list is not here, or
 * when it holds no such server. A catalog card and the CSY-12 bell row send
 * this address. The panel opens with the catalog on or off. The sign-in ask
 * (`signin=1`) is a catalog act, so it needs the catalog and the right.
 */
export function serverToOpen(
  params: Pick<URLSearchParams, "get">,
  rows: readonly Connection[] | null | undefined,
  catalog: boolean,
  canManage: boolean,
): { rowId: string; name: string; signIn: boolean } | null {
  const name = params.get("server");
  if (!name || !rows) return null;
  const row = rows.find((r) => r.kind === "mcp" && mcpName(r) === name);
  if (!row) return null;
  const signIn = catalog && params.get("signin") === "1" && mcpConnect(row, canManage) !== null;
  return { rowId: row.id, name, signIn };
}

// ── The "always confirm" switch of an MCP server (H-300) ──────────────────
//
// With the switch on, every tool of the server waits for a member to approve
// it. With it off, a member's chat in Metorite runs each tool with no card
// (MCP-NC1, owner directive 2026-11-16). WhatsApp still runs only the tools
// that the server marks as read-only. It is off for a new server, and a
// re-register keeps it unless the admin ticks it. The gateway sends it as
// `detail.always_confirm`, "true" or "false". A row with no key reads as off,
// which is what the gateway reads too.

export const ALWAYS_CONFIRM_LABEL = "Always ask before any tool runs";
/** CSY-7: what the Description field tells the admin. The chat reads the text. */
export const DESCRIPTION_HINT = "The chat reads this to know when to use the server. Say what data it holds.";

/** CSY-7: the gateway stores 400 characters of a description at most. */
export const MCP_DESCRIPTION_MAX = 400;

/** CSY-7: the description that the list sends for an MCP server ("" when none). */
export function mcpDescription(row: Connection): string {
  return row.kind === "mcp" ? (row.detail?.description ?? "") : "";
}

export const ALWAYS_CONFIRM_HELP =
  `With this off, the ${productName()} chat runs each tool of this server without asking. ` +
  "With this on, each tool waits for a member to approve it.";

/** The switch of an MCP row. `null` on a row that is not an MCP server. */
export function mcpAlwaysConfirm(row: Connection): boolean | null {
  if (row.kind !== "mcp") return null;
  return row.detail?.always_confirm === "true";
}

// ── The read-only key of an MCP server (MCP-C2, item 32) ─────────────────
//
// The admin says that the key of the server can only read, so the server
// refuses each write at the source. With the switch on, no tool of the
// server waits for a member to approve it. After MCP-NC1 a member's chat in
// Metorite asks for no tool anyway. So the switch changes only a chat that
// cannot ask, such as WhatsApp: that chat then uses each tool. No scheduled
// run gets an MCP server, so the words claim nothing about one. The gateway
// sends it as
// `detail.read_only_key`, "true" or "false", and a row with no key reads as
// off. The two switches are never both on: a tick of one clears the other,
// and the console sends both keys in one PATCH.

export const READ_ONLY_KEY_LABEL = "This key can only read";
export const READ_ONLY_KEY_HELP =
  "Chats that cannot ask for approval, such as WhatsApp, can then use every tool of this server. " +
  "Turn this on only when the key cannot change data at the source.";
/** The extra line under the tick on a row that acts as an admin through OAuth. */
export const READ_ONLY_KEY_OAUTH_NOTE =
  "This switch does not apply to a connection that acts as an admin through OAuth.";

/**
 * True for an MCP row that acts as an admin through OAuth (D98). The gateway
 * names that admin in `acts_as`, and it refuses the read-only key there.
 */
export function mcpActsThroughOAuth(row: Pick<Connection, "kind" | "acts_as">): boolean {
  return row.kind === "mcp" && Boolean((row.acts_as ?? "").trim());
}

/** The read-only key of an MCP row. `null` on a row that is not an MCP server. */
export function mcpReadOnlyKey(row: Connection): boolean | null {
  if (row.kind !== "mcp") return null;
  return row.detail?.read_only_key === "true";
}

/** The two switches of an MCP server, with the names the gateway uses. */
export interface McpSwitches {
  always_confirm: boolean;
  read_only_key: boolean;
}

export type McpSwitch = keyof McpSwitches;

/** The switches of an MCP row. `null` on a row that is not an MCP server. */
export function mcpSwitches(row: Connection): McpSwitches | null {
  if (row.kind !== "mcp") return null;
  return { always_confirm: mcpAlwaysConfirm(row) === true, read_only_key: mcpReadOnlyKey(row) === true };
}

/**
 * One tick. A tick of one switch ON clears the other, because the gateway
 * refuses a server with both on. A tick OFF leaves the other as it is.
 */
export function tickSwitch(current: McpSwitches, which: McpSwitch, next: boolean): McpSwitches {
  const out: McpSwitches = { ...current, [which]: next };
  if (next) out[which === "always_confirm" ? "read_only_key" : "always_confirm"] = false;
  return out;
}

/**
 * What new chats do after a change. A live chat keeps the switches that it
 * read when it started, so the words speak of new chats only.
 */
export function switchesSavedText(s: McpSwitches): string {
  if (s.always_confirm) return "New chats will ask before any tool runs.";
  // MCP-NC1: with the switch off, a member's chat in Metorite asks before no
  // tool, and WhatsApp runs only the tools that the server marks as read-only.
  if (s.read_only_key) return "New chats, WhatsApp too, will run every tool of this server without asking.";
  return `New chats in ${productName()} will run every tool of this server without asking. WhatsApp will run only its read-only tools.`;
}

/**
 * A save of the switches that the list may not show yet (review of MCP-C2).
 *
 * The cached list keeps its old rows while it reads again, so a tick right
 * after a save would build the pair from the OLD row and could turn a
 * switch back. `pair` is what the gateway saved, or null when the save
 * failed and the stored pair is not known. `list` is the list object that
 * was on screen when the save ended.
 */
export interface HeldSwitches {
  id: string;
  pair: McpSwitches | null;
  list: unknown;
}

/**
 * What the panel draws for *row* while *held* is open, given the list that
 * is on screen now.
 *
 * - After a save, the panel draws the saved pair until the row shows it.
 *   A tick builds from that pair. Then the hold is `done`.
 * - After a failed save, the panel draws the row, and the ticks `wait`
 *   until a newer list arrives. Then the hold is `done`.
 * - A hold of another row is `done` at once.
 */
export function heldSwitches(
  row: Connection,
  held: HeldSwitches | null,
  list: unknown,
): { switches: McpSwitches | null; wait: boolean; done: boolean } {
  const shown = mcpSwitches(row);
  if (!held || held.id !== row.id || shown === null) {
    return { switches: shown, wait: false, done: held !== null };
  }
  if (held.pair === null) {
    const newer = list !== held.list;
    return { switches: shown, wait: !newer, done: newer };
  }
  const same =
    shown.always_confirm === held.pair.always_confirm && shown.read_only_key === held.pair.read_only_key;
  return { switches: same ? shown : held.pair, wait: false, done: same };
}

// ── The MCP add form (spec §3.4) ──────────────────────────────────────────

export interface McpForm {
  name: string;
  label: string;
  description: string;
  url: string;
  headerName: string;
  /** Write-only. It goes out in the POST and is never drawn again. */
  headerValue: string;
  agentScope: string;
  /** H-300. OFF for a new server (MCP-NC1, owner directive 2026-11-16). */
  alwaysConfirm: boolean;
  /**
   * True once the admin ticks "always confirm" (F7 of the MCP-NC1 review).
   * Until then the POST names no switch, so a re-register of a server that
   * exists keeps its stored switch.
   */
  alwaysConfirmTouched: boolean;
  /** MCP-C2. OFF for a new server. Never on with `alwaysConfirm`. */
  readOnlyKey: boolean;
}

export const EMPTY_MCP_FORM: McpForm = {
  name: "",
  label: "",
  description: "",
  url: "",
  headerName: "",
  headerValue: "",
  agentScope: "*",
  alwaysConfirm: false,
  alwaysConfirmTouched: false,
  readOnlyKey: false,
};

/** One tick in the Add form. It follows `tickSwitch`, so a tick of one clears the other. */
export function tickFormSwitch(f: McpForm, which: McpSwitch, next: boolean): McpForm {
  const s = tickSwitch({ always_confirm: f.alwaysConfirm, read_only_key: f.readOnlyKey }, which, next);
  return {
    ...f,
    alwaysConfirm: s.always_confirm,
    alwaysConfirmTouched: f.alwaysConfirmTouched || which === "always_confirm",
    readOnlyKey: s.read_only_key,
  };
}

export function mcpFormReady(f: McpForm): boolean {
  return Boolean(f.name.trim() && f.url.trim());
}

// ── Connect in place (WS-STU I8a) ─────────────────────────────────────────

/** What `?add=mcp&name=<server>&return=<path>` asks of the console. */
export interface AddMcpAsk {
  /** The server name to fill in. Empty when the address gave no name of the gateway's rule. */
  name: string;
  /** Where the browser goes after the add: a path of this site under `/studio/`, or null to stay. */
  returnTo: string | null;
}

/** The keys of the ask. The page removes them once it opens the form. */
export const ADD_MCP_KEYS = ["add", "name", "return"] as const;

/**
 * The ask of Studio's Connect in place (`ai_studio.md` §14 I8a), or null for any other address. Studio
 * sends the browser here with the server name of the draft and the way back. The return goes through
 * `safeStudioReturn`, so a path that leaves Studio, or this site, is dropped and the page stays.
 */
export function addMcpAsk(search: URLSearchParams): AddMcpAsk | null {
  if (search.get("add") !== "mcp") return null;
  const name = (search.get("name") ?? "").trim();
  return { name: MCP_NAME.test(name) ? name : "", returnTo: safeStudioReturn(search.get("return")) };
}

/** The Add form with the name of the ask filled in. Every other field is the empty form's. */
export function prefilledMcpForm(name: string): McpForm {
  return { ...EMPTY_MCP_FORM, name: MCP_NAME.test(name) ? name : "" };
}

/** The address of the page once the ask is read: the same view, with no key of the ask. */
export function withoutAddMcp(pathname: string, search: URLSearchParams): string {
  const rest = new URLSearchParams(search);
  for (const k of ADD_MCP_KEYS) rest.delete(k);
  const qs = rest.toString();
  return qs ? `${pathname}?${qs}` : pathname;
}

/** The body of `POST /api/integrations/mcp`. */
export function mcpBody(f: McpForm): Record<string, unknown> {
  const headers: Record<string, string> = {};
  if (f.headerName.trim() && f.headerValue.trim()) {
    headers[f.headerName.trim()] = f.headerValue.trim();
  }
  const scope = f.agentScope.split(",").map((s) => s.trim()).filter(Boolean);
  return {
    name: f.name.trim(),
    label: f.label.trim() || f.name.trim(),
    description: f.description.trim(),
    transport: "http-sse",
    url: f.url.trim(),
    headers,
    agent_scope: scope.length ? scope : ["*"],
    enabled: true,
    // F7 of the MCP-NC1 review: the switch goes out only when the admin ticked
    // it. Else the gateway keeps the stored switch of a server that exists,
    // and a new one gets off. A re-register with the read-only key of a server
    // that always confirms gets the gateway's 422, and the form shows it.
    ...(f.alwaysConfirmTouched ? { always_confirm: f.alwaysConfirm } : {}),
    // MCP-C2: always sent. A register is a full register, so a body with no
    // key turns it off.
    read_only_key: f.readOnlyKey,
  };
}

/**
 * Task 5189: the words of a permission refusal. An admin can change a grant
 * while this page is open. The page then reads the member's access again, so
 * each control shows what the member can do now.
 */
export const GRANT_CHANGED = "You no longer have permission to do this. The page now shows what you can do.";

/**
 * The words that every permission refusal carries (task 5189). A path that
 * does not read the access again shows only these, so it makes no promise.
 * A path that reads it again shows `GRANT_CHANGED` (`useGrantRefusal`).
 */
export const GRANT_REFUSED = "You no longer have permission to do this.";

/** The code that a permission refusal gets in the console (task 5189). */
export const GRANT_CHANGED_CODE = "grant_changed";

/**
 * True for a 403 of a permission check (task 5189). The gateway's checks say
 * "Forbidden: missing permission ...", or match `ROLE_REFUSAL`. A 403 with no
 * words is one too. A 403 with its own words, such as a locked platform key,
 * keeps them.
 */
export function isGrantRefusal(body: unknown, status: number): boolean {
  if (status !== 403) return false;
  const b = (body ?? {}) as { detail?: unknown; error?: unknown };
  if (b.detail === undefined || b.detail === null || b.detail === "") return !b.error;
  return typeof b.detail === "string" && (/^Forbidden\b/.test(b.detail) || ROLE_REFUSAL.test(b.detail));
}

/** The server's own words for a refusal, or a status line. */
export function refusalText(body: unknown, status: number): string {
  const b = (body ?? {}) as { detail?: unknown; error?: unknown };
  const d = b.detail;
  if (typeof d === "string" && d) return d;
  if (Array.isArray(d) && d.length) {
    const first = d[0] as { msg?: unknown };
    if (typeof first?.msg === "string") return first.msg;
  }
  if (d && typeof d === "object") {
    const o = d as { message?: unknown; code?: unknown };
    if (typeof o.message === "string" && o.message) return o.message;
    if (typeof o.code === "string" && o.code) return o.code.replace(/_/g, " ");
  }
  if (typeof b.error === "string" && b.error) return b.error;
  return `The request failed (${status}).`;
}

/** A refused disconnect, as a toast line and an optional link to the app. */
export function disconnectFailure(
  err: { code?: string; setupHref?: string; message?: string } | null,
  row: Pick<Connection, "owner" | "owning_app" | "setup_href">,
  viewer = "",
): { title: string; href: string | null } {
  if (err?.code === "member_connection") {
    return {
      title: managesLine(row, viewer),
      href: err.setupHref || row.setup_href,
    };
  }
  // `key_locked` and every other refusal: the server's own message.
  return { title: err?.message || "The request failed.", href: null };
}

// ── Labels, test words and the key cards ──────────────────────────────────

/** The row's name. The old Zoho key row says so, so it is not a second Zoho. */
export function rowLabel(row: Pick<Connection, "id" | "kind" | "provider" | "label">): string {
  if (row.kind === "api_key" && (row.provider === "zoho-crm" || row.id === "key:zoho-crm")) {
    return "Zoho CRM (old settings)";
  }
  // The gateway capitalises an unnamed provider ("Github"). The brand spelling wins.
  if (row.label.toLowerCase() === row.provider.toLowerCase()) return providerLabel(row.provider);
  return row.label;
}

const TEST_TEXT: Record<string, string> = {
  url_refused: `${productName()} cannot reach this address. Use a public https URL.`,
  timeout: "The server did not answer in time.",
  connect_failed: `${productName()} cannot connect to the server.`,
  unauthorized: "The server refused the stored header or sign-in.",
  server_error: "The server returned an error.",
  // Task 4625: the Test is a real MCP handshake.
  not_mcp: "The address answered, but not as an MCP server. Check the URL.",
  too_large: "The server's answer is too large to read.",
  redirect: "The server redirects. Use its final URL.",
  no_url: "This server has no URL.",
  stdio_unsupported: `${productName()} cannot test a stdio server.`,
  // WS-54 IN-8a: the stored OAuth token of the server has ended.
  token_expired: "The sign-in to this server has expired. Connect it again.",
  // LNK-4b part (d): the Test of a local connector reads its last poll. It calls nothing.
  link_source_down: `The ${programName()} polls, but TallyPrime is closed. Open TallyPrime on that computer.`,
  link_no_poll: `The ${programName()} has not polled in the last minute. Check that it runs on that computer.`,
  link_revoked: `The ${programName()} is not connected, or its connection ended. Connect it again from the ${programName()} on that computer.`,
  link_off: "Connecting a computer is not on for this organization.",
};

/** The toast line of an MCP test. A code never reaches the screen. */
export function testMessage(r: { ok: boolean; error: string | null; tools?: number | null }): string {
  if (r.ok) {
    if (typeof r.tools !== "number") return "The server answered.";
    return `The server answered with ${r.tools} tool${r.tools === 1 ? "" : "s"}.`;
  }
  return TEST_TEXT[r.error ?? ""] ?? "The test failed.";
}

/**
 * The tiles whose connection an app owns (D96.1), and the registry row that
 * stands for each one. Such a tile counts that row, of any kind, and never a
 * key row. Its panel links to the app and offers no key form. The gateway
 * mirror is `APP_OWNED_SERVICES` in `routes/integrations.py`.
 *
 * WhatsApp stays out on purpose. Its tile counts the numbers that
 * `/api/whatsapp/accounts` returns, and that read works for a member. The
 * registry read needs `admin:members:read`, so a member would see "Not set up".
 */
export const APP_OWNED_TILES: Record<
  string,
  { provider: string; owningApp: OwningApp; settingsHref: string }
> = {
  "zoho-crm": { provider: "zoho", owningApp: "crm", settingsHref: "/crm?tab=settings&section=setup" },
};

/** The entry of an app-owned tile, or undefined. An own key only, never "constructor". */
export function appOwnedTile(service: string): (typeof APP_OWNED_TILES)[string] | undefined {
  return Object.prototype.hasOwnProperty.call(APP_OWNED_TILES, service)
    ? APP_OWNED_TILES[service]
    : undefined;
}

/**
 * Whether the API keys view draws the tile of `service`. No app offers a person
 * a new WhatsApp connection (D241.14, QW-4). So the WhatsApp tile draws only
 * while the member holds a connected number, and its panel only disconnects.
 */
export function tileDrawn(service: string, configured: boolean): boolean {
  return service !== "whatsapp" || configured;
}

const LIVE: ReadonlySet<ConnectionStatus> = new Set(["connected", "configured"]);

/**
 * The rows that a tile may read. An app-owned tile reads the `registry`
 * source, so when the read model names that source in `unavailable`, the
 * tile gets `null` and the server's status stands. A key tile keeps the rows.
 */
export function rowsForTile(
  rows: readonly Connection[] | null,
  unavailable: readonly string[],
  service: string,
): readonly Connection[] | null {
  if (rows !== null && appOwnedTile(service) && unavailable.includes("registry")) return null;
  return rows;
}

/** The app's registry row for an app-owned tile, or null. */
export function appConnection(
  rows: readonly Connection[] | null,
  service: string,
): Connection | null {
  const owned = appOwnedTile(service);
  if (!owned || rows === null) return null;
  return rows.find((r) => r.provider === owned.provider && r.owning_app === owned.owningApp) ?? null;
}

/**
 * Whether the org holds a live connection for `service`: the app's row for an
 * app-owned tile, else a key row. `rows` is `null` when the read model could
 * not be read, and then the server's status stands.
 */
export function orgKeyConfigured(
  rows: readonly Connection[] | null,
  service: string,
  fallback: boolean,
): boolean {
  if (rows === null) return fallback;
  return rows.some((r) => ofTile(r, service) && LIVE.has(r.status));
}

/** Whether `row` is the row of a tile. The GitHub App gives an `oauth` row, and an old token a key row. */
function ofTile(row: Connection, service: string): boolean {
  const owned = appOwnedTile(service);
  if (owned) return row.provider === owned.provider && row.owning_app === owned.owningApp;
  if (row.provider !== service) return false;
  return row.kind === "api_key" || (service === "github" && row.kind === "oauth");
}

/** Whether the account of an app tile or of GitHub needs a new sign-in. */
export function accountNeedsReconnect(rows: readonly Connection[] | null, service: string): boolean {
  return rows !== null && rows.some((r) => ofTile(r, service) && r.status === "needs_reconnect");
}
