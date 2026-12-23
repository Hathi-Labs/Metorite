/**
 * Sample rows for the Preview of a DRAFT (`ai_studio.md` §6.3, slice G3a).
 *
 * Object rows exist only after a publish, so the Studio IDE draws a draft on sample rows.
 * `sampleRowsFor` is pure and fixed: the same fields always give the same rows, so the
 * preview does not flicker at each refresh. `makeDraftDoor` reads those rows and keeps
 * each write in memory (G4b). No call reaches app data. The pattern is `sampleDoor.ts`, which holds one
 * fixed object for the block preview.
 */
import { samplePlaces, type PlaceDoor } from "@/lib/maps/place";
import { sampleRoute, type RouteDoor } from "@/lib/maps/route";
import type { ActionResult, Row, StudioDataDoor } from "./dataDoor";
import type { FieldSpec } from "./fieldCheck";
import { autonumberText, validateRecord } from "./fieldCheck";
import { unknownActionMessage } from "./doorVet";
import { BYTES_REASON, holdsBytes, writeBody } from "./outsideKit/writeBody";
import { SAMPLE_ME } from "./screenMe";

export const SAMPLE_COUNT = 5;
export const SAMPLE_LABEL = "Sample data. Changes stay in this session only.";
export const SAMPLE_REFUSAL = "This is a sample. Nothing is saved.";
export const PREVIEW_KEPT = "Kept in this preview only. Nothing is saved.";

const PEOPLE = ["asha@example.com", "ravi@example.com", "meera@example.com"];

// STU-CF-R3: small fixed lists, so a preview reads like a real small company. Never random.
const NAMES = ["Asha Nair", "Ravi Kulkarni", "Meera Iyer", "Imran Sheikh", "Priya Deshmukh"];
const COMPANIES = ["Kulkarni Textiles", "Sahyadri Foods", "Bluebird Logistics", "Nair & Sons", "Deccan Tools"];
const TITLES = [
  "Follow up on the pending quote", "Review the monthly report", "Schedule the site visit",
  "Update the customer records", "Prepare the delivery plan",
];
const CITIES = ["Pune", "Mumbai", "Bengaluru", "Chennai", "Hyderabad"];
const ADDRESSES = [
  "12 MG Road, Pune", "48 Linking Road, Mumbai", "7 Indiranagar Main, Bengaluru",
  "21 Anna Salai, Chennai", "5 Banjara Hills, Hyderabad",
];
const NOTES = [
  "Customer asked for a call back on Monday.", "Waiting for the parts to arrive from the supplier.",
  "Sent the revised estimate. No reply yet.", "Work is done. The customer needs to sign off.",
  "Needs a second visit to check the fix.",
];
const AMOUNTS = [125000, 480000, 1250000, 275000, 89000];
const PHONES = ["+919876543210", "+919822012345", "+919845067890", "+919790011223", "+919900188776"];

/** The words of a key and a label, in lower case, for the name rules of `textFor`. */
function wordsOf(f: FieldSpec): string {
  return `${f.key} ${f.label ?? ""}`.toLowerCase().replace(/[_-]+/g, " ");
}

/** "Product name", "item name": a name of a thing, not of a person. It gets no person name. */
const THING_NAME = /\b(product|item|part|project|task|file|site|asset|plan|service|category|team|stage|department|brand|model|sku|template|group)s? name\b/;

/** A short realistic value for a text field that a common name or label names. null: no rule. */
function textFor(f: FieldSpec, i: number): string | null {
  const w = wordsOf(f);
  const pick = (list: readonly string[]) => list[i % list.length];
  if (/\b(company|organi[sz]ation|vendor|supplier|firm|business)\b/.test(w)) return pick(COMPANIES);
  if (/\b(email|e mail)\b/.test(w)) return `${pick(NAMES).split(" ")[0].toLowerCase()}@example.in`;
  if (/\b(phone|mobile|whatsapp|tel)\b/.test(w)) return pick(PHONES);
  if (/\b(city|town|location|place)\b/.test(w)) return pick(CITIES);
  if (/\b(address)\b/.test(w)) return pick(ADDRESSES);
  if (/\b(subject|title|summary|issue|heading)\b/.test(w)) return pick(TITLES);
  if (/\b(description|notes?|details?|comments?|remarks?)\b/.test(w)) return pick(NOTES);
  if (THING_NAME.test(w)) return null;
  if (/\b(name|customer|client|contact|owner|assignee|agent|manager|technician|requester|reporter)\b/.test(w)) return pick(NAMES);
  return null;
}

