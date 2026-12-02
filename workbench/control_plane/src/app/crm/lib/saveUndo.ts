/**
 * The Undo of a CRM settings save (CRM-U17b-2a, `crm_platform.md` §20.21).
 *
 * A settings control saves a whole value, such as the access rule or the map
 * of record names. Its Undo writes the OLD value again through the SAME
 * write path, and its redo writes the new one. Each entry puts a value in
 * place and adds nothing, so it is idempotent: `useAction` may run it twice
 * (rule 6 of `lib/useAction.ts`). A failed write throws, and the SaveMark
 * shows `UNDO_FAILED`.
 */

import type { UndoEntry } from "@/lib/undo";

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
