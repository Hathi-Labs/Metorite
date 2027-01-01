"use client";

/**
 * The milestones of the open project, for the canvases (WS-39 EM-7, §13.10.6).
 *
 * The page reads them once and passes them down through one context, so Board,
 * List, Table and Timeline say the same thing. With the flag off the context
 * holds `OFF`: no header, no chip, no line, and every canvas is as before.
 */
import { createContext, useContext, useMemo } from "react";

import Button from "@/components/ui/Button";
import { useToast } from "@/components/ui/Toast";
import { useUndo } from "@/components/UndoProvider";

import { type TaskRow, type TaskTypeRow, projectsApi } from "../lib/api";
import { optimisticDrop } from "../lib/board";
import { type CascadeLane, completionAsk } from "../lib/cascadeAsk";
import {
  type DropIo,
  type DropPlan,
  type DropResult,
  type UndoAnswer,
  dropIntoMilestone,
  inTurn,
} from "../lib/milestoneDrop";
import { UNSET } from "../lib/grouping";
import { type MilestoneHead, milestoneKey, optimisticMilestone, planHeads } from "../lib/milestoneGroups";
import { movedText } from "../lib/planView";
import { isEpicTask } from "../lib/taskEpic";
import { createVersionLedger, taskVersions } from "../lib/taskUndo";
import { answeredPlan, heldKey, replayText } from "./planActions";
import { usePlanRead } from "./usePlanRead";

/** The versions that the writes of a milestone drag gave. */
const dragVersions = createVersionLedger();
/** The versions that only a move of the milestone Undo may send. */
const readVersions = createVersionLedger();

function newestOf(id: string, ...held: (string | null)[]): string | null {
  const newest = createVersionLedger();
  for (const version of held) newest.note(id, version);
  return newest.get(id);
}

