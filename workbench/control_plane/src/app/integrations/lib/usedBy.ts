/**
 * What uses one connection (WS-54 IN-10a, `integrations_console.md` §3.7 rule 2).
 *
 * The gateway route `GET /integrations/connections/{id}/users` lists each app,
 * workflow and skill that names a connection. It names an item only when the
 * member may open it, and it counts the rest. With its flag off, it answers
 * `{available: false}`, and the sheet and the dialog stay as they were.
 *
 * This file holds every word and every decision. `ConnectionSheet` draws the
 * list, and `disconnectCopy` (`connections.ts`) puts the count in the dialog.
 * Fence: `usedBy.test.ts`.
 */

import type { Connection } from "./connections";

export type UserKind = "app" | "workflow" | "skill";

export const USER_KINDS: readonly UserKind[] = ["app", "workflow", "skill"];

export interface UsedByItem {
  kind: UserKind;
  id: string;
  name: string;
}

export type UserCounts = Record<UserKind, number>;

/** The answer of the route, read safely. `null` is "show nothing new". */
export interface ConnectionUsers {
  items: UsedByItem[];
  total: UserCounts;
  hidden: UserCounts;
}

/**
 * The cache key of the read of one connection. It starts with
 * `integrations:`, so a write that wakes the list wakes it too.
 */
export function usersKey(id: string): string {
  return `integrations:connections:${id}:users`;
}

/** The row kinds that carry a connection name: a registry row and an MCP row. */
export function hasUsersList(row: Pick<Connection, "kind">): boolean {
  return row.kind === "oauth" || row.kind === "mcp";
}

function counts(raw: unknown): UserCounts {
  const src = raw && typeof raw === "object" ? (raw as Record<string, unknown>) : {};
  const out: UserCounts = { app: 0, workflow: 0, skill: 0 };
  for (const k of USER_KINDS) {
    const v = src[k];
    out[k] = typeof v === "number" && Number.isInteger(v) && v > 0 ? v : 0;
  }
  return out;
}

/**
 * The answer of the route. `null` when the flag is off, when the row has no
 * list (a mailbox or a key), or when the shape is wrong. So `null` never
 * changes what the sheet or the dialog shows.
 */
export function parseConnectionUsers(raw: unknown): ConnectionUsers | null {
  if (!raw || typeof raw !== "object") return null;
  const body = raw as Record<string, unknown>;
  if (body.available !== true || body.listable !== true) return null;
  const items: UsedByItem[] = [];
  if (Array.isArray(body.items)) {
    for (const it of body.items) {
      if (!it || typeof it !== "object") continue;
      const { kind, id, name } = it as Record<string, unknown>;
      if (!USER_KINDS.includes(kind as UserKind)) continue;
      if (typeof id !== "string" || typeof name !== "string" || !name.trim()) continue;
      items.push({ kind: kind as UserKind, id, name: name.trim() });
    }
  }
  return { items, total: counts(body.total), hidden: counts(body.hidden) };
}

function totalOf(c: UserCounts): number {
  return c.app + c.workflow + c.skill;
}

function plural(n: number, word: string): string {
  return `${n} ${word}${n === 1 ? "" : "s"}`;
}

function joinAnd(parts: string[]): string {
  if (parts.length <= 1) return parts.join("");
  return `${parts.slice(0, -1).join(", ")} and ${parts[parts.length - 1]}`;
}

/**
 * The count sentence: "2 apps and 1 workflow stop working." A kind with no
 * user is left out, and skills come last. `null` when nothing uses it.
 */
export function stopLine(users: ConnectionUsers): string | null {
  const t = users.total;
  const parts: string[] = [];
  if (t.app > 0) parts.push(plural(t.app, "app"));
  if (t.workflow > 0) parts.push(plural(t.workflow, "workflow"));
  if (t.skill > 0) parts.push(plural(t.skill, "skill"));
  if (parts.length === 0) return null;
  return `${joinAnd(parts)} ${totalOf(t) === 1 ? "stops" : "stop"} working.`;
}

/** The line of the items that the member cannot open, or `null`. */
export function hiddenLine(users: ConnectionUsers): string | null {
  const n = totalOf(users.hidden);
  if (n === 0) return null;
  return `${n} more that you cannot open.`;
}

/** The names that the member may open, as the sheet lists them. */
export function itemLabel(item: UsedByItem): string {
  const kind = item.kind === "app" ? "App" : item.kind === "workflow" ? "Workflow" : "Skill";
  return `${item.name} (${kind})`;
}

/**
 * IN-10c: the names of the apps that the member may open, for the result card.
 * A workflow or a skill is left out, and a hidden item is never named. An empty
 * list changes nothing on the card.
 */
export function appNames(users: ConnectionUsers | null | undefined): string[] {
  if (!users) return [];
  return users.items.filter((i) => i.kind === "app").map((i) => i.name);
}

/** The state of the read of the users: dark, not back yet, failed, or answered. */
export type UsersStatus = "off" | "loading" | "error" | "ready";

/** What an API connection says when the list of its users is not known. */
export const USERS_UNREAD_LINE = "The list of what uses this connection did not load.";

/** The state of the cached read. `data` is `null` when the route is dark. */
export function usersStatus(res: {
  data?: ConnectionUsers | null;
  error: string | null;
}): UsersStatus {
  if (res.data) return "ready";
  if (res.error) return "error";
  return res.data === null ? "off" : "loading";
}

/** True when an API row must not claim "nothing stops": the read failed. A read still in flight shows main's words. */
export function usersUnknown(row: Pick<Connection, "provider" | "kind">, status?: UsersStatus): boolean {
  return (
    hasUsersList(row) && row.provider.startsWith("api:") && status === "error"
  );
}

/** The line of a connection that nothing uses. */
export const NO_USERS_LINE = "No app, workflow or skill uses this connection.";

/** What the sheet lists, in the shape of `UsedBySection` (`apiConnect.UsedBy`). */
export function usedByView(users: ConnectionUsers): { names: string[]; line: string; more: string | null } {
  return {
    names: users.items.map(itemLabel),
    line: stopLine(users) ?? NO_USERS_LINE,
    more: hiddenLine(users),
  };
}

/**
 * The words that the dialog adds before a disconnect. `null` when nothing
 * uses the connection, so the dialog asks with no list.
 */
export function disconnectUsersText(users: ConnectionUsers | null): string | null {
  if (!users) return null;
  const stops = stopLine(users);
  if (!stops) return null;
  const parts = [stops];
  if (users.items.length > 0) parts.push(`These stop: ${joinAnd(users.items.map((i) => i.name))}.`);
  const more = hiddenLine(users);
  if (more) parts.push(more);
  return parts.join(" ");
}
