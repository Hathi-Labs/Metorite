// ── The filter words of a core list (WS-53 CRM-UI-1, task 3705) ────────────
//
// Spec: project-docs/specs/crm_platform.md section 21.3, the row CRM-UI-1.
//
// For an org on `CRM_CORE_FILTER_WORDS_ORGS`, the layout says `words_on`, and
// the list, both boards and the export take `custom.<key><word>=<value>` on a
// custom field (CRM-UI-1g, `field_sql.core_word_filter`). A view keeps each
// word in `words`, as `region.has` to `nor`. This file holds every rule of a
// word on the client: which words a type takes, which the panel offers, the
// value of each, the chip, and the check before the fetch.
//
// Pure, so the vitest setup (no DOM) tests every rule. `FilterBar.tsx` draws
// what this file decides.
//
// ⚠️ The gateway is the authority. `CORE_WORDS_BY_TYPE` and the two limits
// are literals on purpose: `tests/unit/test_crm_filter_words_parity.py` reads
// them out of this file and compares them with `field_sql.core_words` and
// `views.py`. A change on one side only turns it red (R7).

import { dropWords, setCustom, setWord } from "@/lib/filterModel";

import { isDateValue, type FieldLayout } from "./fieldLayout";
import type { FieldDef } from "./fields";
import { pickable } from "./fields";
import type { SavedView } from "./savedViews";
import type { CrmView } from "./urlState";

/** The words of a core custom filter: `field_sql.CORE_WORDS`. */
export const CORE_WORDS = [".has", ".starts", ".from", ".to", ".not", ".empty"] as const;
export type CoreWord = (typeof CORE_WORDS)[number];

/**
 * The words that `field_sql.core_words` gives each field type. The panel
 * offers fewer (`OFFERED_WORDS`), and never more. Fence:
 * `test_crm_filter_words_parity.py`.
 */
export const CORE_WORDS_BY_TYPE: Readonly<Record<string, readonly CoreWord[]>> = {
  text: [".has", ".starts", ".not", ".empty"],
  textarea: [".has", ".starts", ".not", ".empty"],
  email: [".has", ".starts", ".not", ".empty"],
  phone: [".has", ".starts", ".not", ".empty"],
  url: [".has", ".starts", ".not", ".empty"],
  select: [".has", ".starts", ".not", ".empty"],
  multiselect: [".has", ".starts", ".not", ".empty"],
  lookup: [".has", ".starts", ".not", ".empty"],
  number: [".from", ".to", ".not", ".empty"],
  decimal: [".from", ".to", ".not", ".empty"],
  currency: [".from", ".to", ".not", ".empty"],
  percent: [".from", ".to", ".not", ".empty"],
  date: [".from", ".to", ".not", ".empty"],
  datetime: [".from", ".to", ".not", ".empty"],
  boolean: [".not", ".empty"],
};

/** The most words of one view: `views.MAX_CUSTOM_WORDS`. */
export const MAX_CUSTOM_WORDS = 20;
/** The longest value of one word: `views.MAX_WORD_VALUE`. */
export const MAX_WORD_VALUE = 200;

/** How the panel draws a field with words. `FilterBar.tsx` reads it. */
export type WordKind = "options" | "text" | "number" | "date" | "datetime" | "boolean";

/** The type of each kind that the panel offers with words on. */
const KIND_OF_TYPE: Readonly<Record<string, WordKind>> = {
  select: "options",
  multiselect: "options",
  text: "text",
  textarea: "text",
  email: "text",
  phone: "text",
  url: "text",
  number: "number",
  decimal: "number",
  currency: "number",
  percent: "number",
  date: "date",
  datetime: "datetime",
  boolean: "boolean",
};

/**
 * The words the panel offers for each kind. A lookup and a fixed column take
 * none. A boolean takes "is empty" beside today's Yes and No.
 *
 * ⚠️ A number and a datetime take no "is not" here, although the gateway
 * takes `.not` on them. `.not` compares the exact stored text. So a stored
 * `55.0` is not excluded by "is not 55", and a stored time is never equal
 * to a day. The panel would show a filter that the rows do not obey, so it
 * offers less. `pruneWords` drops and names such a word of an old link or
 * view (verify round 1, P1-1 and P2-3).
 */
export const OFFERED_WORDS: Readonly<Record<WordKind, readonly CoreWord[]>> = {
  options: [".has", ".starts", ".not", ".empty"],
  text: [".has", ".starts", ".not", ".empty"],
  number: [".from", ".to", ".empty"],
  date: [".from", ".to", ".not", ".empty"],
  datetime: [".from", ".to", ".empty"],
  boolean: [".empty"],
};