export interface MilestoneRead {
  on: boolean;
  heads: readonly MilestoneHead[];
  ids: ReadonlySet<string>;
  /** True while more tasks can load, so a count of a group can be short. */
  more?: boolean;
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
   * *patch* is the other field of the same drop. False means that the server
   * refused the milestone, and then nothing was written.
   */
  move: (
    task: TaskRow,
    target: string,
    patch?: Record<string, string | number | null> | null,
  ) => Promise<boolean>;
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

/** What the drag needs from the page for a second field on the same drop. */
export interface MilestoneMoveExtras {
  statuses: readonly (CascadeLane & { name?: string | null })[];
  /** Ask whether the open subtasks close with their parent (D-PM-38). */
  ask: (open: number, subject?: string | null) => Promise<boolean>;
}

/**
 * The drag of a card between milestone groups, with the other field of the same
 * drop. One message and one Undo for the whole gesture, also on Ctrl+Z. The
 * order of the writes and of the Undo is in `lib/milestoneDrop.ts`.
 */
export function useMilestoneMove(
  read: MilestoneRead,
  setTasks: (next: (current: TaskRow[]) => TaskRow[]) => void,
  reload: () => Promise<void>,
  /** The dialog's own refresh: the lenses, the tree, the plan and the rows. */
  changed: () => void,
  extras?: MilestoneMoveExtras,
): MilestoneView["move"] {
  const toast = useToast();
  const undoApi = useUndo();

  const ioFor = (task: TaskRow, head: MilestoneHead | null): DropIo => ({
    put: async () => {
      const target = head as MilestoneHead;
      const body = {
        project_id: target.project_id ?? task.project_id,
        milestones: [{ milestone_id: target.id, tasks: [{ task_id: task.id }] }],
      };
      const shape = JSON.stringify(body);
      const result = await projectsApi.applyPlan({ ...body, idempotency_key: heldKey(shape) });
      answeredPlan();
      const mine = result.moved.find((m) => m.id === task.id);
      return {
        text: result.replayed ? replayText(target.title) : movedText(result, target.title),
        from: mine?.moved_from?.id ?? null,
        moved: result.moved.some((m) => m.id === task.id),
        version: mine?.version ?? null,
      };
    },
    move: async (parentId, ifMatch) => {
      const row = await projectsApi.moveUnder(task.id, parentId, ifMatch);
      // The task left its milestone, so the next plan of it needs a new key.
      answeredPlan();
      return row;
    },
    // The drag decides which of its versions the shared ledger gets.
    patch: (payload, ifMatch, includeSubtasks) =>
      projectsApi.patchTask(task.id, payload, { ifMatch, includeSubtasks, ledger: false }),
    read: (id) => projectsApi.task(id),
    writeStatus: (id, statusId, ifMatch) =>
      projectsApi.patchTask(id, { status_id: statusId }, { ifMatch, ledger: id !== task.id }),
    shared: () => taskVersions.get(task.id),
    version: () => newestOf(task.id, taskVersions.get(task.id), dragVersions.get(task.id)),
    note: (version, chained) => {
      dragVersions.note(task.id, version);
      if (chained) taskVersions.note(task.id, version);
    },
    moveVersion: () => newestOf(
      task.id,
      taskVersions.get(task.id),
      dragVersions.get(task.id),
      readVersions.get(task.id),
    ),
    noteRead: (version) => readVersions.note(task.id, version),
  });

  /** One toast with Undo, and the same step for Ctrl+Z. */
  const offer = (task: TaskRow, plan: DropPlan, io: DropIo, result: DropResult) => {
    const key = `projects:milestone-drop:${task.id}`;
    let undo = result.undo;
    if (!undo) {
      toast.show({ key, ...result.message });
      return;
    }
    let applied = true;
    let redo: UndoAnswer["redo"];
    // Ctrl+Z draws no error of its own, so each step says its fault here. The
    // step then throws, so it stays on the stack.
    const entry = {
      label: `moved ${task.title}`,
      spent: () => (applied ? !undo : !redo),
      undo: async () => {
        if (!applied || !undo) return;
        let answer: Awaited<ReturnType<NonNullable<typeof undo>>>;
        try {
          answer = await undo();
        } catch (err) {
          const title = (err as Error).message;
          toast.show({ key, variant: "error", title, action });
          throw err;
        }
        applied = !answer.done;
        // A refusal ends the step: it has no second Undo and no Redo.
        if (!answer.done) undo = null;
        redo = answer.redo;
        toast.show({ key, variant: answer.variant, title: answer.title });
        changed();
      },
      redo: async () => {
        if (applied || !redo) return;
        let again: DropResult;
        try {
          again = await redo();
        } catch (err) {
          toast.show({ key, variant: "error", title: (err as Error).message });
          // The server can have the move, so the board reads again.
          changed();
          throw err;
        }
        undo = again.undo;
        applied = again.moved;
        // A refusal ends the step here too.
        if (!again.moved) redo = undefined;
        toast.show({ key, ...again.message });
        changed();
      },
    };
    undoApi.record(entry);
    /** The toast's Undo. The step itself says a fault. */
    const action = {
      label: "Undo",
      onClick: (): void => void undoApi.undoEntry(entry).catch(() => {}),
    };
    toast.show({ key, ...result.message, action });
  };

  return async (task, target, patch = null) => {
    const from = milestoneKey(task, read.ids);
    if (from === target) return true;
    const head = read.heads.find((h) => h.id === target) ?? null;
    if (target !== UNSET && !head) return false;
    const old = read.heads.find((h) => h.id === from) ?? null;
    const statuses = extras?.statuses ?? [];
    const status = patch && typeof patch.status_id === "string" ? patch.status_id : null;
    // The question comes before the first write.
    const open =
      status && Object.keys(patch ?? {}).length === 1 ? completionAsk(task, status, statuses) : 0;
    const plan: DropPlan = {
      task,
      to: head ? { id: head.id, title: head.title } : null,
      from:
        from === UNSET
          ? null
          : {
              id: from,
              title: old?.title ?? task.milestone?.title ?? "its milestone",
              projectId: old?.project_id ?? null,
            },
      fromArchived: Boolean(task.milestone?.archived),
      patch: patch && Object.keys(patch).length ? patch : null,
      includeSubtasks: open && extras ? await extras.ask(open, task.title) : undefined,
      statusName: (id) => statuses.find((s) => s.id === id)?.name ?? null,
      titleOf: (id) => read.heads.find((h) => h.id === id)?.title ?? null,
    };
    setTasks((current) =>
      optimisticDrop(optimisticMilestone(current, task.id, head), task.id, patch),
    );
    const io = ioFor(task, head);
    const result = await inTurn(task.id, () => dropIntoMilestone(plan, io));
    if (!result.moved) {
      toast.show(result.message);
      await reload();
      return false;
    }
    offer(task, plan, io, result);
    changed();
    return true;
  };
}
