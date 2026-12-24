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

export interface Press {
  x: number;
  y: number;
  at: number;
}

/** The same spot again, at once. The first press removed its row, so the next
 *  row's Done is now under the pointer or the finger. */
export function isRepeatPress(last: Press | null, next: Press): boolean {
  return (
    !!last &&
    next.at - last.at < 500 &&
    Math.abs(next.x - last.x) < 80 &&
    Math.abs(next.y - last.y) < 30
  );
}

/** One for all the rows: the second press lands on another row's button. */
let lastPress: Press | null = null;

export function InboxDoneButton({ id, title }: { id: string; title: string }) {
  const quickDispose = useTaskStore((s) => s.quickDispose);
  return (
    <Button
      variant="secondary"
      size="sm"
      icon="Check"
      aria-label={`Done: ${title}`}
      // 44 px for a finger on a phone.
      className="shrink-0 max-sm:min-h-11"
      // The row, and the Inbox's window listener, also act on Enter and Space.
      // Stop those two, so they press only this button. Ctrl+Z still passes.
      onKeyDown={(e) => {
        if (e.key === "Enter" || e.key === " ") e.stopPropagation();
      }}
      onClick={(e) => {
        e.stopPropagation();
        // A keyboard press reports a `detail` of 0, and passes.
        if (e.detail > 0) {
          const press = { x: e.clientX, y: e.clientY, at: e.timeStamp };
          const repeat = e.detail > 1 || isRepeatPress(lastPress, press);
          lastPress = press;
          if (repeat) return;
        }
        quickDispose(id, "DONE");
      }}
    >
      Done
    </Button>
  );
}
