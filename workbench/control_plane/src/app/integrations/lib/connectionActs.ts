/**
 * FLOW-3 (`integrations_console.md` §3.11.2): one state and one act for an API
 * connection. The gateway computes the state (`attention`). This table gives
 * its chip, its line and its one button, and each surface reads this table:
 * the card, the Connected row, the side panel and the "Connect an API" dialog.
 *
 * ⚠️ No surface derives the state from `status` or `last_error`. A row with no
 * `attention`, as from an older gateway, gets no act here.
 */

import { productName } from "@/lib/brand";
import { connector } from "@/lib/connectors";

import { providerLabel } from "./providerLabel";

export const BOOKS_PROVIDER = "api:zoho_books";
/** API-11: the provider of the Salesforce connection. */
export const SALESFORCE_PROVIDER = "api:salesforce";

export const RECONNECT_LABEL = "Connect again";
export const ASK_ADMIN_LINE = "Ask an admin to connect it again.";

/** The T1 APIs that the console can start a sign-in for. */
export function hasConsent(provider: string): boolean {
  return provider === BOOKS_PROVIDER || provider === SALESFORCE_PROVIDER;
}

/**
 * The provider of a row in words. `api:` marks an API connection, and it is no
 * word for a member. ⚠️ Only the Integrations screens use this. The install
 * consent of an app keeps `providerLabel`, because there `github` and
 * `api:github` are two connections that must not read the same.
 */
export function sourceName(provider: string): string {
  if (!provider.startsWith("api:")) return providerLabel(provider);
  return connector(provider)?.label ?? providerLabel(provider.slice(4));
}

/** The label of a row. The gateway names an API that the company added "Api:Acme Erp". */
export function plainLabel(row: { provider: string; label: string }): string {
  return row.provider.startsWith("api:") ? row.label.replace(/^api:\s*/i, "") : row.label;
}

// ── What the gateway says ─────────────────────────────────────────────────

const STATES = ["none", "finishing", "reconnect", "more_access", "disconnected"] as const;
export type Attention = (typeof STATES)[number];

export interface Named {
  id: string;
  title: string;
}

/** The three keys of §3.11.3, as a list row and a status answer carry them. */
export interface AttentionKeys {
  attention?: Attention | null;
  reasons?: string[];
  missing?: { scopes: Named[]; operations: Named[] };
}

function named(v: unknown): Named[] {
  if (!Array.isArray(v)) return [];
  return v.flatMap((x) => {
    const o = (x && typeof x === "object" ? x : {}) as Record<string, unknown>;
    if (typeof o.id !== "string" || !o.id) return [];
    return [{ id: o.id, title: typeof o.title === "string" && o.title ? o.title : o.id }];
  });
}

/** A safe copy of the three keys. An unknown state reads as `null`. */
export function parseAttention(body: unknown): Required<AttentionKeys> {
  const b = (body && typeof body === "object" ? body : {}) as Record<string, unknown>;
  const m = (b.missing && typeof b.missing === "object" ? b.missing : {}) as Record<string, unknown>;
  return {
    attention: STATES.find((s) => s === b.attention) ?? null,
    reasons: Array.isArray(b.reasons) ? b.reasons.filter((r): r is string => typeof r === "string") : [],
    missing: { scopes: named(m.scopes), operations: named(m.operations) },
  };
}

// ── The table ─────────────────────────────────────────────────────────────

export type ActKind = "connect" | "finish" | "manage" | "again" | "more";

export interface Chip {
  label: string;
  /** A colour NAME of `statusAccent`. */
  color: string;
}

export interface ConnectionAct {
  kind: ActKind;
  /** The words of the button. */
  label: string;
  icon: string;
  /** True when the connection asks for this act. */
  asks: boolean;
  /** Null when there is no connection yet. */
  chip: Chip | null;
  /** Why it asks, or "". It holds no instruction, so each member can read it. */
  line: string;
}

type ActShape = Omit<ConnectionAct, "line">;