const DAY_MS = 86_400_000;
/** The first and the last day of the spread, from today: about 10 days back, 14 days ahead. */
const FIRST_DAY = -10;
const LAST_DAY = 14;

/** The day offset of row `i` of `count`, spread from `FIRST_DAY` to `LAST_DAY`. */
function dayOffset(i: number, count: number): number {
  return count <= 1 ? 0 : Math.round(FIRST_DAY + (i * (LAST_DAY - FIRST_DAY)) / (count - 1));
}

/** The calendar day of `today` (UTC) moved by `days`, as `YYYY-MM-DD`. */
function dayText(today: Date, days: number): string {
  const base = Date.UTC(today.getUTCFullYear(), today.getUTCMonth(), today.getUTCDate());
  return new Date(base + days * DAY_MS).toISOString().slice(0, 10);
}

/** A due or end date reads later than the row's own day. */
const LATER = /\b(due|deadline|end|ends|until|expir\w*|renew\w*|delivery|close|closes|closing)\b/;

export interface SampleOptions {
  /** The day the dates count from. Default: today. A test passes one, so its dates stay fixed. */
  today?: Date;
  /** The names of the objects of the app. A relation to one of them holds the id of a sample row of it. */
  objects?: readonly string[];
  /** The name of the object that these fields belong to. A relation to itself links to the previous row, never to its own row. */
  self?: string;
  /** The rows that the app carries for this object (`samples` of the manifest). */
  own?: readonly Record<string, unknown>[];
  /**
   * STU-LAND review of PR 4156. The code-first fact of the org. Off (the default), the rows are main's, and the
   * other options do nothing. On, the rows are realistic, dated from today, and the app's own rows come first.
   */
  codeFirst?: boolean;
}

/**
 * Main's value of field `f` in row `i`, as on origin/main (STU-LAND review of PR 4156). An org off the code-first
 * fact gets these rows: the IDE app pane and each other preview of every Studio org draws them. Keep it as main has it.
 */
function mainOne(f: FieldSpec, i: number): unknown {
  const n = i + 1;
  const day = String(Math.min(28, n * 2)).padStart(2, "0");
  switch (f.type) {
    case "text": return `${f.label || f.key} ${n}`;
    case "longText": return `Sample notes ${n}.\nA second line.`;
    case "number": return n * 3;
    case "money": return { minor: n * 125000, currency: "INR" };
    case "date": return `2026-11-${day}`;
    case "datetime": return `2026-11-${day}T09:30:00Z`;
    case "checkbox": return i % 2 === 0;
    case "select": return f.options?.length ? f.options[i % f.options.length] : `Option ${String.fromCharCode(65 + (i % 3))}`;
    case "multiSelect": return f.options?.length ? [f.options[i % f.options.length]] : [];
    case "person": return PEOPLE[i % PEOPLE.length];
    case "relation": return { id: `sample-${f.to || "record"}-${n}` };
    case "file": return { id: `00000000-0000-4000-8000-00000000000${n % 10}` };
    case "url": return `https://example.com/${f.key}/${n}`;
    case "email": return `contact${n}@example.com`;
    case "phone": return `+9198765432${String(10 + n).padStart(2, "0")}`;
    case "geo": return { lat: 18.5204 + i / 100, lng: 73.8567 + i / 100 };
    case "richText": return `**Sample report ${n}**\n\n- First point\n- Second point`;
    case "rating": return Math.min(f.max ?? 5, Math.max(f.min ?? 1, (f.min ?? 1) + (i % 5)));
    case "duration": return 900 * n;
    case "quantity": return { value: String(n * 5), unit: f.units?.[0] ?? "kg" };
    case "percent": return n * 250;
    case "barcode": return f.format === "ean13" ? "4006381333931" : f.format === "code128" ? `SAMPLE-${n}` : `https://example.com/${n}`;
    case "autonumber": return autonumberText(f, n);
    case "coded": return { system: f.system ?? "SYS", code: `X-${String(n).padStart(4, "0")}` };
    default: return null;
  }
}

