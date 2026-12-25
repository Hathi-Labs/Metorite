/**
 * The pure half of the Table, Form and Detail blocks (`ai_studio.md` §5.1,
 * slice STU-D2a).
 *
 * A form control holds a *draft*, the text or the choice a member sees. This
 * file turns a draft into the value that `fieldCheck.ts` checks, and a stored
 * value into a draft or into the words of a cell. No React import and no
 * `createContext`: a server route reaches `lib/studio` (see `fieldCheck.ts`).
 * Fence: `blocks.test.ts`.
 */
import { formatCardDate } from "@/lib/cardFields";
import type { AccentHue } from "@/lib/statusAccent";
import { crmTargetOf } from "./coreTargets";
import {
  type FieldSpec, type QuantityConversion, type QuantityFlag, type QuantityRange,
  checkValue, minorDigits, quantityFlag, ratingRange,
} from "./fieldCheck";
import { TITLE_IS_ID, idName, isSensitive, isWithheld, titleFieldOf, withheldWord } from "./fieldLevel";
import type { FieldType } from "./manifest";
import type { BulkAction } from "./bulkAction";
import type { RowAction } from "./rowAction";

/** What a control holds: text, a tick, a list of picks, or the parts of a compound field. */
export type Draft = string | boolean | string[] | { [part: string]: string };

export const FIELD_TYPE_LIST: readonly FieldType[] = [
  "text", "longText", "number", "money", "date", "datetime", "checkbox", "select",
  "multiSelect", "person", "relation", "file", "url", "email", "phone", "geo",
  "richText", "rating", "duration", "quantity", "percent", "barcode", "autonumber", "coded",
];

const isObject = (v: unknown): v is Record<string, unknown> =>
  !!v && typeof v === "object" && !Array.isArray(v);

// --- REL-R2: the words of a relation -----------------------------------------

/**
 * The `names` of a get or a list answer (REL-R1): `{<record id>: <title or null>}`. A null
 * means that the viewer may not read the record, or that it is not there.
 */
export type RelationNames = Readonly<Record<string, string | null>>;

/** The words of a linked record whose name is null. */
export const RESTRICTED_RECORD = "Restricted";
/** The words of a linked record that no answer names: a target the door does not name, or a door with no `names`. */
export const LINKED_RECORD = "Linked record";

const idForm = (s: string): string => s.replace(/-/g, "").toLowerCase();

/**
 * True when a dotted target takes no name from `names`. A CRM core target and its alias take
 * the name that the door gives (REL-R4a, REL-R4b). Each other dotted target never does:
 * `crm.product`, and a held target such as `crm.organization`. `names` is one flat map keyed by
 * id, so such a field could take the name of the record of another relation.
 */
const unnamedTarget = (to: string | undefined): boolean => !!to?.includes(".") && crmTargetOf(to) === null;

/**
 * REL-R2. The words of one linked record, and never its id. A dotted target outside the CRM
 * core targets and an id with no entry in `names` read "Linked record", so a door with no
 * `names` (the sample door, the history feed, a tree read) restricts nothing. A null entry
 * reads "Restricted". The door names a record with no title text by its id, and that reads
 * "Linked record" too. REL-R4b: a CRM core target reads its CRM name, as a target of this app does.
 */
export function relationText(f: FieldSpec, id: string, names?: RelationNames): string {
  if (unnamedTarget(f.to) || !names || !Object.hasOwn(names, id)) return LINKED_RECORD;
  const title = names[id];
  if (title === null) return RESTRICTED_RECORD;
  return title.trim() && idForm(title) !== idForm(id) ? title : LINKED_RECORD;
}

/**
 * SHARE-2c-2. `relationText` for a form that knows the fields of the target. A linked record with a sensitive title
 * reads the same words as in the picker (`idName`). A record that the member may not read stays "Restricted".
 */
