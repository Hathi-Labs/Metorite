/**
 * The level of a sensitive field on a screen (SHARE-2c-2, `ai_studio_rows/SHARE-2.md`). Pure, with no import
 * of a value, so the kit of a custom screen can hold it.
 *
 * The server decides who gets a value and where it may go. The screen only reads the answer, in two forms:
 *
 * - The key is not there. The value is hidden from this member, or the field is empty. The server does not say
 *   which, so the screen says "Hidden". A member who reads the field (`withReads`) sees an empty field.
 * - The value is the mark `[restricted]` (`MARK` of `studio_access.py`). The value may not go to this place.
 *
 * Three rules follow, and each block asks this file. No block has a check of its own.
 *
 * 1. A title never comes from a sensitive field (`titleSlot`). `idName` then gives the words.
 * 2. A withheld value reads as a muted word (`withheldWord`).
 * 3. A write never sends a withheld value that the member did not type (`isWithheld`, and `leaveOut` of
 *    `formModel.ts`).
 *
 * A field with no level never takes one of these paths, except one that `can` names as hidden (`reads` is false,
 * SHARE-1f-2). ⚠️ `can` speaks of some record. So such a field can read "Hidden" where it is empty and not hidden. That is
 * the safe side: no screen says "empty" for a value that exists. Fence: `fieldLevel.test.ts` and `memberCan.test.ts`.
 */
import type { FieldSpec } from "./fieldCheck";
import type { MemberCan } from "./memberCan";

/** What the server sends in the place of a restricted value. The twin of `MARK` in `studio_access.py`. */
export const MARK = "[restricted]";
/** The word of a sensitive value that is not in the answer. */
export const HIDDEN_WORD = "Hidden";
/** The word of a sensitive value that reads `MARK`. */
export const RESTRICTED_WORD = "Restricted";
/** The key of the title when no field may name the record. Each record has it, and no field does. */
export const TITLE_IS_ID = "id";

type Leveled = Pick<FieldSpec, "sensitivity" | "reads">;

/** SHARE-2b. True for a personal or a restricted field. The twin of `level != NORMAL` in `record_title`. */
export const isSensitive = (f: Leveled | null | undefined): boolean => (f?.sensitivity ?? "normal") !== "normal";

/** The field that names a record: the first text field, else the first field. A sensitive one names no record (`titleSlot`). */
export const titleFieldOf = (fields: readonly FieldSpec[]): FieldSpec | undefined =>
  fields.find((f) => f.type === "text" && !f.many) ?? fields[0];

/** The key that names a record: the key of its title field, or `id` when that field is sensitive. */
export function titleSlot<F extends { key: string; sensitivity?: string | null }>(f: F | null | undefined): string | null {
  if (!f) return null;
  return isSensitive({ sensitivity: f.sensitivity ?? undefined }) ? TITLE_IS_ID : f.key;
}

/** The card fields of a card. A withheld title that is one of `listed` shows its value there, and it takes no slot of another field. */
export const cardSlots = (max: number, title: FieldSpec | undefined, listed: readonly FieldSpec[]): number =>
  max + (title && isSensitive(title) && listed.some((f) => f.key === title.key) ? 1 : 0);

const holdsMark = (v: unknown): boolean =>
  Array.isArray(v) ? v.some(holdsMark) : typeof v === "string" && v.trim() === MARK;

/** The word for a value that the server kept back, or null for a value that the screen may show. */
export function withheldWord(f: Leveled, v: unknown): string | null {
  if (!isSensitive(f) && f.reads !== false) return null;
  if (v === undefined) return f.reads ? null : HIDDEN_WORD;
  return holdsMark(v) ? RESTRICTED_WORD : null;
}

/** True when the server kept the value of this field back. A blank control over it must write nothing. */
export const isWithheld = (f: Leveled, v: unknown): boolean => withheldWord(f, v) !== null;

/** How many last marks of an id name a record. A time-ordered id shares its first marks. */
const ID_MARKS = 8;

/**
 * The words on the screen for a record that no field may name: the label of its object and the last marks of its
 * id, as "People 0000a1f1". Only the words. A key, a link and the title of the server keep the whole id.
 */
export const idName = (f: Pick<FieldSpec, "record"> | null | undefined, id: unknown): string =>
  `${f?.record || "Record"} ${String(id ?? "").slice(-ID_MARKS)}`.trim();

/** `idName` for a narrow place, as an event of the calendar: the marks come first, so a cut still tells two records apart. */
export const idNameCut = (f: Pick<FieldSpec, "record"> | null | undefined, id: unknown): string =>
  `${String(id ?? "").slice(-ID_MARKS)} ${f?.record || "Record"}`.trim();

/** Does this member read the field `key` of `object`? Undefined: no answer, so the field gets no mark. */
export type Reads = (object: string, key: string, sensitive: boolean) => boolean | undefined;

/**
 * SHARE-1f-2. True for a field that a save of an edit form sends only when the member touched it: a sensitive one, and
 * each field of a member with `can`. The stored record can hold a value that the form did not show.
 */
export const onlyTouched = (f: Leveled): boolean => isSensitive(f) || f.reads !== undefined;

/**
 * THE place that says which fields a member reads, so that a missing key means "empty" and not
 * "Hidden". The owner reads each one on the app surface (`withheld_keys` of `studio_access.py`). SHARE-1f-2: a viewer
 * reads each key that `unread` of `can` does not name, with a level or with none. `closed` cannot say it: it names keys that a member may not
 * write. With no `can`, or no such list, no field gets a mark, and a sensitive one then reads as hidden.
 */
export const readsFor = (access: "owner" | "viewer", can?: MemberCan): Reads => (object, key, sensitive) => {
  if (access === "owner") return sensitive ? true : undefined;
  const unread = can && Object.hasOwn(can, object) ? can[object].unread : null;
  return unread ? !unread.includes(key) : undefined;
};

interface LeveledObject { name: string; fields: readonly { key: string; sensitivity?: string | null }[] }

/** The objects with the `reads` mark on each field that has an answer. The same array when there is none. */
export function withReads<O extends LeveledObject>(objects: readonly O[], reads: Reads): readonly O[] {
  const mark = (o: O, f: O["fields"][number]) => reads(o.name, f.key, isSensitive({ sensitivity: f.sensitivity ?? undefined }));
  if (!objects.some((o) => o.fields?.some((f) => mark(o, f) !== undefined))) return objects;
  return objects.map((o) => ({ ...o, fields: o.fields.map((f) => { const r = mark(o, f); return r === undefined ? f : { ...f, reads: r }; }) }));
}
