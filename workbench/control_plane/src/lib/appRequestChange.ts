/**
 * The readable part of the approval card of a Studio change (task 6727).
 *
 * Spec: `project-docs/specs/external_agent_access.md` §19.5 ("The card"). `components/AppRequestChange.tsx` draws it. A
 * card of another source does not use this file.
 *
 * The rule of D8 stays: a member can see each value that they approve. So this file never drops a value in silence.
 *
 * - **A value in words.** Null, a yes or a no, a date, an amount and a list read as words. The words come from the
 *   one formatter of Studio (`displayValue`). Text stays whole.
 * - **A technical value** is exactly an id, a list of ids, or an id with a place (`TECHNICAL`). Its field keeps its
 *   row, and the value reads "1 id" or "2 ids". So a member sees WHICH fields change, always. A caller cannot point
 *   `approved_by` at another id with no sign on the card.
 * - **The address of the change** (the target, the id of the record, the stamp of the record and the ids of the changed
 *   lines) stays out of the list. `below` says which of them are out, and the fold "Show the exact values" holds each one.
 * - **Anything else** (deep nesting, a shape that this file does not know, a long list) shows as its exact text, in place.
 *
 * The app and the agent write the field keys and the values, so both are hostile text:
 *
 * - A label comes from the key only, never from the manifest. An author must not rename what a member approves.
 * - Only a key that the store can hold (`PLAIN_KEY`) becomes words. Each other key shows as it is: `Field "due date"`.
 * - Text that reads as the words of the card stands in quotes (`readsAsCard`). The words of the card are muted.
 *
 * **The type of a field** (task 6775) comes from the server (`card.fields`), and never from the call or the manifest. A
 * percent, a duration and a rating then show in their unit, through `displayValue`. A value that does not fit its type
 * shows as the call holds it. A relation shows the names of its records, where the member may read them. A blank text
 * that the store reads as no change says "No change". A card with no types reads as before.
 *
 * The gateway takes a call of 32 KiB, and the door does not check the shape of a value before the card opens. So each
 * step here is linear in the size of the call: a text or a deep value of an attacker never holds the page.
 *
 * Pure: no fetch and no DOM. Fence: `lib/appRequestChange.test.ts` and `components/AppRequestCard.test.ts`.
 */
import {
  FILE_CHANGE_WORDS, FRAME_LABELS, cardFiles, fileRows, payloadRows, shownData, valueText,
  type AppRequestCall, type AppRequestFields, type AppRequestFile, type FileRow, type PayloadRow,
} from "@/lib/appRequest";
import { browserTimeZone } from "@/app/tasks/lib/utils";
import { withoutBidi } from "@/lib/bidi";
import { formatCardDate, formatWords } from "@/lib/cardFields";
import { dateText, offsetMinutes, pad, wallParts } from "@/lib/reminderClock";
import { LINKED_RECORD, displayValue } from "@/lib/studio/blocks";
import { checkValue, type FieldSpec } from "@/lib/studio/fieldCheck";
import type { FieldType } from "@/lib/studio/manifest";

/** One row of the readable part. `words` are words of the card, drawn muted. `value` and `list` are values. */
export interface ChangeRow {
  key: string;
  label: string;
  words?: string;
  value?: string;
  /** The values of a list, one bullet each. */
  list?: string[];
}

/** One line of a list of lines: "Events, line 1", what happens to it, its fields and then its files. */
export interface ChangeLine {
  key: string;
  label: string;
  words: string;
  rows: (ChangeRow | FileRow)[];
  /** The words of a line that shows no row. */
  empty?: string;
}

export interface StudioChange {
  /**
   * The list, in its order: each field, each file row of the record, and then each line. So a field or a file of the
   * record never reads as a part of the last line. A file of a line with no group comes last, with its full label.
   */
  rows: (ChangeRow | FileRow | ChangeLine)[];
  /** True when the list has a file row, of the record or of a line. */
  hasFiles: boolean;
  /** The whole call with the stamp of the record (`if_match`). It leaves out only the fields of the file rows. */
  exact: PayloadRow[];
  /** The sentence that says what the fold holds and the list does not. */
  below: string;
  /** The words of a change that shows no row and no file. */
  empty?: string;
}

