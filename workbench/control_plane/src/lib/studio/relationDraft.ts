/**
 * STU-L4b-2 (task 5070). The draft of a picked relation, apart from the picker.
 *
 * `StudioForm` goes into the kit of a custom screen, and `relationPick.ts` cannot (its imports
 * reach the network). So the pure parts live here. `relationPick.ts` re-exports both.
 */

/** The ids of a picked relation draft, one on each line. */
export function draftIds(draft: string): string[] {
  return draft.split("\n").map((s) => s.trim()).filter(Boolean);
}

/** The draft of a list of ids. */
export function idsDraft(ids: readonly string[]): string {
  return [...new Set(ids)].join("\n");
}
