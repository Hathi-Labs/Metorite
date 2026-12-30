"use client";

/**
 * The milestones of the open project, for the canvases (WS-39 EM-7, §13.10.6).
 *
 * The page reads them once and passes them down through one context, so Board,
 * List, Table and Timeline say the same thing. With the flag off the context
 * holds `OFF`: no header, no chip, no line, and every canvas is as before.
 */
import { createContext, useContext, useMemo } from "react";

import { Button } from "@/components/ui/Button";
import { useToast } from "@/components/ui/Toast";

import { type TaskRow, type TaskTypeRow, projectsApi } from "../lib/api";
import { UNSET } from "../lib/grouping";
import { type MilestoneHead, milestoneKey, optimisticMilestone, planHeads } from "../lib/milestoneGroups";
import { movedText } from "../lib/planView";
import { isEpicTask } from "../lib/taskEpic";
import { answeredPlan, heldKey, replayText, usePlanUndo } from "./planActions";
import { usePlanRead } from "./usePlanRead";

export interface MilestoneRead {
  on: boolean;
  heads: readonly MilestoneHead[];
  ids: ReadonlySet<string>;
  /** True for a task that is a milestone itself. */
  isMilestone: (task: TaskRow) => boolean;
  /** Why the Plan read gave no milestones, or null. */
  error: string | null;
  retry: () => void;
}

export interface MilestoneView extends MilestoneRead {
  open: (id: string) => void;
  /**
   * Move a task to the group *target*: a milestone, or `UNSET` for none.
   * False means that the server refused, and the card went back.
   */
  move: (task: TaskRow, target: string) => Promise<boolean>;
}

const NONE: MilestoneRead = {
  on: false,
  heads: [],
  ids: new Set(),
  isMilestone: () => false,
  error: null,
  retry: () => {},
};

const Context = createContext<MilestoneView>({
  ...NONE,
  open: () => {},
  move: async () => true,
});

export const MilestoneViewProvider = Context.Provider;

export function useMilestoneView(): MilestoneView {
  return useContext(Context);
}

/** The Plan read of *nodeId*, while the flag is on. */
export function useMilestoneRead(
  on: boolean,
  nodeId: string | null,
  taskTypes: readonly TaskTypeRow[],
): MilestoneRead {
  const read = usePlanRead(on ? nodeId : null);
  const milestones = read.data?.on ? read.data.plan.milestones : null;
  // A failed refresh over a held answer keeps the answer, so it says nothing.
  const error = milestones ? null : read.error ? String(read.error) : null;
  const { refresh } = read;
  return useMemo(() => {
    if (!on) return NONE;
    const heads = planHeads(milestones ?? []);
    const ids = new Set(heads.map((h) => h.id));
    return {
      on,
      heads,
      ids,
      isMilestone: (task) => ids.has(task.id) || isEpicTask(task, taskTypes),
      error,
      retry: () => void refresh(),
    };
  }, [on, milestones, taskTypes, error, refresh]);
}

/** Why the headers have no date and no state, and the way to read again. */
export function MilestoneReadError({ error, onRetry }: { error: string; onRetry: () => void }) {
  return (
    <div
      className="flex shrink-0 flex-wrap items-center gap-2 px-3 py-2 text-sm text-muted-foreground"
      role="alert"
      data-milestones-unread=""
    >
      <p>Could not read the milestones. {error}</p>
      <Button size="sm" variant="secondary" icon="RefreshCw" onClick={onRetry}>
        Try again
      </Button>
    </div>
  );
}

/**
 * The drag of a card between milestone groups. It writes through the plan door,
 * with the same Undo toast as "Put in a milestone". A take-out moves the task
 * to the top level, and its Undo puts it back through the same door.
 */
export function useMilestoneMove(
  read: MilestoneRead,
  setTasks: (next: (current: TaskRow[]) => TaskRow[]) => void,
  reload: () => Promise<void>,
  /** The dialog's own refresh: the lenses, the tree, the plan and the rows. */
  changed: () => void,
): MilestoneView["move"] {
  const toast = useToast();
  const announce = usePlanUndo(changed);

  const put = async (task: TaskRow, head: MilestoneHead) => {
    const body = {
      project_id: head.project_id ?? task.project_id,
      milestones: [{ milestone_id: head.id, tasks: [{ task_id: task.id }] }],
    };
    const shape = JSON.stringify(body);
    const result = await projectsApi.applyPlan({ ...body, idempotency_key: heldKey(shape) });
    answeredPlan();
    return result;
  };

  return async (task, target) => {
    const from = milestoneKey(task, read.ids);
    if (from === target) return true;
    const head = read.heads.find((h) => h.id === target) ?? null;
    if (target !== UNSET && !head) return false;
    const old = read.heads.find((h) => h.id === from) ?? null;
    setTasks((current) => optimisticMilestone(current, task.id, head));
    try {
      if (head) {
        const result = await put(task, head);
        announce(
          result.plan_id,
          result.replayed ? replayText(head.title) : movedText(result, head.title),
        );
      } else {
        await projectsApi.takeOutOfMilestone(task.id);
        toast.show({
          key: `projects:milestone-out:${task.id}`,
          variant: "success",
          title: old ? `Took “${task.title}” out of “${old.title}”.` : `Took “${task.title}” out of its milestone.`,
          action: old
            ? {
                label: "Undo",
                onClick: () =>
                  void put(task, old)
                    .then(changed)
                    .catch((err: Error) => void toast.show({ variant: "error", title: err.message })),
              }
            : undefined,
        });
      }
      changed();
      return true;
    } catch (err) {
      toast.show({ variant: "error", title: String((err as Error).message) });
      await reload();
      return false;
    }
  };
}