/** STU-CF-R3 and R4. The value of field `f` in row `i` for an org on the code-first fact: realistic, and dated from today. */
function one(f: FieldSpec, i: number, count: number, today: Date, objects: ReadonlySet<string>, self?: string): unknown {
  const n = i + 1;
  const off = dayOffset(i, count) + (LATER.test(wordsOf(f)) ? 4 : 0);
  const day = dayText(today, off);
  switch (f.type) {
    case "text": return textFor(f, i) ?? `${f.label || f.key} ${n}`;
    case "longText": return `${NOTES[i % NOTES.length]}\nA second line.`;
    case "number": return n * 3;
    case "money": return { minor: AMOUNTS[i % AMOUNTS.length], currency: "INR" };
    case "date": return day;
    case "datetime": return `${day}T${String(9 + (i % 6)).padStart(2, "0")}:30:00Z`;
    case "checkbox": return i % 2 === 0;
    case "select": return f.options?.length ? f.options[i % f.options.length] : `Option ${String.fromCharCode(65 + (i % 3))}`;
    case "multiSelect": return f.options?.length ? [f.options[i % f.options.length]] : [];
    case "person": return PEOPLE[i % PEOPLE.length];
    // A link to an object of the app holds the id of a real sample row (`s1`..`s5`), so a join finds it.
    case "relation":
      // A link to its own object points at the previous row, so a screen that walks parents ends at row 1.
      if (f.to && f.to === self) return i > 0 ? { id: `s${i}` } : f.required ? { id: "s2" } : null;
      return f.to && objects.has(f.to) ? { id: `s${(i % SAMPLE_COUNT) + 1}` } : { id: `sample-${f.to || "record"}-${n}` };
    // STU-FILE Q8 (task 5776): a sample row holds no file. A fake id would name no file, and a screen would show it.
    case "file": return null;
    case "url": return `https://example.com/${f.key}/${n}`;
    case "email": return `${NAMES[i % NAMES.length].split(" ")[0].toLowerCase()}@example.in`;
    case "phone": return PHONES[i % PHONES.length];
    case "geo": return { lat: 18.5204 + i / 100, lng: 73.8567 + i / 100 };
    case "richText": return `**Sample report ${n}**\n\n- First point\n- Second point`;
    case "rating": return Math.min(f.max ?? 5, Math.max(f.min ?? 1, (f.min ?? 1) + (i % 5)));
    case "duration": return 900 * n;
    case "quantity": return { value: String(n * 5), unit: f.units?.[0] ?? "kg" };
    case "percent": return n * 250;
    case "barcode": return f.format === "ean13" ? "4006381333931" : f.format === "code128" ? `SAMPLE-${n}` : `https://example.com/${n}`;
    case "autonumber": return autonumberText(f, n);
    case "coded": return { system: f.system ?? "SYS", code: `X-${String(n).padStart(4, "0")}` };
    default: return null;
  }
}

/**
 * The fields as a sample row meets them (STU-CF-R4). A file field takes no sample value, so it is never required
 * of a sample row. The server check (`_check_sample_values`) holds the same rule.
 */
function sampleFieldsOf(fields: readonly FieldSpec[]): FieldSpec[] {
  return fields.map((f) => (f.type === "file" && f.required ? { ...f, required: false } : f));
}

/** One line for a sample row that the preview drops. It names the row and each reason, and never a value. */
function droppedRowLine(object: string | undefined, index: number, problems: readonly { field: string; message: string }[]): string {
  const why = problems.map((p) => (p.field ? `${p.field}: ${p.message}` : p.message)).join(" | ");
  return `Sample row ${index + 1} of ${object ?? "an object"} is dropped, and a generated row stands in its place. ${why}`;
}

