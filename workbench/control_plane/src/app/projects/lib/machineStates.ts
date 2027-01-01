/**
 * The state of a machine on the Agents map and in the Machines panel
 * (MCAP-6b, task 7142, `agent_coordination.md` §3.12.19).
 *
 * The server decides the state (`machine_state.py`). This file reads it, picks
 * the rows and holds the words. Its one rule about time is `STOPPED_WINDOW_MS`,
 * the `LIVE_WINDOW` of the server, held equal by `test_machine_state.py`.
 *
 * ⚠️ `host` is untrusted display data of the machine, drawn as text. An answer
 * with no `states` or `machines` key means that `AGENT_MACHINE_STATE_ORGS`
 * leaves the organization out. Each part of this file then draws nothing.
 */
import type { LensModel, LensSession } from "./agentLenses";
import type { AgentMachine } from "./agentMachines";
import { NO_MACHINE_WORD, hostLabelMatches } from "./agentTree";
import { type MachineState, type MachineStateWord, words } from "./machineStateRows";
import { silentSince } from "./stoppedAgents";

export { type MachineState, type MachineStateWord, parseMachineStates } from "./machineStateRows";

const samePerson = (a: string, b: string): boolean => a.trim().toLowerCase() === b.trim().toLowerCase();

/** The state of one machine, by its member and its label: THE match of `hostLabelMatches`. */
export function stateOf(
  states: readonly MachineState[] | null | undefined,
  person: string,
  host: string | null | undefined,
): MachineState | null {
  return states?.find((s) => samePerson(s.person, person) && hostLabelMatches(s.host, host)) ?? null;
}

/** The machine of these sessions when it is down, else null. */
export function downOf(
  states: readonly MachineState[] | null | undefined,
  person: string,
  host: string | null | undefined,
): MachineState | null {
  const found = stateOf(states, person, host);
  return found?.state === "down" ? found : null;
}

export const downMachines = (states: readonly MachineState[] | null | undefined): MachineState[] =>
  (states ?? []).filter((s) => s.state === "down");

/** The server counts an agent as stopped when its last event is in this time before the silence (`machine_state.LIVE_WINDOW`). */
export const STOPPED_WINDOW_MS = 2 * 3_600_000;

type OnMachine = Pick<LensSession, "id" | "person" | "host" | "state" | "lastAt" | "pausedLimit" | "askedOf">;

/** An open question to a person: to the viewer (`you`), or to another member (`askedOf`). */
const asksPerson = (s: OnMachine): boolean => s.state === "you" || (s.askedOf ?? null) !== null;

/**
 * True for an agent that stopped with the machine *down*. An agent that went
 * quiet long before the outage did not. One that asks a person, that failed or
 * that a Claude limit paused did not either. A declared wait, such as a wait on
 * CI, still counts as work, as on the server (`machine_state._stopped`).
 */
export function stoppedWith(down: MachineState, s: OnMachine): boolean {
  if (s.state === "done" || s.state === "failed" || asksPerson(s) || s.pausedLimit) return false;
  const since = Date.parse(down.down_since ?? "");
  if (Number.isNaN(since)) return true;
  const last = Date.parse(s.lastAt ?? "");
  return !Number.isNaN(last) && last >= since - STOPPED_WINDOW_MS;
}

/** The agents that stopped with a machine that is down. Their cards draw muted, and they never leave the map. */
export function downSessionIds(states: readonly MachineState[] | null | undefined, sessions: readonly OnMachine[]): ReadonlySet<string> {
  const down = downMachines(states);
  if (down.length === 0) return NONE;
  return new Set(
    sessions.filter((s) => {
      const on = downOf(down, s.person, s.host);
      return on !== null && stoppedWith(on, s);
    }).map((s) => s.id),
  );
}

/** The agents on a machine that nobody uses. They are not live: Active leaves them out, and All draws them muted. A question to a person stays. */
export function asideSessionIds(states: readonly MachineState[] | null | undefined, sessions: readonly OnMachine[]): ReadonlySet<string> {
  const aside = (states ?? []).filter((m) => m.state === "not_in_use");
  if (aside.length === 0) return NONE;
  return new Set(sessions.filter((s) => !asksPerson(s) && stateOf(aside, s.person, s.host)).map((s) => s.id));
}
const NONE: ReadonlySet<string> = new Set();

