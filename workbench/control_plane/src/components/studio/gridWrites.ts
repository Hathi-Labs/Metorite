/**
 * STU-L4c-2 (task 5076). May the Table and the Board write? This module is swapped.
 *
 * The app draws both blocks with this module: a cell edits, a row has its actions, rows take a
 * tick for a bulk run, and a card moves to another lane. The frame of a custom screen only shows
 * rows. So the kit build (`lib/studio/frameBuild.ts`) puts `lib/studio/kitGridWrites.ts` in its
 * place. Both modules export the same names.
 *
 * A write from the frame is a later slice (`ai_studio_rows/L4.md` L4c). Import this module by its
 * `@/` path only, because the build swaps that specifier.
 */
export const BLOCK_WRITES: boolean = true;
