/**
 * Sample rows for the Preview of a DRAFT (`ai_studio.md` §6.3, slice G3a).
 *
 * Object rows exist only after a publish, so the Studio IDE draws a draft on sample rows.
 * `sampleRowsFor` is pure and fixed: the same fields always give the same rows, so the
 * preview does not flicker at each refresh. `makeDraftDoor` reads those rows and keeps
 * each write in memory (G4b). No call reaches app data. The pattern is `sampleDoor.ts`, which holds one
 * fixed object for the block preview.
 */
import type { ActionResult, Row, StudioDataDoor } from "./dataDoor";
import type { FieldSpec } from "./fieldCheck";
import { autonumberText, validateRecord } from "./fieldCheck";

export const SAMPLE_COUNT = 5;
export const SAMPLE_LABEL = "Sample data. Changes stay in this session only.";
export const SAMPLE_REFUSAL = "This is a sample. Nothing is saved.";
export const PREVIEW_KEPT = "Kept in this preview only. Nothing is saved.";

const PEOPLE = ["asha@example.com", "ravi@example.com", "meera@example.com"];

function one(f: FieldSpec, i: number): unknown {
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

/** `count` rows for `fields`. A field of many values holds a list. Every row has an id `s1`, `s2`, and so on. */
export function sampleRowsFor(fields: readonly FieldSpec[], count: number = SAMPLE_COUNT): Row[] {
  const rows: Row[] = [];
  for (let i = 0; i < Math.max(0, count); i++) {
    const row: Row = { id: `s${i + 1}` };
    for (const f of fields) {
      const v = one(f, i);
      row[f.key] = f.many && f.type !== "multiSelect" ? [v] : v;
    }
    rows.push(row);
  }
  return rows;
}

/** The object name in `object:<name>.list`, or null. */
export function listedObject(action: string): string | null {
  const m = /^object:([^.]+)\.list$/.exec(action);
  return m ? m[1] : null;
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
 * holds a plain sample name and not a sample id.
 */
export function makeRefusingDoor(
  scope: string, objects: Readonly<Record<string, readonly FieldSpec[]>>,
): StudioDataDoor {
  const rows = new Map<string, Row[]>();
  const rowsOf = (name: string): Row[] => {
    let r = rows.get(name);
    if (!r) {
      // A file cell shows its value as text. A plain sample name reads better than a sample id.
      const files = objects[name].filter((f) => f.type === "file" && !f.many).map((f) => f.key);
      r = sampleRowsFor(objects[name]).map((row, i) => {
        const out: Row = { ...row };
        for (const k of files) out[k] = { id: `sample-${k}-${i + 1}.pdf` };
        return out;
      });
      rows.set(name, r);
    }
    return r;
  };
  return {
    scope: `sample-frame:${scope}`,
    sample: true,
    async read(source) {
      const listed = listedObject(source.action);
      if (listed && objects[listed]) return rowsOf(listed).map((r) => ({ ...r }));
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

/**
 * A door over the sample rows of each object. `read` lists. `run` creates, updates and deletes
 * in an in-memory preview store that this door instance owns (slice G4b). The store lives in the
 * closure only: no network call, no browser storage, and a reload brings the sample rows back.
 * A record passes `validateRecord` first, and a refusal gives the validator's sentence.
 */
export function makeDraftDoor(
  scope: string, objects: Readonly<Record<string, readonly FieldSpec[]>>,
): StudioDataDoor {
  const stores = new Map<string, { rows: Row[]; next: number }>();
  const storeOf = (name: string) => {
    let s = stores.get(name);
    if (!s) {
      const rows = sampleRowsFor(objects[name]);
      s = { rows, next: rows.length + 1 };
      stores.set(name, s);
    }
    return s;
  };
  return {
    scope: `sample:${scope}`,
    async read(source) {
      const name = listedObject(source.action);
      if (!name || !objects[name]) return [];
      return storeOf(name).rows.map((r) => ({ ...r }));
    },
    async run(action, args): Promise<ActionResult> {
      const w = writtenObject(action);
      const fields = w ? objects[w.name] : undefined;
      if (!w || !fields) return { ok: false, message: SAMPLE_REFUSAL };
      const store = storeOf(w.name);
      if (w.verb === "delete") {
        const at = store.rows.findIndex((r) => r.id === args?.id);
        if (at < 0) return { ok: false, message: "That record is gone." };
        store.rows.splice(at, 1);
        return { ok: true, message: PREVIEW_KEPT };
      }
      const at = w.verb === "update" ? store.rows.findIndex((r) => r.id === args?.id) : -1;
      if (w.verb === "update" && at < 0) return { ok: false, message: "That record is gone." };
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
    },
  };
}