/**
 * STU-CF-R4. The lines for the own rows of the app that the preview would drop, over all objects. The author check
 * adds them to the errors of the frame, because the log of `sampleRowsFor` runs in the page and not in the frame.
 * The same rule as `sampleRowsFor`: `validateRecord`, and the first `MAX_SAMPLE_ROWS` rows.
 */
export function droppedSampleLines(
  objects: Readonly<Record<string, readonly FieldSpec[]>>,
  samples: Readonly<Record<string, readonly Record<string, unknown>[]>> | undefined,
): string[] {
  const out: string[] = [];
  for (const [name, fields] of Object.entries(objects)) {
    (samples?.[name] ?? []).slice(0, MAX_SAMPLE_ROWS).forEach((row, i) => {
      const r = validateRecord(sampleFieldsOf(fields), row);
      if (!r.ok) out.push(droppedRowLine(name, i, r.problems));
    });
  }
  return out;
}

/** The most sample rows that one object shows (the manifest allows 8 for each object). */
export const MAX_SAMPLE_ROWS = 8;

/**
 * `count` rows for `fields`. A field of many values holds a list. Every row has an id `s1`, `s2`, and so on.
 * The rows of the app (`opts.own`) come first: slot `n` holds `own[n-1]` when it passes `validateRecord`, and
 * the generated row of that slot when it does not. So a link to `s2` always finds a row. The count grows to
 * the number of own rows, up to `MAX_SAMPLE_ROWS`. The dates count from `opts.today`, so they stay fixed for
 * one day and a test fixes them.
 */
export function sampleRowsFor(fields: readonly FieldSpec[], count: number = SAMPLE_COUNT, opts: SampleOptions = {}): Row[] {
  if (!opts.codeFirst) {
    // Main's rows, for an org off the code-first fact.
    const rows: Row[] = [];
    for (let i = 0; i < Math.max(0, count); i++) {
      const row: Row = { id: `s${i + 1}` };
      for (const f of fields) {
        const v = mainOne(f, i);
        row[f.key] = f.many && f.type !== "multiSelect" ? [v] : v;
      }
      rows.push(row);
    }
    return rows;
  }
  const own = (opts.own ?? []).slice(0, MAX_SAMPLE_ROWS);
  const total = Math.max(0, Math.max(count, own.length));
  const today = opts.today ?? new Date();
  const objects = new Set(opts.objects ?? []);
  const checked = sampleFieldsOf(fields);
  const rows: Row[] = [];
  for (let i = 0; i < total; i++) {
    const given = own[i] === undefined ? null : validateRecord(checked, own[i]);
    // STU-CF-R4: a swap is never silent. The render check reads this error, so the build fails and Mira fixes the row.
    if (given && !given.ok) console.error(droppedRowLine(opts.self, i, given.problems));
    if (given?.ok) {
      const row: Row = { id: `s${i + 1}` };
      for (const f of fields) if (Object.hasOwn(given.value, f.key)) row[f.key] = given.value[f.key];
      rows.push(row);
      continue;
    }
    const row: Row = { id: `s${i + 1}` };
    for (const f of fields) {
      const v = one(f, i, total, today, objects, opts.self);
      // A `many` file field holds an empty list: no sample row holds a file (STU-FILE Q8).
      row[f.key] = f.many && f.type !== "multiSelect" ? (f.type === "file" ? [] : [v]) : v;
    }
    rows.push(row);
  }
  return rows;
}

export interface SampleDoorOptions {
  /** The sample rows that the app carries, by object name (`samples` of the manifest). The preview doors read them first. */
  samples?: Readonly<Record<string, readonly Record<string, unknown>[]>>;
  /** The ids of the actions that the app declares, so a screen that names one is not flagged as unknown. */
  actions?: readonly string[];
  /** The day that the dates count from. A test fixes it. */
  today?: Date;
  /**
   * STU-LAND review of PR 4156. The code-first fact of the org. Off (the default), the door is main's: main's
   * sample rows, no `me`, no `vet`, and a write takes its arguments as they came. The other options do nothing.
   */
  codeFirst?: boolean;
}