export function linkText(f: FieldSpec, id: string, names: RelationNames | undefined, target: readonly FieldSpec[]): string {
  const words = relationText(f, id, names);
  const title = titleFieldOf(target);
  return words === LINKED_RECORD && isSensitive(title) ? idName(title, id) : words;
}

/** REL-R2. The ids that a stored relation value holds, one value or many. */
export function relationIds(v: unknown): string[] {
  return (Array.isArray(v) ? v : [v]).flatMap((x) => (isObject(x) && typeof x.id === "string" && x.id ? [x.id] : []));
}

/** REL-R2. A relation draft in two parts: the stored links, which a form names, and the typed lines. */
export function splitLinks(draft: string, known: ReadonlySet<string>): { kept: string[]; typed: string } {
  const kept: string[] = [];
  const typed: string[] = [];
  for (const line of draft.split("\n")) {
    if (known.has(line.trim())) kept.push(line.trim());
    else typed.push(line);
  }
  return { kept, typed: typed.join("\n") };
}

/** The draft of `splitLinks` parts again. */
export function joinLinks(kept: readonly string[], typed: string): string {
  return [...kept, ...(typed === "" ? [] : [typed])].join("\n");
}

/** "due_date" reads "Due date" when a field has no label. */
export function labelOf(f: FieldSpec): string {
  const own = f.label?.trim();
  if (own) return own;
  const words = f.key.replace(/_/g, " ");
  return words.charAt(0).toUpperCase() + words.slice(1);
}

/** Read `fields` from a node's props. A model writes it, so each part is checked. */
export function parseFields(raw: unknown): FieldSpec[] {
  if (!Array.isArray(raw)) return [];
  const out: FieldSpec[] = [];
  for (const r of raw) {
    if (!isObject(r) || typeof r.key !== "string" || !FIELD_TYPE_LIST.includes(r.type as FieldType)) continue;
    out.push({
      key: r.key,
      type: r.type as FieldType,
      label: typeof r.label === "string" ? r.label : undefined,
      required: r.required === true,
      many: r.many === true,
      options: Array.isArray(r.options) ? r.options.filter((o): o is string => typeof o === "string") : undefined,
      to: typeof r.to === "string" ? r.to : undefined,
      ...extrasOf(r),
      ...(typeof r.sensitivity === "string" ? { sensitivity: r.sensitivity } : {}),
      ...(typeof r.record === "string" ? { record: r.record } : {}),
      ...(typeof r.reads === "boolean" ? { reads: r.reads } : {}),
      ...(r.closed === true ? { closed: true } : {}),
    });
  }
  return out;
}

/** STU-C24a. The word of each flag. `normal` and `none` have none. Never the word "Safe". */
export const FLAG_WORDS: Record<QuantityFlag, string> = {
  none: "", normal: "", low: "Low", high: "High",
  critical_low: "Critical low", critical_high: "Critical high", unchecked: "Not checked",
};

/**
 * STU-C24a. One quantity value as words: `text` is the value and its unit, `flag` is the
 * computed flag, and `word` is its word, empty for `normal` and `none`. The one place that
 * joins them: the Table cell and the Detail sheet both read it.
 */
export function quantityReading(
  f: FieldSpec, v: unknown,
): { text: string; flag: QuantityFlag; word: string } | null {
  if (!isObject(v) || typeof v.value !== "string" || typeof v.unit !== "string") return null;
  const flag = quantityFlag(f, v);
  return { text: `${v.value} ${v.unit}`, flag, word: FLAG_WORDS[flag] };
}

/** STU-C24a. The hue of a flag in `statusAccent.ts`, the one status vocabulary. Colour never stands alone: the word is always drawn. */
export const FLAG_HUE: Partial<Record<QuantityFlag, AccentHue>> = {
  low: "amber", high: "amber", critical_low: "red", critical_high: "red", unchecked: "gray",
};

