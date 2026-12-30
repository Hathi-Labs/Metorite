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
import { isClosedMilestone, splitMilestones } from "./planView";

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
  if (fact) return fact.hidden || !fact.id ? HIDDEN_MILESTONE : fact.id;
  // A row just written, before the next read: its parent can be a milestone.
  const parent = task.parent_task_id;
  return fact === undefined && parent && ids.has(parent) ? parent : UNSET;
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
 * A move inside the same group is a reorder, and it is always allowed.
 */
export function milestoneDropRefusal(
  task: TaskRow,
  target: string,
  ids: ReadonlySet<string>,
): string | null {
  if (milestoneKey(task, ids) === target) return null;
  if (target === HIDDEN_MILESTONE) return "You cannot see that milestone, so you cannot add to it.";
  if (task.parent_task_id && !isDirectMilestoneChild(task, ids)) {
    const parent = task.parent && !task.parent.hidden ? task.parent.title : null;
    return parent
      ? `This is a subtask of ${parent}. It goes where that task goes.`
      : "This is a subtask of a task. It goes where that task goes.";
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

/**
 * The column sizes of the server count the milestones too. The Board draws no
 * card for one, so each milestone that is loaded leaves the count of its lane.
 */
export function withoutMilestones(
  totals: ReadonlyMap<string, number> | null,
  laneKeys: readonly (string | null)[],
): ReadonlyMap<string, number> | null {
  if (!totals) return totals;
  const out = new Map(totals);
  for (const key of laneKeys) {
    if (key && out.has(key)) out.set(key, Math.max(0, (out.get(key) as number) - 1));
  }
  return out;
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
