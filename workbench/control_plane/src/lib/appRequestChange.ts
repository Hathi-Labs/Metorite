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
 * - **A technical value** is exactly an id, a list of ids, or an id with a place (`TECHNICAL`). It leaves the
 *   readable part, and `technical` counts it. The card shows the count beside the fold "Show the exact values".
 * - **Anything else** (deep nesting, a shape that this file does not know, a long list) shows as its exact text, in place.
 *
 * The app and the agent write the field keys and the values, so both are hostile text:
 *
 * - A label comes from the key only, never from the manifest. An author must not rename what a member approves.
 * - Only a key that the store can hold (`PLAIN_KEY`) becomes words. Each other key shows as it is: `Field "due date"`.
 * - Text that reads as the words of the card stands in quotes (`readsAsCard`). The words of the card are muted.
 *
 * Pure: no fetch and no DOM. Fence: `lib/appRequestChange.test.ts` and `components/AppRequestCard.test.ts`.
 */
import {
  FILE_CHANGE_WORDS, FRAME_LABELS, cardFiles, payloadRows, shownData, valueText,
  type AppRequestCall, type AppRequestFile, type PayloadRow,
} from "@/lib/appRequest";
import { withoutBidi } from "@/lib/bidi";
import { formatWords } from "@/lib/cardFields";
import { displayValue } from "@/lib/studio/blocks";
import { checkValue } from "@/lib/studio/fieldCheck";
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

/** One line of a list of lines: "Events, line 1", what happens to it, and its rows. */
export interface ChangeLine {
  key: string;
  label: string;
  words: string;
  rows: ChangeRow[];
  /** The words of a line that shows no row. */
  empty?: string;
}

export interface StudioChange {
  rows: (ChangeRow | ChangeLine)[];
  /** The file rows of the card, as `payloadRows` makes them. */
  files: PayloadRow[];
  /** The whole call, as the card showed it before this part: no file id, and no stamp of the record (`if_match`). */
  exact: PayloadRow[];
  /** How many technical values the readable part leaves out. */
  technical: number;
  /** The words of a change that shows no row and no file. */
  empty?: string;
}

/** The label of the fold. */
export const EXACT_LABEL = "Show the exact values";
/** The line in the fold of a card with files, whose ids the card never shows. */
export const FILE_ID_LINE = "The ids of the files are left out. The list above shows each file.";
const CLEARED = "Cleared";
const LEFT_EMPTY = "Left empty";
const BLANK = "Blank text";
const EMPTY_LIST = "Empty list";
const ADDS = "Adds a line";
const CHANGES = "Changes a line";
const NO_VALUES = "No values";
const ONLY_TECHNICAL = "Technical values only";

/** The line beside the fold: how many technical values the readable part leaves out. */
export function technicalLine(count: number): string {
  if (count === 0) return "No value is left out.";
  return `${count} technical ${count === 1 ? "value is" : "values are"} left out, such as an id.`;
}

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
  ...FRAME_LABELS, "record id", "line id", "approval", "approve", "decline", "cleared", "technical values", "exact values",
  "show the exact values",
]);
/** A character with no ink, or a space that is not the plain one. */
const NO_INK = /[\p{Cc}\p{Cf}\p{Zl}\p{Zp}\u00a0\u034f\u115f\u1160\u2000-\u200a\u202f\u205f\u2800\u3000\u3164\uffa0]/gu;

/** A key as it is, with a code for each character that a member cannot see. */
function rawKey(key: string): string {
  return withoutBidi(key).replace(NO_INK, (c) => `\\u${c.codePointAt(0)!.toString(16).padStart(4, "0")}`);
}

/** The label of each key of one group. No two of them are equal, and none is equal to a label in `taken`. */
export function changeLabels(keys: readonly string[], taken: readonly string[] = []): string[] {
  const fold = (s: string) => s.replace(/\s+/g, " ").trim().toLowerCase();
  const count = (all: readonly string[], one: string) => all.filter((s) => s === one).length;
  const words = keys.map((k) => (PLAIN_KEY.test(k) ? formatWords(k).replace(/\s+/g, " ") : ""));
  const folded = words.map(fold);
  const used = new Set(taken.map(fold));
  const labels = keys.map((key, i) => {
    const own = words[i] && !CARD_LABELS.has(folded[i]) && !used.has(folded[i]) && count(folded, folded[i]) === 1;
    return own ? words[i] : `Field "${rawKey(key)}"`;
  });
  return labels.map((label, i) => (count(labels, label) === 1 ? label : `${label} (${i + 1})`));
}

