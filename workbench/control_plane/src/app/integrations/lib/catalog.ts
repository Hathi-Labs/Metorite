// ── The catalog console (INT-UX, task 4698) ───────────────────────────────
//
// Spec: project-docs/specs/integrations_console.md §3.10.
//
// One card for one provider, over the one connector list (IN-11): its `rows`
// and its `mcp_catalog`. This file holds every decision and every word of the
// cards, so `catalog.test.ts` holds each rule. The components only draw.
//
// ⚠️ A card says "Connected" only when the gateway's answer proves it. An
// enabled MCP row reads `connected` before any consent, so the status alone
// never says it (§3.10.2).

import { connectorRows, mcpCatalog, type Connector, type McpCatalogEntry, type McpVariant } from "@/lib/connectors";
import { productName } from "@/lib/brand";

import { BOOKS_PROVIDER, SALESFORCE_PROVIDER, type Attention, type AttentionKeys } from "./connectionActs";
import {
  APP_LABEL,
  EMPTY_MCP_FORM,
  mcpName,
  mcpTestState,
  RULE_GOES_TOO,
  RULE_MAY_GO,
  testMessage,
  type Connection,
  type McpForm,
  type OwningApp,
  type RuleKnown,
} from "./connections";
import { guideKindOf, type GuideEntry, type GuideKind } from "./connectGuide";
import { isLinkRow } from "./connectorLink";
import { BC_KIND } from "./connectorPairing";
import { keyRowState, NO_KEY_NEEDED, SAVED_NOT_IN_CHAT } from "./honest";
import { operatorOnly, type KeyService } from "./keyServices";
import { KINDS, SERVICE_PARAM, viewHref, type CardKind, type KindFilter } from "./views";

// ── The cards ─────────────────────────────────────────────────────────────

export const KIND_LABEL: Record<CardKind, string> = {
  apps: "Apps",
  mcp: "MCP servers",
  apis: "APIs",
  onprem: "On-prem",
};

export interface CatalogCard {
  key: string;
  label: string;
  line: string;
  /** The vendor domain for the logo, or "" for the generic icon. */
  domain: string;
  aliases: readonly string[];
  kinds: CardKind[];
  mcp: McpCatalogEntry | null;
  /** The `api:` row of the connector list, for "Connect by API". */
  api: Connector | null;
  /** A row whose connect flow an app owns, such as a mailbox. */
  app: Connector | null;
  /** A row whose key the key panel takes, such as Apollo.io. */
  key_row: Connector | null;
  /** A service that only the key list holds, such as SMTP or an API that the company added. */
  service: KeyService | null;
  /** CONN-10c: a system on an office computer. Connect opens the guide of this kind. */
  guide: GuideKind | null;
}

/** The generic "Another system" row. The custom server card stands for it. */
const GENERIC_MCP_ROW = "mcp";

/** The logo domain of a `rows` entry that has no catalog entry. */
const ROW_DOMAIN: Record<string, string> = {
  whatsapp: "whatsapp.com",
  zoho: "zoho.com",
  github: "github.com",
  "api:zoho_books": "zoho.com",
  "api:salesforce": "salesforce.com",
  google_calendar: "calendar.google.com",
  outlook_calendar: "outlook.office.com",
  google_drive: "drive.google.com",
  apollo: "apollo.io",
  google_maps: "google.com",
  instantly: "instantly.ai",
  serpapi: "serpapi.com",
  apify: "apify.com",
  anymailfinder: "anymailfinder.com",
  google_sheets: "sheets.google.com",
};

function isApiRow(row: Connector): boolean {
  return row.id.startsWith("api:");
}

/** A key that the console itself stores, through the key panel. */
function isKeyRow(row: Connector): boolean {
  return row.signin === "key" && row.owning_app === "console";
}

