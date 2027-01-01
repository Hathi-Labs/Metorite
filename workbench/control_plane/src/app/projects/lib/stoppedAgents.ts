// ── The agents that stopped before they finished (FORGE-10b) ───────────────
//
// Spec: `project-docs/specs/metorite_forge.md` §14.2 FORGE-10. The gateway
// lists the agents of ONE own machine that a press starts again. A machine
// that restarts and an agent that crashes give the same report, so no word
// here names a cause. The words follow UX-5: "agent" and "machine" only.
//
// Pure and framework-free, so `stoppedAgents.test.ts` holds every rule.

import { FOLDER_NOTE, STEP_WORDS, type StepLeft, placeStepLeft } from "@/app/integrations/lib/runAgents";

import type { BlockPlace } from "./agentBlock";
import { BLOCK_COPY } from "./agentBlockCopy";

/** One agent that stopped, with the task it worked on. */
export interface StoppedAgent {
  runId: string;
  taskId: string;
  title: string;
  taskNumber: number | null;
}

export interface StartAgainResult {
  started: number;
  /** The new sessions, by id. The task card opens the first one. */
  newRunIds: string[];
  /** Agents of the machine that still wait for a press. */
  left: number;
}

/** What a notice knows. `off` covers a flag that is off and a machine that never reports. */
export type NoticeRead<A> =
  | { kind: "loading" }
  | { kind: "off" }
  | { kind: "error" }
  | { kind: "ready"; agents: A[] };
export type StoppedRead = NoticeRead<StoppedAgent>;

/** The most agents that one read lists and that one press starts (`RECOVER_MAX`). */
export const STOPPED_MAX = 64;
/** How often an open screen reads again, as the machines do (`MACHINES_REREAD_MS`). */
export const STOPPED_REREAD_MS = 60_000;

const text = (value: unknown): string => (typeof value === "string" ? value : "");

type WireRow = Record<string, unknown> | null;

/** The rows of a read. A row with no id is left out: a press could not name it. */
function rowsOf<A extends StoppedAgent>(raw: unknown, more: (r: WireRow) => Omit<A, keyof StoppedAgent>): A[] {
  const rows = (raw as { jobs?: unknown } | null)?.jobs;
  if (!Array.isArray(rows)) return [];
  return (rows as WireRow[])
    .map((r) => ({
      runId: text(r?.run_id),
      taskId: text(r?.task_id),
      title: text(r?.title),
      taskNumber: typeof r?.task_number === "number" ? r.task_number : null,
      ...more(r),
    }) as A)
    .filter((a) => a.runId !== "");
}

export function parseStopped(raw: unknown): StoppedAgent[] {
  return rowsOf<StoppedAgent>(raw, () => ({}));
}

export function parseStartAgain(raw: unknown): StartAgainResult {
  const body = (raw ?? {}) as { starts?: unknown; left?: unknown };
  const starts = Array.isArray(body.starts) ? body.starts : [];
  return {
    started: starts.length,
    newRunIds: starts.map((s) => text(s?.run_id)).filter(Boolean),
    left: typeof body.left === "number" ? body.left : 0,
  };
}

/** Only the agents of the notice: all of them, or the one of the open task. */
export function shownAgents(agents: readonly StoppedAgent[], runId?: string): StoppedAgent[] {
  return runId === undefined ? [...agents] : agents.filter((a) => a.runId === runId);
}

export const STOPPED_COPY = {
  /** The head of the agent block of a task. */
  one: (who: string) => `${who} stopped before it finished`,
  again: (n: number) => (n === 1 ? "Start it again" : "Start them again"),
  readFailed: "Could not check for stopped agents.",
  tryAgain: "Try again",
  startFailed: "Could not start the agents. Try again.",
  machineOff: "This machine is off. Turn it on first.",
  noneYet: "No agent was started. Try again.",
  none: "No agent was started. They already work again, or their tasks are closed.",
  noneOne: "No agent was started. It already works again, or its task is closed.",
} as const;