// ── the values ───────────────────────────────────────────────────────────────

const CARD_WORDS: ReadonlySet<string> = new Set([
  CLEARED, LEFT_EMPTY, BLANK, EMPTY_LIST, ADDS, CHANGES, NO_VALUES, ONLY_TECHNICAL, EXACT_LABEL, "No value is left out", ...Object.values(FILE_CHANGE_WORDS),
].map((s) => s.toLowerCase()));

/** True when a text of the app or the agent reads as words of the card. The card then puts it in quotes. */
export function readsAsCard(text: string): boolean {
  const plain = text.normalize("NFKC").replace(/\p{Cf}/gu, "").replace(/\s+/g, " ").toLowerCase()
    .replace(/^[^\p{L}\p{N}]+|[^\p{L}\p{N}]+$/gu, "");
  return CARD_WORDS.has(plain) || /\btechnical values?\b/.test(plain) || /^linked to \d+ records?$/.test(plain);
}

const as = (type: FieldType, value: unknown) => displayValue({ key: "value", type }, value);
const fits = (type: FieldType, value: unknown) => checkValue({ key: "value", type }, value).ok;

/** A text whole. An ISO date or time reads in the zone of the member, as the screens of Studio show it. */
function textWords(raw: string): string {
  if (fits("date", raw)) return as("date", raw);
  if (fits("datetime", raw)) return as("datetime", raw);
  const text = withoutBidi(raw);
  return readsAsCard(text) || !text.replace(NO_INK, "").trim() ? `"${text}"` : text;
}

/** The words of one simple value, or null for a value of another shape. */
function simpleText(value: unknown): string | null {
  if (typeof value === "string") return textWords(value);
  if (typeof value === "boolean") return value ? "Yes" : "No";
  return typeof value === "number" ? String(value) : null;
}

/** The amounts, the points and the quantities. Each shape has exactly these keys, so nothing of the value is lost. */
function shapedText(value: Json): string | null {
  if (fits("money", value)) return as("money", value);
  if (fits("geo", value)) return as("geo", value);
  const { unit } = value;
  if (typeof unit !== "string" || !unit.trim()) return null;
  const quantity = { key: "value", type: "quantity" as const, units: [unit] };
  return checkValue(quantity, value).ok ? withoutBidi(displayValue(quantity, value)) : null;
}

/** The most values that a list shows as bullets. A longer one shows as its exact text. */
const MAX_BULLETS = 50;
/** The most lines of one save (`studio_rules.MAX_LINES_PER_SAVE`). */
const MAX_LINES = 49;

type Read = Pick<ChangeRow, "words" | "value" | "list"> & { technical: number };

/** One value as the readable part shows it. A read with a count and no text leaves the row out. */
function readValue(value: unknown, isNew: boolean): Read {
  if (value === null) return { words: isNew ? LEFT_EMPTY : CLEARED, technical: 0 };
  if (isTechnical(value)) return { technical: 1 };
  if (typeof value === "string" && !withoutBidi(value).replace(NO_INK, "").trim()) return { words: BLANK, technical: 0 };
  const text = simpleText(value);
  if (text !== null) return { value: text, technical: 0 };
  if (linkId(value)) return { words: linkedTo(1), technical: 1 };
  if (Array.isArray(value)) {
    if (value.length === 0) return { words: EMPTY_LIST, technical: 0 };
    const links = value.map(linkId);
    if (links.every((id) => id !== null)) return { words: linkedTo(new Set(links).size), technical: 1 };
    const list = value.map(simpleText);
    if (list.length <= MAX_BULLETS && list.every((s): s is string => s !== null)) return { list, technical: 0 };
  }
  const shaped = isPlain(value) ? shapedText(value) : null;
  return { value: shaped ?? valueText(value), technical: 0 };
}