function emptyCard(key: string, label: string, line: string, domain: string): CatalogCard {
  return {
    key,
    label,
    line,
    domain,
    aliases: [],
    kinds: [],
    mcp: null,
    api: null,
    app: null,
    key_row: null,
    service: null,
    guide: null,
  };
}

function addKind(card: CatalogCard, kind: CardKind): void {
  if (!card.kinds.includes(kind)) card.kinds.push(kind);
}

/**
 * Every card, one for one provider. A catalog entry with a `connector` joins
 * the row of that provider, so Salesforce shows one card with both ways
 * (task 4670). A card that holds an MCP entry takes its name and its line.
 */
export function buildCards(
  rows: readonly Connector[] = connectorRows(),
  catalog: readonly McpCatalogEntry[] = mcpCatalog(),
  guides: readonly GuideEntry[] = [],
): CatalogCard[] {
  const cards: CatalogCard[] = [...onPremCards(guides)];
  const byRow = new Map<string, CatalogCard>();
  for (const entry of catalog) {
    const card = emptyCard(`mcp:${entry.id}`, entry.label, entry.line, entry.domain);
    card.mcp = entry;
    card.aliases = entry.aliases;
    addKind(card, "mcp");
    cards.push(card);
    if (entry.connector) byRow.set(entry.connector, card);
  }
  for (const row of rows) {
    if (row.id === GENERIC_MCP_ROW) continue;
    let card = byRow.get(row.id);
    if (!card) {
      card = emptyCard(row.id, row.label, row.unlocks, ROW_DOMAIN[row.id] ?? "");
      cards.push(card);
    }
    if (isApiRow(row)) {
      card.api = row;
      addKind(card, "apis");
    } else if (isKeyRow(row)) {
      card.key_row = row;
      addKind(card, "apis");
    } else {
      card.app = row;
      addKind(card, "apps");
    }
  }
  return cards.sort((a, b) => a.label.localeCompare(b.label));
}

/** The service of a connector row in the key list, or null. The service ids use hyphens. */
export function serviceOf(row: Connector): string | null {
  if (row.id === "zoho") return "zoho-crm";
  if (row.id === "whatsapp" || row.id === "github") return row.id;
  return isKeyRow(row) ? row.id.replace(/_/g, "-") : null;
}

/** INT-SHAPE rung 2: a card for each service that the connector list does not hold, so Browse loses none. */
export function withKeyServices(cards: readonly CatalogCard[], services: readonly KeyService[]): CatalogCard[] {
  const held = new Set(cards.flatMap((c) => [c.app, c.key_row].flatMap((r) => (r ? (serviceOf(r) ?? []) : []))));
  const extra = services
    // A service that only the operator sets has no act here. Its address still opens it.
    .filter((s) => !held.has(s.service) && !operatorOnly(s))
    .map((s) => {
      const card = emptyCard(`key:${s.service}`, s.label, s.description, s.domain ?? "");
      card.service = s;
      addKind(card, "apis");
      return card;
    });
  return [...cards, ...extra].sort((a, b) => a.label.localeCompare(b.label));
}

// ── The systems on an office computer (CONN-10c, task 6331) ────────────────

/** The words of each on-prem card. The search finds a card by its name or an alias. */
const ON_PREM: Record<GuideKind, { label: string; line: string; domain: string; aliases: string[] }> = {
  tally: {
    label: "Tally",
    line: "Reads your TallyPrime books through a program on an office computer.",
    domain: "tallysolutions.com",
    aliases: ["TallyPrime", "Tally Prime", "Tally ERP"],
  },
  [BC_KIND]: {
    label: "Business Central (on-premises)",
    line: "Reads Business Central on your own server through a program on an office computer.",
    domain: "dynamics.microsoft.com",
    aliases: ["Business Central", "Dynamics 365 Business Central", "Dynamics NAV", "Navision"],
  },
};

/**
 * One card for each guide that the page offers. The page passes `guideEntries`,
 * so a card shows only while `LINK_CONNECTOR_ORGS` and `CONNECT_GUIDE_ORGS`
 * hold the org, for a member with `integrations:manage`. No entry, no card.
 */