const CONNECT: ActShape = { kind: "connect", label: "Connect", icon: "LogIn", asks: false, chip: null };

const ACTS: Record<Attention, ActShape> = {
  none: { kind: "manage", label: "Manage", icon: "Settings2", asks: false, chip: { label: "Connected", color: "green" } },
  finishing: { kind: "finish", label: "Finish setup", icon: "LogIn", asks: true, chip: { label: "Not finished", color: "amber" } },
  reconnect: { kind: "again", label: RECONNECT_LABEL, icon: "LogIn", asks: true, chip: { label: "Needs reconnect", color: "amber" } },
  more_access: { kind: "more", label: "Give more access", icon: "LogIn", asks: true, chip: { label: "Needs more access", color: "amber" } },
  disconnected: { kind: "again", label: RECONNECT_LABEL, icon: "LogIn", asks: true, chip: { label: "Disconnected", color: "gray" } },
};

/** "Items", "Items and Bills", "Items, Bills and Contacts". */
function words(names: readonly string[]): string {
  return names.length < 2 ? (names[0] ?? "") : `${names.slice(0, -1).join(", ")} and ${names[names.length - 1]}`;
}

/** The reasons of a state, in the order in which one of them gives the line. */
const REASON_LINE: readonly [Attention, string, (label: string) => string][] = [
  ["finishing", "pick_organization", (l) => `The sign-in worked, but no ${l} organization is picked yet. Sign in again to pick one.`],
  ["reconnect", "token_refused", (l) => `${l} needs a new sign-in.`],
  ["reconnect", "template_unavailable", (l) => `${productName()} cannot load the setup of ${l}.`],
  ["reconnect", "operations_changed", (l) => `The actions of ${l} changed and need a new approval.`],
  ["reconnect", "connection_error", (l) => `${l} does not work now.`],
];

function lineOf(state: Attention, keys: Required<AttentionKeys>, label: string): string {
  if (state === "more_access") {
    const adds = words(keys.missing.scopes.map((s) => s.title));
    return adds ? `${label} needs new access for ${adds}. The rest keeps working.` : `${label} needs new access. The rest keeps working.`;
  }
  const hit = REASON_LINE.find(([s, code]) => s === state && keys.reasons.includes(code));
  if (hit) return hit[2](label);
  return state === "reconnect" ? `${label} does not work now.` : "";
}

/**
 * The state and the one act of a connection. *exists* is false for a provider
 * with no row. Null when the gateway names no state, so nothing is guessed.
 */
export function connectionAct(keys: AttentionKeys, label: string, exists = true): ConnectionAct | null {
  const read = parseAttention(keys);
  const state = read.attention;
  if (state === null) return null;
  if (state === "none" && !exists) return { ...CONNECT, line: "" };
  return { ...ACTS[state], line: lineOf(state, read, label) };
}

/** The act of a list row, or null for a row that is not an API connection. */
export function rowAct(row: AttentionKeys & { provider: string; label: string }): ConnectionAct | null {
  return row.provider.startsWith("api:") ? connectionAct(row, plainLabel(row)) : null;
}

/**
 * What a row that asks for an act offers this member: the button for a manager,
 * the words for each other member, else nothing. An API with no sign-in in the
 * console, such as one that the company added, gets no button that leads
 * nowhere, and no member is sent to an admin who has none.
 */
export function actOffer(row: AttentionKeys & { provider: string; label: string }, canManage: boolean): "button" | "ask" | null {
  if (!rowAct(row)?.asks) return null;
  if (!hasConsent(row.provider)) return null;
  return canManage ? "button" : "ask";
}

/** The status filter that holds an API row, so the pills count what the chips say. */
export function actBucket(row: AttentionKeys & { provider: string; label: string }): "connected" | "needs_reconnect" | "disconnected" | null {
  if (!rowAct(row)) return null;
  if (row.attention === "none") return "connected";
  return row.attention === "disconnected" ? "disconnected" : "needs_reconnect";
}
