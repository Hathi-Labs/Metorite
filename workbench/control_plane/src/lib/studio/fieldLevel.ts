/**
 * The level of a sensitive field on a screen (SHARE-2c-2, `ai_studio_rows/SHARE-2.md`). Pure, with no import
 * of a value, so the kit of a custom screen can hold it.
 *
 * The server decides who gets a value and where it may go. The screen only reads the answer, in two forms:
 *
 * - The key is not there. The value is hidden from this member, or the field is empty. The server does not say
 *   which, so the screen says "Hidden" and never shows an empty value.
 * - The value is the mark `[restricted]` (`MARK` of `studio_access.py`). The value may not go to this place.
 *
 * Three rules follow, and each block asks this file. No block has a check of its own.
 *
 * 1. A title never comes from a sensitive field (`titleSlot`). The id of the record is then the title.
 * 2. A withheld value reads as a muted word (`withheldWord`).
 * 3. A write never sends a withheld value that the member did not type (`isWithheld`, and `leaveOut` of
 *    `formModel.ts`).
 *
 * A field with no level never takes one of these paths. Fence: `fieldLevel.test.ts`.
 */
import type { FieldSpec } from "./fieldCheck";

/** What the server sends in the place of a restricted value. The twin of `MARK` in `studio_access.py`. */
export const MARK = "[restricted]";
/** The word of a sensitive value that is not in the answer. */
export const HIDDEN_WORD = "Hidden";
/** The word of a sensitive value that reads `MARK`. */
export const RESTRICTED_WORD = "Restricted";
/** The key of the title when no field may name the record. Each record has it, and no field does. */
export const TITLE_IS_ID = "id";

type Leveled = Pick<FieldSpec, "sensitivity">;

/** SHARE-2b. True for a personal or a restricted field. The twin of `level != NORMAL` in `record_title`. */
export const isSensitive = (f: Leveled | null | undefined): boolean => (f?.sensitivity ?? "normal") !== "normal";

/** The key that names a record: the key of its title field, or `id` when that field is sensitive. */
export function titleSlot<F extends { key: string; sensitivity?: string | null }>(f: F | null | undefined): string | null {
  if (!f) return null;
  return isSensitive({ sensitivity: f.sensitivity ?? undefined }) ? TITLE_IS_ID : f.key;
}

const holdsMark = (v: unknown): boolean =>
  Array.isArray(v) ? v.some(holdsMark) : typeof v === "string" && v.trim() === MARK;

/** The word for a value that the server kept back, or null for a value that the screen may show. */
export function withheldWord(f: Leveled, v: unknown): string | null {
  if (!isSensitive(f)) return null;
  if (v === undefined) return HIDDEN_WORD;
  return holdsMark(v) ? RESTRICTED_WORD : null;
}

/** True when the server kept the value of this field back. A blank control over it must write nothing. */
export const isWithheld = (f: Leveled, v: unknown): boolean => withheldWord(f, v) !== null;

/** How many last marks of an id a picker shows. A time-ordered id shares its first marks. */
export const ID_MARKS = 8;

/** The hint of a pick that only its id names: the last marks of the id. Undefined for a field with no level. */
export const idHint = (title: Leveled | null | undefined, id: string): string | undefined =>
  isSensitive(title) && id ? id.slice(-ID_MARKS) : undefined;