export function onPremCards(guides: readonly GuideEntry[]): CatalogCard[] {
  return guides.map((g) => {
    const words = ON_PREM[g.kind];
    const card = emptyCard(`onprem:${g.kind}`, words.label, words.line, words.domain);
    card.aliases = words.aliases;
    card.guide = g.kind;
    addKind(card, "onprem");
    return card;
  });
}

/** CONN-10c: the button of an on-prem card. */
export const ON_PREM_BUTTON = "Connect";

// ── The search ────────────────────────────────────────────────────────────

const fold = (s: string) => s.toLowerCase().replace(/\s+/g, " ").trim();
const squash = (s: string) => s.toLowerCase().replace(/[^a-z0-9]/g, "");

/** 0 for no match. A name match ranks over an alias, and an alias over the line. */
export function matchRank(card: CatalogCard, query: string): number {
  const q = fold(query);
  if (!q) return 1;
  const compact = squash(q);
  const names = [card.label, ...card.aliases];
  for (const [i, name] of names.entries()) {
    if (fold(name).includes(q) || (compact && squash(name).includes(compact))) return i === 0 ? 3 : 2;
  }
  return fold(card.line).includes(q) ? 1 : 0;
}

/** The cards that match, best first, then by name. */
export function searchCards(cards: readonly CatalogCard[], query: string): CatalogCard[] {
  return cards
    .map((card) => ({ card, rank: matchRank(card, query) }))
    .filter((x) => x.rank > 0)
    .sort((a, b) => b.rank - a.rank || a.card.label.localeCompare(b.card.label))
    .map((x) => x.card);
}

/**
 * The card under one filter. "MCP servers" shows only the MCP way, and "APIs"
 * only the API and the key way, each with the line of that way. The other
 * filters show one card with each way (§3.10.2).
 */
export function narrowCard(card: CatalogCard, kind: KindFilter): CatalogCard {
  if (kind === "mcp") return { ...card, api: null, app: null, key_row: null };
  if (kind === "apis") return { ...card, mcp: null, app: null, line: (card.api ?? card.key_row)?.unlocks ?? card.line };
  return card;
}

export function filterKind(cards: readonly CatalogCard[], kind: KindFilter): CatalogCard[] {
  return kind === "all" ? [...cards] : cards.filter((c) => c.kinds.includes(kind));
}

/**
 * The pills, each with its count over the searched cards. An empty kind hides,
 * but the active one stays, so a search never takes away the way back.
 */
export function kindPills(cards: readonly CatalogCard[], active: KindFilter = "all"): { id: KindFilter; label: string; count: number }[] {
  return [
    { id: "all", label: "All", count: cards.length },
    ...KINDS
      .map((k) => ({ id: k, label: KIND_LABEL[k], count: filterKind(cards, k).length }))
      .filter((p) => p.count > 0 || p.id === active),
  ];
}

// ── The server names of a catalog entry ───────────────────────────────────

/** The server name that one variant fills in (§3.10.3). */
export function serverName(entry: McpCatalogEntry, variant: McpVariant): string {
  return variant.id === entry.variants[0].id ? entry.id : `${entry.id}-${variant.id}`;
}

export function serverNames(entry: McpCatalogEntry): string[] {
  return entry.variants.map((v) => serverName(entry, v));
}

// ── The state of a card ───────────────────────────────────────────────────

export type CardState = "connected" | "needs_reconnect" | "configured" | "saved" | "no_key" | "untested" | "failed" | "added" | "more_access" | "finishing" | "disconnected";

/** The order of the states of a card with more than one row. */
const STATE_ORDER: readonly CardState[] = [
  "connected", "finishing", "needs_reconnect", "more_access", "failed", "untested", "configured", "saved", "no_key", "added", "disconnected",
];

