/**
 * The state of a machine on the Agents map and in the Machines panel
 * (MCAP-6b, task 7142, `agent_coordination.md` §3.12.19).
 *
 * The server decides the state (`machine_state.py`). This file reads it, picks
 * the rows and holds the words. It holds no rule about time or silence.
 *
 * ⚠️ `host` is untrusted display data of the machine, drawn as text. An answer
 * with no `states` or `machines` key means that `AGENT_MACHINE_STATE_ORGS`
 * leaves the organization out. Each part of this file then draws nothing.
 */
import type { LensSession } from "./agentLenses";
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

/** The sessions on a machine that is down. Their cards draw muted, and they never leave the map. */
export function downSessionIds(
  states: readonly MachineState[] | null | undefined,
  sessions: readonly Pick<LensSession, "id" | "person" | "host" | "state">[],
): ReadonlySet<string> {
  const down = downMachines(states);
  if (down.length === 0) return NONE;
  return new Set(sessions.filter((s) => s.state !== "done" && downOf(down, s.person, s.host)).map((s) => s.id));
}
const NONE: ReadonlySet<string> = new Set();

/* ── The words ───────────────────────────────────────────────────────────── */

export const MACHINE_DOWN = "Down";
/** Only the agents say it, so the words claim less. */
export const MACHINE_SEEMS_DOWN = "Seems down";
export const SEE = "See";
export const NOT_IN_USE = "Not in use";
/** The words of the press. "Not in use" alone reads as a state. */
export const SET_ASIDE = "Mark as not in use";
export const USE_AGAIN = "Use again";
export const MOVE_WORK = "Move its work";
export const MOVE_WORK_COPY =
  "Open an agent to see its task. There you can release the task. You can also start the agent on another machine if it waits for your answer.";
export const NOT_IN_USE_COPY = "The machine then leaves the map. It comes back by itself when it works again.";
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

/** The one line above the map, or null when no machine is down. */
export function downLine(down: readonly MachineState[], nowMs: number): string | null {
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

/** "Offline since 3 days", or "Offline" with no time. */
export function offlineFor(m: MachineState, nowMs: number): string {
  const at = Date.parse(m.silent_since ?? "");
  return Number.isNaN(at) ? "Offline" : `Offline since ${longAge(Math.max(0, nowMs - at) / 1000)}`;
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
  for (const state of states ?? []) if (!used.has(state)) rows.push({ record: null, state });
  const rank = (r: PanelRow) => RANK[r.state?.state ?? "active"];
  const sorted = rows.map((r, i) => ({ r, i })).sort((a, b) => rank(a.r) - rank(b.r) || a.i - b.i).map((x) => x.r);
  return {
    shown: sorted.filter((r) => r.state?.state !== "not_in_use"),
    notInUse: sorted.filter((r) => r.state?.state === "not_in_use"),
  };
}

/** Only its person, or an admin, may set a machine aside. The route decides, and this hides a button that it refuses. */
export function maySetAside(m: MachineState, me: string | null | undefined, admin: boolean): boolean {
  if (m.host === null) return false;
  return admin || (Boolean(me) && samePerson(m.person, me ?? ""));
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
