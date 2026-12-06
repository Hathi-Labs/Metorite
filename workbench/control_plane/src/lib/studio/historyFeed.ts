/**
 * The model of the Activity tab of a record (STU-C4b, `ai_studio.md` §14, rows C4b and D22a).
 * Pure: no React, no I/O.
 *
 * It turns the answer of the door op `object:<name>.history` (C4a-2) into display lines. The wire
 * shape is `{history: [{id, op, actor, via_kind, via_id, changes, at}], next}`. `changes` is
 * `{key: {old?, new}}`. The door lists the changes OLDEST FIRST, and pages by `id > after`, so
 * `next` is the cursor of the next page, or null on the last page.
 *
 * **The order.** The view keeps the order of the door: oldest first, and "Load more" brings the
 * later changes. The C4b row says newest first, but the door cannot page from the end, so a
 * newest-first list would need each page to be read first. A later slice can add a direction to
 * the door. Until then the section says "Oldest first".
 *
 * **The keys.** A line is drawn for each key that is IN `changes`, and for no other. The door drops
 * a key that C8 hides, or that the viewer may not read. This model never fills a key from the
 * record, so a hidden field shows no line, not even a blank one.
 *
 * **A boundary change has no `old`.** The first value of a record, and the first change after a
 * viewer's scope start, carry only `new`. The line then shows the new value, with no old value before it.
 *
 * **The words of a value** come from `displayValue` (`blocks.ts`), the one formatter that the Table
 * and the Detail block use. So money, dates and selects read as they read there. A value is never
 * drawn as raw JSON. A long value is cut at `MAX_VALUE_CHARS`.
 *
 * **The runs (STU-D22c-2).** The door op `object:<name>.runs` (D22c-1) answers
 * `{runs: [{id, workflow_name, status, trigger, started_at, finished_at}], next}`, oldest first by
 * `(started_at, id)`. `next` is a run id. `parseRuns` turns it into run lines. A run line has no
 * link, and it shows no data of the run, because the door sends none.
 *
 * **The comments (STU-D22b-2).** A comment is a record of the notes object of the record's object
 * (D22b-1). The tab reads it with the declared `object:<notes>.list`, with the filter `on eq <id>`
 * and the sort `at` ascending, paged by `offset` (`notesSource`). The door gives rows
 * `{id, on, body, author, at}`. The store fills `author` and `at`. `parseNotes` keeps a row only
 * when its `on` names this record, compared without case. The list answer holds no `via`, so a
 * comment line shows no origin. A post sends `on` and `body` only (`noteCreateArgs`).
 *
 * **The merge.** The tab reads up to three paged streams, and each one is oldest first. `mergeFeed` shows
 * each item up to the frontier: the earliest last time among the streams that still have a `next`.
 * An item after the frontier waits, because a page that is not read yet can hold an item before
 * it. "Load more" reads the next page of the stream that sets the frontier (`more`).
 *
 * Fence: `historyFeed.test.ts`.
 */
import { FLOW_STATES, type FlowState } from "@/lib/statusAccent";

import { displayValue } from "./blocks";
import type { FieldSpec } from "./fieldCheck";
import { runState } from "./flowModel";

/** The longest value that a line shows, in characters. A longer value ends with an ellipsis. */
export const MAX_VALUE_CHARS = 160;

/** The word of an empty value. */
export const EMPTY_VALUE = "empty";

/** The words of an op, as a verb in the past tense. */
export const OP_WORDS: Readonly<Record<string, string>> = {
  create: "Created",
  update: "Changed",
  delete: "Deleted",
};

/** The words of the writer when the door gives no address. */
export const VIA_WORDS: Readonly<Record<string, string>> = {
  workflow_run: "a workflow run",
  agent: "an agent",
};

export interface HistoryLine {
  key: string;
  label: string;
  /** The words of the old value, or null when the change has no `old` key. */
  old: string | null;
  /** The words of the new value. */
  next: string;
}

