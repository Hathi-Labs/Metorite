// ── "Connected computers", as pure decisions (task 7328) ───────────────────
//
// The member's own list groups sign-ins by the computer that used them. It
// shows a computer only while an agent works there. All else folds into one
// line (owner, 2026-12-30: "only show what is actually live and running").
// `components/ConnectedComputers.tsx` and `AgentsView.tsx` only draw what this
// module decides, so `computers.test.ts` runs every rule in the node-env vitest.
//
// Two facts hold this together:
//
// - One sign-in is not one computer. The computers come from the runs of a
//   sign-in (`place.computers`), never from the name of the sign-in.
// - A sign-in that is not active still works until it expires or is revoked.
//   So each one is in a live row or in the fold. None is left out.
//
// ⚠️ A computer name is the claim of an agent. It groups and it prints. It is
// never a key for an act: each act names a connection id.

import { productName } from "@/lib/brand";
import { relativeTime } from "@/lib/taskCard";

import { AgentsError, agentHost, listMyAgents, revoke, type AgentConnection } from "./agents";
import { isBox } from "./box";
import { isRunnerToken, machineName, machinePairs, type ListItem, type MachineRows } from "./machinePair";

/** A sign-in with no use for this long folds. The server's `EDITOR_IDLE`. */
export const UNUSED_DAYS = 14;
const UNUSED_MS = UNUSED_DAYS * 24 * 60 * 60_000;

/** A computer is live when an agent worked there in this time. */
export const LIVE_MINUTES = 30;
const LIVE_MS = LIVE_MINUTES * 60_000;

export const NO_USE = "No use recorded";

/** The connections of one line of the list: one, or the two tokens of a machine. */
export function rowsOf(item: ListItem): AgentConnection[] {
  return "pair" in item ? [item.pair.agent, item.pair.runner] : [item.row];
}

export function itemKey(item: ListItem): string {
  return "pair" in item ? item.pair.agent.id : item.row.id;
}

/** The newest of some times, or `null`. A bad value counts as no time. */
function newest(times: readonly (string | null | undefined)[]): string | null {
  let best: string | null = null;
  for (const time of times) {
    if (!time || Number.isNaN(Date.parse(time))) continue;
    if (best === null || Date.parse(time) > Date.parse(best)) best = time;
  }
  return best;
}

/** The last use of a sign-in: its stamp, or a newer run of it. */
export function lastUse(row: AgentConnection): string | null {
  return newest([row.last_used_at, ...(row.place?.computers ?? []).map((c) => c.last_used_at)]);
}

function within(time: string | null, ms: number, now: number): boolean {
  return time !== null && now - Date.parse(time) <= ms;
}

function recent(time: string | null, now: number): boolean {
  return within(time, UNUSED_MS, now);
}

/** No use for two weeks. A sign-in made in that time is new, so it is not unused. */
export function isUnused(row: AgentConnection, now: number): boolean {
  return !recent(newest([lastUse(row), row.created_at]), now);
}

/** The agent program of a sign-in. */
export function programName(row: AgentConnection): string {
  if (isBox(row)) return "Box token";
  return row.place?.program?.trim() || row.client_name.trim() || agentHost(row);
}

/** The name of a machine or of a box. An editor sign-in has no name of a computer. */
function boxName(item: ListItem): string | null {
  if ("pair" in item) return machineName(item.pair);
  return isBox(item.row) ? agentHost(item.row) : null;
}

/** Each computer that a line used, newest first, one for each name. */
export function computersOf(item: ListItem): { name: string; lastUsed: string }[] {
  const byName = new Map<string, { name: string; lastUsed: string }>();
  for (const row of rowsOf(item)) {
    for (const c of row.place?.computers ?? []) {
      if (!c.name) continue;
      const key = c.name.toLowerCase();
      const held = byName.get(key);
      if (!held) byName.set(key, { name: c.name, lastUsed: c.last_used_at });
      else held.lastUsed = newest([held.lastUsed, c.last_used_at]) ?? held.lastUsed;
    }
  }
  return [...byName.values()].sort((a, b) => Date.parse(b.lastUsed) - Date.parse(a.lastUsed));
}