/** The parts of a preview door that only a code-first org gets: the sample viewer and the vet of an unknown action. */
function codeFirstParts(objects: Readonly<Record<string, readonly FieldSpec[]>>, opts: SampleDoorOptions): Pick<StudioDataDoor, "me" | "vet"> {
  return opts.codeFirst ? { me: SAMPLE_ME, vet: vetOf(objects, opts) } : {};
}

/** The rows of one object on a preview door: the app's own rows first, the generated rows after them. */
function rowsFor(
  name: string, objects: Readonly<Record<string, readonly FieldSpec[]>>, opts: SampleDoorOptions,
): Row[] {
  return sampleRowsFor(objects[name], SAMPLE_COUNT, {
    today: opts.today, objects: Object.keys(objects), self: name, own: opts.samples?.[name], codeFirst: opts.codeFirst,
  });
}

/** The vet of a preview door (`StudioDataDoor.vet`): an action that the app does not declare. */
function vetOf(objects: Readonly<Record<string, readonly FieldSpec[]>>, opts: SampleDoorOptions) {
  return (action: string): string | null => unknownActionMessage(action, { objects: Object.keys(objects), actions: opts.actions });
}

/** The object name in `object:<name>.list`, or null. */
export function listedObject(action: string): string | null {
  const m = /^object:([^.]+)\.list$/.exec(action);
  return m ? m[1] : null;
}

/** The object name in `object:<name>.aggregate`, or null (task 6607). */
export function aggregatedObject(action: string): string | null {
  const m = /^object:([^.]+)\.aggregate$/.exec(action);
  return m ? m[1] : null;
}

type Measure = { op: "count" | "sum" | "average"; field?: string };

/**
 * The aggregate of the sample rows, in the wire shape of C2b (`objects_store.AggregateResult`).
 * The preview and the draft doors call no live door, so this plays the server for `object:<o>.aggregate`: a group
 * by one field (a date by day or by month), and a count, a sum or an average of each group.
 */
export function sampleAggregate(rows: readonly Row[], args: Record<string, unknown> | undefined): Row {
  const g = args?.group_by as { field?: string; bucket?: string } | undefined;
  const ms = (Array.isArray(args?.measures) && args.measures.length ? args.measures : [{ op: "count" }]) as Measure[];
  const keyOf = (r: Row): unknown => {
    const v = g?.field ? r[g.field] : null;
    if (typeof v === "string" && /^\d{4}-\d{2}-\d{2}/.test(v) && g?.bucket === "month") return v.slice(0, 7);
    return v === undefined || v === "" ? null : v;
  };
  const cell = (rs: readonly Row[], m: Measure): number | null => {
    if (m.op === "count" || !m.field) return rs.length;
    const xs = rs.map((r) => r[m.field as string]).map((v) => (v && typeof v === "object" ? (v as { minor?: number }).minor : v))
      .filter((v): v is number => typeof v === "number");
    if (m.op === "sum") return xs.reduce((a, b) => a + b, 0);
    return xs.length ? xs.reduce((a, b) => a + b, 0) / xs.length : null;
  };
  const make = (key: unknown, rs: readonly Row[]) => ({ key, count: rs.length, values: ms.map((m) => cell(rs, m)) });
  const by = new Map<unknown, Row[]>();
  if (g?.field) for (const r of rows) by.set(keyOf(r), [...(by.get(keyOf(r)) ?? []), r]);
  const money = ms.map((m) => (m.field ? rows.map((r) => r[m.field as string]).find((v) => v && typeof v === "object") : undefined));
  return {
    measures: ms.map((m) => (m.field ? { op: m.op, field: m.field } : { op: m.op })),
    currencies: money.map((v) => ((v as { currency?: string } | undefined)?.currency ?? null)),
    groups: [...by.entries()].sort((a, b) => String(a[0]).localeCompare(String(b[0]))).map(([k, rs]) => make(k, rs)),
    other: null, folded: 0, total: make(null, rows),
  };
}

/** The object name in `object:<name>.create`, `.update` or `.delete`, with its verb, or null. */
export function writtenObject(action: string): { name: string; verb: "create" | "update" | "delete" } | null {
  const m = /^object:([^.]+)\.(create|update|delete)$/.exec(action);
  return m ? { name: m[1], verb: m[2] as "create" | "update" | "delete" } : null;
}