/** The kind of a custom field with words, or null when it takes no word. */
export function wordKindOf(def: Pick<FieldDef, "type" | "is_system">): WordKind | null {
  if (def.is_system) return null;
  return Object.hasOwn(KIND_OF_TYPE, def.type) ? KIND_OF_TYPE[def.type] : null;
}

// ── The operators of the editor ─────────────────────────────────────────────

/**
 * One choice of the operator control. `in` is "one of" a picklist and `eq`
 * is the equals of today. Both write `custom` (`.in` on the wire), as before.
 * Each other choice writes one or two words.
 */
export type WordOp =
  | "in"
  | "eq"
  | "has"
  | "starts"
  | "not"
  | "from"
  | "to"
  | "between"
  | "empty"
  | "filled";

const OP_LABEL: Record<WordOp, string> = {
  in: "is one of",
  eq: "equals",
  has: "contains",
  starts: "starts with",
  not: "is not",
  from: "at least",
  to: "at most",
  between: "between",
  empty: "is empty",
  filled: "is not empty",
};

/** The choices of the operator control for each kind, in order. */
export function wordOps(kind: WordKind): Array<{ value: WordOp; label: string }> {
  const ops: WordOp[] =
    kind === "options"
      ? ["in", "has", "starts", "not", "empty", "filled"]
      : kind === "text"
        ? ["has", "starts", "not", "empty", "filled"]
        : kind === "number"
          ? ["eq", "from", "to", "between", "empty", "filled"]
          : kind === "date"
            ? ["eq", "from", "to", "between", "not", "empty", "filled"]
            : kind === "datetime"
              ? ["from", "to", "between", "empty", "filled"]
              : ["empty", "filled"];
  // A day is "on", "from" and "to". A number is "equals", "at least" and "at most".
  const dated: Partial<Record<WordOp, string>> =
    kind === "date" || kind === "datetime" ? { eq: "on", from: "from", to: "to" } : {};
  return ops.map((value) => ({ value, label: dated[value] ?? OP_LABEL[value] }));
}

/** The words of one field of the view, by word. */
export function fieldWords(view: CrmView, key: string): Partial<Record<CoreWord, string>> {
  const out: Partial<Record<CoreWord, string>> = {};
  for (const word of CORE_WORDS) {
    const value = view.words?.[`${key}${word}`];
    if (value) out[word] = value;
  }
  return out;
}

/** The operator that the view holds for one field, or the first of its kind. */
export function opOf(view: CrmView, key: string, kind: WordKind): WordOp {
  const w = fieldWords(view, key);
  if (w[".from"] && w[".to"]) return "between";
  if (w[".from"]) return "from";
  if (w[".to"]) return "to";
  if (w[".has"]) return "has";
  if (w[".starts"]) return "starts";
  if (w[".not"]) return "not";
  if (w[".empty"]) return w[".empty"] === "false" ? "filled" : "empty";
  return wordOps(kind)[0].value;
}

/** How many words the view holds. */
export function wordCount(view: CrmView): number {
  return Object.keys(view.words ?? {}).length;
}

/** The view with no filter on one field: no pick and no word. */
export function clearField(view: CrmView, key: string): CrmView {
  const names = new Set(CORE_WORDS.map((w) => `${key}${w}`));
  const bare = dropWords(view, (name) => names.has(name));
  return Object.hasOwn(bare.custom, key) ? setCustom(bare, key, "") : bare;
}

/** The view with the picks of today on one field and no word on it. */
export function withoutWords(view: CrmView, key: string): CrmView {
  const names = new Set(CORE_WORDS.map((w) => `${key}${w}`));
  return dropWords(view, (name) => names.has(name));
}

/**
 * Set one word of a field. The picks of the field go, because a word and
 * "one of" never hold together. The other words of the field go too, unless
 * `keep` names them: "between" keeps `.from` and `.to`. An empty value
 * removes the word. A new word past `MAX_CUSTOM_WORDS` changes nothing.
 */
export function putWord(
  view: CrmView,
  key: string,
  word: CoreWord,
  value: string,
  keep: readonly CoreWord[] = [],
): CrmView {
  const name = `${key}${word}`;
  if (value.length > MAX_WORD_VALUE) return view;
  const others = new Set(
    CORE_WORDS.filter((w) => w !== word && !keep.includes(w)).map((w) => `${key}${w}`),
  );
  let next = dropWords(view, (n) => others.has(n));
  if (Object.hasOwn(next.custom, key)) next = setCustom(next, key, "");
  if (value && !Object.hasOwn(next.words ?? {}, name) && wordCount(next) >= MAX_CUSTOM_WORDS) {
    return view;
  }
  return setWord(next, name, value);
}