export interface HistoryEntry {
  id: number;
  op: string;
  /** "Created", "Changed" or "Deleted". Another op shows its own word. */
  opWord: string;
  /** Who wrote: an address, with its origin when an agent or a run wrote for the member. */
  who: string;
  /** The `at` of the door, for the `time` element. */
  at: string;
  /** The words of the time, in the local time of the viewer. */
  atText: string;
  lines: HistoryLine[];
}

export interface HistoryPage {
  entries: HistoryEntry[];
  /** The cursor of the next page (`after`), or null on the last page. */
  next: number | null;
}

const isObject = (v: unknown): v is Record<string, unknown> =>
  !!v && typeof v === "object" && !Array.isArray(v);

/** Cut a value to `MAX_VALUE_CHARS`, with an ellipsis. */
export function clip(text: string): string {
  return text.length > MAX_VALUE_CHARS ? `${text.slice(0, MAX_VALUE_CHARS - 1).trimEnd()}…` : text;
}

/**
 * The words of one value of one field. `displayValue` is the formatter. A key with no field (a
 * field removed since) reads as text. A value that no formatter words never shows as JSON:
 * a number or a boolean reads as itself, and any other shape reads as "a value".
 */
export function valueWords(field: FieldSpec | undefined, v: unknown): string {
  if (v === null || v === undefined || v === "") return EMPTY_VALUE;
  const spec: FieldSpec = field ?? { key: "", type: "text" };
  const words = displayValue(spec, v).trim();
  if (words) return clip(words);
  if (typeof v === "number" || typeof v === "boolean") return String(v);
  if (typeof v === "string") return EMPTY_VALUE;
  return "a value";
}

/**
 * Who wrote. With an address and a `via`, both show: "ann@x, through an agent" (task 5155). With
 * one of the two, that one shows. With neither, "Someone". The door gives a viewer of an install
 * neither, so this function adds nothing for a viewer.
 */
export function whoWords(actor: unknown, viaKind: unknown): string {
  const who = typeof actor === "string" ? actor.trim() : "";
  const via = typeof viaKind === "string" && Object.hasOwn(VIA_WORDS, viaKind) ? VIA_WORDS[viaKind] : "";
  if (who && via) return `${who}, through ${via}`;
  return who || via || "Someone";
}

/** The words of a time, in the local time of the viewer. An `at` that is not a time stays as it is. */
export function timeWords(at: string): string {
  return displayValue({ key: "at", type: "datetime" }, at);
}

function labelOf(field: FieldSpec | undefined, key: string): string {
  return field?.label?.trim() || key;
}

/**
 * The lines of one change: one for each key of `changes`, in the order of the fields of the
 * object, then the keys that the object has no field for. A value that is not `{old?, new}` is
 * taken as the new value, so a bad shape never breaks the page.
 */
export function changeLines(changes: unknown, fields: readonly FieldSpec[]): HistoryLine[] {
  if (!isObject(changes)) return [];
  const byKey = new Map(fields.map((f, i) => [f.key, { f, i }] as const));
  const keys = Object.keys(changes).sort((a, b) => {
    const ia = byKey.get(a)?.i ?? Number.MAX_SAFE_INTEGER;
    const ib = byKey.get(b)?.i ?? Number.MAX_SAFE_INTEGER;
    return ia - ib;
  });
  return keys.map((key) => {
    const field = byKey.get(key)?.f;
    const c = changes[key];
    const pair = isObject(c) && ("new" in c || "old" in c) ? c : { new: c };
    return {
      key,
      label: labelOf(field, key),
      old: "old" in pair ? valueWords(field, pair.old) : null,
      next: valueWords(field, pair.new),
    };
  });
}

/**
 * The page of the answer of the door op, or `null` when the answer has no `history` list (so the
 * caller can fail). A row with no numeric `id` is left out.
 */