/** An enabled server with no proof. It says the word of its row in Connected. */
function unproven(row: Connection): CardState {
  const test = mcpTestState(row);
  return test === "untested" || test === "failed" ? test : "added";
}

export const ADDED_LABEL = "Added";

/**
 * A server that asks for a sign-in and never had one. It is added, and not
 * "reconnect": the sheet of Connected offers Connect for it too (`mcpConnect`).
 */
function neverSignedIn(row: Connection): boolean {
  return row.last_error === "needs_signin" && !(row.acts_as ?? "").trim();
}

/**
 * One MCP row of an entry. `oauth` kinds are connected only with `acts_as`. A
 * key server is connected only after a Test that passed.
 */
export function mcpRowState(entry: McpCatalogEntry, row: Connection, tested: ReadonlySet<string>): CardState {
  if (row.status === "needs_reconnect") return neverSignedIn(row) ? "added" : "needs_reconnect";
  if (entry.signin === "key") {
    const passed = tested.has(mcpName(row) ?? "") || mcpTestState(row) === "passed";
    return row.status === "connected" && passed ? "connected" : unproven(row);
  }
  return row.status === "connected" && (row.acts_as ?? "").trim() ? "connected" : unproven(row);
}

/**
 * The state of a server in "Your servers". The status alone never says
 * Connected: a consent does, or a Test that passed.
 */
export function serverState(row: Connection, tested: ReadonlySet<string> = new Set()): CardState {
  if (row.status === "needs_reconnect") return neverSignedIn(row) ? "added" : "needs_reconnect";
  if (row.status === "disconnected") return "disconnected";
  if (row.status !== "connected") return "added";
  const passed = tested.has(mcpName(row) ?? "") || mcpTestState(row) === "passed";
  return (row.acts_as ?? "").trim() || passed ? "connected" : unproven(row);
}

/**
 * A server whose sign-in waits. It can connect, nobody signed in yet, and
 * something says that it needs a sign-in: its own answer, or an OAuth card. A
 * custom server with no key may need no sign-in at all.
 */
export function waitsForSignin(
  row: Connection,
  tested: ReadonlySet<string> = new Set(),
  catalog: readonly McpCatalogEntry[] = mcpCatalog(),
): boolean {
  if (!row.can_connect || serverState(row, tested) === "connected") return false;
  if (row.status === "needs_reconnect" || row.last_error === "needs_signin") return true;
  const name = mcpName(row) ?? "";
  return catalog.some((e) => e.signin !== "key" && serverNames(e).includes(name));
}

/** True for a server of a card whose sign-in takes the company's own app. */
export function usesOwnApp(name: string, catalog: readonly McpCatalogEntry[] = mcpCatalog()): boolean {
  return catalog.some((e) => e.signin === "oauth_own_app" && serverNames(e).includes(name));
}

/**
 * The Tests that passed on this page. An add or a failed Test drops the name,
 * so an old pass never proves a new token (verify of task 4698).
 */
export function withTest(prev: ReadonlySet<string>, name: string, passed: boolean): ReadonlySet<string> {
  const next = new Set(prev);
  if (passed) next.add(name);
  else next.delete(name);
  return next;
}

/** The first variant whose server name the org does not use yet, else the first. */
export function freeVariant(entry: McpCatalogEntry, existing: readonly string[]): McpVariant {
  return entry.variants.find((v) => !existing.includes(serverName(entry, v))) ?? entry.variants[0];
}

/** The MCP rows of the org that belong to an entry. */
export function entryRows(entry: McpCatalogEntry, rows: readonly Connection[]): Connection[] {
  const names = new Set(serverNames(entry));
  return rows.filter((r) => r.kind === "mcp" && names.has(mcpName(r) ?? ""));
}