/** The rows of the fields of one record or one line. */
function fieldRows(data: Json, isNew: boolean, at: string, taken: readonly string[] = []): { rows: ChangeRow[]; technical: number } {
  const labels = changeLabels(Object.keys(data), taken);
  const out: { rows: ChangeRow[]; technical: number } = { rows: [], technical: 0 };
  Object.entries(data).forEach(([key, value], i) => {
    const { technical, ...read } = readValue(value, isNew);
    out.technical += technical;
    if (Object.keys(read).length > 0) out.rows.push({ key: `${at}${withoutBidi(key)}`, label: labels[i], ...read });
  });
  return out;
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

function lineGroup(line: Line, label: string, key: string, hasFiles: boolean): { line: ChangeLine; technical: number } {
  const isNew = line.id === undefined;
  const { rows, technical } = fieldRows(line.data, isNew, `${key}:`);
  const empty = rows.length > 0 || hasFiles ? undefined : technical > 0 ? ONLY_TECHNICAL : NO_VALUES;
  return { line: { key, label, words: isNew ? ADDS : CHANGES, rows, empty }, technical: technical + (isNew ? 0 : 1) };
}

// ── the whole change ─────────────────────────────────────────────────────────

/** The parts of the call that are not in its body: the method, the path and the query. */
function addressRows(call: AppRequestCall): { rows: ChangeRow[]; technical: number } {
  const address = call.path ? `${call.method ?? ""} ${call.path}`.trim() : "";
  const door = call.method === "POST" && DOOR_PATH.test(call.path ?? "");
  const rows: ChangeRow[] = address && !door ? [{ key: "target", label: "Target", value: valueText(address) }] : [];
  const query = call.query ?? [];
  const shown = query.filter(([key, value]) => key !== "uses" || !DOOR_USES.test(value));
  const labels = changeLabels(shown.map(([key]) => key));
  shown.forEach(([key, value], i) => rows.push({ key: `query:${withoutBidi(key)}`, label: labels[i], value: valueText(value) }));
  return { rows, technical: (door ? 1 : 0) + query.length - shown.length };
}

/**
 * The change of one Studio request, as a member reads it. A call of a shape that the Studio door does not make still
 * shows each value: a body that is no object, and each key beside `id` and `data`, show as a row.
 */
export function studioChange(call: AppRequestCall, files?: readonly AppRequestFile[] | null): StudioChange {
  const all = payloadRows(call, files, { version: false });
  const fileRows = all.filter((r) => r.items);
  const named = cardFiles(files);
  const { rows: head, technical: address } = addressRows(call);
  const rows: (ChangeRow | ChangeLine)[] = [...head];
  let technical = address;
  const body = call.body;
  if (isPlain(body)) {
    const isNew = !Object.hasOwn(body, "id");
    const { id, data, ...rest } = body;
    if (isId(id)) technical += 1;
    else if (!isNew) rows.push({ key: "id", label: "Record id", value: valueText(id) });
    // A call with a `data` that is no object keeps it as one row.
    const extra = data === undefined || isPlain(data) ? rest : { ...rest, data };
    const more = fieldRows(extra, isNew, "body:", fileRows.map((r) => r.label));
    rows.push(...more.rows);
    technical += more.technical;
    if (isPlain(data)) {
      const shown = shownData(data, named);
      const keys = Object.keys(shown);
      const labels = changeLabels(keys, [...fileRows, ...more.rows].map((r) => r.label));
      keys.forEach((key, i) => {
        const at = `data:${withoutBidi(key)}`;
        const lines = linesOf(shown[key], isNew);
        if (lines) {
          lines.forEach((line, n) => {
            const own = named.some((f) => f.list === key && f.line === n + 1);
            const group = lineGroup(line, `${labels[i]}, line ${n + 1}`, `${at}:${n + 1}`, own);
            rows.push(group.line);
            technical += group.technical;
          });
          return;
        }
        const { technical: left, ...read } = readValue(shown[key], isNew);
        technical += left;
        if (Object.keys(read).length > 0) rows.push({ key: at, label: labels[i], ...read });
      });
    }
  } else if (body !== undefined && body !== null) {
    rows.push({ key: "body", label: "Body", value: valueText(body) });
  }
  const empty = rows.length + fileRows.length > 0 ? undefined : technical > 0 ? ONLY_TECHNICAL : NO_VALUES;
  return { rows, files: fileRows, exact: all.filter((r) => !r.items), technical, empty };
}
