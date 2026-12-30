/**
 * The Plan tab, the New milestone dialog and "Put in a milestone" (WS-39 EM-3
 * and EM-4, `project_management_app.md` §13.10.5 and §13.10.6). Pure.
 *
 * The gateway computes every number and every state. This file words and
 * orders what it gave. It never computes a state.
 */
import type { PlanApplyBody, PlanApplyResult, PlanMilestone, PlanRead, PlanUndoResult, TaskRow } from "./api";

/** §13.10.3: one meaning, one sentence, in each place a member can make one. */
export const MILESTONE_LINE = "A result that needs several tasks, usually by a date.";
export const TASK_LINE = "One piece of work for one person.";
export const MIRA_LINE = "Say what you want. Mira drafts it and you approve.";
export const OTHER_TASKS_LINE = "Not in a milestone. That is fine.";
export const DATE_LINE = "Optional. You can add it later.";

/** The caps of the plan door (`plan_apply.MAX_*`). */
export const MAX_CHECKS = 7;
export const MAX_PLAN_TASKS = 100;

// ── The flag ────────────────────────────────────────────────────────────────

export type PlanProbe = { on: true; plan: PlanRead } | { on: false };

/**
 * Read the plan of a node. A 404 means `PROJECTS_PLAN_VIEW_ORGS` does not hold
 * the org. Any other failure is thrown: the caller does not know, and an
 * unknown answer also hides every part.
 */
export async function probePlan(read: () => Promise<PlanRead>): Promise<PlanProbe> {
  try {
    return { on: true, plan: await read() };
  } catch (err) {
    if ((err as { status?: number } | null)?.status === 404) return { on: false };
    throw err;
  }
}

// ── The list ────────────────────────────────────────────────────────────────

/** A milestone that a person closed (done or cancelled) folds under "Closed". */
export function isClosedMilestone(m: Pick<PlanMilestone, "category">): boolean {
  return m.category === "done" || m.category === "cancelled";
}

export function splitMilestones(list: readonly PlanMilestone[]): {
  open: PlanMilestone[];
  closed: PlanMilestone[];
} {
  return {
    open: list.filter((m) => !isClosedMilestone(m)),
    closed: list.filter(isClosedMilestone),
  };
}

/** "2 of 3 tasks done", and the hidden ones. The numbers come from the server. */
export function progressText(m: Pick<PlanMilestone, "slices" | "hidden">): string {
  const { done, total } = m.slices;
  const parts = [total === 0 ? "No tasks" : `${done} of ${total} ${total === 1 ? "task" : "tasks"} done`];
  if (m.hidden > 0) parts.push(`and ${m.hidden} that you cannot see`);
  return parts.join(" ");
}

/** The share of the bar. No task is an empty bar. */
export function progressPercent(m: Pick<PlanMilestone, "slices">): number {
  const { done, total } = m.slices;
  return total > 0 ? Math.round((done / total) * 100) : 0;
}

/** The name of a sub-project, only for a milestone that is not in *projectId*. */
export function subProjectName(
  m: Pick<PlanMilestone, "project_id" | "project_name">,
  projectId: string,
): string | null {
  return m.project_id === projectId ? null : m.project_name;
}

// ── Put in a milestone (§13.10.5 rules 4 and 5) ─────────────────────────────

export interface LeftOut {
  id: string;
  title: string;
  reason: string;
}

export interface Eligible {
  ids: string[];
  left: LeftOut[];
}

/**
 * Which of *tasks* may go into a milestone. A task of a normal parent is named
 * and left out, and so is a milestone. A task of another milestone moves.
 * *milestoneIds* holds each milestone of the plan read.
 */
export function eligibleTasks(
  tasks: readonly Pick<TaskRow, "id" | "title" | "parent_task_id" | "parent">[],
  milestoneIds: ReadonlySet<string>,
): Eligible {
  const out: Eligible = { ids: [], left: [] };
  for (const task of tasks) {
    if (milestoneIds.has(task.id)) {
      out.left.push({ id: task.id, title: task.title, reason: "It is a milestone itself." });
      continue;
    }
    const parent = task.parent_task_id;
    if (parent && !milestoneIds.has(parent)) {
      const named = task.parent && "title" in task.parent && task.parent.title ? task.parent.title : null;
      out.left.push({
        id: task.id,
        title: task.title,
        reason: named
          ? `This is a subtask of ${named}. Move it out first.`
          : "This is a subtask of a task. Move it out first.",
      });
      continue;
    }
    out.ids.push(task.id);
  }
  return out;
}