/** The same map with no agent of *ids*. The phone and the strip read it, so they call no such agent live. */
export function withoutSessions(model: LensModel, ids: ReadonlySet<string>): LensModel {
  if (ids.size === 0) return model;
  const stays = (s: LensSession) => !ids.has(s.id);
  const people = model.people
    .map((p) => ({
      ...p,
      groups: p.groups
        .map((g) => ({ ...g, orch: g.orch && stays(g.orch) ? g.orch : null, sessions: g.sessions.filter(stays) }))
        .filter((g) => g.orch !== null || g.sessions.length > 0),
    }))
    .filter((p) => p.groups.length > 0);
  const sessions = model.sessions.filter(stays);
  return { ...model, people, sessions, byId: new Map(sessions.map((s) => [s.id, s])) };
}

/**
 * The same map, with the agents of *ids* marked as stopped. Each list keeps the
 * one object of a session. A stopped agent takes the quiet state, because its
 * last state (Working, or a wait on CI) ended with the machine. So no card, no
 * filter and no count of the map calls it live, and `stopped` gives its word.
 */
export function markStopped(model: LensModel, ids: ReadonlySet<string>): LensModel {
  if (ids.size === 0) return model;
  const byId = new Map(model.sessions.map((s) => [s.id, ids.has(s.id) ? { ...s, state: "idle" as const, ownState: "quiet" as const, wait: null, stopped: true as const } : s]));
  const marked = (s: LensSession): LensSession => byId.get(s.id) ?? s;
  return {
    ...model,
    byId,
    sessions: model.sessions.map(marked),
    people: model.people.map((p) => ({
      ...p,
      groups: p.groups.map((g) => ({ ...g, orch: g.orch && marked(g.orch), sessions: g.sessions.map(marked) })),
    })),
  };
}

/* ── The words ───────────────────────────────────────────────────────────── */

export const MACHINE_DOWN = "Down";
/** Only the agents say it, so the words claim less. */
export const MACHINE_SEEMS_DOWN = "Seems down";
export const SEE = "See";
export const NOT_IN_USE = "Not in use";
/** The words of the press. "Not in use" alone reads as a state. */
export const SET_ASIDE = "Mark as not in use";
export const USE_AGAIN = "Use again";
/** The list on the card of a machine that is down. The card moves nothing, so the words promise no move (FORGE-20). */
export const STOPPED_AGENTS = "Stopped agents";
export const STOPPED_AGENTS_COPY =
  "Open an agent to see its task. There you can release the task. You can also start the agent on another machine if it waits for your answer.";
export const NOT_IN_USE_COPY = "The machine then leaves the Active map. It comes back by itself when it works again.";
/** A row of "Not in use" with no button. */
export const COMES_BACK = "Comes back when it works again.";
export const USE_FAILED = "The machine did not change. Try again in a moment.";
export const WORKS_NOW = "Works now";

export const machineStateName = (m: Pick<MachineState, "host">): string => m.host ?? NO_MACHINE_WORD;

export const stoppedWords = (n: number): string => `${n} ${n === 1 ? "agent" : "agents"} stopped.`;

export const downWord = (m: MachineState): string => (m.source === "runs" ? MACHINE_SEEMS_DOWN : MACHINE_DOWN);

/** "Down since 11:30". With no time, "Down". */
export function downHead(m: MachineState, nowMs: number): string {
  const since = silentSince(m.down_since, new Date(nowMs));
  return since ? `${downWord(m)} since ${since}` : downWord(m);
}

/** "Down since 11:30. 13 agents stopped." */
export const machineDownWords = (m: MachineState, nowMs: number): string => `${downHead(m, nowMs)}. ${stoppedWords(m.agents)}`;

/**
 * One row for each machine. The server gives a shared server once for each
 * member with work on it, and one outage of it is one machine in the line.
 */
function eachMachineOnce(rows: readonly MachineState[]): MachineState[] {
  const found = new Map<string, MachineState>();
  rows.forEach((m, i) => {
    const key = m.host_kind === "server" && m.host ? m.host.trim().toLowerCase() : `#${i}`;
    const first = found.get(key);
    if (!first) return void found.set(key, m);
    const since = [first.down_since, m.down_since].filter((t): t is string => t !== null).sort()[0] ?? null;
    found.set(key, { ...first, agents: first.agents + m.agents, down_since: since, source: first.source === "report" ? first.source : m.source });
  });
  return [...found.values()];
}

/** The one line above the map, or null when no machine is down. */
export function downLine(rows: readonly MachineState[], nowMs: number): string | null {
  const down = eachMachineOnce(rows);
  if (down.length === 0) return null;
  if (down.length > 1) {
    const sure = down.every((m) => m.source === "report");
    const agents = down.reduce((sum, m) => sum + m.agents, 0);
    return `${down.length} machines ${sure ? "are" : "seem"} down. ${stoppedWords(agents)}`;
  }
  const m = down[0];
  const since = silentSince(m.down_since, new Date(nowMs));
  return `${machineStateName(m)} ${m.source === "runs" ? "seems" : "is"} down${since ? ` since ${since}` : ""}. ${stoppedWords(m.agents)}`;
}