/** The line of the app pane of the Studio IDE (ONE-2, `ai_studio.md` §6.3). */
export const FRAME_SAMPLE_LABEL = "Sample data. Nothing is saved.";

/**
 * STU-I11b (`ai_studio.md` §8.1 rule 7). The second line of the app pane, after a live read of a
 * connection in a preview. `server` is the server key of `live_from`.
 */
export function liveLine(server: string): string {
  return `Live data from ${server}. Nothing is sent.`;
}

/** The object name in `object:<name>.get`, or null. */
export function gotObject(action: string): string | null {
  const m = /^object:([^.]+)\.get$/.exec(action);
  return m ? m[1] : null;
}

/**
 * The door of the app pane of the Studio IDE (ONE-2). It reads the same fixed sample rows as
 * `makeDraftDoor`: a `list` gives the rows of the object, and a `get` gives the row with that id.
 * Each other read gives no row. It refuses EVERY write with `SAMPLE_REFUSAL` and keeps nothing,
 * not even in memory. It has no `fileAddress`, no `ask` and no `spend`, so no part of the frame
 * reaches a file, a request or any live data of the package. `sample` tells a relation picker to
 * offer sample names, so no picker reads the live CRM, Projects or People either. A file field
 * holds no value on the code-first fact (STU-FILE Q8): the door has no `upload`, so `door.pickFile` of
 * a screen keeps a picked file in memory only. Off the fact it holds a plain sample name, as on main.
 */
export function makeRefusingDoor(
  scope: string, objects: Readonly<Record<string, readonly FieldSpec[]>>, doorOpts: SampleDoorOptions = {},
): StudioDataDoor & RouteDoor & PlaceDoor {
  const rows = new Map<string, Row[]>();
  const rowsOf = (name: string): Row[] => {
    let r = rows.get(name);
    if (!r) {
      r = rowsFor(name, objects, doorOpts);
      // Off the code-first fact the rows are main's: a file cell shows a plain sample name, not a sample id.
      if (!doorOpts.codeFirst) {
        const files = objects[name].filter((f) => f.type === "file" && !f.many).map((f) => f.key);
        r = r.map((row, i) => {
          const out: Row = { ...row };
          for (const k of files) out[k] = { id: `sample-${k}-${i + 1}.pdf` };
          return out;
        });
      }
      rows.set(name, r);
    }
    return r;
  };
  return {
    scope: `sample-frame:${scope}`,
    sample: true,
    ...codeFirstParts(objects, doorOpts),
    // STU-MAPS MAPS-2 D6: a straight sample line. A check of a draft asks no route service.
    route: sampleRoute,
    // STU-MAPS MAPS-3b D5: one marked sample place. It looks up nothing.
    place: (request) => samplePlaces(request),
    async read(source) {
      const listed = listedObject(source.action);
      if (listed && objects[listed]) return rowsOf(listed).map((r) => ({ ...r }));
      // Task 6607: an aggregate answers one row in the wire shape, as the real door does.
      const summed = aggregatedObject(source.action);
      if (summed && objects[summed]) return [sampleAggregate(rowsOf(summed), source.args)];
      const got = gotObject(source.action);
      if (got && objects[got]) {
        const id = source.args?.id;
        return rowsOf(got).filter((r) => r.id === id).map((r) => ({ ...r }));
      }
      return [];
    },
    async run(): Promise<ActionResult> {
      return { ok: false, message: SAMPLE_REFUSAL };
    },
  };
}

const isPlain = (v: unknown): v is Record<string, unknown> => !!v && typeof v === "object" && !Array.isArray(v);

type Store = { rows: Row[]; next: number };

/**
 * The one write of the in-memory doors: a create, an update or a delete on `store`. A record passes
 * `validateRecord` first, and a refusal gives the sentence of the validator.
 */
