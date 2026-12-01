// ── The CRM filter bar's choices (WS-53 CRM-Q8) ───────────────────────────
//
// Pure, so the vitest setup (no DOM) tests every rule. `components/FilterBar.tsx`
// draws what this file decides.

import { ANY, setCustom, setRange, toggleCustom } from "@/lib/filterModel";

import { isDateValue, toWire, type FieldLayout } from "./fieldLayout";
import type { FieldDef } from "./fields";
import { fieldOptions, pickable } from "./fields";
import { MAX_WORD_VALUE, numberInLimit, pruneWords } from "./filterWords";
import type { EntitySlug } from "./types";
import { RANGE_KEYS, type CrmView, type RangeKey } from "./urlState";

// The pure model lives in `@/lib/filterModel` (AF-4). The CRM re-exports the
// names its components and tests import, so no import line changes.
export {
  ANY,
  SEARCH_DELAY_MS,
  searchBoxStart,
  searchBoxSync,
  searchBoxWrote,
  searchChanges,
  searchCommitter,
  setCustom,
  setRange,
  toggleCustom,
} from "@/lib/filterModel";
export type { SearchBoxState } from "@/lib/filterModel";

/** The owner option that means the caller. The gateway resolves it from the session. */
export const ME = "me";

/** The `source` values the gateway accepts (core.SOURCES). */
export const SOURCE_OPTIONS: ReadonlyArray<{ value: string; label: string }> = [
  { value: "manual", label: "Manual" },
  { value: "import", label: "Import" },
  { value: "email", label: "Email" },
  { value: "agent", label: "Agent" },
];

export type DateFilter = { label: string; from: RangeKey; to: RangeKey };

/**
 * The date ranges an entity offers. Only a deal has a close date. A generic
 * module (`null`) offers Updated only: its record keeps no created date.
 */
export function dateFilters(entity: EntitySlug | null, mirror = false): DateFilter[] {
  // A synced record keeps no created date, and the gateway refuses the range.
  const out: DateFilter[] = [
    ...(mirror || entity === null ? [] : [{ label: "Created", from: "created_from", to: "created_to" } as DateFilter]),
    { label: "Updated", from: "updated_from", to: "updated_to" },
  ];
  if (entity === "deals") out.push({ label: "Closing", from: "close_from", to: "close_to" });
  return out;
}

// ── The order of the values of a picklist filter (task 4638) ───────────────
//
// `toggleCustom` puts a new value at the end. A saved view compares its
// arrays in order, so an untick and a tick again made the view read
// "changed". The CRM editor keeps the values in option order instead.
// `toggleCustom` and `stableJson` stay as they are, because AI Studio shares
// them.

/**
 * Tick or untick one option, then put the values in the order of `options`.
 * A value that the field no longer lists goes last, in its old order.
 */
export function pickInOptionOrder(
  view: CrmView,
  key: string,
  value: string,
  options: readonly string[],
): CrmView {
  const next = toggleCustom(view, key, value);
  const items = next.custom[key];
  if (next === view || !items) return next;
  const listed = options.filter((o) => items.includes(o));
  const unlisted = items.filter((v) => !options.includes(v));
  return { ...next, custom: { ...next.custom, [key]: [...listed, ...unlisted] } };
}

// ── The date presets of a range filter (CRM-UI-1a) ─────────────────────────
//
// A preset fills From and To with fixed days. A saved view keeps those days,
// so no name may say that the range moves with the clock. The days are the
// member's local date, and the week starts on Monday, as `startOfWeek` of the
// Calendar app does.

export type DatePresetId = "today" | "week" | "month" | "last30";

/** The presets of the date editor, in the order of the buttons. */
export const DATE_PRESETS: ReadonlyArray<{ id: DatePresetId; label: string }> = [
  { id: "today", label: "Today" },
  { id: "week", label: "This week" },
  { id: "month", label: "This month" },
  { id: "last30", label: "Last 30 days" },
];

/** A local date as `YYYY-MM-DD`. `toISOString` would give the UTC day. */
function localDayText(d: Date): string {
  const m = String(d.getMonth() + 1).padStart(2, "0");
  const day = String(d.getDate()).padStart(2, "0");
  return `${d.getFullYear()}-${m}-${day}`;
}

/** The first and the last day of a preset, on the member's local calendar. */
export function datePresetRange(id: DatePresetId, now: Date = new Date()): { from: string; to: string } {
  const y = now.getFullYear();
  const m = now.getMonth();
  const d = now.getDate();
  const today = new Date(y, m, d);
  if (id === "week") {
    const sinceMonday = (today.getDay() + 6) % 7;
    return {
      from: localDayText(new Date(y, m, d - sinceMonday)),
      to: localDayText(new Date(y, m, d - sinceMonday + 6)),
    };
  }
  if (id === "month") {
    return { from: localDayText(new Date(y, m, 1)), to: localDayText(new Date(y, m + 1, 0)) };
  }
  if (id === "last30") return { from: localDayText(new Date(y, m, d - 29)), to: localDayText(today) };
  return { from: localDayText(today), to: localDayText(today) };
}