/** The label of the fold. */
export const EXACT_LABEL = "Show the exact values";
/** The line in the fold of a card with files, whose ids the card never shows. */
export const FILE_ID_LINE = "Each file field and its ids are left out here. The list above shows the files.";
const CLEARED = "Cleared";
const LEFT_EMPTY = "Left empty";
const BLANK = "Blank text";
const NONE = "None";
const NO_CHANGE = "No change";
const ADDS = "Adds a line";
const CHANGES = "Changes a line";
const NO_FIELDS = "No fields";

const NOTHING_OUT = "The exact text of each value is below.";

/** What the list can leave out, in the order of the sentence. Each part has the word of its row in the fold. */
const PARTS = ["the target", "the record id", "the version", "each line id", "each id in the list", "each exact time"] as const;
export type BelowPart = (typeof PARTS)[number];

/** The sentence beside the fold: each part of the call that the list leaves out. */
export function belowLine(parts: readonly BelowPart[]): string {
  if (parts.length === 0) return NOTHING_OUT;
  const text = parts.length === 1 ? parts[0] : `${parts.slice(0, -1).join(", ")} and ${parts[parts.length - 1]}`;
  return `${text[0].toUpperCase()}${text.slice(1)} ${parts.length === 1 ? "is" : "are"} below.`;
}

const idCount = (count: number) => `${count} ${count === 1 ? "id" : "ids"}`;
const linkedTo = (count: number) => `Linked to ${count} ${count === 1 ? "record" : "records"}`;

// ── what is technical ────────────────────────────────────────────────────────

const ID = "[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}";
/** The whole text is one id. The case of the letters does not matter, as in the store. */
const ONE_ID = new RegExp(`^${ID}$`, "i");
/** The whole text is an id, ids with a comma between them, or an id with a place of at most 6 digits. */
const TECHNICAL = new RegExp(`^${ID}(?::[0-9]{1,6}|(?:,${ID})*)$`, "i");
/** The path of the one Studio door (`invoke.DOOR_TEMPLATE`). */
const DOOR_PATH = new RegExp(`^/studio/apps/${ID}/actions/[A-Za-z0-9_.:-]{1,200}$`, "i");
/** The object and the verb that the server puts in the query. The title of the card says both in words. */
const DOOR_USES = /^object:[a-z][a-z0-9_]{0,47}\.[a-z_]{1,32}$/;

const isId = (v: unknown): v is string => typeof v === "string" && ONE_ID.test(v);

/** True when the value is exactly an id, an id with a place, or a list of ids. One more character makes it text. */
export function isTechnical(value: unknown): boolean {
  if (typeof value === "string") return TECHNICAL.test(value);
  return Array.isArray(value) && value.length > 0 && value.every(isId);
}

/** How many ids a technical value holds. An id with a place is one id. */
const idsIn = (value: unknown) => (Array.isArray(value) ? value.length : String(value).split(",").length);

type Json = Record<string, unknown>;
const isPlain = (v: unknown): v is Json => typeof v === "object" && v !== null && !Array.isArray(v);
const hasExactly = (v: Json, ...keys: string[]) => Object.keys(v).length === keys.length && keys.every((k) => Object.hasOwn(v, k));

/** The id of a link to one record, `{ id }`, or null. */
const linkId = (v: unknown): string | null => (isPlain(v) && hasExactly(v, "id") && isId(v.id) ? v.id.toLowerCase() : null);

// ── the labels ───────────────────────────────────────────────────────────────

