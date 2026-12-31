"use client";

/**
 * Projects · the "…" menus of the task card (task 7308).
 *
 * The owner could not find how to delete a task from its card: Delete was only
 * in the right-click menu of a board card. This file gives the card two menus:
 *
 *   - `TaskCardMenu`, the "…" in the card's header, for the open task.
 *   - `SubtaskRowMenu`, the "…" and the right-click of one subtask row.
 *
 * **No second vocabulary.** Every entry comes from `lib/taskMenu.ts`, the
 * registry that the board reads, so the words and the order are the same.
 * **No second confirm.** `useTaskDelete` opens the board's `DeleteTaskDialog`.
 *
 * The menus own the delete. `TaskPanel` draws the header menu, in Projects and
 * on My Day. `TaskBody` draws the rows, so My Tasks and Calendar get the row
 * menu too. Their own header keeps its Delete button. A host only learns that
 * its list is old.
 *
 * ⚠️ The menu draws in `document.body`. The card can sit in a box with a
 * transform, and a `fixed` menu inside one lands in the wrong place.
 * React still sends the keys of a portal through the card, so `TaskPanel`
 * ignores a key from outside its own element.
 */

import { type ReactNode, useRef, useState } from "react";
import { createPortal } from "react-dom";

import { useAccess } from "@/components/AccessProvider";
import { ContextMenu, type CtxItem } from "@/components/ContextMenu";
import { themedIcon } from "@/components/Icon";
import Button from "@/components/ui/Button";
import { useToast } from "@/components/ui/Toast";
import { useViewMode } from "@/components/ViewModeProvider";
import { useMilestoneFlag } from "@/lib/useMilestoneFlag";

import { type StatusRow, type TaskRow, projectsApi } from "../lib/api";
import { taskDeepLink } from "../lib/card";
import { afterDeleteTitle } from "../lib/deleteSubtasks";
import type { SubtaskRow } from "../lib/relations";
import {
  type TaskMenuActions,
  type TaskMenuContext,
  taskMenuItems,
  taskMenuKind,
} from "../lib/taskMenu";
import DeleteTaskDialog from "./DeleteTaskDialog";
import { useSubtaskComplete } from "./useSubtaskComplete";
import { useTaskUndo } from "./useTaskUndo";

/** The registry's entries as the shared menu's items. Delete reads as danger. */
export function cardMenuItems(ctx: TaskMenuContext, actions: TaskMenuActions): CtxItem[] {
  return taskMenuItems(ctx).map((entry): CtxItem =>
    entry.kind === "item"
      ? {
          kind: "item",
          label: entry.label,
          icon: entry.icon ? themedIcon(entry.icon) : undefined,
          checked: entry.checked,
          danger: taskMenuKind(entry.id) === "task.delete",
          onSelect: () => entry.run(actions, ctx),
        }
      : entry,
  );
}

/**
 * Delete one task, with the board's dialog and the board's words. `ask` opens
 * the dialog. A refusal of the server shows its own words, and changes nothing.
 */
function useTaskDelete(onDeleted: (taskId: string) => void | Promise<void>) {
  const [doomed, setDoomed] = useState<{ id: string; title: string } | null>(null);
  const { isMobile } = useViewMode();
  const toast = useToast();

  async function run(taskId: string, deleteSubtaskIds: string[], deleteAllSubtasks: boolean) {
    try {
      const done = await projectsApi.deleteTask(taskId, { deleteSubtaskIds, deleteAllSubtasks });
      toast.show({ variant: "success", title: afterDeleteTitle(done.cascaded) });
    } catch (err) {
      toast.show({
        variant: "error",
        title: "Couldn't delete the task",
        description: String((err as Error).message),
      });
      return;
    }
    await onDeleted(taskId);
  }

  const dialog = doomed ? (
    <DeleteTaskDialog
      key={doomed.id}
      taskId={doomed.id}
      title={doomed.title}
      isMobile={isMobile}
      onCancel={() => setDoomed(null)}
      onConfirm={(ids, all) => {
        setDoomed(null);
        void run(doomed.id, ids, all);
      }}
    />
  ) : null;

  return { ask: (task: Pick<TaskRow, "id" | "title">) => setDoomed({ id: task.id, title: task.title }), dialog };
}

/** Put the task's link on the clipboard. A refused write claims nothing. */
function useCopyLink() {
  const orgId = useAccess().access.organization?.id ?? null;
  return (task: Pick<TaskRow, "id">) => {
    void navigator.clipboard
      ?.writeText(taskDeepLink(task, window.location.origin, orgId))
      .catch(() => undefined);
  };
}

type At = { x: number; y: number } | null;

/** The menu itself, in `document.body`. It takes the focus, and gives it back. */
function Popup({ at, items, onClose }: { at: At; items: CtxItem[]; onClose: () => void }) {
  if (!at) return null;
  return createPortal(
    <ContextMenu x={at.x} y={at.y} items={items} autoFocus onClose={onClose} />,
    document.body,
  );
}

/** The "…" button, and the place under it where its menu opens. */
function MoreButton({
  label,
  open,
  onOpen,
  boxRef,
}: {
  label: string;
  open: boolean;
  onOpen: (at: { x: number; y: number }) => void;
  /** The box of the button. The shared `Button` takes no ref (it is in the Studio kit). */
  boxRef: React.RefObject<HTMLSpanElement | null>;
}) {
  return (
    <span ref={boxRef} className="inline-flex shrink-0">
      <Button
        variant="ghost"
        size="icon-xs"
        icon="MoreHorizontal"
        aria-label={label}
        title={label}
        aria-haspopup="menu"
        aria-expanded={open}
        onClick={(event) => {
          const box = event.currentTarget.getBoundingClientRect();
          onOpen({ x: box.left, y: box.bottom + 4 });
        }}
      />
    </span>
  );
}

