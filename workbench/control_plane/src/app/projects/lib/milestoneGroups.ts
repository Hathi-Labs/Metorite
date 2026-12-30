/**
 * "Group by milestone" (WS-39 EM-7, `project_management_app.md` §13.10.6). Pure.
 *
 * The one grouping seam is `grouping.groupTasks`, and it calls this module for
 * its `milestone` axis. The headers come from the Plan read, in the server's
 * order. The milestone of a row comes from the server (`row.milestone`). This
 * file computes no state.
 */
import type { MilestoneState, PlanMilestone, TaskRow } from "./api";
import { UNSET, type TaskGroup } from "./grouping";
import { eligibleTasks, isClosedMilestone, splitMilestones } from "./planView";

/** The group of the tasks whose milestone the reader cannot see. */
export const HIDDEN_MILESTONE = "__hidden_milestone__";
export const HIDDEN_MILESTONE_LABEL = "A milestone you cannot see";
export const NO_MILESTONE_LABEL = "No milestone";

/** What a group header and a chip say about one milestone. */
export interface MilestoneHead {
  id: string;
  title: string;
  due_at: string | null;
  state: MilestoneState | null;
  closed: boolean;
  /** Null when the Plan read did not give it. Then quick add stays in place. */
  project_id: string | null;
  /** Named by a row only. The Plan read gave no date and no state for it. */
  stray?: boolean;
}

type Row = Pick<TaskRow, "id" | "parent_task_id" | "milestone">;

/** The heads of a Plan read, in the order of the Plan tab: open, then closed. */
export function planHeads(milestones: readonly PlanMilestone[]): MilestoneHead[] {
  const { open, closed } = splitMilestones(milestones);
  return [...open, ...closed].map((m) => ({
    id: m.id,
    title: m.title,
    due_at: m.due_at,
    state: m.state,
    closed: isClosedMilestone(m),
    project_id: m.project_id,
  }));
}

/** The group key of one task: a milestone id, the hidden group, or `UNSET`. */
export function milestoneKey(task: Row, ids: ReadonlySet<string>): string {
  const fact = task.milestone;
  // An archived milestone has no group: its open work shows under no milestone.
  if (fact?.archived) return UNSET;
  if (fact) return fact.hidden || !fact.id ? HIDDEN_MILESTONE : fact.id;
  // A row just written, before the next read: its parent can be a milestone.
  const parent = task.parent_task_id;
  return fact === undefined && parent && ids.has(parent) ? parent : UNSET;
}

/** §13.10.6: the Board shows no card for a milestone. The other views list it. */
export function drawsAsRow<T>(task: T, mode: string, isMilestone: (task: T) => boolean): boolean {
  return mode !== "board" || !isMilestone(task);
}

/** True when the parent of *task* is its milestone, not a normal task. */
export function isDirectMilestoneChild(task: Row, ids: ReadonlySet<string> = new Set()): boolean {
  if (task.milestone) return task.milestone.direct;
  return Boolean(task.milestone === undefined && task.parent_task_id && ids.has(task.parent_task_id));
}

/** Each milestone a row names, when the Plan read has no head for it. */
function strayHeads(tasks: readonly TaskRow[], known: ReadonlySet<string>): MilestoneHead[] {
  const out = new Map<string, MilestoneHead>();
  for (const task of tasks) {
    const fact = task.milestone;
    if (!fact?.id || known.has(fact.id) || out.has(fact.id)) continue;
    out.set(fact.id, {
      id: fact.id,
      title: fact.title ?? "Milestone",
      due_at: null,
      state: null,
      closed: false,
      project_id: null,
      stray: true,
    });
  }
  return [...out.values()];
}

/**
 * The groups of the `milestone` axis.
 *
 * Open milestones come first, in the order of the heads, also when empty. A
 * closed one shows only when it holds a task. "No milestone" is last. A
 * milestone is a header, so it is in no group.
 */