/** A field key that the store can hold (`studio_fields.NAME_PATTERN`). */
const PLAIN_KEY = /^[a-z][a-z0-9_]{0,47}$/;
/** The labels and the words that belong to the card. A field that would read so keeps its key. */
const CARD_LABELS: ReadonlySet<string> = new Set([
  ...FRAME_LABELS, "record id", "line id", "approval", "approve", "decline", "cleared", "exact values",
  "show the exact values",
]);
/** A character with no ink, or a space that is not the plain one. */
const NO_INK = /[\p{Cc}\p{Cf}\p{DI}\p{Zl}\p{Zp}\u00a0\u2000-\u200a\u202f\u205f\u2800\u3000]/gu;
/** The characters of it that draw as a space. Unicode calls four of them a letter. */
const LIKE_SPACE = /[\s\p{Cc}\u115f\u1160\u2800\u3164\uffa0]+/gu;

/** A key as it is, with a code for each character that a member cannot see. */
function rawKey(key: string): string {
  return withoutBidi(key).replace(NO_INK, (c) => `\\u${c.codePointAt(0)!.toString(16).padStart(4, "0")}`);
}

/** The label of each key of one group. No two of them are equal, and none is equal to a label in `taken`. */
export function changeLabels(keys: readonly string[], taken: readonly string[] = []): string[] {
  const fold = (s: string) => s.replace(/\s+/g, " ").trim().toLowerCase();
  const counts = (all: readonly string[]) => all.reduce((m, one) => m.set(one, (m.get(one) ?? 0) + 1), new Map<string, number>());
  const words = keys.map((k) => (PLAIN_KEY.test(k) ? formatWords(k).replace(/\s+/g, " ") : ""));
  const folded = words.map(fold);
  const same = counts(folded);
  const used = new Set(taken.map(fold));
  const labels = keys.map((key, i) => {
    const own = words[i] && !CARD_LABELS.has(folded[i]) && !used.has(folded[i]) && same.get(folded[i]) === 1;
    return own ? words[i] : `Field "${rawKey(key)}"`;
  });
  const twice = counts(labels);
  return labels.map((label, i) => (twice.get(label) === 1 ? label : `${label} (${i + 1})`));
}

// ── the values ───────────────────────────────────────────────────────────────

const CARD_WORDS: ReadonlySet<string> = new Set([
  CLEARED, LEFT_EMPTY, BLANK, NONE, NO_CHANGE, LINKED_RECORD, ADDS, CHANGES, NO_FIELDS, EXACT_LABEL, ...Object.values(FILE_CHANGE_WORDS),
].map((s) => s.toLowerCase()));
/** The words of the card that hold a count, and the sentence of `belowLine`. */
const CARD_PHRASES = [
  /^\p{N}+ (?:ids?|technical values?)$/u, /^linked to \p{N}+ records?$/u,
  /^(?:the (?:target|record id|version|exact text)|each (?:line id|id|exact time))\b.* (?:is|are) below$/,
];

/** No words of the card are longer than this. */
const LONGEST_WORDS = 200;
const LETTER = /[\p{L}\p{N}]/u;

/** True when a text of the app or the agent reads as words of the card. The card then puts it in quotes. */
export function readsAsCard(text: string): boolean {
  // Hidden characters go before the length counts, so they cannot carry the words of the card over the limit.
  const seen = text.replace(LIKE_SPACE, " ").replace(/[\p{Cf}\p{DI}]/gu, "").trim();
  if (seen.length > LONGEST_WORDS) return false;
  const chars = [...seen.normalize("NFKC").replace(LIKE_SPACE, " ").toLowerCase()];
  const first = chars.findIndex((c) => LETTER.test(c));
  const plain = chars.slice(first, chars.findLastIndex((c) => LETTER.test(c)) + 1).join("");
  return CARD_WORDS.has(plain) || CARD_PHRASES.some((phrase) => phrase.test(plain));
}

const as = (type: FieldType, value: unknown) => displayValue({ key: "value", type }, value);
const fits = (type: FieldType, value: unknown) => checkValue({ key: "value", type }, value).ok;
/** The formatter words the years 1000 to 9999. */
const inYears = (year: number) => year >= 1000 && year <= 9999;