export function parseHistory(answer: unknown, fields: readonly FieldSpec[]): HistoryPage | null {
  if (!isObject(answer) || !Array.isArray(answer.history)) return null;
  const entries: HistoryEntry[] = [];
  for (const raw of answer.history) {
    if (!isObject(raw) || typeof raw.id !== "number") continue;
    const op = typeof raw.op === "string" ? raw.op : "update";
    const at = typeof raw.at === "string" ? raw.at : "";
    entries.push({
      id: raw.id,
      op,
      opWord: OP_WORDS[op] ?? op,
      who: whoWords(raw.actor, raw.via_kind),
      at,
      atText: at ? timeWords(at) : "",
      lines: changeLines(raw.changes, fields),
    });
  }
  return { entries, next: typeof answer.next === "number" ? answer.next : null };
}

/**
 * The pages together: the entries of each page in order, with the `next` of the last. A page that
 * repeats an id of an earlier page adds nothing, so a refresh cannot show a change twice.
 */
export function joinPages(first: HistoryPage, later: readonly HistoryPage[]): HistoryPage {
  const seen = new Set<number>();
  const entries: HistoryEntry[] = [];
  for (const page of [first, ...later]) {
    for (const e of page.entries) {
      if (!seen.has(e.id)) { seen.add(e.id); entries.push(e); }
    }
  }
  const last = later.length ? later[later.length - 1] : first;
  return { entries, next: last.next };
}

/** The door source of a page of the history of one record. `after` is the cursor, when there is one. */
export function historySource(object: string, recordId: string, after: number | null): {
  action: string; args: { id: string; after?: number };
} {
  return {
    action: `object:${object}.history`,
    args: after === null ? { id: recordId } : { id: recordId, after },
  };
}

/* ── The runs of a record (STU-D22c-2) ─────────────────────────────────────── */

/** The longest workflow name that a run line shows, in characters. */
export const MAX_NAME_CHARS = 80;

/** The end of the sentence of a run, by its trigger word (`record_runs.TRIGGERS` of the gateway). */
export const TRIGGER_WORDS: Readonly<Record<string, string>> = {
  created: "ran when the record was created",
  updated: "ran when the record changed",
  deleted: "ran when the record was deleted",
  breach: "ran when a due time of the record passed",
  other: "ran for this record",
};

export interface RunEntry {
  id: string;
  workflowName: string;
  /** The trigger word of the door. An unknown word reads as `other`. */
  trigger: string;
  /** "Workflow “<name>” ran when the record changed". The quotes set the name apart from the words. */
  sentence: string;
  /** The state of the run, for the chip. A run with no finish that runs now is `running`. */
  state: FlowState;
  /** The word of the chip: "Running", "Done", "Failed". */
  stateWord: string;
  /** The `started_at` of the door, for the `time` element, or "" when the door sent none. */
  at: string;
  /** The words of the time, in the local time of the viewer. */
  atText: string;
}

export interface RunPage {
  entries: RunEntry[];
  /** The cursor of the next page (a run id), or null on the last page. */
  next: string | null;
}

/** The sentence of a run. The name is cut at `MAX_NAME_CHARS`, and quotes set it apart. */
export function runSentence(name: string, trigger: string): string {
  const words = Object.hasOwn(TRIGGER_WORDS, trigger) ? TRIGGER_WORDS[trigger] : TRIGGER_WORDS.other;
  const cut = name.length > MAX_NAME_CHARS ? `${name.slice(0, MAX_NAME_CHARS - 1).trimEnd()}…` : name;
  return cut ? `Workflow “${cut}” ${words}` : `A workflow ${words}`;
}

/**
 * The page of the answer of the door op `object:<name>.runs`, or `null` when the answer has no
 * `runs` list (so the caller can fail). A row with no text `id` is left out.
 */