/** The view with both ends of one range set by a preset. */
export function applyDatePreset(
  view: CrmView,
  from: RangeKey,
  to: RangeKey,
  id: DatePresetId,
  now: Date = new Date(),
): CrmView {
  const range = datePresetRange(id, now);
  return setRange(setRange(view, from, range.from), to, range.to);
}

/** One owner that `GET /crm/owners` names (CRM-X1). */
export type CrmOwner = {
  email: string;
  /** The display name of a member. Null for an owner who is not a member. */
  name: string | null;
  /** True for an active member of the organization. */
  member: boolean;
};

/**
 * The owner options: anyone, me, each owner of `GET /crm/owners` in its order,
 * then a chosen owner that the list does not hold (CRM-X1).
 *
 * The list is the members and the record owners of the whole organization,
 * not the rows on screen. So an owner with no row on page 1 is still offered.
 * `null` means the list is not read yet, or the read failed.
 */
export function ownerOptions(
  owners: ReadonlyArray<CrmOwner> | null,
  chosen: string | null,
): Array<{ value: string; label: string }> {
  const seen = new Set<string>();
  const out: Array<{ value: string; label: string }> = [];
  for (const owner of owners ?? []) {
    const key = owner.email.toLowerCase();
    if (!owner.email.trim() || seen.has(key)) continue;
    seen.add(key);
    out.push({ value: owner.email, label: owner.name?.trim() || owner.email });
  }
  if (chosen && chosen !== ME && !seen.has(chosen.toLowerCase())) {
    out.push({ value: chosen, label: chosen });
  }
  return [{ value: ANY, label: "Anyone" }, { value: ME, label: "Me" }, ...out];
}

/**
 * The active options of a picklist definition. `fieldOptions` is the one
 * reader of the options (CRM-C4p). A retired option is left out, because no
 * picker offers it.
 */
export function optionsOf(def: FieldDef): Array<{ value: string; label: string }> {
  return fieldOptions(def)
    .filter((o) => !o.retired)
    .map(({ value, label }) => ({ value, label }));
}

/** The custom fields a member may filter by: picklists that carry options. */
export function picklistDefs(defs: FieldDef[] | null | undefined): FieldDef[] {
  return pickable(defs).filter(
    (d) => (d.type === "select" || d.type === "multiselect") && optionsOf(d).length > 0,
  );
}

// ── The custom filters of the field studio (WS-53 CRM-C4b) ──────────────────
//
// Spec section 20.7, CRM-C4b Scope item 5, with the audit fix B: a pick
// sends `custom.<key>.in` through `extraQuery`. The gateway matches it the
// same way as `custom.<key>=` (`core.py`, the custom filter): the text of the
// stored value, or an item of a stored array. Since CRM-UI-1a a picklist
// filter can hold several options (`toggleCustom`), and the gateway matches
// any one of them. Since CRM-UI-1, an org whose layout says `words_on` also
// gets the filter words of CRM-UI-1g on a custom field: contains, starts
// with, is not, is empty, at least, at most and between (`filterWords.ts`).

/** How the bar draws the filter of one custom field. */
export type CustomFilterKind = "options" | "boolean" | "number" | "date" | "text" | "datetime";

/** The types that the studio adds to the bar, and the control of each. */
const STUDIO_FILTERS: Readonly<Record<string, CustomFilterKind>> = {
  boolean: "boolean",
  number: "number",
  decimal: "number",
  currency: "number",
  date: "date",
};

/**
 * The types that the studio adds to the bar only with the filter words on
 * (CRM-UI-1). The studio panel of before offers no text, percent or
 * datetime filter, because equality could not filter them well.
 */
const WORD_FILTERS: Readonly<Record<string, CustomFilterKind>> = {
  text: "text",
  textarea: "text",
  email: "text",
  phone: "text",
  url: "text",
  percent: "number",
  datetime: "datetime",
};

export type CustomFilter = { def: FieldDef; kind: CustomFilterKind };

/**
 * The custom filters of the bar. Without the studio: the picklists, as
 * before. With it: also a checkbox, a number, a decimal, a currency and a
 * date. With the studio and `words` (CRM-UI-1): also a text, a percent and a
 * datetime. Each one reads `pickable`, so a retired field and a system row
 * are never offered (done-when 6).
 */