/** The rows of an app or an API connector of the connector list. */
function connectorRowsOf(row: Connector, rows: readonly Connection[]): Connection[] {
  if (row.id === "mailbox") return rows.filter((r) => r.kind === "mailbox");
  if (row.id === "whatsapp") return rows.filter((r) => r.kind === "whatsapp");
  return rows.filter((r) => r.kind !== "mcp" && r.provider === row.id);
}

function appRowState(row: Connection): CardState {
  if (row.status === "connected" || row.status === "configured") return row.status;
  return row.status === "needs_reconnect" ? "needs_reconnect" : "added";
}

/** The state of an API way, by the state that the gateway names (FLOW-3). */
const API_STATE: Record<Attention, CardState> = {
  none: "connected",
  finishing: "finishing",
  reconnect: "needs_reconnect",
  more_access: "more_access",
  disconnected: "disconnected",
};

/**
 * What the gateway says of the API way of a card, or null when no connection
 * exists. The status answer wins over the list row, because only it knows
 * `finishing` (§3.11.2). A member who does not manage has only the row.
 */
export function cardApiKeys(
  card: CatalogCard,
  rows: readonly Connection[] | null,
  status: (AttentionKeys & { status: string | null }) | null | undefined,
): AttentionKeys | null {
  if (!card.api) return null;
  if (status) return status.status === null && status.attention !== "finishing" ? null : status;
  return connectorRowsOf(card.api, rows ?? [])[0] ?? null;
}

/**
 * The state chip of a card, or null for none. `rows` is null for a member who
 * cannot read the org rows (`admin:members:read`), and then no card shows one.
 */
export function cardState(
  card: CatalogCard,
  rows: readonly Connection[] | null,
  tested: ReadonlySet<string> = new Set(),
  apiKeys: AttentionKeys | null = cardApiKeys(card, rows, null),
): CardState | null {
  if (rows === null) return null;
  const states: CardState[] = [];
  if (card.mcp) states.push(...entryRows(card.mcp, rows).map((r) => mcpRowState(card.mcp!, r, tested)));
  if (apiKeys?.attention) states.push(API_STATE[apiKeys.attention]);
  if (card.app) states.push(...connectorRowsOf(card.app, rows).map(appRowState));
  if (card.key_row) {
    const service = card.key_row.id.replace(/_/g, "-");
    states.push(...rows.filter((r) => r.kind === "api_key" && r.provider === service && r.status !== "disconnected").map(appRowState));
  }
  if (card.service?.configured) {
    const { word } = keyRowState(card.service);
    states.push(word === SAVED_NOT_IN_CHAT ? "saved" : word === NO_KEY_NEEDED ? "no_key" : "configured");
  }
  if (card.guide) {
    const mine = rows.filter((r) => isLinkRow(r) && r.status !== "disconnected" && guideKindOf(r) === card.guide);
    states.push(...mine.map(appRowState));
  }
  return STATE_ORDER.find((s) => states.includes(s)) ?? null;
}

// ── The ways of a card ────────────────────────────────────────────────────

export type ApiWay = "open" | "off" | "waiting" | "unknown";

/**
 * The way from one read of an API status route: `status` is undefined while it
 * loads, and null for a 404 or a 403, which means off. A failed read means
 * unknown, so the card never calls a broken read "not on".
 */
export function apiWay(status: unknown, failed: boolean = false): ApiWay {
  if (status === undefined) return failed ? "unknown" : "waiting";
  return status === null ? "off" : "open";
}

export const MCP_BUTTON = "Connect";
export const MCP_BESIDE_API_BUTTON = "Connect by MCP";
export const MCP_BESIDE_API_LINE = "The chat can use it.";
export const API_BUTTON = "Connect by API";
export const WAY_OFF_LINE = "Connecting by API is not on yet for your company.";
export const WAY_UNKNOWN_LINE = "The API sign-in cannot be checked now. Reload the page to try again.";

export interface CardLink {
  label: string;
  href: string;
  /** The service whose key panel opens over the page. Absent for a link into an app. */
  service?: string;
}

