/**
 * Who owns a task type, a tag or a custom field (`project_management_app.md`
 * §14.9, row HP-3a, task 6484).
 *
 * `project_id: null` alone does not say it. It means the whole organization,
 * or a space or project that the member cannot see. The server tells the two
 * apart with `owner_hidden`, so each reader asks here.
 */
export interface VocabOwner {
  project_id?: string | null;
  owner_hidden?: boolean | null;
}

/** The row belongs to a space or project that the member cannot see. */
export function ownerHidden(row: VocabOwner): boolean {
  return row.owner_hidden === true;
}

/** The row belongs to the whole organization, and every project shares it. */
export function orgWide(row: VocabOwner): boolean {
  return row.project_id === null && !ownerHidden(row);
}

/** Why each edit control of such a row is off. It names no space. */
export const OWNER_HIDDEN_NOTE =
  "It belongs to a space or project that you cannot open. Your tasks can " +
  "still use it. Ask a person who can open it to change it.";