export function parseRuns(answer: unknown): RunPage | null {
  if (!isObject(answer) || !Array.isArray(answer.runs)) return null;
  const entries: RunEntry[] = [];
  for (const raw of answer.runs) {
    if (!isObject(raw) || typeof raw.id !== "string" || !raw.id) continue;
    const name = typeof raw.workflow_name === "string" ? raw.workflow_name.trim() : "";
    const trigger = typeof raw.trigger === "string" && Object.hasOwn(TRIGGER_WORDS, raw.trigger) ? raw.trigger : "other";
    const state = runState(typeof raw.status === "string" ? raw.status : null);
    const at = typeof raw.started_at === "string" ? raw.started_at : "";
    entries.push({
      id: raw.id,
      workflowName: name,
      trigger,
      sentence: runSentence(name, trigger),
      state,
      stateWord: FLOW_STATES[state].word,
      at,
      atText: at ? timeWords(at) : "",
    });
  }
  return { entries, next: typeof answer.next === "string" && answer.next ? answer.next : null };
}

/** The run pages together, as `joinPages` joins the change pages. A repeated id adds nothing. */
export function joinRunPages(first: RunPage, later: readonly RunPage[]): RunPage {
  const seen = new Set<string>();
  const entries: RunEntry[] = [];
  for (const page of [first, ...later]) {
    for (const e of page.entries) {
      if (!seen.has(e.id)) { seen.add(e.id); entries.push(e); }
    }
  }
  const last = later.length ? later[later.length - 1] : first;
  return { entries, next: last.next };
}

/** The door source of a page of the runs of one record. `after` is a run id, when there is one. */
export function runsSource(object: string, recordId: string, after: string | null): {
  action: string; args: { id: string; after?: string };
} {
  return {
    action: `object:${object}.runs`,
    args: after === null ? { id: recordId } : { id: recordId, after },
  };
}

/* ── The comments of a record (STU-D22b-2) ─────────────────────────────────── */

/** The page size of a comment read. The list allows 1 to 100. */
export const NOTES_LIMIT = 20;

/** The highest `offset` that the list takes (`studio_query.MAX_OFFSET`). A later page is not read. */
export const NOTES_MAX_OFFSET = 10_000;

export interface NoteEntry {
  /** The record id of the comment. */
  id: string;
  /** Who posted: the `author` that the store filled, or "Someone". */
  author: string;
  /** The text of the comment, as the member typed it. The line draws it as plain text. */
  body: string;
  /** The `at` that the store filled, for the `time` element, or "" when the row has none. */
  at: string;
  /** The words of the time, in the local time of the viewer. */
  atText: string;
}

export interface NotePage {
  entries: NoteEntry[];
  /** The `offset` of the next page, or null on the last page. */
  next: number | null;
}

/** True when two record ids are the same id. The store keeps an upper-case `on` as it was sent. */
export function sameRecordId(a: string, b: string): boolean {
  return a.trim().toLowerCase() === b.trim().toLowerCase();
}

/** The id that a relation value names: `{id}` on the wire, or a bare id. Else "". */
function relationId(v: unknown): string {
  if (typeof v === "string") return v;
  return isObject(v) && typeof v.id === "string" ? v.id : "";
}

/**
 * The page of the rows of a comment read, or `null` when `rows` is no list (so the caller can
 * fail). `offset` is the `offset` of this page, and `total` the count of the answer, when the
 * store gave one. A row whose `on` names another record is left out, but it still counts for the
 * next `offset`. With no `total`, a full page means that a next page can exist.
 */