function panelLink(service: string, label: string): CardLink {
  return { label, service, href: viewHref("browse", { [SERVICE_PARAM]: service }, true) };
}

/**
 * The way of a row that an app or the key panel owns. `service` opens that panel. A connected row
 * offers to open or manage it, and never to connect it again (INT-SHAPE).
 */
export function appLink(row: Connector, connected = false): CardLink {
  const go = (app: string, href: string) => ({ label: `${connected ? "Open" : "Connect in"} ${app}`, href });
  if (row.id === "mailbox") return go("Email", connected ? "/email" : "/email?connect=1");
  if (row.id === "zoho") return go("CRM", "/crm?tab=settings&section=setup");
  // No page sends a member into the WhatsApp app (D241.18).
  if (row.id === "whatsapp") return panelLink("whatsapp", "Manage numbers");
  if (row.id === "github") return panelLink("github", connected ? "Manage" : "Set up");
  if (row.owning_app === "calendar") return go("Calendar", "/calendar?settings=1");
  if (row.owning_app === "knowledge") return go("Knowledge", "/knowledge/sources");
  const app = APP_LABEL[row.owning_app as OwningApp] ?? "Integrations";
  return { label: `Open in ${app}`, href: viewHref("connections", {}, true) };
}

/** The key panel of a key row. */
export function keyLink(row: Connector, connected = false, service: KeyService | null = null): CardLink {
  const label = service && operatorOnly(service) ? "Details" : connected ? "Manage key" : "Add a key";
  return panelLink(serviceOf(row) ?? row.id, label);
}

/** The key panel of a card that only the key list holds. An API with no key has nothing to add. */
export function serviceLink(s: KeyService): CardLink {
  const keyed = (s.env_vars?.length ?? 0) > 0;
  return panelLink(s.service, !keyed ? "Open" : s.configured ? "Manage key" : "Add a key");
}

export function apiProviders(card: CatalogCard): "salesforce" | "zoho_books" | null {
  if (card.api?.id === SALESFORCE_PROVIDER) return "salesforce";
  if (card.api?.id === BOOKS_PROVIDER) return "zoho_books";
  return null;
}

// ── The connect panel of an MCP card (§3.10.4) ────────────────────────────

export const SIGNIN_LINE: Record<McpCatalogEntry["signin"], string> = {
  oauth: "You sign in with your own account after the add. The assistant then acts as you for your company.",
  oauth_own_app:
    "Your company makes its own app at the provider. The next step takes the client ID and the secret of that app.",
  key: "You paste a token from your account. It is stored encrypted and never shown again.",
};

export const SIGNIN_OFF = (label: string) =>
  `Signing in to ${label} is not on yet for your company. Ask your ${productName()} contact.`;

export const NOT_CONNECTED_YET =
  "The server is added, but its sign-in is not on yet for your company. You can remove it.";

export const REPLACED_NOT_CONNECTED =
  "The server is replaced, but its sign-in is not on yet for your company. Open Connected to manage it.";

/** The words of the confirm before the panel removes the server that it added. */
/**
 * The confirm of the panel's remove. Task 5189: the remove deletes the access
 * rule of the server too. The panel does not read the rules, so the default
 * line says that a rule may go.
 */
export function removeCopy(
  name: string,
  rule: RuleKnown = "unknown",
): { title: string; body: string; confirmLabel: string } {
  const line = rule === "ruled" ? RULE_GOES_TOO : rule === "unknown" ? RULE_MAY_GO : "";
  return {
    title: `Remove the server ${name}?`,
    body: `The assistant loses its tools. Its address and its saved header are deleted.${line ? ` ${line}` : ""}`,
    confirmLabel: "Remove the server",
  };
}

/**
 * The server address from the address of the member's own service, or null when it is no
 * https address of a host. A page of the service is fine: only its host counts. A port is
 * refused here too, because the gateway calls an MCP server on port 443 only. The host ends
 * in a name, so a version number such as 19.4 is no address.
 */