/** The open milestones of one project, the only ones the picker offers. */
export function pickable(list: readonly PlanMilestone[], projectId: string): PlanMilestone[] {
  return list.filter((m) => m.project_id === projectId && !isClosedMilestone(m));
}

function tasksWord(n: number): string {
  return n === 1 ? "1 task" : `${n} tasks`;
}

/** The toast after "Put in a milestone". It names the milestone that a task left. */
export function movedText(result: Pick<PlanApplyResult, "moved" | "unchanged" | "hidden">, name: string): string {
  const moved = result.moved.length;
  if (moved === 0) return `Those tasks are in “${name}” already.`;
  const from = [...new Set(result.moved.flatMap((m) => (m.moved_from ? [m.moved_from.title] : [])))];
  const head = `Put ${tasksWord(moved)} in “${name}”.`;
  return from.length ? `${head} Moved from ${from.join(", ")}.` : head;
}

/** What an undo could not take back, or null when it took back everything. */
export function undoLeftText(result: Pick<PlanUndoResult, "left" | "hidden">): string | null {
  if (result.left.length === 0) return null;
  const rows = result.left.map((row) => (row.title ? `${row.title}: ${row.message}` : row.message));
  return `Some things stay. ${rows.join(" ")}`;
}

// ── The New milestone dialog ────────────────────────────────────────────────

export interface MilestoneDraft {
  name: string;
  date: string;
  outcome: string;
  tasks: string[];
  checks: string[];
  /** The ids of tasks that exist. */
  existing: string[];
}

export const EMPTY_MILESTONE: MilestoneDraft = {
  name: "", date: "", outcome: "", tasks: [""], checks: [], existing: [],
};

const trimmed = (list: readonly string[]) => list.map((v) => v.trim()).filter(Boolean);

/** The body of the one call. Only what the member wrote goes. */
export function milestoneBody(
  projectId: string,
  key: string,
  draft: MilestoneDraft,
): PlanApplyBody {
  const checks = trimmed(draft.checks);
  const tasks = [
    ...trimmed(draft.tasks).map((title, i) => ({ key: `t${i + 1}`, title })),
    ...draft.existing.map((task_id) => ({ task_id })),
  ];
  return {
    project_id: projectId,
    idempotency_key: key,
    milestones: [{
      name: draft.name.trim(),
      ...(draft.date ? { date: draft.date } : {}),
      ...(draft.outcome.trim() ? { outcome: draft.outcome.trim() } : {}),
      ...(checks.length ? { checks } : {}),
      ...(tasks.length ? { tasks } : {}),
    }],
  };
}

export type DraftField = "name" | "date" | "tasks" | "checks" | "outcome" | "form";
export type DraftErrors = Partial<Record<DraftField, string>>;

/** The checks of the browser. The server holds the real rules. */
export function draftErrors(draft: MilestoneDraft): DraftErrors {
  const out: DraftErrors = {};
  if (!draft.name.trim()) out.name = "Give it a name.";
  if (trimmed(draft.checks).length > MAX_CHECKS) out.checks = `Keep at most ${MAX_CHECKS} checks.`;
  if (trimmed(draft.tasks).length + draft.existing.length > MAX_PLAN_TASKS) {
    out.tasks = `Keep at most ${MAX_PLAN_TASKS} tasks. You can add more later.`;
  }
  return out;
}

/** Where a refusal of the server shows. A sentence that names no field shows below. */
export function serverField(message: string): DraftField {
  if (/\bdate\b/i.test(message)) return "date";
  if (/\bcheck/i.test(message)) return "checks";
  if (/\boutcome\b/i.test(message)) return "outcome";
  if (/\btasks?\b/i.test(message)) return "tasks";
  return "form";
}

// ── The Mira draft ──────────────────────────────────────────────────────────

/** The words that wait in the composer. Nothing sends until the member does. */
export function miraDraft(projectName: string): string {
  return `Set up a milestone in ${projectName}. The result I want to reach is `;
}