/** Can the member add one more word to the view? */
export function wordsFull(view: CrmView): boolean {
  return wordCount(view) >= MAX_CUSTOM_WORDS;
}

/**
 * Can `putWord` write `word` on the field `key` now? It is false only when
 * the view holds `MAX_CUSTOM_WORDS` words and the write adds one. The editor
 * then turns the box off and says why, so no box keeps a text that the view
 * did not take.
 */
export function wordRoom(
  view: CrmView,
  key: string,
  word: CoreWord,
  keep: readonly CoreWord[] = [],
): boolean {
  return putWord(view, key, word, "1", keep) !== view;
}

// ── The names and the chips ────────────────────────────────────────────────

/**
 * The key and the word of a name `<key><word>`, or null. A known key wins,
 * as on the gateway (`field_sql.core_word_name`), so a key `Notes.has`
 * stays a key. A word with no key before it is no word.
 */
export function parseWordName(
  name: string,
  known: ReadonlySet<string> = new Set(),
): { key: string; word: CoreWord } | null {
  if (known.has(name)) return null;
  for (const word of CORE_WORDS) {
    if (name.endsWith(word) && name.length > word.length) {
      return { key: name.slice(0, -word.length), word };
    }
  }
  return null;
}

/** The words of one word for a person: "contains", "at least", "is empty". */
export function wordLabel(word: CoreWord, type: string | null, value?: string): string {
  const measure = type !== null && KIND_OF_TYPE[type] === "number";
  if (word === ".has") return "contains";
  if (word === ".starts") return "starts with";
  if (word === ".not") return "is not";
  if (word === ".empty") return value === "false" ? "is not empty" : "is empty";
  if (word === ".from") return measure ? "at least" : "from";
  return measure ? "at most" : "to";
}

/**
 * The name of a word that the list could not apply: "Region (contains)".
 * The operator stands in brackets, so the note "A filter was removed: Paid
 * (is not)." reads as one name.
 */
export function wordName(name: string, defs: readonly FieldDef[] | null | undefined): string {
  const parsed = parseWordName(name);
  if (!parsed) return name;
  const def = (defs ?? []).find((d) => d.key === parsed.key);
  return `${def?.label ?? parsed.key} (${wordLabel(parsed.word, def?.type ?? null)})`;
}

/**
 * The names of the words that a saved view read left out (`skipped_filters`
 * of `GET /crm/views`). An entry that is no word (a retired key of a pick)
 * stays out, as before.
 */
export function skippedWordNames(
  skipped: readonly string[] | null | undefined,
  defs: readonly FieldDef[] | null | undefined,
): string[] {
  const known = new Set((defs ?? []).map((d) => d.key));
  return (skipped ?? [])
    .filter((name) => parseWordName(name, known) !== null)
    .map((name) => wordName(name, defs));
}

// ── The value of a word ─────────────────────────────────────────────────────

/**
 * The largest exponent of a number that the gateway takes:
 * `field_sql.MAX_EXPONENT`. Its check is `abs(Decimal(value).adjusted())`.
 * `numberFilterValue` gives the text of a JS number, so it has at most 17
 * digits, far below `field_sql.MAX_DIGITS` (60).
 */
export const MAX_NUMBER_EXPONENT = 100;

/**
 * Is the text of a number inside the gateway limit? The adjusted exponent is
 * the exponent of the first digit that is not zero, as in Python's
 * `Decimal.adjusted()`. Zero counts as 0.
 */
export function numberInLimit(value: string): boolean {
  const m = /^[+-]?(\d*)(?:\.(\d*))?(?:e([+-]?\d+))?$/i.exec(value.trim());
  if (!m) return false;
  const whole = m[1] ?? "";
  const digits = `${whole}${m[2] ?? ""}`;
  if (digits === "") return false;
  const first = digits.search(/[1-9]/);
  if (first === -1) return true;
  const adjusted = Number(m[3] ?? "0") + whole.length - 1 - first;
  return Math.abs(adjusted) <= MAX_NUMBER_EXPONENT;
}

/** What a bad value of each kind of box asks the member to type. */
export function wordHint(kind: "text" | "number" | "date"): string {
  if (kind === "number") return "Type a number, such as 1500 or 12.5.";
  if (kind === "date") return "Choose a real day.";
  return `Type at most ${MAX_WORD_VALUE} characters.`;
}

