"use client";

/**
 * UNDO-1 — binds `lib/taskUndo.ts` to the page's undo stack and the toast.
 *
 * A door calls `edited(...)` after its write landed. The member sees the
 * existing toast with an Undo action, and Ctrl+Z reverts the same step.
 * `after` refreshes that door's surface once a revert or redo has run.
 */

import { useToast } from "@/components/ui/Toast";
import { useUndo } from "@/components/UndoProvider";
import type { UndoEntry } from "@/lib/undo";

import { type TaskRow, projectsApi } from "../lib/api";
import { ASSIGN_ADD_REFUSED, type MemberAdded, assignedReceipt } from "../lib/assignees";
import type { BulkRequest } from "../lib/selection";
import {
  type BulkAssigned,
  type EditIo,
  bulkAssignGroups,
  recordAssigneesEdit,
  recordBulkAssign,
  recordTaskEdit,
  taskVersions,
} from "../lib/taskUndo";

export const taskEditIo: EditIo = {
  patch: (id, payload, ifMatch) => projectsApi.patchTask(id, payload, { ifMatch }),
  setAssignees: (id, list, ifMatch) => projectsApi.setAssignees(id, list, { ifMatch }),
  removeMember: (projectId, grantId, opts) => projectsApi.revokeAccess(projectId, grantId, opts),
  read: (id) => projectsApi.task(id),
  versions: taskVersions,
};

export function useTaskUndo() {
  const undoApi = useUndo();
  const toast = useToast();
  const hooksFor = (after: () => Promise<void> | void) => ({
    record: undoApi.record,
    notify: (message: string) => toast.show({ variant: "error", title: message }),
    after,
  });
  // ⚠️ A door that already raised a toast for this write passes its key, so
  // the Undo toast REPLACES that one in place (fix round 1, finding 5). Two
  // success toasts for one act said the same thing twice.
  //
  // The Undo button runs its entry through `undoApi.undoEntry`, the SAME
  // one-at-a-time gate as Ctrl+Z (fix round 1, finding 6). Called directly,
  // a click and Ctrl+Z in one round trip sent two writes.
  const offer = (taskId: string, title: string, entry: UndoEntry, key?: string) =>
    toast.show({
      key: key ?? `projects:undo:${taskId}`,
      variant: "success",
      title,
      action: {
        label: "Undo",
        onClick: () =>
          void undoApi
            .undoEntry(entry)
            .catch((e: Error) => toast.show({ variant: "error", title: String(e.message) })),
      },
    });

  return {
    /**
     * A PATCH of `patch` landed on `before`; `fresh` is what it returned.
     * `toastKey` is the key of the toast the door already raised for this
     * write, if any. The Undo toast takes its place.
     */
    edited(
      before: TaskRow,
      patch: Record<string, unknown>,
      fresh: { updated_at?: string | null } | null,
      opts: {
        label: string;
        receipt: string;
        after: () => Promise<void> | void;
        toastKey?: string;
      },
    ) {
      const entry = recordTaskEdit(taskEditIo, hooksFor(opts.after), {
        before,
        patch,
        version: fresh?.updated_at ?? null,
        label: opts.label,
      });
      offer(before.id, opts.receipt, entry, opts.toastKey);
    },
    assigneesEdited(
      id: string,
      before: readonly string[],
      next: readonly string[],
      opts: {
        label: string;
        after: () => Promise<void> | void;
        /** PJM-4: `members_added` of the answer. Undo takes them back too. */
        added?: readonly MemberAdded[];
      },
    ) {
      const entry = recordAssigneesEdit(taskEditIo, hooksFor(opts.after), {
        id,
        before,
        next,
        label: opts.label,
        added: opts.added,
      });
      offer(id, assignedReceipt(opts.added), entry);
    },
    /**
     * A bulk assign landed. Only one that added a person to the project gets
     * an Undo (PJM-4). `before` is the selection as it was before the write.
     * The toast says so when the same act changed more than the assignees,
     * because Undo takes back the assignees alone.
     */
    bulkAssigned(
      request: BulkRequest,
      before: readonly TaskRow[],
      results: readonly BulkAssigned[],
      after: () => Promise<void> | void,
    ) {
      const added = results.flatMap((r) => r.members_added ?? []);
      if (added.length === 0) return;
      const entry = recordBulkAssign(
        {
          removeMember: taskEditIo.removeMember,
          bulk: (ids, key, who) => projectsApi.bulkEdit({ task_ids: ids, [key]: [who] }),
        },
        hooksFor(after),
        {
          groups: bulkAssignGroups(request, before, results),
          added,
          label: "assigned the selected tasks",
        },
      );
      const more = request.patch || request.tags_add || request.tags_remove;
      offer(
        "bulk-assign",
        assignedReceipt(added) + (more ? ". Undo takes back the assignees only" : ""),
        entry,
      );
    },
    /**
     * The assignees of a task that a quick add just made. It is silent, as
     * before, unless the assign added a person to the project (PJM-4). Then
     * the member is told, and Undo takes back both. A refusal of rule 10 says
     * so, because the task is made and it has no assignee.
     */
    async assignNew(
      task: { id: string; title: string },
      assignees: string[],
      after: () => Promise<void> | void,
    ) {
      let saved: Awaited<ReturnType<typeof projectsApi.setAssignees>>;
      try {
        saved = await projectsApi.setAssignees(task.id, assignees);
      } catch (err) {
        const message = String((err as Error).message);
        if (!message.includes(ASSIGN_ADD_REFUSED)) throw err;
        toast.show({ variant: "error", title: `The task has no assignee. ${message}` });
        return;
      }
      if (saved.members_added?.length) {
        this.assigneesEdited(task.id, [], saved.assignees ?? assignees, {
          label: `changed assignees of ${task.title}`,
          after,
          added: saved.members_added,
        });
      }
    },
  };
}