function writeOn(
  store: Store, fields: readonly FieldSpec[], verb: "create" | "update" | "delete", args: Record<string, unknown> | undefined,
): ActionResult {
  if (verb === "delete") {
    const at = store.rows.findIndex((r) => r.id === args?.id);
    if (at < 0) return { ok: false, message: "That record is gone." };
    store.rows.splice(at, 1);
    return { ok: true, message: PREVIEW_KEPT };
  }
  const at = verb === "update" ? store.rows.findIndex((r) => r.id === args?.id) : -1;
  if (verb === "update" && at < 0) return { ok: false, message: "That record is gone." };
  let data: unknown = args?.data;
  if (at >= 0 && isPlain(data)) {
    // A patch joins the stored record before the check, and a null clears the field.
    const { id: _id, ...rest } = store.rows[at];
    void _id;
    const joined: Record<string, unknown> = { ...rest, ...data };
    for (const k of Object.keys(joined)) if (joined[k] === null) delete joined[k];
    data = joined;
  }
  const checked = validateRecord(fields, data);
  if (!checked.ok) {
    const fieldErrors = Object.fromEntries(checked.problems.map((p) => [p.field, p.message]));
    return { ok: false, message: checked.problems[0]?.message ?? "Fix the marked fields.", data: { fieldErrors } };
  }
  if (at >= 0) store.rows[at] = { id: store.rows[at].id, ...checked.value };
  else store.rows.push({ id: `s${store.next++}`, ...checked.value });
  return { ok: true, message: PREVIEW_KEPT };
}

/**
 * A door over the sample rows of each object. `read` lists. `run` creates, updates and deletes
 * in an in-memory preview store that this door instance owns (slice G4b). The store lives in the
 * closure only: no network call, no browser storage, and a reload brings the sample rows back.
 * A record passes `validateRecord` first, and a refusal gives the validator's sentence.
 */
export function makeDraftDoor(
  scope: string, objects: Readonly<Record<string, readonly FieldSpec[]>>, doorOpts: SampleDoorOptions = {},
): StudioDataDoor {
  const stores = new Map<string, Store>();
  const storeOf = (name: string) => {
    let s = stores.get(name);
    if (!s) {
      const rows = rowsFor(name, objects, doorOpts);
      s = { rows, next: rows.length + 1 };
      stores.set(name, s);
    }
    return s;
  };
  return {
    scope: `sample:${scope}`,
    ...codeFirstParts(objects, doorOpts),
    async read(source) {
      // Task 6607: an aggregate answers one row in the wire shape, as the real door does.
      const summed = aggregatedObject(source.action);
      if (summed && objects[summed]) return [sampleAggregate(storeOf(summed).rows, source.args)];
      const name = listedObject(source.action);
      if (!name || !objects[name]) return [];
      return storeOf(name).rows.map((r) => ({ ...r }));
    },
    async run(action, given): Promise<ActionResult> {
      const w = writtenObject(action);
      const fields = w ? objects[w.name] : undefined;
      if (!w || !fields) return { ok: false, message: SAMPLE_REFUSAL };
      // STU-FILE Q6, on the code-first fact: a file never rides in a write, as on the real door.
      if (doorOpts.codeFirst && holdsBytes(given)) return { ok: false, message: BYTES_REASON };
      // STU-CF-R3, on the code-first fact: the same body shape as the real door takes, whatever the screen passed.
      const args = doorOpts.codeFirst ? writeBody(action, given) : given;
      return writeOn(storeOf(w.name), fields, w.verb, args);
    },
  };
}

/** The words of an act that would reach the outside, in the test view of the Studio IDE (task 6001). */
export const OUTSIDE_REFUSAL = "Not sent. This is the test view.";
/** The one line over the app of the Studio IDE (task 6001). */
export const TEST_LINE = "Draft · test data. Try anything, nothing is saved.";

/** The door of the test view: a door with memory, and a way to put the sample rows back. */
export interface TestDoor extends StudioDataDoor, RouteDoor, PlaceDoor {
  /** Marks a door whose writes run on memory at once, with no card to approve. A screen write goes to `run`. */
  test: true;
  /** Put the sample rows back, for each object. */
  reset(): void;
}