/** "3 days", "5 hours", "12 minutes". */
export function longAge(seconds: number): string {
  const say = (n: number, unit: string) => `${n} ${unit}${n === 1 ? "" : "s"}`;
  const minutes = Math.max(1, Math.floor(seconds / 60));
  if (minutes < 60) return say(minutes, "minute");
  const hours = Math.floor(minutes / 60);
  return hours < 48 ? say(hours, "hour") : say(Math.floor(hours / 24), "day");
}

/** "Offline for 3 days", or "Offline" with no time. */
export function offlineFor(m: MachineState, nowMs: number): string {
  const at = Date.parse(m.silent_since ?? "");
  return Number.isNaN(at) ? "Offline" : `Offline for ${longAge(Math.max(0, nowMs - at) / 1000)}`;
}

/** The words of a row of the panel for a state with no health record. */
export function stateWords(m: MachineState, nowMs: number): string {
  if (m.state === "down") return machineDownWords(m, nowMs);
  if (m.state === "active") return `${WORKS_NOW}.`;
  return `${offlineFor(m, nowMs)}. No work.`;
}

/* ── The rows of the panel ───────────────────────────────────────────────── */

export interface PanelRow {
  /** The health record. Null for a machine that only its agents name. */
  record: AgentMachine | null;
  /** Null while the states are off, or for a record that no state matches. */
  state: MachineState | null;
}

const RANK: Record<MachineStateWord, number> = { down: 0, active: 1, resting: 2, not_in_use: 3 };

/**
 * The rows of the panel, and the closed group "Not in use". *records* come
 * sorted (`sortMachines`), and that order holds inside one state. With no
 * states, each record is a row, as before MCAP-6.
 */
export function panelRows(
  records: readonly AgentMachine[],
  states: readonly MachineState[] | null | undefined,
): { shown: PanelRow[]; notInUse: PanelRow[] } {
  const used = new Set<MachineState>();
  const rows: PanelRow[] = records.map((record) => {
    const state = stateOf(states, record.member_email, record.host_label);
    if (state) used.add(state);
    return { record, state };
  });
  // The agents with no machine name are no machine, so they make no row of their own.
  for (const state of states ?? []) if (!used.has(state) && state.host !== null) rows.push({ record: null, state });
  const rank = (r: PanelRow) => RANK[r.state?.state ?? "active"];
  const sorted = rows.map((r, i) => ({ r, i })).sort((a, b) => rank(a.r) - rank(b.r) || a.i - b.i).map((x) => x.r);
  return {
    shown: sorted.filter((r) => r.state?.state !== "not_in_use"),
    // A box that registered again has two records with one state. The group shows the machine once.
    notInUse: sorted.filter((r, i) => r.state?.state === "not_in_use" && sorted.findIndex((x) => x.state === r.state) === i),
  };
}

/** Only its person, or an admin, may set a machine aside. The route decides, and this hides a button that it refuses. */
export function maySetAside(m: MachineState, me: string | null | undefined, admin: boolean): boolean {
  if (m.host === null) return false;
  return admin || (Boolean(me) && samePerson(m.person, me ?? ""));
}

/**
 * What "See" opens. `panel`: the Machines panel, for more than one machine, and
 * only when it holds each of them, because a member reads only their own there.
 * Else the agents of the first machine that is down with an agent on this map.
 * `null`: nothing to open, so the line shows no button.
 */
export function seeTarget<T extends Pick<LensSession, "person" | "host">>(
  down: readonly MachineState[],
  panel: readonly MachineState[] | null | undefined,
  sessions: readonly T[],
): "panel" | T[] | null {
  if (down.length === 0) return null;
  const inPanel = down.every((m) => stateOf(panel, m.person, m.host) !== null);
  if (inPanel && down.length > 1) return "panel";
  for (const m of down) {
    const on = sessions.filter((s) => downOf([m], s.person, s.host));
    if (on.length > 0) return on;
  }
  return inPanel ? "panel" : null;
}

/* ── The act ─────────────────────────────────────────────────────────────── */

/** Sets one machine aside, or takes it back. Null when it worked, else the words of the failure. */
export async function setMachineInUse(m: Pick<MachineState, "person" | "host">, inUse: boolean): Promise<string | null> {
  try {
    const res = await fetch("/api/agent-machines/in-use", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ host: m.host, person: m.person, in_use: inUse }),
    });
    if (res.ok) return null;
    const body = (await res.json().catch(() => null)) as { detail?: { message?: unknown } } | null;
    return words(body?.detail?.message) ?? USE_FAILED;
  } catch {
    return USE_FAILED;
  }
}