export function stoppedTitle(n: number): string {
  if (n >= STOPPED_MAX) return `${STOPPED_MAX} or more agents stopped before they finished`;
  return n === 1 ? "1 agent stopped before it finished" : `${n} agents stopped before they finished`;
}

export function agentTask(a: Pick<StoppedAgent, "title" | "taskNumber">): string {
  const name = a.title.trim() || "Untitled task";
  return a.taskNumber === null ? name : `#${a.taskNumber} ${name}`;
}

/** The read that stands after a new one. A failed read never drops the agents on the screen. */
export function afterStoppedRead<A>(prev: NoticeRead<A>, next: NoticeRead<A>): NoticeRead<A> {
  return next.kind === "error" && prev.kind === "ready" ? prev : next;
}

/** True when the read lists this run: its agent is gone, whatever the run says. */
export function isStopped(read: StoppedRead, runId: string | null | undefined): boolean {
  return Boolean(runId) && read.kind === "ready" && read.agents.some((a) => a.runId === runId);
}

/**
 * The line after a press. It judges only the agents that this screen shows, so
 * a task card never speaks of the other agents of the machine. `after` is the
 * read that follows the press, or null when that read failed.
 */
export function pressText(started: number, after: readonly StoppedAgent[] | null, runId?: string): string {
  const left = after === null ? 1 : shownAgents(after, runId).length;
  return startedText({ started, left }, runId !== undefined);
}

export function startedText(r: Pick<StartAgainResult, "started" | "left">, one = false): string {
  if (r.started === 0) return r.left > 0 ? STOPPED_COPY.noneYet : one ? STOPPED_COPY.noneOne : STOPPED_COPY.none;
  return r.started === 1 ? "1 agent starts again." : `${r.started} agents start again.`;
}

/* ── A machine that is silent while an answer waits (FORGE-4c) ──────────── */
//
// The person answered, and the machine of the agent does not call. Silence
// proves nothing, so no word here says that the machine is off or that the
// agent is gone: the machine can be alive under a new sign-in.

/** One agent on a silent machine. The answer of the person waits, and no agent read it. */
export interface SilentAgent extends StoppedAgent {
  /** The machine of the agent, as the start knew it. A claim does not move this id. */
  seatId: string;
  /** The last call of that machine, or null. */
  lastSeenAt: string | null;
}

export function parseSilent(raw: unknown): SilentAgent[] {
  return rowsOf<SilentAgent>(raw, (r) => ({
    seatId: text(r?.seat_connection_id),
    lastSeenAt: text(r?.last_seen_at) || null,
  }));
}

/** The row of this run, or null. While it is there, the block may not say that the agent works. */
export function silentOf(read: NoticeRead<SilentAgent>, runId: string | null | undefined): SilentAgent | null {
  if (!runId || read.kind !== "ready") return null;
  return read.agents.find((a) => a.runId === runId) ?? null;
}

/** The name of the silent machine: the place with that very id, or null. */
export function silentMachine(agent: SilentAgent, places: readonly BlockPlace[] | null | undefined): string | null {
  return places?.find((p) => p.id === agent.seatId)?.name.trim() || null;
}

/**
 * The machines of the picker, in the order of the server: each one that starts
 * now, and the silent one, where the new agent waits. An editor takes no such
 * start, and the server refuses another machine that is off. With a ready
 * machine in the list, one that names no folders at all stays out: the server
 * read the folders, so that one has no program that starts an agent. Only a
 * ready machine keeps the text "Starts right away" of the server.
 */
export function silentTargets(
  places: readonly BlockPlace[] | null | undefined, seatId: string, projectId: string,
): BlockPlace[] {
  const all = (places ?? []).filter((p) => p.starts === "now" || (p.id === seatId && p.starts === "offline"));
  const ready = all.some((p) => p.id !== seatId && targetRank(p, projectId) === 0);
  return all
    .filter((p) => !ready || p.id === seatId || targetRank(p, projectId) < UNKNOWN)
    .map((p) => {
      const rank = targetRank(p, projectId);
      if (p.starts !== "now" || rank === 0) return p;
      return { ...p, startsText: rank === UNKNOWN ? SILENT_COPY.mayNotStart : SILENT_COPY.notReady, unsure: true as const };
    });
}