const rangeOf = (x: unknown): QuantityRange | undefined =>
  isObject(x)
    ? {
        low: typeof x.low === "string" ? x.low : null,
        high: typeof x.high === "string" ? x.high : null,
      }
    : undefined;

/** The C14 parts of a field: the bounds of a rating, the units of a quantity, the format of a barcode. */
export function extrasOf(
  r: Record<string, unknown>,
): Pick<FieldSpec, "min" | "max" | "units" | "format" | "normal" | "critical" | "conversions" | "prefix" | "pad" | "reset" | "system"> {
  return {
    system: typeof r.system === "string" ? r.system : undefined,
    prefix: typeof r.prefix === "string" ? r.prefix : undefined,
    pad: typeof r.pad === "number" ? r.pad : undefined,
    reset: typeof r.reset === "string" ? r.reset : undefined,
    normal: rangeOf(r.normal),
    critical: rangeOf(r.critical),
    conversions: Array.isArray(r.conversions)
      ? r.conversions.filter((c): c is QuantityConversion =>
          isObject(c) && typeof c.from === "string" && typeof c.to === "string" && typeof c.factor === "string")
      : undefined,
    min: typeof r.min === "number" ? r.min : undefined,
    max: typeof r.max === "number" ? r.max : undefined,
    units: Array.isArray(r.units) ? r.units.filter((u): u is string => typeof u === "string") : undefined,
    format: typeof r.format === "string" ? r.format : undefined,
  };
}

// --- the Table ---------------------------------------------------------------

/**
 * The cell kind of `dataGridLayout.ts` that draws a field type. A date has no
 * kind of its own: `displayValue` words it, once, for the Table and the Detail.
 */
export function cellKindFor(type: FieldType): "text" | "tag" | "person" {
  switch (type) {
    case "select":
    case "multiSelect":
      return "tag";
    case "person":
      return "person";
    default:
      return "text";
  }
}

const LOCALE = "en-IN";

export { minorDigits };

const pad = (n: number): string => String(n).padStart(2, "0");

// --- STU-C14: the words and the drafts of the six more types ----------------

/** Whole seconds as words: 5400 reads "1h 30m", and 0 reads "0s". */
export function formatDuration(seconds: number): string {
  const h = Math.floor(seconds / 3600);
  const m = Math.floor((seconds % 3600) / 60);
  const s = seconds % 60;
  const parts = [h ? `${h}h` : "", m ? `${m}m` : "", s ? `${s}s` : ""].filter(Boolean);
  return parts.length > 0 ? parts.join(" ") : "0s";
}

/**
 * Whole seconds from what a member types: "1h 30m", "45m", "90s", "1:30" (hours and
 * minutes), "1:30:15", or bare digits as seconds. Text that fits none stays text, so
 * the check refuses it.
 */
export function parseDuration(text: string): number | string {
  const t = text.trim();
  if (/^[0-9]+$/.test(t)) return Number(t);
  const clock = /^([0-9]+):([0-5][0-9])(?::([0-5][0-9]))?$/.exec(t);
  if (clock) return Number(clock[1]) * 3600 + Number(clock[2]) * 60 + Number(clock[3] ?? 0);
  const words = /^(?:([0-9]+)\s*h)?\s*(?:([0-9]+)\s*m)?\s*(?:([0-9]+)\s*s)?$/i.exec(t);
  if (words && (words[1] || words[2] || words[3])) {
    return Number(words[1] ?? 0) * 3600 + Number(words[2] ?? 0) * 60 + Number(words[3] ?? 0);
  }
  return t;
}

/** Basis points as percent text: 2550 reads "25.5", and -5 reads "-0.05". */
export function formatPercent(bp: number): string {
  const abs = Math.abs(bp);
  const whole = Math.floor(abs / 100);
  const frac = String(abs % 100).padStart(2, "0").replace(/0+$/, "");
  return `${bp < 0 ? "-" : ""}${whole}${frac ? "." + frac : ""}`;
}