export function milestoneGroups(
  tasks: readonly TaskRow[],
  heads: readonly MilestoneHead[],
  isMilestone: (task: TaskRow) => boolean = () => false,
): TaskGroup[] {
  const known = new Set(heads.map((h) => h.id));
  const rows = tasks.filter((t) => !known.has(t.id) && !isMilestone(t));
  const all = [...heads, ...strayHeads(rows, known)];
  const ids = new Set(all.map((h) => h.id));
  const buckets = new Map<string, TaskRow[]>();
  for (const task of rows) {
    const key = milestoneKey(task, ids);
    const bucket = buckets.get(key);
    if (bucket) bucket.push(task);
    else buckets.set(key, [task]);
  }

  const out: TaskGroup[] = [];
  for (const head of all) {
    const held = buckets.get(head.id) ?? [];
    if (head.closed && held.length === 0) continue;
    out.push({
      key: head.id,
      label: head.title,
      tasks: held,
      milestone: head,
      keepEmpty: !head.closed,
    });
  }
  const hidden = buckets.get(HIDDEN_MILESTONE);
  if (hidden) out.push({ key: HIDDEN_MILESTONE, label: HIDDEN_MILESTONE_LABEL, tasks: hidden });
  const loose = buckets.get(UNSET) ?? [];
  // With a milestone on screen, the empty group stays: a member drops work
  // on it to take that work out of a milestone.
  if (loose.length || out.length) {
    out.push({ key: UNSET, label: NO_MILESTONE_LABEL, tasks: loose, keepEmpty: out.length > 0 });
  }
  return out;
}

/**
 * Why a drag of *task* to the group *target* is refused, or null.
 *
 * A move inside the same group is a reorder, and it is always allowed. *heads*
 * are the milestones of the Plan read: with them, a target that the read does
 * not hold, or one of another project, is refused on the target.
 */
export function milestoneDropRefusal(
  task: TaskRow,
  target: string,
  ids: ReadonlySet<string>,
  heads?: readonly MilestoneHead[],
): string | null {
  const from = milestoneKey(task, ids);
  if (from === target) return null;
  // No Undo could put it back, so it does not leave by a drag.
  if (from === HIDDEN_MILESTONE) {
    return "This task is in a milestone that you cannot see, so you cannot move it.";
  }
  if (target === HIDDEN_MILESTONE) return "You cannot see that milestone, so you cannot add to it.";
  // The same rule and words as "Put in a milestone".
  if (task.parent_task_id && !isDirectMilestoneChild(task, ids)) {
    const reason = eligibleTasks([task], ids).left[0]?.reason;
    if (reason) return reason;
  }
  if (!heads || target === UNSET) return null;
  const head = heads.find((h) => h.id === target);
  if (!head || head.stray) return "The app did not read this milestone. Try again, then move the task.";
  if (head.project_id && head.project_id !== task.project_id) {
    return "This milestone is in another project. Move the task to that project first.";
  }
  return null;
}

/** The row as it reads right after a move, before the next read lands. */
export function optimisticMilestone<T extends TaskRow>(
  tasks: readonly T[],
  taskId: string,
  head: Pick<MilestoneHead, "id" | "title"> | null,
): T[] {
  return tasks.map((task) =>
    task.id === taskId
      ? ({
          ...task,
          parent_task_id: head?.id ?? null,
          parent: null,
          milestone: head ? { id: head.id, title: head.title, direct: true } : null,
        } as T)
      : task,
  );
}

export interface LineLabel {
  id: string;
  /** The x of the line, in chart pixels. */
  px: number;
  /** The width that its name needs. */
  width: number;
}

/**
 * The row of each name above the milestone lines of the Timeline. A name takes
 * the first row that has room. `null` means that no row has room: the line then
 * shows its diamond only, so two names never lie on each other.
 */
export function labelRows(
  labels: readonly LineLabel[],
  maxRows: number,
  gap = 8,
): Map<string, number | null> {
  const ends: number[] = [];
  const out = new Map<string, number | null>();
  for (const label of [...labels].sort((a, b) => a.px - b.px)) {
    let row = ends.findIndex((end) => end + gap <= label.px);
    if (row === -1 && ends.length < maxRows) row = ends.length;
    if (row === -1) {
      out.set(label.id, null);
      continue;
    }
    ends[row] = label.px + label.width;
    out.set(label.id, row);
  }
  return out;
}

/**
 * True when a row's "↳ Parent" line would only repeat the header of its group.
 */
export function crumbRepeatsHeader(groupBy: string | undefined, task: Row): boolean {
  return groupBy === "milestone" && Boolean(task.milestone?.direct && task.milestone.id);
}