export interface ComputerRow {
  key: string;
  name: string;
  /** No agent named a computer, so the row has the name of the program. */
  byProgram: boolean;
  items: ListItem[];
  lastUsed: string | null;
  /** The newest sign-in was made then. A new one shows before its first use. */
  made: string | null;
  /** The sessions that work there now. */
  sessions: number;
  programs: string[];
}

export interface ComputerList {
  /** An agent works there now, or did in the last {@link LIVE_MINUTES} minutes. */
  live: ComputerRow[];
  /** Used in the last {@link UNUSED_DAYS} days, and not live. */
  quiet: ComputerRow[];
  /** The lines that nobody used for {@link UNUSED_DAYS} days. */
  unused: ListItem[];
}

/** An agent works there, or did a moment ago, or the sign-in is brand new. */
export function isLive(row: Pick<ComputerRow, "sessions" | "lastUsed" | "made">, now: number): boolean {
  return row.sessions > 0 || within(newest([row.lastUsed, row.made]), LIVE_MS, now);
}

function sessionsOf(item: ListItem, name: string | null): number {
  let n = 0;
  for (const row of rowsOf(item)) {
    for (const c of row.place?.computers ?? []) {
      if ((c.name?.toLowerCase() ?? null) === (name?.toLowerCase() ?? null)) n += c.sessions;
    }
  }
  return n;
}

/**
 * The live computers of the member, the quiet ones, then the unused lines. A
 * line that used two computers is in two rows. Each line is in at least one place.
 */
export function computerList(items: readonly ListItem[], now: number): ComputerList {
  const rows = new Map<string, ComputerRow>();
  const unused: ListItem[] = [];

  function add(
    key: string,
    name: string,
    byProgram: boolean,
    item: ListItem,
    lastUsed: string | null,
    sessions: number,
  ): void {
    const held = rows.get(key) ?? { key, name, byProgram, items: [], lastUsed: null, made: null, sessions: 0, programs: [] };
    held.items.push(item);
    held.lastUsed = newest([held.lastUsed, lastUsed]);
    // Only a sign-in with no use yet is new. An old PC of a new sign-in is not.
    if (rowsOf(item).every((row) => lastUse(row) === null)) {
      held.made = newest([held.made, ...rowsOf(item).map((row) => row.created_at)]);
    }
    held.sessions += sessions;
    for (const row of rowsOf(item)) {
      // A box names no program, and its row has the Box badge.
      const program = programName(row);
      if (!isBox(row) && !held.programs.includes(program)) held.programs.push(program);
    }
    rows.set(key, held);
  }

  for (const item of items) {
    if (rowsOf(item).every((row) => isUnused(row, now))) {
      unused.push(item);
      continue;
    }
    const named = computersOf(item).filter((c) => recent(c.lastUsed, now));
    // A use that is newer than each run names no computer. With one computer it
    // was there. With more, nobody knows which, so it gets its own row below.
    const stamp = newest(rowsOf(item).map((row) => row.last_used_at));
    // A run that named no computer explains the use, so it is not unplaced.
    const nameless = newest(
      rowsOf(item).flatMap((row) => (row.place?.computers ?? []).filter((c) => !c.name).map((c) => c.last_used_at)),
    );
    const unplaced =
      within(stamp, LIVE_MS, now) && ![nameless, ...named.map((c) => c.lastUsed)].some((t) => within(t, LIVE_MS, now));
    if (unplaced && named.length === 1) named[0].lastUsed = stamp ?? named[0].lastUsed;
    for (const c of named) {
      add(`c:${c.name.toLowerCase()}`, c.name, false, item, c.lastUsed, sessionsOf(item, c.name));
    }
    // Sessions that work now and named no computer must not drop out of sight.
    const loose = sessionsOf(item, null) > 0 || within(nameless, LIVE_MS, now) || (unplaced && named.length > 1);
    if (named.length > 0 && !loose) continue;
    const used = named.length > 0 ? newest([nameless, unplaced ? stamp : null]) : newest(rowsOf(item).map(lastUse));
    const box = boxName(item);
    if (box !== null) {
      add(`c:${box.toLowerCase()}`, box, false, item, used, sessionsOf(item, null));
    } else {
      const program = programName(rowsOf(item)[0]);
      add(`p:${program.toLowerCase()}`, program, true, item, used, sessionsOf(item, null));
    }
  }

  const rank = (r: ComputerRow) => (r.lastUsed ? Date.parse(r.lastUsed) : 0);
  const computers = [...rows.values()].sort(
    (a, b) => Number(b.sessions > 0) - Number(a.sessions > 0) || rank(b) - rank(a),
  );
  return {
    live: computers.filter((row) => isLive(row, now)),
    quiet: computers.filter((row) => !isLive(row, now)),
    unused,
  };
}