export function customFilters(
  defs: FieldDef[] | null | undefined,
  studio: boolean,
  words = false,
): CustomFilter[] {
  const out: CustomFilter[] = [];
  for (const def of pickable(defs)) {
    if (def.type === "select" || def.type === "multiselect") {
      if (optionsOf(def).length > 0) out.push({ def, kind: "options" });
    } else if (studio && Object.hasOwn(STUDIO_FILTERS, def.type)) {
      out.push({ def, kind: STUDIO_FILTERS[def.type] });
    } else if (studio && words && Object.hasOwn(WORD_FILTERS, def.type)) {
      out.push({ def, kind: WORD_FILTERS[def.type] });
    }
  }
  return out;
}

/**
 * The hint of the "No" choice. The gateway compares the stored text, so a
 * record with no value for the key is not "No".
 */
export const NO_HINT = "A record with no value is not found.";

/** The choices of a checkbox filter: any, Yes (`true`) or No (`false`). */
export function booleanFilterOptions(
  def: FieldDef,
): Array<{ value: string; label: string; description?: string }> {
  return [
    { value: ANY, label: `Any ${def.label.toLowerCase()}` },
    { value: "true", label: "Yes" },
    { value: "false", label: "No", description: NO_HINT },
  ];
}

/**
 * The value of a number filter for the text that the member typed. `""`
 * clears the filter, and `null` means the text is not a number.
 *
 * `toWire` reads the text as the record form does, so `1,20,000` is
 * 120000. The value is `String(Number(text))`, the text that Postgres gives
 * for a JSON number that the client wrote.
 */
export function numberFilterValue(def: FieldDef, text: string): string | null {
  const value = toWire(def, text);
  if (value === null) return ANY;
  return typeof value === "number" && Number.isFinite(value) ? String(value) : null;
}

/** The value of a date filter: `YYYY-MM-DD`, `""` to clear, or null when not a day. */
export function dateFilterValue(text: string): string | null {
  const day = text.trim();
  if (day === "") return ANY;
  return isDateValue(day) ? day : null;
}

/** How many of the bar's filters are in force. */
export function activeCount(view: CrmView): number {
  return (
    (view.owner ? 1 : 0) +
    (view.source ? 1 : 0) +
    RANGE_KEYS.filter((k) => view.ranges[k]).length +
    Object.values(view.custom).filter((items) => items.length > 0).length +
    Object.values(view.words ?? {}).filter(Boolean).length
  );
}

/** What a view lost before its request: stale custom fields and ranges the mode refuses. */
export type Pruned = {
  view: CrmView;
  removed: string[];
  /**
   * The definitions failed to load, so the custom filters cannot be checked.
   * They are kept (dropping them would widen the list without a word), and the
   * caller must not fetch with them.
   */
  unchecked: boolean;
};

/**
 * Drop each filter the gateway would refuse (CRM-Q8 review).
 *
 * CRM-UI-1: `layout` checks the filter words. A view with no word reads no
 * layout, so its result is the result of before. With words, a `null`
 * layout (still loading, or the read failed) keeps them and sets
 * `unchecked`, so the list is not read wider without a word. A layout with
 * no `words_on` drops each word and names it. With `words_on`, each word
 * that the field cannot take goes and is named (`pruneWords`).
 *
 * A saved view or a `cf.X` link can name a custom field that no longer exists,
 * for example after a mode reset deleted the Zoho definitions. The gateway
 * answers 422 for an unknown key, and the whole list would fail. So a key that
 * the loaded definitions do not list is dropped before the fetch. A FAILED
 * read (`defs` is null) drops nothing and sets `unchecked`: a one-off network
 * error must not widen the list. In Mirror mode the Created range is dropped as well,
 * because a synced record keeps no created date.
 *
 * Pure. The caller shows `removed` as a short note.
 */
export function pruneFilters(
  view: CrmView,
  defs: FieldDef[] | null,
  mirror: boolean,
  layout: FieldLayout | null = null,
): Pruned {
  const removed: string[] = [];
  const hasWords = Object.keys(view.words ?? {}).length > 0;
  const unchecked =
    (defs === null && Object.keys(view.custom).length > 0) || (hasWords && layout === null);
  const known = new Set((defs ?? []).map((d) => d.key));
  const labels = new Map((defs ?? []).map((d) => [d.key, d.label]));
  let custom = view.custom;
  for (const key of Object.keys(view.custom)) {
    if (defs === null || known.has(key)) continue;
    if (custom === view.custom) custom = { ...view.custom };
    delete custom[key];
    removed.push(labels.get(key) ?? key);
  }
  let ranges = view.ranges;
  if (mirror) {
    for (const key of ["created_from", "created_to"] as const) {
      if (!ranges[key]) continue;
      if (ranges === view.ranges) ranges = { ...view.ranges };
      delete ranges[key];
      if (!removed.includes("Created")) removed.push("Created");
    }
  }
  let next: CrmView = view;
  if (hasWords && layout !== null) {
    const checked = pruneWords(view.words ?? {}, layout, numberFilterValue);
    if (checked.removed.length > 0) {
      const { words: _words, ...rest } = view;
      void _words;
      next = checked.words ? { ...rest, words: checked.words } : rest;
      removed.push(...checked.removed);
    }
  }
  if (removed.length === 0) return { view, removed, unchecked };
  return { view: { ...next, custom, ranges }, removed, unchecked };
}

