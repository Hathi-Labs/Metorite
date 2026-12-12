/**
 * Ready on a task card (FORGE-W8, task 6065, `metorite_forge.md` §11.6a).
 *
 * The list read gives a row the key `agent_ready` when the newest run of the
 * task ended and the viewer did not open the task since. `AgentReady` draws
 * it. When the member opens the task, the page sends ONE mark for that end
 * (`POST /projects/agent-runs/{run_id}/seen`). The marks below remember each
 * end that this tab sent and each end that the server took.
 *
 * Why the tab remembers the end: a read that started before the mark can come
 * back after it, with the old key. The chip of an end that the server took
 * stays hidden, so that late read cannot draw Ready again. A run that ends
 * again has a new `ended_at`, so its Ready shows again.
 *
 * With the flag off the key is absent. Then nothing draws and no mark goes out.
 */

import { asAgentState } from "./agentRuns";

/** `agent_ready` of a list row: the run, its end, and the result counts. */
export interface AgentReadyFacts {
  run_id: string;
  ended_at: string;
  files: number;
  links: number;
}

/** The facts of *value* when it has the shape of `agent_ready`, else null. */
export function agentReadyOf(value: unknown): AgentReadyFacts | null {
  if (!value || typeof value !== "object") return null;
  const v = value as Record<string, unknown>;
  if (typeof v.run_id !== "string" || !v.run_id) return null;
  if (typeof v.ended_at !== "string" || !v.ended_at) return null;
  return {
    run_id: v.run_id,
    ended_at: v.ended_at,
    files: typeof v.files === "number" ? v.files : 0,
    links: typeof v.links === "number" ? v.links : 0,
  };
}

/** One end of one run. */
function endKey(r: Pick<AgentReadyFacts, "run_id" | "ended_at">): string {
  return `${r.run_id}|${r.ended_at}`;
}

/**
 * The marks of this tab. `claim` holds an end before its POST, so a second
 * open of the same end sends nothing. `took` records an end that the server
 * took, and `hidden` then answers true for it. A failed POST keeps its claim:
 * the tab does not try again until the page loads again.
 */
export class ReadyMarks {
  private readonly sent = new Set<string>();
  private readonly seen = new Set<string>();
  private readonly listeners = new Set<() => void>();
  private stamp = 0;

  /** True the first time for an end, false after. */
  claim(r: Pick<AgentReadyFacts, "run_id" | "ended_at">): boolean {
    const key = endKey(r);
    if (this.sent.has(key)) return false;
    this.sent.add(key);
    return true;
  }

  took(r: Pick<AgentReadyFacts, "run_id" | "ended_at">): void {
    this.seen.add(endKey(r));
    this.stamp += 1;
    for (const listener of this.listeners) listener();
  }

  hidden(r: Pick<AgentReadyFacts, "run_id" | "ended_at">): boolean {
    return this.seen.has(endKey(r));
  }

  /** For `useSyncExternalStore`: a number that moves on each `took`. */
  version = (): number => this.stamp;

  subscribe = (listener: () => void): (() => void) => {
    this.listeners.add(listener);
    return () => {
      this.listeners.delete(listener);
    };
  };
}

/** The one set of marks of the tab. Tests make their own. */
export const readyMarks = new ReadyMarks();

/** The row facts that the Ready rule reads. */
export interface ReadyRow {
  id: string;
  agent_state?: string | null;
  agent_ready?: unknown;
}

/**
 * The facts to draw on a card, or null. Null when the key is absent or null,
 * when the row has an open-run pill, or when this tab already marked that end.
 */
export function readyShown(row: Pick<ReadyRow, "agent_state" | "agent_ready">,
  marks: ReadyMarks = readyMarks): AgentReadyFacts | null {
  const facts = agentReadyOf(row.agent_ready);
  if (!facts) return null;
  if (asAgentState(row.agent_state)) return null;
  if (marks.hidden(facts)) return null;
  return facts;
}

/**
 * The member opened the task of *row*. Send ONE mark for the end that the
 * card showed, through *send*. When the server takes it, record the end and
 * call *cleared*, so the caller can drop the key from its rows. Nothing is
 * sent for a row with no Ready. A failure is quiet and is not tried again.
 * Gives back true when the server took the mark.
 */
export async function markReadyOnOpen(
  row: ReadyRow | null | undefined,
  send: (runId: string) => Promise<unknown>,
  cleared: (taskId: string, facts: AgentReadyFacts) => void,
  marks: ReadyMarks = readyMarks,
): Promise<boolean> {
  if (!row) return false;
  const facts = readyShown(row, marks);
  if (!facts || !marks.claim(facts)) return false;
  try {
    await send(facts.run_id);
  } catch {
    return false;
  }
  marks.took(facts);
  cleared(row.id, facts);
  return true;
}

/**
 * *rows* with the key `agent_ready` set to null on the task *taskId*, but only
 * while the row still holds the same end. A row with a newer end keeps it.
 */
export function clearReady<T extends ReadyRow>(rows: T[], taskId: string,
  facts: Pick<AgentReadyFacts, "run_id" | "ended_at">): T[] {
  let changed = false;
  const next = rows.map((row) => {
    if (row.id !== taskId) return row;
    const held = agentReadyOf(row.agent_ready);
    if (!held || held.run_id !== facts.run_id || held.ended_at !== facts.ended_at) return row;
    changed = true;
    return { ...row, agent_ready: null };
  });
  return changed ? next : rows;
}