/** What each menu of the card cannot do. The registry then drops the entry. */
const noop = () => undefined;

/**
 * The "…" of the card's header. It holds what acts on the open task: Copy
 * link, Move to project and Delete. The status has its own control in the
 * card, so the menu does not list the lanes a second time.
 */
export function TaskCardMenu({
  task,
  onMoveToProject,
  onPutInMilestone,
  onDeleted,
}: {
  task: TaskRow;
  onMoveToProject?: () => void;
  /** EM-3. The page withholds it on a task that is a milestone. */
  onPutInMilestone?: () => void;
  onDeleted: () => void;
}) {
  const [at, setAt] = useState<At>(null);
  const box = useRef<HTMLSpanElement | null>(null);
  const copyLink = useCopyLink();
  const removal = useTaskDelete(onDeleted);
  const milestones = useMilestoneFlag();

  const ctx: TaskMenuContext = {
    task,
    statuses: [],
    canSelect: false,
    selected: false,
    isOpen: true,
    canMoveToProject: Boolean(onMoveToProject),
    canPutInMilestone: Boolean(onPutInMilestone) && !task.archived_at,
    milestones,
    canDelete: task.can_delete !== false,
  };
  const items = cardMenuItems(ctx, {
    open: noop,
    toggleSelect: noop,
    setStatus: noop,
    copyLink,
    moveToProject: () => onMoveToProject?.(),
    putInMilestone: () => onPutInMilestone?.(),
    deleteTask: removal.ask,
  });

  return (
    <>
      <MoreButton label="More for this task" open={at !== null} onOpen={setAt} boxRef={box} />
      <Popup
        at={at}
        items={items}
        onClose={() => {
          setAt(null);
          box.current?.querySelector("button")?.focus();
        }}
      />
      {removal.dialog}
    </>
  );
}

/**
 * One subtask row of the card. `children` is the row's own button, which opens
 * the subtask. A right-click anywhere on the row and the "…" open one menu.
 *
 * The list of subtasks carries no delete right. So the menu opens at once, and
 * a read of the subtask behind it takes Delete away when the member may not.
 * The server refuses in any case, and its words show.
 */
export function SubtaskRowMenu({
  child,
  parentProjectId,
  statuses,
  onOpen,
  onChanged,
  children,
}: {
  child: SubtaskRow;
  parentProjectId: string | null;
  statuses: readonly StatusRow[];
  onOpen: () => void;
  onChanged: () => void | Promise<void>;
  children: ReactNode;
}) {
  const [at, setAt] = useState<At>(null);
  const [full, setFull] = useState<TaskRow | null>(null);
  const box = useRef<HTMLSpanElement | null>(null);
  const toast = useToast();
  const taskUndo = useTaskUndo();
  const subtaskComplete = useSubtaskComplete();
  const copyLink = useCopyLink();
  const removal = useTaskDelete(() => onChanged());

  function openAt(place: { x: number; y: number }) {
    setAt(place);
    setFull(null);
    void projectsApi.task(child.id).then(setFull, () => undefined);
  }

  async function setStatus(statusId: string) {
    if (statusId === child.status_id) return;
    try {
      // D-PM-38: the one door of a status move. A move to Done asks about the
      // open subtasks first. This row carries no count, so the relations give it.
      if (statuses.find((s) => s.id === statusId)?.category === "done") {
        const [row, open] = await Promise.all([
          projectsApi.task(child.id),
          projectsApi
            .relations(child.id)
            .then((r) => Math.max(0, (r.progress?.total ?? 0) - (r.progress?.done ?? 0))),
        ]);
        if (await subtaskComplete.changeStatus(row, statusId, statuses, onChanged, open)) return;
      }
      const fresh = await projectsApi.patchTask(child.id, { status_id: statusId });
      taskUndo.edited({ ...fresh, status_id: child.status_id }, { status_id: statusId }, fresh, {
        label: `moved ${child.title}`,
        receipt: `Moved to ${statuses.find((s) => s.id === statusId)?.name ?? "a new lane"}`,
        after: onChanged,
      });
      await onChanged();
    } catch (err) {
      toast.show({
        variant: "error",
        title: "Couldn't change the status",
        description: String((err as Error).message),
      });
    }
  }

  // The lanes are those of the parent's project. A subtask in another project
  // has other lanes, so its menu lists none.
  const sameProject = !full || !parentProjectId || full.project_id === parentProjectId;
  const task = full ?? ({ ...child, project_id: parentProjectId ?? "" } as unknown as TaskRow);
  const ctx: TaskMenuContext = {
    task,
    statuses: sameProject ? statuses : [],
    canSelect: false,
    selected: false,
    canDelete: full?.can_delete !== false,
  };
  const items = cardMenuItems(ctx, {
    open: onOpen,
    toggleSelect: noop,
    copyLink,
    setStatus: (_task, statusId) => void setStatus(statusId),
    deleteTask: removal.ask,
  });

  return (
    <li
      className="flex items-center gap-1"
      onContextMenu={(event) => {
        // The menu and the dialog draw outside the row, and React still sends
        // their right-click here.
        if (!event.currentTarget.contains(event.target as Node)) return;
        event.preventDefault();
        openAt({ x: event.clientX, y: event.clientY });
      }}
    >
      {children}
      <MoreButton
        label={`More for ${child.title}`}
        open={at !== null}
        onOpen={openAt}
        boxRef={box}
      />
      <Popup
        at={at}
        items={items}
        onClose={() => {
          setAt(null);
          box.current?.querySelector("button")?.focus();
        }}
      />
      {removal.dialog}
      {subtaskComplete.dialog}
    </li>
  );
}