/** "Working now, 6 sessions", "Connected 5m ago", "Last used 2h ago" or "No use recorded". */
export function statusWords(
  row: Pick<ComputerRow, "sessions" | "lastUsed"> & Partial<Pick<ComputerRow, "made">>,
  now: number,
): string {
  if (row.sessions > 0) return `Working now, ${row.sessions} ${row.sessions === 1 ? "session" : "sessions"}`;
  const made = row.made ?? null;
  // The new sign-in is why the row is live, so the row says that.
  if (within(made, LIVE_MS, now) && !within(row.lastUsed, LIVE_MS, now)) {
    const since = relativeTime(made!, now);
    return since === "now" || since.startsWith("in ") ? "Connected just now" : `Connected ${since}`;
  }
  if (!row.lastUsed) return NO_USE;
  const ago = relativeTime(row.lastUsed, now);
  // A clock that is behind must not print "in 2m".
  return ago === "now" || ago.startsWith("in ") ? "Last used just now" : `Last used ${ago}`;
}

/** The count of sign-ins in the fold. The two tokens of a machine count as two. */
export function signInCount(items: readonly ListItem[]): number {
  return items.reduce((n, item) => n + rowsOf(item).length, 0);
}

export function signIns(n: number): string {
  return n === 1 ? "1 sign-in" : `${n} sign-ins`;
}

export function foldWords(n: number): string {
  return `${signIns(n)} not used for ${UNUSED_DAYS} days`;
}

/** The second line of the fold: how many rows it holds, of each kind. */
export function quietWords(quiet: number, unused: number): string {
  const said: string[] = [];
  if (quiet > 0) said.push(`${quiet} from the last ${UNUSED_DAYS} days`);
  if (unused > 0) said.push(foldWords(unused));
  return said.join(", ");
}

/** A list in words: "A", "A and B", "A, B and C". */
function andList(names: readonly string[]): string {
  return names.length < 2 ? (names[0] ?? "") : `${names.slice(0, -1).join(", ")} and ${names[names.length - 1]}`;
}

/**
 * What a Disconnect takes away beside the computer the member looks at.
 * *from* is the name of that row, or `null` for a press in the fold or on a
 * row with the name of a program. `null` when there is no other computer.
 */
export function disconnectNote(item: ListItem, from: string | null): string | null {
  const names = computersOf(item)
    .map((c) => c.name)
    .filter((name) => name.toLowerCase() !== from?.toLowerCase());
  if (names.length === 0) return null;
  const also = from === null ? "This sign-in was used on" : "This sign-in is also used on";
  const lose = names.length === 1 ? "It loses access too." : "Each of them loses access too.";
  return `${also} ${andList(names)}. ${lose}`;
}

// ── Remove all ─────────────────────────────────────────────────────────────

export interface RemovePlan {
  /** The ids to revoke. */
  send: AgentConnection[];
  /** Used again since the page loaded, so they stay. */
  kept: AgentConnection[];
  /** No longer in the list: revoked or expired already. */
  gone: AgentConnection[];
}

