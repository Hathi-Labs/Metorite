/**
 * One drag that changes the milestone of a task, and maybe one more field
 * (WS-39 EM-7). One gesture, one message, one Undo.
 *
 * The milestone is written first: the server can refuse it, and then nothing
 * else is written. The other field comes second. Undo runs in the reverse
 * order: the field first, then the milestone.
 *
 * ⚠️ **A drop with a second field never calls the Undo of the plan door.** That
 * door leaves each task whose fields changed after the plan, and our own write
 * of the field is such a change. Its rule stays as it is. This Undo reads the
 * task, stops when somebody moved it, writes the field back with `If-Match`,
 * and puts the old parent back through the move door with `If-Match`. So a
 * write of another person is refused by the server, as in any other Undo.
 *
 * Pure: the network is `DropIo`, so each rule is a node test.
 */

import { type CascadeChange, revertCascade, revertSummary } from "@/lib/subtaskCascade";

import { writeCompletion } from "./cascadeAsk";
import { taskInverse } from "./taskUndo";

export interface DropRow {
  status_id: string;
  parent_task_id?: string | null;
  updated_at?: string | null;
  subtask_changes?: CascadeChange[];
}

export interface DropIo {
  /** Put the task in the milestone, through the plan door. */
  put: () => Promise<{ plan_id: string; text: string }>;
  undoPlan: (planId: string) => Promise<{ variant: "success" | "error"; title: string }>;
  /** The move door: *parentId* is the new parent, or null for the top level. */
  move: (parentId: string | null, ifMatch: string | null) => Promise<{ updated_at?: string | null }>;
  patch: (
    payload: Record<string, unknown>,
    ifMatch: string | null,
    includeSubtasks?: boolean,
  ) => Promise<DropRow>;
  read: (id: string) => Promise<DropRow>;
  /** A write of one status, for a subtask that a completion closed. */
  writeStatus: (id: string, statusId: string, ifMatch: string | null) => Promise<unknown>;
  /** The newest version of the task that this session wrote. */
  version: () => string | null;
  note: (version: string | null | undefined) => void;
}

export interface DropPlan {
  task: DropRow & { id: string; title: string };
  /** The milestone that takes the task, or null for "No milestone". */
  to: { id: string; title: string } | null;
  /** The milestone that the task leaves, or null when it had none. */
  from: { id: string; title: string; projectId: string | null } | null;
  projectId: string;
  /** The task leaves an archived milestone. Nothing offers to go back there. */
  fromArchived: boolean;
  /** The other field of the drop, or null. */
  patch: Record<string, unknown> | null;
  /** The member's answer, when the status closes a task with open subtasks. */
  includeSubtasks?: boolean;
  statusName: (id: string) => string | null;
}

export interface DropMessage {
  variant: "success" | "error";
  title: string;
}

export interface DropResult {
  /** False when the server refused the milestone. Then nothing was written. */
  moved: boolean;
  message: DropMessage;
  /** Takes back what was saved. Null when there is no way back. */
  undo: (() => Promise<DropMessage & { done: boolean }>) | null;
}

const reason = (err: unknown): string => (err instanceof Error ? err.message : String(err));

const isStale = (err: unknown): boolean => (err as { status?: number } | null)?.status === 412;

const NO_UNDO = "The old milestone is archived, so there is no Undo.";

