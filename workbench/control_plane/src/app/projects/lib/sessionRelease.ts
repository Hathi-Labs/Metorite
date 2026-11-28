/**
 * The release of a session on the Agents map (WS-MCP SW-62 item 4, task 4137,
 * `agent_coordination.md` §3.12.10 cause 4).
 *
 * A session that ended days ago keeps its open runs, and they fill the map. The
 * dock of such a session offers "Release all runs". The gateway route
 * (`POST /projects/agents/sessions/{node_id}/release`) releases each run with
 * the one release write and its fixed handoff note. These are the rules and
 * the words of the control, as pure functions, so a test reads them.
 */
import { ProjectsApiError, type SessionReleaseResult } from "./api";
import type { MapRun } from "./agentMap";
import type { SessionRead } from "./agentSessionReads";

/** The states of a run of the session read that ended. Every other state is open. */
const ENDED_STATES: ReadonlySet<string> = new Set(["completed", "stopped", "failed", "abandoned", "released"]);

/** The open runs of a session read. */
export function openRuns(runs: readonly MapRun[]): MapRun[] {
  return runs.filter((r) => !ENDED_STATES.has(r.state));
}

/**
 * Whether the dock offers "Release all runs". The org has the release on
 * (`canRelease` of the session read), the session holds an open run, and no
 * open run works: each one is quiet, or waits on a person (`awaiting`). The
 * route asks first for a run that waits. A session with a working run never
 * offers it.
 */
export function releaseOffered(read: SessionRead | undefined): boolean {
  if (read?.kind !== "ready" || read.canRelease !== true) return false;
  const open = openRuns(read.runs);
  return open.length > 0 && open.every((r) => r.quiet || r.state === "awaiting");
}

/** The words of the control and of its two questions. One place, so a test reads them. */
export const SESSION_RELEASE_COPY = {
  button: "Release all runs",
  title: "Release all runs of this session?",
  waitTitle: "Some runs wait on a person",
  waitConfirm: "Release them too",
  note: "A run that works now stays open. A run that you may not end stays open too.",
  icon: "LogOut",
} as const;

function runs(n: number): string {
  return n === 1 ? "1 run" : `${n} runs`;
}

/** The first question: how many runs, what each one gets, and that it cannot be undone. */
export function releaseAsk(open: number, name: string): { body: string; confirmLabel: string } {
  return {
    body:
      `This releases ${open === 1 ? "the open run" : `the ${open} open runs`} of ${name}. ` +
      "Each run gets a handoff note. Each task goes to To Do when work started on it, else back to where it was. " +
      "You cannot undo this.",
    confirmLabel: `Release ${runs(open)}`,
  };
}

/** The second question, after the route answered 409: how many runs wait. */
export function releaseWaitBody(waiting: number): string {
  const verb = waiting === 1 ? "waits" : "wait";
  return `${runs(waiting)} of this session ${verb} on a person. Release ${waiting === 1 ? "it" : "them"} too?`;
}

/** The title of the success toast after a release. */
export function releaseDone(result: SessionReleaseResult): string {
  const head = `Released ${runs(result.released)}.`;
  return result.skipped > 0 ? `${head} ${runs(result.skipped)} stayed open.` : head;
}

export type ReleaseOutcome =
  | { kind: "done"; result: SessionReleaseResult }
  | { kind: "ask"; waiting: number }
  | { kind: "error"; message: string };

/** The client call, as `agentRunsApi.releaseSession` takes it. */
export type ReleaseCall = (
  nodeId: string,
  opts: { confirm?: boolean; projectId?: string },
) => Promise<SessionReleaseResult>;

/** The count of runs that wait, from a 409 of the route, or `null`. */
export function waitingOf(err: unknown): number | null {
  if (!(err instanceof ProjectsApiError) || err.status !== 409) return null;
  const detail = err.detail;
  if (!detail || typeof detail !== "object") return null;
  const n = (detail as { waiting?: unknown }).waiting;
  return typeof n === "number" && Number.isInteger(n) && n > 0 ? n : null;
}

/** The failure line: what happened and what to do next. */
export function releaseFailure(err: unknown): string {
  const why = err instanceof Error && err.message ? ` ${err.message.replace(/\.?$/, ".")}` : "";
  return `Could not release the runs.${why} Try again.`;
}

/**
 * One release. A 409 for runs that wait becomes a second question, so the
 * member confirms them. Any other failure is an error line.
 */
export async function runRelease(
  call: ReleaseCall,
  nodeId: string,
  opts: { confirm: boolean; projectId?: string },
): Promise<ReleaseOutcome> {
  try {
    return { kind: "done", result: await call(nodeId, opts) };
  } catch (err) {
    const waiting = opts.confirm ? null : waitingOf(err);
    if (waiting !== null) return { kind: "ask", waiting };
    return { kind: "error", message: releaseFailure(err) };
  }
}

/**
 * The words when a release ended no run: each run works now, or the member may
 * end none of them. It is not a success, so it never shows as a success toast.
 */
export const NOTHING_RELEASED =
  "No run was released. Only the member of a run, an assignee of its task or an admin can end it. A run that works now stays open.";

/** What the control does after one outcome of {@link runRelease}. */
export interface ReleaseAftermath {
  /** The title of a success toast, or `null`. */
  toast: string | null;
  /** The line under the button, or `null`. */
  failure: string | null;
  /** Ask again with this count of runs that wait on a person, or `null`. */
  ask: number | null;
  /** Read the map again. Also after a failure: some runs may have ended before it. */
  reread: boolean;
}

export function releaseAftermath(outcome: ReleaseOutcome): ReleaseAftermath {
  if (outcome.kind === "ask") return { toast: null, failure: null, ask: outcome.waiting, reread: false };
  if (outcome.kind === "error") return { toast: null, failure: outcome.message, ask: null, reread: true };
  if (outcome.result.released === 0) return { toast: null, failure: NOTHING_RELEASED, ask: null, reread: true };
  return { toast: releaseDone(outcome.result), failure: null, ask: null, reread: true };
}