/**
 * What the readable part notes while it reads a call: the parts that only the fold holds. `zone` is the zone that each
 * time shows in. With no zone, it is the zone of the browser.
 */
class Out extends Set<BelowPart> {
  constructor(readonly zone: string = browserTimeZone() ?? "UTC") {
    super();
  }
}

/**
 * An ISO time in `zone`, or null for any other text. The seconds show when they are not zero. A fraction of a second does
 * not show, and an hour that comes twice at a clock change reads the same. So the caller notes "each exact time".
 *
 * Task 6940. The zone is the saved zone of the member, as on the card of a CRM change. The screens of Studio show the clock
 * of the browser. So a time names its zone when the browser shows another clock at that moment.
 */
function timeWords(raw: string, zone: string): string | null {
  const checked = checkValue({ key: "value", type: "datetime" }, raw);
  if (!checked.ok) return null;
  const when = new Date(String(checked.value));
  const { year, month, day, hour, minute, second } = wallParts(when.getTime(), zone);
  if (!inYears(year)) return null;
  const words = `${formatCardDate(`${dateText(year, month, day)}T${pad(hour)}:${pad(minute)}`)}${second ? `:${pad(second)}` : ""}`;
  return offsetMinutes(when.getTime(), zone) === -when.getTimezoneOffset() ? words : `${words}, ${zoneName(when, zone)}`;
}

const zoneName = (when: Date, zone: string): string =>
  new Intl.DateTimeFormat(undefined, { timeZone: zone, timeZoneName: "long" }).formatToParts(when).find((p) => p.type === "timeZoneName")?.value ?? zone;

/** A text whole. It stands in quotes when it reads as the card, or when it starts or ends with white space. */
function quoted(raw: string): string {
  const text = withoutBidi(raw);
  return text !== text.trim() || readsAsCard(text) || !text.replace(NO_INK, "").trim() ? `"${text}"` : text;
}

const isSimple = (v: unknown): v is string | boolean | number => ["string", "boolean", "number"].includes(typeof v);

/** The words of one simple value. */
function simpleText(value: string | boolean | number, out: Out): string {
  if (typeof value === "boolean") return value ? "Yes" : "No";
  if (typeof value === "number") return String(value);
  if (fits("date", value) && inYears(Number(value.slice(0, 4)))) return as("date", value);
  const time = timeWords(value, out.zone);
  if (time !== null) out.add("each exact time");
  return time ?? quoted(value);
}

/** The most levels of lists and objects that a value shows with indents. Each level adds its indent to each line. */
const MAX_LEVELS = 20;

/**
 * The exact text of a value, as `valueText` gives it. A deeper value goes on one line: with indents, the text of a deep
 * value of 32 KiB has 50 million characters. This walk has no recursion, because `JSON.stringify` fails on 9,000 levels.
 */
export function exactText(value: unknown): string {
  if (typeof value !== "object" || value === null) return valueText(value);
  const text: string[] = [];
  let deepest = 0;
  const todo: { at: number; value?: unknown; text?: string }[] = [{ at: 1, value }];
  for (let one = todo.pop(); one; one = todo.pop()) {
    const { at, value: v } = one;
    if (one.text !== undefined) text.push(one.text);
    else if (typeof v !== "object" || v === null) text.push(JSON.stringify(v) ?? "null");
    else {
      deepest = Math.max(deepest, at);
      const isList = Array.isArray(v);
      const parts = Object.entries(v).map(([key, inner], i) => ({ before: `${i ? "," : ""}${isList ? "" : `${JSON.stringify(key)}:`}`, inner: inner as unknown }));
      todo.push({ at, text: isList ? "]" : "}" });
      for (const { before, inner } of parts.reverse()) todo.push({ at: at + 1, value: inner }, { at, text: before });
      text.push(isList ? "[" : "{");
    }
  }
  return deepest > MAX_LEVELS ? withoutBidi(text.join("")) : valueText(value);
}