/**
 * The view that a change of the bar writes to the URL (CRM-UI-1, verify
 * round 2, F1). The bar shows `sent`, the view that the list sends, and
 * gives `next`. Each filter of `view` that `pruneFilters` dropped, and that
 * `next` does not set again, comes back. So a dropped word, pick or date
 * stays in the URL and in the stored view. The member cannot see a dropped
 * filter, so no change touches it. Clear also keeps it, and the note goes
 * on to name it.
 */
export function keepDropped(view: CrmView, sent: CrmView, next: CrmView): CrmView {
  if (sent === view) return next;
  const words = { ...(next.words ?? {}) };
  const custom = { ...next.custom };
  const ranges = { ...next.ranges };
  let kept = false;
  for (const [name, value] of Object.entries(view.words ?? {})) {
    if (Object.hasOwn(sent.words ?? {}, name) || Object.hasOwn(words, name)) continue;
    words[name] = value;
    kept = true;
  }
  for (const [key, items] of Object.entries(view.custom)) {
    if (Object.hasOwn(sent.custom, key) || Object.hasOwn(custom, key)) continue;
    custom[key] = items;
    kept = true;
  }
  for (const key of RANGE_KEYS) {
    const value = view.ranges[key];
    if (!value || sent.ranges[key] || ranges[key]) continue;
    ranges[key] = value;
    kept = true;
  }
  if (!kept) return next;
  return { ...next, words, custom, ranges };
}

/**
 * The count of the bar, or null for none (CRM-Q8, CRM-UI-1). A board, a
 * list that loads and a list that the page did not read (`unchecked`) show
 * no count.
 */
export function listCount({
  board,
  loading,
  unchecked,
  total,
}: {
  board: boolean;
  loading: boolean;
  unchecked: boolean;
  total: number;
}): number | null {
  return board || loading || unchecked ? null : total;
}

/** What the member types into a word editor (CRM-UI-1). */
export type WordInputKind = "text" | "number" | "date";

/**
 * The value of one word for the text that the member typed. `""` clears the
 * word, and `null` means the text does not fit. A text is trimmed and at most
 * `MAX_WORD_VALUE` characters. A number goes through `numberFilterValue`,
 * and a day is `YYYY-MM-DD`.
 */
export function wordInputValue(def: FieldDef, kind: WordInputKind, text: string): string | null {
  if (kind === "number") {
    // The gateway limit too (`field_sql.MAX_EXPONENT`), so no word is a 422.
    const value = numberFilterValue(def, text);
    return value && !numberInLimit(value) ? null : value;
  }
  if (kind === "date") return dateFilterValue(text);
  const value = text.trim();
  return value.length > MAX_WORD_VALUE ? null : value;
}

/** Whether the page reads the list now (CRM-Q8, CRM-UI-1). */
export type ListGate = {
  /** A pick waits for the definitions that check it. */
  waitingForDefs: boolean;
  /** A word waits for the layout that checks it. */
  waitingForLayout: boolean;
  /** A check failed: the page reads nothing and says so. */
  unchecked: boolean;
};

/**
 * The one gate of the list read (verify round 1, P2-1). A failed read of the
 * definitions holds the picks, as before. A failed read of the layout holds
 * the words at once, also while the definitions still load, so no word goes
 * out unchecked and the list is never read wider. The bar shows each held
 * filter as a chip, so the member can remove it.
 */
export function listGate({
  view,
  defsLoading,
  layoutLoading,
  layout,
  pruned,
}: {
  view: CrmView;
  defsLoading: boolean;
  layoutLoading: boolean;
  layout: FieldLayout | null;
  pruned: Pruned;
}): ListGate {
  const hasWords = Object.keys(view.words ?? {}).length > 0;
  const waitingForDefs = defsLoading && Object.keys(view.custom).length > 0;
  const waitingForLayout = hasWords && layoutLoading;
  const wordsUnchecked = hasWords && !layoutLoading && layout === null;
  const unchecked = (!defsLoading && !waitingForLayout && pruned.unchecked) || wordsUnchecked;
  return { waitingForDefs, waitingForLayout, unchecked };
}