/**
 * Which of the *asked* rows to revoke, after a *fresh* read of the list. A
 * sign-in that was used since the page loaded stays, and so does its partner
 * on the same machine. It can only remove what the member saw and confirmed.
 */
export function removePlan(
  asked: readonly AgentConnection[],
  fresh: readonly AgentConnection[],
  quickStart: boolean,
  now: number,
): RemovePlan {
  const byId = new Map(fresh.map((row) => [row.id, row]));
  // The pairs of both reads. A first use can end the pair of a new machine
  // in the fresh list, and its partner must still stay with it.
  const pairs: MachineRows[] = [...machinePairs(asked, quickStart), ...machinePairs(fresh, quickStart)];
  const plan: RemovePlan = { send: [], kept: [], gone: [] };
  for (const loaded of asked) {
    const row = byId.get(loaded.id);
    if (!row) {
      plan.gone.push(loaded);
      continue;
    }
    const twins = pairs
      .filter((p) => p.agent.id === row.id || p.runner.id === row.id)
      .flatMap((p) => [p.agent.id, p.runner.id])
      .flatMap((id) => byId.get(id) ?? []);
    const before = lastUse(loaded);
    const after = lastUse(row);
    const usedSince = after !== null && (before === null || Date.parse(after) > Date.parse(before));
    if (usedSince || ![row, ...twins].every((twin) => isUnused(twin, now))) plan.kept.push(row);
    else plan.send.push(row);
  }
  return plan;
}

export interface RemoveResult {
  /** The ids that are off now. */
  off: string[];
  kept: AgentConnection[];
  failed: AgentConnection[];
  /** The list did not read, so nothing went out. */
  unread: boolean;
}

export const LIST_NOT_READ_ALL = `${productName()} could not read your list, so it removed nothing. Try again.`;

/** Read the list, then revoke each unused sign-in one after the other. */
export async function removeUnused(asked: readonly AgentConnection[], now: number = Date.now()): Promise<RemoveResult> {
  let fresh: Awaited<ReturnType<typeof listMyAgents>> = null;
  try {
    fresh = await listMyAgents();
  } catch (err) {
    if (!(err instanceof AgentsError) && !(err instanceof TypeError)) throw err;
  }
  if (!fresh) return { off: [], kept: [], failed: [], unread: true };
  const plan = removePlan(asked, fresh.connections, fresh.quickStart, now);
  const result: RemoveResult = { off: plan.gone.map((r) => r.id), kept: plan.kept, failed: [], unread: false };
  // The runner token of a machine goes first, as in the pair act (P7): with it
  // off, nothing starts on the machine if the second call fails.
  const runnerFirst = [...plan.send].sort((a, b) => Number(isRunnerToken(b)) - Number(isRunnerToken(a)));
  for (const row of runnerFirst) {
    try {
      await revoke(row.id, false);
      result.off.push(row.id);
    } catch {
      result.failed.push(row);
    }
  }
  return result;
}

/** What did not go, in words. `null` when every sign-in went. */
export function removeTrouble(result: RemoveResult): string | null {
  if (result.unread) return LIST_NOT_READ_ALL;
  const said: string[] = [];
  const failed = result.failed.length;
  if (failed > 0) {
    const names = andList([...new Set(result.failed.map((r) => (isBox(r) ? agentHost(r) : programName(r))))]);
    said.push(`${signIns(failed)} of ${names} ${failed === 1 ? "was" : "were"} not removed. Try again.`);
  }
  if (result.kept.length > 0) {
    const one = result.kept.length === 1;
    said.push(`${signIns(result.kept.length)} ${one ? "was" : "were"} used again, so ${one ? "it stays" : "they stay"}.`);
  }
  return said.length ? said.join(" ") : null;
}

/** The words of the "Remove all" dialog. */
export function removeAllCopy(n: number): { title: string; body: string } {
  return {
    title: `Remove ${signIns(n)}?`,
    body:
      `${n === 1 ? "It loses" : "Each one loses"} access at once. To use one again, connect it again. ` +
      "A sign-in that was used since this page loaded stays.",
  };
}