/** The amounts, the points and the quantities. Each shape has exactly these keys, so nothing of the value is lost. */
function shapedText(value: Json): string | null {
  if (fits("money", value)) return as("money", value);
  if (fits("geo", value)) return as("geo", value);
  const { unit } = value;
  // A unit with a hidden character, a new line or a space at its end shows as its exact text.
  if (typeof unit !== "string" || !unit.trim() || unit !== unit.trim() || unit.search(NO_INK) >= 0) return null;
  const quantity = { key: "value", type: "quantity" as const, units: [unit] };
  return checkValue(quantity, value).ok ? quoted(displayValue(quantity, value)) : null;
}

/** The most values that a list shows as bullets. A longer one shows as its exact text. */
const MAX_BULLETS = 50;
/** The most lines of one save (`studio_rules.MAX_LINES_PER_SAVE`). */
const MAX_LINES = 49;

type Read = Pick<ChangeRow, "words" | "value" | "list">;

// ── what the server says of a field (task 6775) ──────────────────────────────

/** The types whose stored number is not the number that a member reads. */
const UNIT_TYPES: ReadonlySet<string> = new Set<FieldType>(["percent", "duration", "rating"]);

/** What the server says of one field: its unit, the names of its records, and a blank that changes nothing. */
interface Hint {
  spec?: FieldSpec;
  names?: readonly (string | null)[];
  blank?: boolean;
}
/** The hint of the field `field` of the record, or of the line `line` of the lines field `list`. */
type Hints = (field: string, list?: string, line?: number) => Hint | undefined;

const isText = (v: unknown): v is string => typeof v === "string";
const listOf = (v: unknown): Json[] => (Array.isArray(v) ? v.filter(isPlain) : []);
const placeKey = (field: unknown, list?: unknown, line?: unknown) => JSON.stringify([field, list ?? null, line ?? null]);

/** The hints of a card. An entry of another shape gives none, so its field reads as on a card with no types. */
export function fieldHints(fields?: AppRequestFields | null): Hints {
  const from: Json = isPlain(fields) ? fields : {};
  const types = new Map<string, FieldSpec>();
  for (const { field, type, list, min, max } of listOf(from.types)) {
    if (!isText(field) || !isText(type) || !UNIT_TYPES.has(type)) continue;
    const bounds = typeof min === "number" && typeof max === "number" ? { min, max } : null;
    // A rating with no bounds would read against the default ones, which can be wrong.
    if (type !== "rating" || bounds) types.set(placeKey(field, list), { key: "value", type: type as FieldType, ...bounds });
  }
  const names = new Map<string, readonly (string | null)[]>();
  for (const one of listOf(from.names)) {
    if (Array.isArray(one.names)) names.set(placeKey(one.field, one.list, one.line), one.names.map((n: unknown) => (isText(n) && n.trim() ? n : null)));
  }
  const blanks = new Set(listOf(from.blanks).map((b) => placeKey(b.field, b.list, b.line)));
  return (field, list, line) => {
    const at = placeKey(field, list, line);
    return { spec: types.get(placeKey(field, list)), names: names.get(at), blank: blanks.has(at) };
  };
}

/** A number in its unit, or null when the value does not fit the type. The store then refuses it. */
function unitText(value: unknown, spec: FieldSpec): string | null {
  return checkValue(spec, value).ok ? displayValue(spec, value) : null;
}

