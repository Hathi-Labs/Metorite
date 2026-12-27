// ── The agents that stopped before they finished (FORGE-10b) ───────────────
//
// Spec: `project-docs/specs/metorite_forge.md` §14.2 FORGE-10. The gateway
// lists the agents of ONE own machine that a press starts again. A machine
// that restarts and an agent that crashes give the same report, so no word
// here names a cause. The words follow UX-5: "agent" and "machine" only.
//
// Pure and framework-free, so `stoppedAgents.test.ts` holds every rule.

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

/** What the notice knows. `off` covers a flag that is off and a machine that never reports. */
export type StoppedRead =
  | { kind: "loading" }
  | { kind: "off" }
  | { kind: "error" }
  | { kind: "ready"; agents: StoppedAgent[] };

/** The most agents that one read lists and that one press starts (`RECOVER_MAX`). */
export const STOPPED_MAX = 64;
/** How often an open screen reads again, as the machines do (`MACHINES_REREAD_MS`). */
export const STOPPED_REREAD_MS = 60_000;

const text = (value: unknown): string => (typeof value === "string" ? value : "");

/** The rows of the read. A row with no id is left out: a press could not name it. */
export function parseStopped(raw: unknown): StoppedAgent[] {
  const rows = (raw as { jobs?: unknown } | null)?.jobs;
  if (!Array.isArray(rows)) return [];
  return rows
    .map((r) => ({
      runId: text(r?.run_id),
      taskId: text(r?.task_id),
      title: text(r?.title),
      taskNumber: typeof r?.task_number === "number" ? r.task_number : null,
    }))
    .filter((a) => a.runId !== "");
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
export function afterStoppedRead(prev: StoppedRead, next: StoppedRead): StoppedRead {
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