export function parseNotes(
  rows: unknown, recordId: string, offset: number, total?: number, limit: number = NOTES_LIMIT,
): NotePage | null {
  if (!Array.isArray(rows)) return null;
  const entries: NoteEntry[] = [];
  for (const raw of rows) {
    if (!isObject(raw) || typeof raw.id !== "string" || !raw.id) continue;
    if (!sameRecordId(relationId(raw.on), recordId)) continue;
    const author = typeof raw.author === "string" ? raw.author.trim() : "";
    const at = typeof raw.at === "string" ? raw.at : "";
    entries.push({
      id: raw.id,
      author: author || "Someone",
      body: typeof raw.body === "string" ? raw.body : "",
      at,
      atText: at ? timeWords(at) : "",
    });
  }
  const end = offset + rows.length;
  const more = typeof total === "number" ? total > end : rows.length >= limit;
  return { entries, next: more && rows.length > 0 && end <= NOTES_MAX_OFFSET ? end : null };
}

/** The comment pages together, as `joinPages` joins the change pages. A repeated id adds nothing. */
export function joinNotePages(first: NotePage, later: readonly NotePage[]): NotePage {
  const seen = new Set<string>();
  const entries: NoteEntry[] = [];
  for (const page of [first, ...later]) {
    for (const e of page.entries) {
      if (!seen.has(e.id)) { seen.add(e.id); entries.push(e); }
    }
  }
  const last = later.length ? later[later.length - 1] : first;
  return { entries, next: last.next };
}

/**
 * The door source of a page of the comments of one record: the list of the notes object, with the
 * filter `on eq <record id>`, the sort `at` ascending, and the `offset` of the page.
 */
export function notesSource(notes: string, recordId: string, offset: number): {
  action: string;
  args: {
    filter: { field: "on"; op: "eq"; value: string }[];
    sort: { field: "at"; dir: "asc" };
    limit: number;
    offset?: number;
  };
} {
  return {
    action: `object:${notes}.list`,
    args: {
      filter: [{ field: "on", op: "eq", value: recordId }],
      sort: { field: "at", dir: "asc" },
      limit: NOTES_LIMIT,
      ...(offset > 0 ? { offset } : {}),
    },
  };
}

/**
 * The input of a post: `on` and `body`, and no other key. The store fills `author` and `at`, and
 * it refuses a body that names either one (D22b-1 item 5).
 */
export function noteCreateArgs(recordId: string, body: string): { data: { on: { id: string }; body: string } } {
  return { data: { on: { id: recordId }, body } };
}

/** The author of a posted comment when the create answer names none. */
export const POSTED_AUTHOR = "You";

/**
 * The comment that a post made, for the tab to show until a read returns it. It reads the create
 * answer `{record: {id, data: {author, at, ...}}}`. When the answer lacks a value, the comment takes
 * the sent body, `POSTED_AUTHOR`, the time `now` and the id `local`.
 */
export function postedNote(answer: unknown, body: string, local: string, now: string): NoteEntry {
  const rec = isObject(answer) && isObject(answer.record) ? answer.record : {};
  const data = isObject(rec.data) ? rec.data : {};
  const author = typeof data.author === "string" && data.author.trim() ? data.author.trim() : POSTED_AUTHOR;
  const at = typeof data.at === "string" && data.at ? data.at : now;
  return {
    id: typeof rec.id === "string" && rec.id ? rec.id : local,
    author,
    body: typeof data.body === "string" ? data.body : body,
    at,
    atText: timeWords(at),
  };
}

/**
 * A posted comment that the tab holds on screen. `local` is true when the create answer gave no
 * record id, so `note.id` is the id of the post box. `readAtPost` is the comment read that the tab
 * held when the post ended.
 */
export interface PendingNote {
  note: NoteEntry;
  local: boolean;
  readAtPost: unknown;
}

/**
 * The posted comments that the list does not show yet.
 * - A comment with a record id stays until a shown comment item has that id, compared without case.
 * - A comment with a local id stays until the first comment read that completes after the post:
 *   `currentRead` is no longer `readAtPost`. The gateway always gives `record.id` on a good create,
 *   so this case is a fallback, and the tab never matches a comment by its text.
 */