/** True for the door of the test view (`makeTestDoor`). The flag is no part of `StudioDataDoor`, so the kit types stay as they are. */
export function isTestDoor(door: StudioDataDoor): door is TestDoor {
  return (door as { test?: unknown }).test === true;
}

/** The id of a file cell that a sample row holds (`mainOne` and `one` write it). */
const SAMPLE_FILE_ID = /^00000000-0000-4000-8000-00000000000\d$/;

/**
 * The door of the app pane of the Studio IDE (task 6001, owner change of 2026-12-10). It reads the same sample
 * rows as `makeRefusingDoor`: a `list`, and a `get` with an id. A create, an update and a delete of an object of the
 * draft change rows in the memory of this door, and the next read shows them. Anything else that a screen could run
 * (a send, a connection, a workflow, AI, a file upload) gets `OUTSIDE_REFUSAL`.
 *
 * NO NETWORK. The rows live in the closure. The door has no `ask`, no `spend` and no `fileAddress`, it calls no
 * `fetch`, and it never touches browser storage. `reset` makes the store again, so the sample rows come back.
 * `DraftScreenChecker` keeps `makeRefusingDoor`, because a check must never depend on what a person typed.
 */
export function makeTestDoor(
  scope: string, objects: Readonly<Record<string, readonly FieldSpec[]>>, doorOpts: SampleDoorOptions = {},
): TestDoor {
  const stores = new Map<string, Store>();
  const storeOf = (name: string) => {
    let s = stores.get(name);
    if (!s) {
      const rows = rowsFor(name, objects, doorOpts);
      s = { rows, next: rows.length + 1 };
      stores.set(name, s);
    }
    return s;
  };
  // A file cell shows a plain sample name. The stored row keeps its valid value, so an update still passes the check.
  const shown = (name: string, row: Row): Row => {
    const out: Row = { ...row };
    for (const f of objects[name]) {
      const v = out[f.key];
      if (f.type === "file" && !f.many && isPlain(v) && SAMPLE_FILE_ID.test(String(v.id))) {
        out[f.key] = { id: `sample-${f.key}-${String(row.id).replace(/^s/, "")}.pdf` };
      }
    }
    return out;
  };
  // A screen that sends back a row that it read holds the plain sample name of a file. That is no new file: drop it.
  const unshown = (name: string, args: Record<string, unknown> | undefined): Record<string, unknown> | undefined => {
    if (!args || !isPlain(args.data)) return args;
    const data = { ...args.data };
    for (const f of objects[name]) {
      const v = data[f.key];
      if (f.type === "file" && isPlain(v) && /^sample-.+\.pdf$/.test(String(v.id))) Reflect.deleteProperty(data, f.key);
    }
    return { ...args, data };
  };
  return {
    scope: `sample-test:${scope}`,
    sample: true,
    test: true,
    ...codeFirstParts(objects, doorOpts),
    // STU-MAPS MAPS-2 D6: a straight sample line. The app pane of the IDE asks no route service.
    route: sampleRoute,
    // STU-MAPS MAPS-3b D5: one marked sample place. It looks up nothing.
    place: (request) => samplePlaces(request),
    async read(source) {
      const listed = listedObject(source.action);
      if (listed && objects[listed]) return storeOf(listed).rows.map((r) => shown(listed, r));
      // Task 6607: an aggregate answers one row in the wire shape, as the real door does.
      const summed = aggregatedObject(source.action);
      if (summed && objects[summed]) return [sampleAggregate(storeOf(summed).rows, source.args)];
      const got = gotObject(source.action);
      if (got && objects[got]) {
        const id = source.args?.id;
        return storeOf(got).rows.filter((r) => r.id === id).map((r) => shown(got, r));
      }
      return [];
    },
    async run(action, given): Promise<ActionResult> {
      const w = writtenObject(action);
      const fields = w ? objects[w.name] : undefined;
      if (!w || !fields) return { ok: false, message: OUTSIDE_REFUSAL };
      const args = unshown(w.name, doorOpts.codeFirst ? writeBody(action, given) : given);
      return writeOn(storeOf(w.name), fields, w.verb, args);
    },
    reset() {
      stores.clear();
    },
  };
}