/** The value of a field as the server knows it, or null when the server says nothing that fits the value. */
function readKnown(value: unknown, hint: Hint, out: Out): Read | null {
  if (hint.blank && isText(value) && !value.trim()) return { words: NO_CHANGE };
  const items: unknown[] = Array.isArray(value) ? value : [value];
  if (items.length === 0 || items.length > MAX_BULLETS) return null;
  const as = (texts: string[]): Read => (Array.isArray(value) ? { list: texts } : { value: texts[0] });
  if (hint.spec) {
    const spec = hint.spec;
    const texts = items.map((one) => unitText(one, spec));
    return texts.every(isText) ? as(texts) : null;
  }
  const { names } = hint;
  if (!names || names.length !== items.length || !items.every((one) => linkId(one) !== null)) return null;
  // The name is text of a record, so it can be hostile. The id stays in the fold.
  out.add("each id in the list");
  return names.some((n) => n !== null) ? as(names.map((n) => (n === null ? LINKED_RECORD : quoted(n)))) : null;
}

/**
 * One value as the readable part shows it. Each value gives words, a text or a list, so no field loses its row. It
 * notes in `out` when the fold holds more than the row: an id, or an exact time.
 */
function readValue(value: unknown, isNew: boolean, out: Out): Read {
  const ids = (words: string): Read => {
    out.add("each id in the list");
    return { words };
  };
  if (value === null) return { words: isNew ? LEFT_EMPTY : CLEARED };
  if (isTechnical(value)) return ids(idCount(idsIn(value)));
  if (typeof value === "string" && !withoutBidi(value).replace(NO_INK, "").trim()) return { words: BLANK };
  if (isSimple(value)) return { value: simpleText(value, out) };
  if (linkId(value)) return ids(linkedTo(1));
  if (Array.isArray(value)) {
    if (value.length === 0) return { words: NONE };
    const links = value.map(linkId);
    if (links.every((id) => id !== null)) return ids(linkedTo(new Set(links).size));
    if (value.length <= MAX_BULLETS && value.every(isSimple)) return { list: value.map((one) => simpleText(one, out)) };
  }
  const shaped = isPlain(value) ? shapedText(value) : null;
  return { value: shaped ?? exactText(value) };
}

/** The row of one field. */
function fieldRow(key: string, label: string, value: unknown, isNew: boolean, out: Out, hint?: Hint): ChangeRow {
  return { key, label, ...((hint && readKnown(value, hint, out)) ?? readValue(value, isNew, out)) };
}

/** The rows of the fields of one record or one line: one for each field, always. */
function fieldRows(
  data: Json, isNew: boolean, at: string, out: Out, taken: readonly string[] = [], hintOf?: (field: string) => Hint | undefined,
): ChangeRow[] {
  const labels = changeLabels(Object.keys(data), taken);
  return Object.entries(data).map(([key, value], i) => fieldRow(`${at}${withoutBidi(key)}`, labels[i], value, isNew, out, hintOf?.(key)));
}

// ── the lines ────────────────────────────────────────────────────────────────

interface Line {
  id?: string;
  data: Json;
}

/**
 * The lines of a lines field, or null for any other value. The door takes exactly two shapes (`invoke._split_lines`):
 * `{ data }` is a new line, and `{ id, data }` changes the line with that id. A new record takes new lines only. A save
 * removes no line, and a line that the list does not name stays as it is.
 */
function linesOf(value: unknown, isNew: boolean): Line[] | null {
  if (!Array.isArray(value) || value.length === 0 || value.length > MAX_LINES) return null;
  const good = value.every((one) => isPlain(one) && isPlain(one.data)
    && (hasExactly(one, "data") || (!isNew && hasExactly(one, "id", "data") && isId(one.id))));
  return good ? (value as Line[]) : null;
}

/** The group of one line. `own` holds the files of the line. Without its place, a file gets the short label ("Photo"). */
function lineGroup(line: Line, label: string, key: string, own: readonly AppRequestFile[], out: Out, hintOf: (field: string) => Hint | undefined): ChangeLine {
  const isNew = line.id === undefined;
  if (!isNew) out.add("each line id");
  const short = fileRows(own.map(({ field, change, name }) => ({ field, change, name })));
  const files = fileRows(own).map((row, i) => ({ ...row, label: short[i].label }));
  const rows = [...fieldRows(line.data, isNew, `${key}:`, out, files.map((r) => r.label), hintOf), ...files];
  return { key, label, words: isNew ? ADDS : CHANGES, rows, empty: rows.length > 0 ? undefined : NO_FIELDS };
}