/**
 * Does the gateway take `value` for `word` on `def`? `.empty` takes exactly
 * `true` or `false`. A number is the text of `numberFilterValue`, and a day
 * is `YYYY-MM-DD`. Every value is 1 to `MAX_WORD_VALUE` characters, and
 * never blank. `number` is the number rule of the panel, passed in so this
 * file needs no import of `filterBar.ts`.
 */
export function wordValueOk(
  def: FieldDef,
  word: CoreWord,
  value: string,
  number: (def: FieldDef, text: string) => string | null,
): boolean {
  if (!value.trim() || value.length > MAX_WORD_VALUE) return false;
  if (word === ".empty") return value === "true" || value === "false";
  const kind = KIND_OF_TYPE[def.type];
  if (kind === "number") return number(def, value) === value && numberInLimit(value);
  if (kind === "date" || kind === "datetime") return isDateValue(value);
  if (kind === "boolean") return value === "true" || value === "false";
  return true;
}

/** What the check of the words left. */
export type WordPrune = {
  words: Record<string, string> | undefined;
  removed: string[];
};

/**
 * Check the words of a view against the layout, before the fetch. With
 * `words_on` absent, each word goes and is named. With it, a word goes and
 * is named when its field is not a live custom field, its type does not take
 * the word in the panel, its value does not fit, or it is past the 20th.
 */
export function pruneWords(
  words: Readonly<Record<string, string>>,
  layout: FieldLayout,
  number: (def: FieldDef, text: string) => string | null,
): WordPrune {
  const defs = layout.fields;
  const live = new Map(pickable(defs).map((d) => [d.key, d]));
  const known = new Set(defs.filter((d) => !d.is_system).map((d) => d.key));
  const kept: Record<string, string> = {};
  const removed: string[] = [];
  for (const [name, value] of Object.entries(words)) {
    const parsed = parseWordName(name, known);
    const def = parsed ? live.get(parsed.key) : undefined;
    const kind = def ? wordKindOf(def) : null;
    const ok =
      layout.words_on === true &&
      parsed !== null &&
      def !== undefined &&
      kind !== null &&
      OFFERED_WORDS[kind].includes(parsed.word) &&
      wordValueOk(def, parsed.word, value, number) &&
      Object.keys(kept).length < MAX_CUSTOM_WORDS;
    if (ok) kept[name] = value;
    else removed.push(wordName(name, defs));
  }
  return { words: Object.keys(kept).length > 0 ? kept : undefined, removed };
}

/**
 * The names of every filter that a saved view read left out: a word, and a
 * retired key of a pick (`skipped_filters`). The view on screen never holds
 * one, so an update would delete each of them.
 */
export function skippedFilterNames(
  skipped: readonly string[] | null | undefined,
  defs: readonly FieldDef[] | null | undefined,
): string[] {
  const known = new Set((defs ?? []).map((d) => d.key));
  return (skipped ?? []).map((name) =>
    parseWordName(name, known) !== null
      ? wordName(name, defs)
      : ((defs ?? []).find((d) => d.key === name)?.label ?? name),
  );
}

/**
 * Why "Update view" must not write the screen over `active`, or null when
 * it may (verify round 1, P2-2). The PATCH replaces `filters`. So a stored
 * filter that the screen does not hold would be deleted: an entry of
 * `skipped_filters`, or a word that the page dropped before the fetch
 * (`pruneFilters`). A word that the member removed on purpose is no reason.
 * `view` is the view of the URL, and `sent` the view that the list sends.
 * A change of the bar keeps each dropped filter in the URL (`keepDropped`),
 * so the reason stays after a change, a reload and Back. A dropped pick or
 * date stays in the URL, so the PATCH keeps it and it is no reason.
 */
export function viewUpdateBlock(
  active: SavedView | null,
  view: CrmView,
  sent: CrmView,
  defs: readonly FieldDef[] | null | undefined,
): string | null {
  if (!active) return null;
  const stored = active.filters?.custom_words ?? {};
  const dropped = Object.keys(view.words ?? {}).filter(
    (name) => Object.hasOwn(stored, name) && !Object.hasOwn(sent.words ?? {}, name),
  );
  const names = [
    ...skippedFilterNames(active.skipped_filters, defs),
    ...dropped.map((n) => wordName(n, defs)),
  ];
  if (names.length === 0) return null;
  return (
    `Update view would delete ${names.join(", ")}, because this list cannot apply ` +
    `${names.length === 1 ? "it" : "them"}. Use Save view to keep this screen as a new view.`
  );
}

/** The words of a view in order, as `[name, value]`. */
export function wordsOfView(view: CrmView): Array<[string, string]> {
  return Object.entries(view.words ?? {}).filter(([, value]) => Boolean(value));
}