/**
 * How well a press on a machine works, the best first. 0: it is ready. 1: a CLI
 * is missing or signed out. The server takes the press, and the agent waits
 * for that step. 2: no folder. The server refuses until a person chooses one.
 * 3 is the silent machine (`silentTarget`): the server takes the press, and the
 * agent waits. 4: not known. The server refuses it when no program there starts
 * an agent. The chat tool has the same order (`agent_starts.py` `_rank`), and
 * it never starts on the silent machine.
 */
const SILENT_SEAT = 3;
const UNKNOWN = 4;
function targetRank(p: BlockPlace, projectId: string): 0 | 1 | 2 | 4 {
  if (!Array.isArray(p.projects)) return UNKNOWN;
  const left = targetStepLeft(p, projectId);
  return left === null ? 0 : left === "folder" ? 2 : 1;
}

/** What is missing on a machine that starts now, before it can do a task of this project. Null: nothing, or not known. */
export function targetStepLeft(target: BlockPlace | null, projectId: string): StepLeft | null {
  return target?.starts === "now" ? placeStepLeft(target, projectId) : null;
}

/**
 * The choice of the person while it stands, else the best machine of
 * `targetRank`. The silent one is fourth, before a machine that is not known.
 */
export function silentTarget(
  targets: readonly BlockPlace[], seatId: string, projectId: string, chosen?: string | null,
): BlockPlace | null {
  const rank = (p: BlockPlace) => (p.id === seatId ? SILENT_SEAT : targetRank(p, projectId));
  return targets.find((p) => p.id === chosen) ?? [...targets].sort((a, b) => rank(a) - rank(b))[0] ?? null;
}

/** "14:05" for today, "27 Dec, 14:05" for another day, or null. */
export function silentSince(iso: string | null, now: Date = new Date()): string | null {
  const at = new Date(iso ?? "");
  if (Number.isNaN(at.getTime())) return null;
  const clock = at.toLocaleTimeString([], { hour: "2-digit", minute: "2-digit" });
  if (at.toDateString() === now.toDateString()) return clock;
  return `${at.getDate()} ${at.toLocaleDateString("en", { month: "short" })}, ${clock}`;
}

export const SILENT_COPY = {
  title: (name: string | null, since: string | null) =>
    `${name ?? "The machine"} is silent${since ? ` since ${since}` : ""}`,
  saved: "Your answer is saved, but no agent read it.",
  again: "Start again",
  risk: (name: string | null) =>
    `The agent on ${name ?? "that machine"} may still work. If that machine comes back, its agent stops. Work that it did not push stays there.`,
  /** The new session holds no answer of its own, so the same press is not there a second time. */
  once: "If the next machine goes silent too, you cannot start again here. Release the task, then ask an agent again.",
  waits: BLOCK_COPY.waitsForMachine,
  left: (name: string, left: StepLeft) => BLOCK_COPY.stepLeft(name, STEP_WORDS[left]?.step),
  /** The server refuses a machine with no folder, so the button waits for one. The card reads the machines each minute. */
  folderFirst: "Use this command there. After that, you can start again here in about a minute.",
  folderNote: FOLDER_NOTE,
  /** The machine also reports no folder while its new agents are turned off. */
  folderThere: "If the machine has a folder already, it takes no new agents now. To allow them, use this command there:",
  orOther: "You can also pick another machine.",
  /** A missing or signed-out CLI. The limit is the one of the server (`ORDER_TTL_HOURS`). */
  afterStep: BLOCK_COPY.afterStep,
  /** The row of a machine, in place of "Starts right away". */
  notReady: "Not ready",
  mayNotStart: "Might not start",
  /** The pill in the header of the task. */
  pill: "Machine is silent",
  noMachine: "No machine can start an agent now. Turn one on first.",
  startFailed: "Could not start the agent. Try again.",
  cannotStart: "This machine cannot start an agent yet. Pick another one.",
} as const;