export function ownServerUrl(entry: McpCatalogEntry, typed: string): string | null {
  const text = typed.trim();
  if (!entry.own_address || !text || /\s/.test(text)) return null;
  let url: URL;
  try {
    url = new URL(/^[a-z][a-z0-9+.-]*:\/\//i.test(text) ? text : `https://${text}`);
  } catch {
    return null;
  }
  if (url.protocol !== "https:" || url.username || url.password || url.port || !/[^.]\.[a-z][a-z0-9-]*$/.test(url.hostname)) return null;
  return `https://${url.hostname}${entry.own_address.path}`;
}

/** The line under the address field: the address that the add uses, or what to type. */
export function ownAddressLine(entry: McpCatalogEntry, typed: string): string {
  const url = ownServerUrl(entry, typed);
  if (url) return `The server address is ${url}.`;
  const own = entry.own_address;
  if (!own) return "";
  return typed.trim()
    ? `Type the https address with no port, such as ${own.placeholder}.`
    : `Type the address that you open in the browser. The server is at that address plus ${own.path}.`;
}

/** The form that a card fills in. The member types the token, and the address of an own service. */
export function cardForm(entry: McpCatalogEntry, variant: McpVariant, token: string, address = ""): McpForm {
  const clean = token.trim();
  const prefix = entry.header?.prefix ?? "";
  // A pasted value that already holds the prefix keeps one copy of it.
  const value = clean && prefix && !clean.toLowerCase().startsWith(prefix.trim().toLowerCase() + " ")
    ? `${prefix}${clean}`
    : clean;
  return {
    ...EMPTY_MCP_FORM,
    name: serverName(entry, variant),
    label: entry.variants.length > 1 && variant.id !== entry.variants[0].id
      ? `${entry.label} (${variant.label})`
      : entry.label,
    description: entry.line,
    url: entry.own_address ? (ownServerUrl(entry, address) ?? "") : variant.url,
    headerName: entry.signin === "key" ? (entry.header?.name ?? "") : "",
    headerValue: entry.signin === "key" ? value : "",
  };
}

/** The next step after a Test that failed, by its code. */
const NEXT_STEP: Record<string, string> = {
  unauthorized: "Check the token and its rights. Then change it.",
  token_expired: "Connect it again.",
  url_refused: "Use the address of the vendor page.",
  connect_failed: "Try again. If it fails again, check the vendor status page.",
  timeout: "Try again in a minute.",
  server_error: "Try again later.",
  not_mcp: "Check the address on the vendor page.",
  redirect: "Use the final address of the server.",
  too_large: "Ask the vendor for a smaller tool list.",
};

/** The codes that an address with no MCP server gives. */
const NO_SERVER: ReadonlySet<string> = new Set(["not_mcp", "redirect", "connect_failed", "url_refused"]);

/** The result line of a Test: what happened, then what to do next. */
export function testOutcome(
  r: { ok: boolean; error: string | null; tools?: number | null },
  entry: McpCatalogEntry | null = null,
): string {
  if (r.ok) {
    return typeof r.tools === "number"
      ? `Connected. The server answered with ${r.tools} tool${r.tools === 1 ? "" : "s"}.`
      : "Connected. The server answered.";
  }
  if (entry?.own_address && NO_SERVER.has(r.error ?? "")) {
    return `No MCP server answered at this address. Check the address. ${entry.own_address.needs}`;
  }
  return `${testMessage(r)} ${NEXT_STEP[r.error ?? ""] ?? "Check the settings, then try again."}`;
}

/** The address of Connected that opens one server, and its sign-in when asked. */
export function serverHref(name: string, signin: boolean, ownApp: boolean = false): string {
  const extra: Record<string, string> = { server: name };
  if (signin) extra.signin = "1";
  if (signin && ownApp) extra.own = "1";
  return viewHref("connections", extra, true);
}
