/**
 * The saves and the Undo of two CRM settings cards (CRM-U17b-2a,
 * `crm_platform.md` §20.21). Pure, so a test with no DOM drives each rule.
 *
 * A settings control saves a whole value, such as the access rule or the map
 * of record names. Its Undo writes the OLD value again through the SAME
 * write path, and its redo writes the new one. Each entry puts a value in
 * place and adds nothing, so it is idempotent: `useAction` may run it twice
 * (rule 6 of `lib/useAction.ts`). A failed write throws, and the SaveMark
 * shows `UNDO_FAILED`.
 *
 * ⚠️ There is no conflict check. When another admin changes the same value
 * between the save and the Undo, the Undo wins and overwrites that change.
 * `lib/undo.ts` says the same ("undo wins"), and Projects works the same way.
 */

import type { ActionSpec } from "@/lib/useAction";
import type { UndoEntry } from "@/lib/undo";

import type { CrmAccess } from "./access";
import { labelsBody, rowsOf, type NameRows } from "./recordNames";
import type { SourceLabels } from "./views";

export function putBack<T>(
  put: (value: T) => Promise<unknown>,
  before: T,
  after: T,
  label: string,
): UndoEntry {
  return {
    label,
    undo: async () => {
      await put(before);
    },
    redo: async () => {
      await put(after);
    },
  };
}

export type AccessValue = { access: CrmAccess; access_groups: string[] };

/**
 * The one write path of the Access card. The save, the Undo and the redo all
 * run it: the write first, then the mode read is dropped so the page sees it.
 */
export function accessPut(
  api: { saveAccess: (value: AccessValue) => Promise<unknown> },
  invalidate: () => void,
): (value: AccessValue) => Promise<void> {
  return async (value) => {
    await api.saveAccess(value);
    invalidate();
  };
}

/** The select and the groups are off while a write runs. */
export function accessSelectDisabled(phase: string): boolean {
  return phase === "running";
}

/** The rule as the card shows it. A missing or unknown value reads "admins only". */
export function storedAccess(
  access: string | undefined | null,
  groups: readonly string[] | undefined | null,
): AccessValue {
  const known = access === "everyone" || access === "groups" ? access : "admins";
  return { access: known, access_groups: [...(groups ?? [])] };
}

/** The save of the Access card: Undo writes the STORED rule back. */
export function accessSaveSpec(opts: {
  put: (value: AccessValue) => Promise<unknown>;
  stored: AccessValue;
  next: AccessValue;
}): ActionSpec<unknown> {
  const { put, stored, next } = opts;
  return {
    write: () => put(next),
    undo: putBack(put, stored, next, "the access rule"),
    failure: "The access did not save. Try again.",
  };
}

/**
 * The save of the Record names card. `rows` are the typed boxes and `stored`
 * the last saved names. Undo writes the STORED names back, never the draft.
 */
export function namesSaveSpec(opts: {
  put: (body: ReturnType<typeof labelsBody>) => Promise<unknown>;
  rows: NameRows;
  stored: SourceLabels | null | undefined;
}): ActionSpec<unknown> {
  const { put, rows, stored } = opts;
  const after = labelsBody(rows);
  const before = labelsBody(rowsOf(stored));
  return {
    write: () => put(after),
    undo: putBack(put, before, after, "the record names"),
    failure: "The record names did not save. Try again.",
  };
}