// ── the whole change ─────────────────────────────────────────────────────────

/** The method, the path and the query of a call that is not exactly the door of Studio. The door itself gives no row. */
function addressRows(call: AppRequestCall, out: Out): ChangeRow[] {
  const address = call.path ? `${call.method ?? ""} ${call.path}`.trim() : "";
  const door = call.method === "POST" && DOOR_PATH.test(call.path ?? "");
  if (door) out.add("the target");
  const rows: ChangeRow[] = address && !door ? [{ key: "target", label: "Target", value: valueText(address) }] : [];
  const shown = (call.query ?? []).filter(([key, value]) => !door || key !== "uses" || !DOOR_USES.test(value));
  const labels = changeLabels(shown.map(([key]) => key));
  shown.forEach(([key, value], i) => rows.push({ key: `query:${withoutBidi(key)}`, label: labels[i], value: valueText(value) }));
  return rows;
}

/**
 * The change of one Studio request, as a member reads it. A call of a shape that the Studio door does not make still
 * shows each value: a body that is no object, and each key beside `id` and `data`, show as a row. A time shows in `zone`.
 */
export function studioChange(
  call: AppRequestCall, files?: readonly AppRequestFile[] | null, fields?: AppRequestFields | null, zone?: string,
): StudioChange {
  const hints = fieldHints(fields);
  const all = payloadRows(call, files, exactText);
  const named = cardFiles(files);
  const fileLabels = all.filter((r) => r.items).map((r) => r.label);
  const out = new Out(zone);
  const rows: ChangeRow[] = addressRows(call, out);
  const groups: ChangeLine[] = [];
  /** The files that a group shows. */
  const placed = new Set<AppRequestFile>();
  if (call.if_match) out.add("the version");
  const body = call.body;
  if (isPlain(body)) {
    const isNew = !Object.hasOwn(body, "id");
    const { id, data, ...rest } = body;
    if (isId(id)) out.add("the record id");
    else if (!isNew) rows.push({ key: "id", label: "Record id", value: exactText(id) });
    // A call with a `data` that is no object keeps it as one row.
    const extra = data === undefined || isPlain(data) ? rest : { ...rest, data };
    const more = fieldRows(extra, isNew, "body:", out, fileLabels);
    rows.push(...more);
    if (isPlain(data)) {
      const shown = shownData(data, named);
      const keys = Object.keys(shown);
      const labels = changeLabels(keys, [...fileLabels, ...more.map((r) => r.label)]);
      keys.forEach((key, i) => {
        const at = `data:${withoutBidi(key)}`;
        const lines = linesOf(shown[key], isNew);
        if (!lines) {
          rows.push(fieldRow(at, labels[i], shown[key], isNew, out, hints(key)));
          return;
        }
        lines.forEach((line, n) => {
          const own = named.filter((f) => f.list === key && f.line === n + 1);
          own.forEach((f) => placed.add(f));
          groups.push(lineGroup(line, `${labels[i]}, line ${n + 1}`, `${at}:${n + 1}`, own, out, (field) => hints(field, key, n + 1)));
        });
      });
    }
  } else if (body !== undefined && body !== null) {
    rows.push({ key: "body", label: "Body", value: exactText(body) });
  }
  const list = [
    ...rows, ...fileRows(named.filter((f) => f.list === undefined)), ...groups,
    ...fileRows(named.filter((f) => f.list !== undefined && !placed.has(f))),
  ];
  return {
    rows: list, hasFiles: named.length > 0, exact: all.filter((r) => !r.items), below: belowLine(PARTS.filter((part) => out.has(part))),
    empty: list.length > 0 ? undefined : NO_FIELDS,
  };
}