export async function dropIntoMilestone(plan: DropPlan, io: DropIo): Promise<DropResult> {
  const { task, to, from, patch } = plan;
  const name = `“${task.title}”`;
  const place = to ? `in “${to.title}”` : "with no milestone";
  const word = patch && "status_id" in patch ? "status" : "other change";

  // 1. The milestone.
  let planId: string | null = null;
  let text: string;
  try {
    if (to) {
      const saved = await io.put();
      planId = saved.plan_id;
      text = saved.text;
    } else {
      const row = await io.move(null, null);
      io.note(row.updated_at);
      text = from ? `Took ${name} out of “${from.title}”.` : `Took ${name} out of its milestone.`;
    }
  } catch (err) {
    return { moved: false, message: { variant: "error", title: reason(err) }, undo: null };
  }

  // 2. The other field.
  let failed: string | null = null;
  let changes: CascadeChange[] | null = null;
  let said = "";
  if (patch) {
    try {
      const status = typeof patch.status_id === "string" ? patch.status_id : null;
      if (status && plan.includeSubtasks !== undefined) {
        const done = await writeCompletion(
          {
            read: io.read,
            write: (_id, sid, withSubtasks) => io.patch({ status_id: sid }, null, withSubtasks),
          },
          task.id,
          status,
          plan.includeSubtasks,
        );
        changes = done.changes;
        io.note(done.fresh.updated_at);
      } else {
        io.note((await io.patch(patch, null)).updated_at);
      }
      const lane = status ? plan.statusName(status) : null;
      said = lane ? ` Status: ${lane}.` : " The other change is saved.";
    } catch (err) {
      failed = reason(err);
    }
  }

  const archived = plan.fromArchived ? ` ${NO_UNDO}` : "";
  const message: DropMessage = failed
    ? {
        variant: "error",
        title: `${name} is now ${place}. The ${word} did not change: ${failed}${archived}`,
      }
    : { variant: "success", title: `${text}${said}${archived}` };
  if (plan.fromArchived) return { moved: true, message, undo: null };

  // Nothing but the plan wrote the task, and its old milestone is one that the
  // plan door can give back. That door does the Undo.
  const onlyThePlan = planId !== null && (!patch || failed !== null);
  if (onlyThePlan && (!from || from.projectId === plan.projectId)) {
    const id = planId as string;
    return {
      moved: true,
      message,
      undo: async () => {
        const answer = await io.undoPlan(id);
        return { ...answer, done: answer.variant === "success" };
      },
    };
  }

  // The move door gives back the old parent, also one of another project.
  if (planId !== null && (!patch || failed !== null)) {
    try {
      io.note((await io.read(task.id)).updated_at);
    } catch {
      return { moved: true, message, undo: null };
    }
  }
  const wrote = patch && !failed ? patch : null;
  const back = from ? `back in “${from.title}”` : "back with no milestone";

  const undo = async (): Promise<DropMessage & { done: boolean }> => {
    const refused = (title: string) => ({ variant: "error" as const, title, done: false });
    let now: DropRow;
    try {
      now = await io.read(task.id);
    } catch (err) {
      return refused(`Nothing was undone. ${reason(err)}`);
    }
    const lane = plan.statusName(now.status_id);
    const stays = lane ? `, with status ${lane}` : "";
    const changed = `Somebody changed ${name} after your move, so nothing was undone.`;
    // Somebody moved it: the milestone of another person is never replaced.
    if ((now.parent_task_id ?? null) !== (to?.id ?? null)) {
      return refused(`${changed} It stays where it is now${stays}.`);
    }
    let note = "";
    if (wrote) {
      try {
        if (changes) {
          const outcome = await revertCascade(changes, { read: io.read, write: io.writeStatus });
          if (changes.some((c) => c.task_id === task.id) && !outcome.restored.includes(task.id)) {
            return refused(`${changed} It stays ${place}${stays}.`);
          }
          const summary = revertSummary(outcome);
          note = summary ? ` ${summary}` : "";
        } else {
          const inverse = taskInverse(task, wrote);
          io.note((await io.patch(inverse, io.version())).updated_at);
        }
      } catch (err) {
        return refused(
          isStale(err)
            ? `${changed} It stays ${place}${stays}.`
            : `Nothing was undone. ${reason(err)} ${name} stays ${place}${stays}.`,
        );
      }
    }
    try {
      io.note((await io.move(plan.task.parent_task_id ?? null, io.version())).updated_at);
    } catch (err) {
      const first = wrote ? `The ${word} is back. ` : "Nothing was undone. ";
      return refused(
        isStale(err)
          ? `${first}Somebody changed ${name} after your move, so it stays ${place}.`
          : `${first}${name} stays ${place}: ${reason(err)}`,
      );
    }
    return {
      variant: note ? "error" : "success",
      title: `Undone. ${name} is ${back}.${note}`,
      done: true,
    };
  };
  return { moved: true, message, undo };
}