/** Basis points from percent text with up to 2 decimals. Other text stays text. */
export function parsePercent(text: string): number | string {
  const t = text.trim().replace(/%$/, "").trim();
  const m = /^([+-]?)([0-9]+)(?:\.([0-9]{1,2}))?$/.exec(t);
  if (!m) return t;
  const bp = Number(m[2]) * 100 + Number((m[3] ?? "").padEnd(2, "0"));
  return m[1] === "-" ? -bp : bp;
}

/** Markdown as one line of plain words, for a Table cell. */
export function plainMarkdown(md: string): string {
  return md
    .replace(/!?\[([^\]]*)\]\([^)]*\)/g, "$1")
    .replace(/[#*_`>~|]/g, "")
    .replace(/\s+/g, " ")
    .trim();
}

/** The ids that a file value holds, one value or many. */
export const fileIds = (v: unknown): string[] =>
  (Array.isArray(v) ? v : [v]).flatMap((x) => (isObject(x) && typeof x.id === "string" ? [x.id] : []));

/**
 * The words for a file value: `{ id }` of a stored file, or a list of them. With `names` (the door puts the file names
 * of a read there), the member reads each name. Else the member reads that a file is there, or how many, and never an
 * id. Empty when there is no file.
 */
export function fileLabel(value: unknown, names?: RelationNames): string {
  const ids = fileIds(value);
  const known = ids.flatMap((id) => (names && Object.hasOwn(names, id) && names[id]?.trim() ? [names[id] as string] : []));
  if (ids.length > 0 && known.length === ids.length) return known.join(", ");
  return ids.length === 0 ? "" : ids.length === 1 ? "File attached" : `${ids.length} files`;
}

function scalarText(f: FieldSpec, v: unknown, names?: RelationNames): string {
  if (v === null || v === undefined) return "";
  switch (f.type) {
    case "checkbox":
      return v === true ? "Yes" : "No";
    case "date":
      return typeof v === "string" ? formatCardDate(v) : "";
    case "datetime": {
      // The viewer's local time, with the time, as the Table words a day.
      if (typeof v !== "string") return "";
      const d = new Date(v);
      if (Number.isNaN(d.getTime())) return v;
      return formatCardDate(
        `${d.getFullYear()}-${pad(d.getMonth() + 1)}-${pad(d.getDate())}T${pad(d.getHours())}:${pad(d.getMinutes())}`,
      );
    }
    case "money": {
      if (!isObject(v) || typeof v.minor !== "number" || typeof v.currency !== "string") return "";
      const d = minorDigits(v.currency);
      try {
        return new Intl.NumberFormat(LOCALE, { style: "currency", currency: v.currency }).format(v.minor / 10 ** d);
      } catch {
        return `${v.currency} ${(v.minor / 10 ** d).toFixed(d)}`;
      }
    }
    case "geo":
      return isObject(v) ? `${v.lat}, ${v.lng}` : "";
    case "relation":
      return isObject(v) && typeof v.id === "string" && v.id ? relationText(f, v.id, names) : "";
    case "file":
      return fileLabel(v, names);
    case "number":
      return typeof v === "number" ? new Intl.NumberFormat(LOCALE, { maximumFractionDigits: 6 }).format(v) : "";
    case "richText":
      return typeof v === "string" ? plainMarkdown(v) : "";
    case "rating":
      return typeof v === "number" ? `${v} / ${ratingRange(f)[1]}` : "";
    case "duration":
      return typeof v === "number" ? formatDuration(v) : "";
    case "quantity": {
      const q = quantityReading(f, v);
      return q ? (q.word ? `${q.text} (${q.word})` : q.text) : "";
    }
    case "percent":
      return typeof v === "number" ? `${formatPercent(v)}%` : "";
    case "coded":
      return isObject(v) && typeof v.code === "string" ? v.code : "";
    default:
      return typeof v === "string" ? v : "";
  }
}

/**
 * The words of one stored value. The ONE formatter: a Table cell and the
 * Detail sheet both call it, and `blocks.test.ts` holds them to the same text.
 * `names` names the linked records of a relation (`relationText`). SHARE-2c-2: a value that
 * the server kept back reads "Hidden" or "Restricted", and never as empty (`withheldWord`).
 */
export function displayValue(f: FieldSpec, v: unknown, names?: RelationNames): string {
  const kept = withheldWord(f, v);
  if (kept !== null) return kept;
  if (f.type === "file") return fileLabel(v, names);
  if (Array.isArray(v)) return v.map((x) => scalarText(f, x, names)).filter(Boolean).join(", ");
  return scalarText(f, v, names);
}

/**
 * SHARE-2c-2. The ONE title of a card. A sensitive title field gives the words of `idName`, as
 * `recordName` does. With no title field the title is empty, and the card reads "Untitled".
 */
export function cardTitle(field: FieldSpec | null, row: Record<string, unknown>, names?: RelationNames): string {
  if (!field) return "";
  return isSensitive(field) || isWithheld(field, row[field.key]) ? idName(field, row.id) : displayValue(field, row[field.key], names);
}

/**
 * The title field of a card block: the named one, else `fallback`. `TITLE_IS_ID` names the sensitive title field that
 * the builder left out, so `cardTitle` gives its `idName`. With no sensitive field, `id` is no title field.
 */
export function cardTitleField(named: unknown, fields: readonly FieldSpec[], fallback: () => FieldSpec | undefined): FieldSpec | null {
  const own = typeof named === "string" ? fields.find((f) => f.key === named) : undefined;
  const kept = !own && named === TITLE_IS_ID ? fields.find(isSensitive) : undefined;
  if (kept) return { key: TITLE_IS_ID, type: "text", sensitivity: kept.sensitivity, record: kept.record };
  return own ?? fallback() ?? null;
}

/**
 * Door rows as `dataGrid` data, for a Table with `data.fields`. A column is
 * a field. Its header is the label, its kind comes from the type, and its
 * cell is the words of the value under the key.
 *
 * SHARE-2c-2. The column of a sensitive title shows its value to a member who may read it, as the link of the row: it is
 * the value in its own column. Without a value the cell reads `idName`, so the member can still open the record.
 * `nameEmpty` false (a sheet) keeps an empty cell empty. Each question, toast and label uses `rowSubject`, never this cell.
 */
export function fieldGrid(
  fields: readonly FieldSpec[],
  rows: readonly Record<string, unknown>[],
  names?: RelationNames,
  nameEmpty = true,
): { columns: string[]; kinds: string[]; rows: { id?: unknown; cells: string[]; muted?: number[] }[] } {
  const title = titleFieldOf(fields);
  return {
    columns: fields.map(labelOf),
    kinds: fields.map((f) => cellKindFor(f.type)),
    rows: rows
      .filter((r) => r && typeof r === "object")
      .map((r) => {
        // A withheld value draws as a muted word, never as a chip.
        const muted = fields.flatMap((f, i) => (isWithheld(f, r[f.key]) ? [i] : []));
        return {
          ...(r.id !== undefined ? { id: r.id } : {}),
          cells: fields.map((f, i) => {
            const words = displayValue(f, r[f.key], names);
            const unnamed = f === title && r.id !== undefined && (muted.includes(i) || (isSensitive(f) && nameEmpty && !words.trim()));
            return unnamed ? idName(f, r.id) : words;
          }),
          ...(muted.length > 0 ? { muted } : {}),
        };
      }),
  };
}

/** The node that draws a Table: the `dataGrid` template on the D1 bind path. */
export function tableBlock(
  fields: readonly FieldSpec[],
  source: { action: string; args?: Record<string, unknown> },
  title?: string,
  /**
   * `editable` turns on the inline edit of a cell (STU-D2b). `computed` names
   * the fields that a formula or a roll-up fills, and these never edit.
   * `rowActions` draws a button on each row (STU task 4849). `rowAction.ts` gives only the ones
   * that the member may run. `bulk` draws a checkbox on each row and the bulk bar (STU-LY-2b),
   * and `bulkAction.ts` gives only the actions that the member may run.
   */
  opts?: { editable?: boolean; computed?: readonly string[]; openBase?: string; rowActions?: readonly RowAction[]; bulk?: readonly BulkAction[]; bulkScope?: string },
): { type: "template"; props: Record<string, unknown> } {
  return {
    type: "template",
    props: {
      name: "dataGrid",
      source,
      data: {
        title, fields, filterable: true,
        // The record link of a row (STU-AF5): the grid appends the id of the record.
        ...(opts?.openBase ? { openBase: opts.openBase } : {}),
        ...(opts?.editable ? { editable: true, computed: [...(opts.computed ?? [])] } : {}),
        ...(opts?.rowActions?.length ? { rowActions: opts.rowActions.map((a) => ({ ...a, args: { ...a.args }, fixed: { ...a.fixed }, ...(a.subject ? { subject: { ...a.subject } } : {}) })) } : {}),
        ...(opts?.bulk?.length ? { bulk: opts.bulk.map((a) => ({ ...a })), ...(opts.bulkScope ? { bulkScope: opts.bulkScope } : {}) } : {}),
      },
    },
  };
}

// --- the Form ----------------------------------------------------------------

/** The types that a `many` field takes as one value for each line. */
const LINE_TYPES: ReadonlySet<FieldType> = new Set([
  "text", "longText", "number", "date", "datetime", "select", "person", "relation",
  "file", "url", "email", "phone",
]);

/** A `many` money or geo field has no control in this slice. */
export const manyUnsupported = (f: FieldSpec): boolean => f.many === true && !LINE_TYPES.has(f.type);

export const isLines = (f: FieldSpec): boolean => f.many === true && LINE_TYPES.has(f.type);

export function emptyDraft(f: FieldSpec): Draft {
  if (isLines(f)) return "";
  switch (f.type) {
    case "checkbox": return false;
    case "multiSelect": return [];
    case "money": return { amount: "", currency: "INR" };
    case "geo": return { lat: "", lng: "" };
    case "quantity": return { value: "", unit: f.units?.[0] ?? "" };
    default: return "";
  }
}

function scalarDraft(f: FieldSpec, v: unknown): string {
  if (v === null || v === undefined) return "";
  if (f.type === "datetime" && typeof v === "string") {
    const d = new Date(v);
    return Number.isNaN(d.getTime())
      ? v
      : `${d.getFullYear()}-${pad(d.getMonth() + 1)}-${pad(d.getDate())}T${pad(d.getHours())}:${pad(d.getMinutes())}`;
  }
  if (f.type === "relation" || f.type === "file") return isObject(v) && typeof v.id === "string" ? v.id : "";
  if (f.type === "duration" && typeof v === "number") return formatDuration(v);
  if (f.type === "percent" && typeof v === "number") return formatPercent(v);
  if (f.type === "coded") return isObject(v) && typeof v.code === "string" ? v.code : "";
  return String(v);
}

/** The draft of a stored value, for an edit form. */
export function valueToDraft(f: FieldSpec, v: unknown): Draft {
  if (v === null || v === undefined || isWithheld(f, v)) return emptyDraft(f);
  if (isLines(f)) return Array.isArray(v) ? v.map((x) => scalarDraft(f, x)).join("\n") : "";
  switch (f.type) {
    case "checkbox": return v === true;
    case "multiSelect": return Array.isArray(v) ? v.map(String) : [];
    case "money": {
      if (!isObject(v) || typeof v.minor !== "number" || typeof v.currency !== "string") return emptyDraft(f);
      const d = minorDigits(v.currency);
      return { amount: (v.minor / 10 ** d).toFixed(d), currency: v.currency };
    }
    case "geo":
      return isObject(v) ? { lat: String(v.lat ?? ""), lng: String(v.lng ?? "") } : emptyDraft(f);
    case "quantity":
      return isObject(v) ? { value: String(v.value ?? ""), unit: String(v.unit ?? "") } : emptyDraft(f);
    default:
      return scalarDraft(f, v);
  }
}

const NUMBER_TEXT = /^[+-]?(?:\d+\.?\d*|\.\d+)$/;

/** A number from text. Text that is no number stays text, so the check refuses it. */
const toNumber = (s: string): number | string => {
  const t = s.trim();
  return NUMBER_TEXT.test(t) ? Number(t) : t;
};

function scalarValue(f: FieldSpec, s: string): unknown {
  switch (f.type) {
    case "number":
      return s.trim() === "" ? undefined : toNumber(s);
    case "datetime": {
      if (s.trim() === "") return undefined;
      const d = new Date(s);
      return Number.isNaN(d.getTime()) ? s : d.toISOString();
    }
    case "relation":
    case "file":
      return s.trim() === "" ? undefined : { id: s.trim() };
    case "person":
    case "email":
    case "url":
    case "phone":
    case "date":
    case "select":
      return s.trim() === "" ? undefined : s.trim();
    default:
      return s === "" ? undefined : s;
  }
}

/** The value that a draft stands for, or `undefined` when the control is blank. */
export function draftToValue(f: FieldSpec, d: Draft): unknown {
  if (isLines(f)) {
    const lines = String(d).split("\n").map((l) => l.trim()).filter(Boolean);
    return lines.length === 0 ? undefined : lines.map((l) => scalarValue(f, l));
  }
  switch (f.type) {
    case "checkbox":
      return d === true;
    case "multiSelect":
      return Array.isArray(d) && d.length > 0 ? d : undefined;
    case "money": {
      const p = isObject(d) ? (d as Record<string, string>) : {};
      const amount = (p.amount ?? "").trim();
      if (amount === "") return undefined;
      const currency = (p.currency ?? "").trim().toUpperCase();
      const n = toNumber(amount);
      const minor = typeof n === "number" ? n * 10 ** minorDigits(currency || "INR") : NaN;
      // An amount with more digits than the currency has is no whole minor unit.
      return { minor: Math.abs(minor - Math.round(minor)) < 1e-6 ? Math.round(minor) : NaN, currency };
    }
    case "geo": {
      const p = isObject(d) ? (d as Record<string, string>) : {};
      const lat = (p.lat ?? "").trim();
      const lng = (p.lng ?? "").trim();
      return lat === "" && lng === "" ? undefined : { lat: toNumber(lat), lng: toNumber(lng) };
    }
    case "quantity": {
      const p = isObject(d) ? (d as Record<string, string>) : {};
      const value = (p.value ?? "").trim();
      return value === "" ? undefined : { value, unit: p.unit ?? "" };
    }
    case "rating":
      return typeof d === "string" && d.trim() !== "" ? toNumber(d) : undefined;
    case "duration":
      return typeof d === "string" && d.trim() !== "" ? parseDuration(d) : undefined;
    case "percent":
      return typeof d === "string" && d.trim() !== "" ? parsePercent(d) : undefined;
    case "barcode":
      return typeof d === "string" && d.trim() !== "" ? d.trim() : undefined;
    case "autonumber":
      return undefined; // the store fills it: no form sends it
    case "coded":
      // The form holds the code only. The system is the one of the field.
      return typeof d === "string" && d.trim() !== "" ? { system: f.system, code: d.trim() } : undefined;
    default:
      return typeof d === "string" ? scalarValue(f, d) : undefined;
  }
}

/** One stored value checked as a link target: only an http or https address links. */
export function safeHref(v: unknown): string | null {
  const r = checkValue({ key: "u", type: "url" }, v);
  return r.ok && typeof r.value === "string" ? r.value : null;
}
