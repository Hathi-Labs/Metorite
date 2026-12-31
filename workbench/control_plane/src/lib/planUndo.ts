/**
 * The words of the undo of a plan, for each screen that offers it (WS-39 EM-3
 * and EM-5). The toast of Projects and the receipt of the chat both say this
 * text, so one act has one answer. `projectsApi.undoPlan` is the one client.
 *
 * Pure, and with no import, so the chat does not load the Plan view for it.
 * Fence: `src/lib/archiveUndo.test.ts`.
 */

/** What the text needs from `POST /projects/plan/undo`. */
export interface PlanUndoAnswer {
  left?: { title?: string | null; message?: string }[];
  /** The tasks of the plan that the member cannot see. */
  hidden?: number;
}

/** True when the undo left work that somebody changed. */
export function planUndoLeft(answer: PlanUndoAnswer | null): boolean {
  return (answer?.left ?? []).length > 0;
}

/**
 * What an undo did. `hidden` counts the tasks of the plan that the member
 * cannot see, whether the undo took them back or not.
 */
export function planUndoWords(answer: PlanUndoAnswer | null): string {
  const hidden = answer?.hidden ?? 0;
  const unseen = hidden === 0 ? "" : ` You cannot see ${hidden === 1 ? "1 task" : `${hidden} tasks`} of this plan.`;
  if (!planUndoLeft(answer)) return `Undone.${unseen}`;
  const rows = (answer?.left ?? []).map((row) => (row.title ? `${row.title}: ${row.message ?? ""}` : row.message ?? "").trim());
  return `Some things stay. ${rows.join(" ")}`.trim() + unseen;
}