export function pendingToShow(items: readonly FeedItem[], pending: readonly PendingNote[], currentRead: unknown): NoteEntry[] {
  const shown = items.flatMap((it) => (it.kind === "note" ? [it.note.id] : []));
  return pending
    .filter((p) => (p.local ? currentRead === p.readAtPost : !shown.some((id) => sameRecordId(id, p.note.id))))
    .map((p) => p.note);
}

/**
 * The lines of the tab, in the order that it draws them: the items of the feed up to the frontier,
 * then each posted comment that the list does not show yet, with the key `posted:<id>`.
 */
export function feedLines(items: readonly FeedItem[], posted: readonly NoteEntry[]): FeedItem[] {
  return [
    ...items,
    ...posted.map((n) => ({ kind: "note" as const, key: `posted:${n.id}`, time: itemTime(n.at), note: n })),
  ];
}

/* ── The merge of the streams (STU-D22c-2, STU-D22b-2) ─────────────────────── */

/**
 * The streams of the tab, in the order that wins a tie of time: a change comes before its run,
 * and a comment comes last.
 */
export type FeedStream = "changes" | "runs" | "notes";

export type FeedItem =
  | { kind: "change"; key: string; time: number; change: HistoryEntry }
  | { kind: "run"; key: string; time: number; run: RunEntry }
  | { kind: "note"; key: string; time: number; note: NoteEntry };

export interface MergedFeed {
  /** The items up to the frontier, oldest first. */
  items: FeedItem[];
  /** The stream that "Load more" reads, or null when no stream has a next page. */
  more: FeedStream | null;
  /** The items that wait after the frontier. */
  waiting: number;
}

/**
 * The time of an item, in ms. A time that does not parse sorts last, as Postgres sorts a null
 * `started_at` last, so it never sets a frontier before the items that the door sent first.
 */
export function itemTime(at: string): number {
  const t = at ? Date.parse(at) : Number.NaN;
  return Number.isNaN(t) ? Number.POSITIVE_INFINITY : t;
}

/**
 * The feed of the tab. A stream that is not declared, or that failed, is `null`, and it takes no
 * part. The frontier is the earliest last time among the streams that still have a `next`. A
 * stream with a `next` and no item sets the frontier before every item. Each item at or before
 * the frontier shows, in time order. A tie keeps the stream order, then the order of the door.
 */
export function mergeFeed(changes: HistoryPage | null, runs: RunPage | null, notes: NotePage | null = null): MergedFeed {
  const streams: Array<{ id: FeedStream; items: FeedItem[]; open: boolean }> = [];
  if (changes) {
    streams.push({
      id: "changes", open: changes.next !== null,
      items: changes.entries.map((e) => ({ kind: "change" as const, key: `change:${e.id}`, time: itemTime(e.at), change: e })),
    });
  }
  if (runs) {
    streams.push({
      id: "runs", open: runs.next !== null,
      items: runs.entries.map((e) => ({ kind: "run" as const, key: `run:${e.id}`, time: itemTime(e.at), run: e })),
    });
  }
  if (notes) {
    streams.push({
      id: "notes", open: notes.next !== null,
      items: notes.entries.map((e) => ({ kind: "note" as const, key: `note:${e.id}`, time: itemTime(e.at), note: e })),
    });
  }
  let frontier = Number.POSITIVE_INFINITY;
  let more: FeedStream | null = null;
  for (const s of streams) {
    if (!s.open) continue;
    const last = s.items.length ? s.items[s.items.length - 1].time : Number.NEGATIVE_INFINITY;
    if (more === null || last < frontier) { frontier = last; more = s.id; }
  }
  const ranked = streams.flatMap((s, si) => s.items.map((item, i) => ({ item, si, i })));
  ranked.sort((a, b) => (a.item.time - b.item.time) || (a.si - b.si) || (a.i - b.i));
  const all = ranked.map((r) => r.item);
  const items = more === null ? all : all.filter((it) => it.time <= frontier);
  return { items, more, waiting: all.length - items.length };
}
