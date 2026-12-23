"use client";

/**
 * The Done control of one inbox row (MW-1, `one_projects_app.md` §9d.3 item 1).
 * The card and the table draw this one control.
 *
 * It closes the task through the store's DONE path, `quickDispose(id, "DONE")`.
 * The store asks about open subtasks (D-PM-38) and offers Undo. Clarify stays
 * the main act of a row, so this is a secondary button.
 */

import Button from "@/components/ui/Button";

import { useTaskStore } from "../lib/taskStore";

export function InboxDoneButton({ id }: { id: string }) {
  const quickDispose = useTaskStore((s) => s.quickDispose);
  return (
    <Button
      variant="secondary"
      size="sm"
      icon="Check"
      // 44 px for a finger on a phone.
      className="shrink-0 max-sm:min-h-11"
      // The row, and the Inbox's window listener, also act on Enter and Space.
      // Stop those two, so they press only this button. Ctrl+Z still passes.
      onKeyDown={(e) => {
        if (e.key === "Enter" || e.key === " ") e.stopPropagation();
      }}
      onClick={(e) => {
        e.stopPropagation();
        quickDispose(id, "DONE");
      }}
    >
      Done
    </Button>
  );
}
