/**
 * A mock door for a custom screen, outside Metorite (`ai_studio.md` §6.5).
 *
 * The outside kit ships a copy of this file as `mock/door.ts`
 * (`scripts/build-studio-kit.mjs`). A coding agent uses it for a local preview and for the
 * unit tests of a screen. It answers from sample rows in memory. It sends no network call,
 * and it holds no token. On Metorite the real door answers, as the viewer.
 *
 *     import samples from "../samples/visit.json";
 *     import { installMockDoor } from "../mock/door";
 *     installMockDoor({ visit: samples });   // window.cc.door now answers from the rows
 *
 * The read grammar is the grammar of the real door: `object:<name>.list` and
 * `object:<name>.get` with `{id}`. Each other read gives no rows. A write has the args of the
 * real door, as the sample door of the Studio preview (`sampleRows.ts` `makeDraftDoor`) takes them:
 *
 *     run("object:visit.create", { data: { title: "New" } })
 *     run("object:visit.update", { id: "v1", data: { status: "Closed" } })   // a null clears a field
 *     run("object:visit.delete", { id: "v1" })
 *
 * A write changes the rows in memory only. The mock checks no field type, and the real door does.
 *
 * `installMockDoor` also puts the reads of the screen SDK on `window.cc`, from the same rows:
 *
 *     await cc.me()                                     // the sample viewer, or `opts.viewer`
 *     await cc.data("visit").list({ limit: 10 })        // {rows, total, atLeast, next}
 *     await cc.data("visit").get("v1")                  // one row, or null
 *     await cc.records.deals.list()                     // {result: {rows}, truncated}, from `opts.records`
 *
 * The mock applies no `where` and no `order`. The real door does, as the viewer.
 *
 * It also puts the writes of the screen SDK on `cc.data(object)` (STU-CF-R3 A2), on the same rows:
 *
 *     await cc.data("visit").create({ title: "New" })            // {ok, id, direct: true}
 *     await cc.data("visit").update("v1", { status: "Closed" })   // a null clears a field
 *     await cc.data("visit").remove("v1")
 *     await cc.data("visit").batch([{ op: "update", id: "v1", values: { status: "Closed" } }])
 *
 * The mock has no click and no card, so each write runs at once. A batch holds at most 50 writes,
 * all or none, as on Metorite. A refused write rejects with `code`, `reason` and, in a batch, the
 * `index` of the write, and no row changes. Each op has the shape of the real bridge: no `id` on a
 * create, no `values` on a remove, and no other key.
 *
 * Give `installMockDoor` the `manifest` option, and the mock also refuses as Metorite does:
 *   - a write verb that the app does not declare as a plain action (`{"uses": "object:<o>.<verb>"}`
 *     with no `set`), with the sentence of the real door;
 *   - a value for a lines field (C13), because a direct write takes no lines. Save a record with
 *     lines through `cc.door.run`, which opens the card.
 * With no manifest, the mock does not know the actions and the fields, so it runs each write.
 * A declared action with `set: null` is plain, as on Metorite. A lines field with an empty list makes no
 * line, so the mock drops the key and writes the rest, as the door does.
 *
 * It also puts the core writes of the screen SDK on `cc.records` (STU-CF-R3 B2), on the rows of
 * `opts.records`:
 *
 *     await cc.records.deals.update("d1", { next_step: "Call" })   // {ok, id, record}
 *     await cc.records.tasks.create({ project_id: "p1", title: "Ring" })
 *
 * `deals`, `companies`, `contacts` and `tasks` have `update`, and `tasks` has `create`. On Metorite each
 * one runs only in a click of the viewer, and the door refuses it with no click. The mock has no click,
 * so it runs at once. Each write takes only the fields of `MOCK_CORE_FIELDS`, as on Metorite, and a
 * value of null changes nothing. With a manifest, each write needs a declared action, such as
 * `{"uses": "core:crm.deals.update"}`.
 *
 * It also puts `cc.ai.complete` of the screen SDK on `window.cc` (STU-CF-R3 C). The mock calls no
 * model and sends no network call. It answers a fixed sample text that names the prompt:
 *
 *     await cc.ai.complete({ prompt: "Sum up the visits", data: rows })   // {text, usage}
 *
 * It refuses as Metorite does: a request that names `model` or `tier`, and a request of the wrong
 * shape. On Metorite a call runs only in a click of the viewer. The mock has no click, so it runs at
 * once. Give `installMockDoor` the option `ai: "credits"`, `ai: "budget"`, `ai: "busy"` or
 * `ai: "refused"`, and each call rejects with the sentence of an org with no credits, of a viewer at
 * the monthly cap, of a viewer with another call in flight, or of a call that the AI refused.
 *
 * It also puts `cc.files.upload` of the screen SDK on `window.cc` (STU-CF-R3 D). The mock keeps the
 * meta of each file (`mockFilesOf`) and never the bytes, and it sets the file field of the record to
 * `{id}`, so the next read shows it:
 *
 *     await cc.files.upload("visit", "v1", "photo", file)   // {ok, file: {id, name, mime, size_bytes}}
 *
 * It refuses as Metorite does: a file over 10,000,000 bytes, an empty file, a bad name, and a file
 * whose first bytes are not a PDF, a PNG or a JPEG, whatever its name says. With a manifest, the app
 * must declare a plain `object:<o>.update`, and the field must be one `file` field. On Metorite a call
 * runs only in a click of the viewer. The mock has no click, so it runs at once.
 *
 * A write takes the shape of a bare row too, as the real door does (`writeBody.ts` beside it, STU-CF-R3).
 * This file imports only `./writeBody`, which the kit ships beside it.
 * Fence: `mockDoor.test.ts` beside it.
 */

import { writeBody } from "./writeBody";

export type MockRow = Record<string, unknown>;

/** What a screen reads: a named action and its arguments. */
export interface MockSource {
  action: string;
  args?: Record<string, unknown>;
}

/** What a write returns. */
export interface MockResult {
  ok: boolean;
  message?: string;
  data?: unknown;
}

/** The `door` of `window.cc`, on sample rows. */
export interface MockDoor {
  read(source: MockSource): Promise<MockRow[]>;
  run(action: string, args?: Record<string, unknown>): Promise<MockResult>;
}

const VERB = /^object:([a-z][a-z0-9_]{0,47})\.([a-z]+)$/;

/** The words of a kept write and of a refusal: the words of the sample door of the Studio preview. */
export const MOCK_KEPT = "Kept in this preview only. Nothing is saved.";
export const MOCK_REFUSAL = "This is a sample. Nothing is saved.";
const GONE = "That record is gone.";

const isPlain = (v: unknown): v is MockRow => !!v && typeof v === "object" && !Array.isArray(v);

/** A copy of a row, so a screen that changes a row it read changes no sample. */
const copy = (row: MockRow): MockRow => JSON.parse(JSON.stringify(row)) as MockRow;

type MockStores = Map<string, { rows: MockRow[]; next: number }>;

/** The rows of each door, for the writes of the screen SDK. */
const STORES = new WeakMap<MockDoor, MockStores>();

/** The most writes of one batch, as `MAX_WRITES_PER_BATCH` of the real door. */
export const MOCK_BATCH_MAX = 50;
/** The refusal of a batch of more than {@link MOCK_BATCH_MAX} writes. Nothing is written. */
export const MOCK_BATCH_REASON = "A batch holds at most 50 writes, so split it into batches of 50 or fewer.";
/** The refusal of an undeclared write: `NOT_DECLARED_SENTENCE` of the real door. */
export const MOCK_NOT_DECLARED =
  "This app does not declare that action yet, so it cannot run here. Ask Mira to add the action to the app.";
/** The refusal of a lines field in a direct write: `NO_LINES_TEXT` of `screen_writes.py`. */
export const MOCK_NO_LINES =
  "A direct screen write takes no lines. Save a record with lines through cc.door.run(<action>, ...), which opens the card.";

/** The parts of a manifest that the mock writes read: the plain write actions and the lines fields. */
export interface MockManifest {
  objects?: readonly { name: string; fields?: readonly { key: string; lines?: unknown; type?: string; many?: unknown }[] }[];
  actions?: readonly { id: string; uses?: string; set?: unknown }[];
}

/** The refusal of a write of a batch of the wrong shape. */
export const MOCK_BATCH_OP_REASON = "Each write of a batch is {op: \"create\", values}, {op: \"update\", id, values} or {op: \"remove\", id}.";

/** A refusal, as the real bridge rejects it: `code`, `reason` and the `index` of the write of a batch. */
function refused(reason: string, index?: number): Error {
  const err = new Error(reason) as Error & { code: string; reason: string; index?: number };
  err.code = "door_refused";
  err.reason = reason;
  if (typeof index === "number") err.index = index;
  return err;
}

/**
 * One write on *stores*: `create`, `update` or `delete` of *object*. It answers the id of the record,
 * or throws the sentence of the refusal. A patch joins the stored record, and a null clears a field.
 */
function applyWrite(stores: MockStores, object: string, verb: string, id: unknown, data: unknown): string {
  const store = stores.get(object);
  if (!store || !["create", "update", "delete"].includes(verb)) throw new Error(MOCK_REFUSAL);
  if (verb === "delete") {
    const at = store.rows.findIndex((r) => r.id === id);
    if (at < 0) throw new Error(GONE);
    store.rows.splice(at, 1);
    return String(id);
  }
  const at = verb === "update" ? store.rows.findIndex((r) => r.id === id) : -1;
  if (verb === "update" && at < 0) throw new Error(GONE);
  if (!isPlain(data)) throw new Error("The write has no data.");
  let value: MockRow = copy(data);
  if (at >= 0) {
    const { id: _id, ...rest } = store.rows[at];
    void _id;
    value = { ...rest, ...value };
  }
  for (const k of Object.keys(value)) if (value[k] === null || k === "id") delete value[k];
  if (at >= 0) {
    store.rows[at] = { id: store.rows[at].id, ...value };
    return String(store.rows[at].id);
  }
  const made = `s${store.next++}`;
  store.rows.push({ id: made, ...value });
  return made;
}

/** A door over `{object name: rows}`. Each door keeps its own copy of the rows. */
export function createMockDoor(samples: Record<string, readonly MockRow[]>): MockDoor {
  const stores: MockStores = new Map();
  for (const [name, rows] of Object.entries(samples)) stores.set(name, { rows: rows.map(copy), next: rows.length + 1 });
  const door: MockDoor = {
    async read(source: MockSource): Promise<MockRow[]> {
      const m = VERB.exec(String(source?.action ?? ""));
      const rows = m ? stores.get(m[1])?.rows ?? [] : [];
      if (m?.[2] === "list") return rows.map(copy);
      if (m?.[2] === "get") return rows.filter((r) => r.id === source.args?.id).map(copy);
      return [];
    },
    async run(action: string, given?: Record<string, unknown>): Promise<MockResult> {
      const m = VERB.exec(String(action));
      const args = writeBody(String(action), given);
      if (!m) return { ok: false, message: MOCK_REFUSAL };
      try {
        applyWrite(stores, m[1], m[2], args?.id, args?.data);
      } catch (err) {
        return { ok: false, message: (err as Error).message };
      }
      return { ok: true, message: MOCK_KEPT };
    },
  };
  STORES.set(door, stores);
  return door;
}

const isPlainObject = (v: unknown): v is Record<string, unknown> =>
  typeof v === "object" && v !== null && !Array.isArray(v);
const isId = (v: unknown): v is string => typeof v === "string" && v.length > 0 && v.length <= 64;

/** One op of a batch as the real bridge checks it (`batchOp` of `ccBridge.ts`), or null. */
function shapeOf(raw: unknown): { verb: string; id?: string; values?: Record<string, unknown> } | null {
  if (!isPlainObject(raw)) return null;
  if (Object.keys(raw).some((k) => k !== "op" && k !== "id" && k !== "values")) return null;
  const { op, id, values } = raw;
  if (op === "create" && id === undefined && isPlainObject(values)) return { verb: "create", values };
  if (op === "update" && isId(id) && isPlainObject(values)) return { verb: "update", id, values };
  if (op === "remove" && isId(id) && values === undefined) return { verb: "delete", id };
  return null;
}

/** The most lines of one save: `MAX_LINES_PER_SAVE` of `studio_rules.py`, one less than a batch. */
export const MOCK_MAX_LINES = MOCK_BATCH_MAX - 1;
/** The refusal of a lines value of the wrong shape: `BAD_LINES_INPUT` of `invoke.py`. */
export const mockBadLines = (key: string): string =>
  `Send the lines of \`${key}\` as a list. A new line is {"data": {...}}, and a changed line is {"id": "<line id>", "data": {...}}.`;
/** The refusal of a line with an id in a create: `NEW_RECORD_LINES` of `invoke.py`. */
export const mockNewRecordLines = (key: string): string =>
  `A new record has no lines yet, so each line of \`${key}\` takes data only, and no id.`;
/** The refusal of a save past {@link MOCK_MAX_LINES} lines: `LINES_OVER_CAP` of `invoke.py`. */
export const mockLinesOverCap = (n: number): string =>
  `A save holds at most ${MOCK_MAX_LINES} lines, and this save holds ${n}. Save at most ${MOCK_MAX_LINES} lines now, and add the rest in a second save.`;

/** True for a declared action that has no `set`. A `set` of null is plain too, as `verbMap` reads it. */
const isPlainAction = (a: { set?: unknown }): boolean => a.set === undefined || a.set === null;

/**
 * The check of a write against the manifest, as the real door runs it: the refusal, or the values that
 * the door writes. With no manifest, the values go on as they are.
 *
 * The lines follow `_split_lines` of `invoke.py`, then the screen route. The door takes each lines field
 * out of the values. A value that is not a list, a save of more than {@link MOCK_MAX_LINES} lines, a line
 * of the wrong shape and a line with an id in a create are each refused. A list with no line makes no
 * line, so the door drops the key and writes the rest. Any line at all is refused: a direct write takes
 * no lines.
 */
function manifestCheck(manifest: MockManifest | undefined, object: string, verb: string,
                       values: Record<string, unknown> | undefined): { refusal: string } | { values: Record<string, unknown> | undefined } {
  if (!manifest) return { values };
  const plain = (manifest.actions ?? []).some((a) => a.uses === `object:${object}.${verb}` && isPlainAction(a));
  if (!plain) return { refusal: MOCK_NOT_DECLARED };
  if (verb === "delete" || !values) return { values };
  const obj = (manifest.objects ?? []).find((o) => o.name === object);
  const kept: Record<string, unknown> = { ...values };
  const lists: [string, unknown[]][] = [];
  for (const f of obj?.fields ?? []) {
    if (f.lines === undefined || f.lines === null || !(f.key in kept)) continue;
    const items = kept[f.key];
    delete kept[f.key];
    if (!Array.isArray(items)) return { refusal: mockBadLines(f.key) };
    lists.push([f.key, items]);
  }
  const total = lists.reduce((n, [, items]) => n + items.length, 0);
  if (total > MOCK_MAX_LINES) return { refusal: mockLinesOverCap(total) };
  for (const [key, items] of lists) {
    for (const item of items) {
      const keys = isPlain(item) ? Object.keys(item).sort().join(",") : "";
      const ok = (keys === "data" || keys === "data,id") && isPlain((item as MockRow).data)
        && (!("id" in (item as MockRow)) || typeof (item as MockRow).id === "string");
      if (!ok) return { refusal: mockBadLines(key) };
      if (verb === "create" && "id" in (item as MockRow)) return { refusal: mockNewRecordLines(key) };
    }
  }
  if (total > 0) return { refusal: MOCK_NO_LINES };
  return { values: kept };
}

/** The writes of `cc.data(object)` on the rows of *door*. A batch is all or none. */
function mockWrites(door: MockDoor, object: string, manifest?: MockManifest) {
  const stores = (): MockStores => {
    const found = STORES.get(door);
    if (!found) throw refused(MOCK_REFUSAL);
    return found;
  };
  const one = (verb: string, id: unknown, data: unknown) => {
    const op = verb === "delete" ? { op: "remove", id } : verb === "create" ? { op: "create", values: data } : { op: "update", id, values: data };
    const shape = shapeOf(op);
    if (!shape) throw refused(MOCK_BATCH_OP_REASON);
    const checked = manifestCheck(manifest, object, shape.verb, shape.values);
    if ("refusal" in checked) throw refused(checked.refusal);
    try {
      return { ok: true, id: applyWrite(stores(), object, verb, id, checked.values), direct: true };
    } catch (err) {
      throw refused((err as Error).message);
    }
  };
  return {
    create: async (values: Record<string, unknown>) => one("create", undefined, values),
    update: async (id: string, values: Record<string, unknown>) => one("update", id, values),
    remove: async (id: string) => one("delete", id, undefined),
    batch: async (ops: readonly Record<string, unknown>[]) => {
      if (!Array.isArray(ops) || ops.length === 0) throw refused(MOCK_BATCH_OP_REASON);
      if (ops.length > MOCK_BATCH_MAX) throw refused(MOCK_BATCH_REASON);
      const all = stores();
      // All or none: the batch runs on a copy, and the copy replaces the rows only at the end.
      const draft: MockStores = new Map();
      for (const [name, s] of all) draft.set(name, { rows: s.rows.map(copy), next: s.next });
      const shapes = ops.map((op, i) => {
        const shape = shapeOf(op);
        if (!shape) throw refused(MOCK_BATCH_OP_REASON, i);
        const checked = manifestCheck(manifest, object, shape.verb, shape.values);
        if ("refusal" in checked) throw refused(checked.refusal, i);
        return { ...shape, values: checked.values };
      });
      const writes = shapes.map(({ verb, id, values }, i) => {
        try {
          return { object, op: verb, id: applyWrite(draft, object, verb, id, values) };
        } catch (err) {
          throw refused((err as Error).message, i);
        }
      });
      for (const [name, s] of draft) all.set(name, s);
      return { ok: true, writes };
    },
  };
}

/** The viewer of the mock: the answer of `cc.me()`. */
export interface MockViewer {
  name: string;
  email: string;
  role: string | null;
  org_name: string | null;
}

/** The sample viewer of `cc.me()`. */
export const MOCK_VIEWER: MockViewer = { name: "Sample viewer", email: "viewer@example.com", role: "employee", org_name: "Sample company" };

/** The kinds of `cc.records`, and whether each one has a `get`. */
const RECORD_KINDS: Record<string, boolean> = { deals: true, companies: true, contacts: true, tasks: true, calendar: false };

/**
 * The writes of each kind of `cc.records` (STU-CF-R3 B2), and its app: `RECORD_WRITES` of the bridge.
 * The calendar has none, and no kind has a delete.
 */
const RECORD_WRITES: Record<string, { app: string; verbs: readonly string[] }> = {
  deals: { app: "crm", verbs: ["update"] },
  companies: { app: "crm", verbs: ["update"] },
  contacts: { app: "crm", verbs: ["update"] },
  tasks: { app: "projects", verbs: ["create", "update"] },
};

const TASK_FIELDS = ["title", "description", "importance", "leveraged", "estimate_mins", "start_date", "due_at", "tags", "status_id"];
/**
 * The ONLY keys of the values of each core write: `SCREEN_WRITE_FIELDS` of `app_manifests`, by
 * `<kind>.<verb>`. The door refuses each other key. `tasks.create` needs `project_id`.
 * Fence: `test_studio_screen_core_writes.py` reads this list and compares it with the gateway.
 */
export const MOCK_CORE_FIELDS: Readonly<Record<string, readonly string[]>> = {
  "deals.update": ["name", "amount", "currency", "probability", "expected_close_date", "next_step", "description"],
  "companies.update": ["name", "website", "industry", "no_of_employees", "annual_revenue", "phone", "email", "address", "description", "linkedin_url"],
  "contacts.update": ["first_name", "last_name", "email", "phone", "mobile", "title", "description", "linkedin_url"],
  "tasks.create": ["project_id", ...TASK_FIELDS],
  "tasks.update": ["expected_version", ...TASK_FIELDS],
};
/** The refusal of a core write that names a key off {@link MOCK_CORE_FIELDS}: `CORE_ARGS_SENTENCE` of the real door. */
export const MOCK_CORE_ARGS =
  "A change sends only the fields that a screen may set on this record. It never names an org, a person or an agent.";

export interface MockSdkOptions {
  /** The answer of `cc.me()`. Default: {@link MOCK_VIEWER}. */
  viewer?: MockViewer;
  /** The rows of `cc.records`, by kind, such as `{deals: [...]}`. */
  records?: Record<string, readonly MockRow[]>;
  /** The manifest of the app. With it, the writes refuse an undeclared verb and a lines field. */
  manifest?: MockManifest;
  /** STU-CF-R3 C. `"credits"`, `"budget"`, `"busy"` or `"refused"` makes each `cc.ai.complete` reject with that refusal. */
  ai?: "credits" | "budget" | "busy" | "refused";
}

/** STU-CF-R3 C. The most characters of a prompt, as on Metorite. */
export const MOCK_AI_PROMPT_MAX = 4000;
/** STU-CF-R3 C. The refusal of a request that names a model or a tier: `AI_MODEL_REASON` of the bridge. */
export const MOCK_AI_MODEL = "A screen cannot choose the model. The app picks it.";
/** STU-CF-R3 C. The refusal of a request of the wrong shape: `AI_ARGS_REASON` of the bridge. */
export const MOCK_AI_ARGS =
  "cc.ai.complete takes one object: prompt, a text of 1 to 4000 characters, and data and max_tokens if you need them.";
/** STU-CF-R3 C. The refusal of an org with no AI credits: `AI_CREDITS_SENTENCE` of the real door. */
export const MOCK_AI_CREDITS =
  "Your organization is out of AI credits. An admin can add credits in Settings, Billing.";
/** STU-CF-R3 C. The refusal of a viewer at the monthly cap: `AI_BUDGET_SENTENCE` of the real door. */
export const MOCK_AI_BUDGET = "This app used all of your AI for this month. It opens again next month.";
/** STU-CF-R3 C. The refusal while another AI call of the viewer runs: `AI_BUSY_SENTENCE` of the real door. */
export const MOCK_AI_BUSY = "Another AI request of yours is still running. Try again in a minute.";
/** STU-CF-R3 C. The refusal of the AI itself, such as the breaker: `AI_REFUSED_SENTENCE` of the real door. */
export const MOCK_AI_REFUSED = "The AI refused this request. Do not send it again. Tell an admin of your company.";
/** STU-CF-R3 C. The start of each sample answer. */
export const MOCK_AI_PREFIX = "Sample answer. In the live app the AI writes this text for: ";

/**
 * STU-CF-R3 C. `cc.ai.complete` of the mock: a fixed sample text, with no model and no network. The
 * same prompt always gives the same text. The tokens are the characters divided by 4, rounded up.
 */
function mockAi(mode: MockSdkOptions["ai"]) {
  return {
    complete: async (...args: unknown[]) => {
      const raw = args[0];
      if (args.length !== 1 || !isPlainObject(raw)) throw refused(MOCK_AI_ARGS);
      if (Object.hasOwn(raw, "model") || Object.hasOwn(raw, "tier")) throw refused(MOCK_AI_MODEL);
      if (Object.keys(raw).some((k) => k !== "prompt" && k !== "data" && k !== "max_tokens")) throw refused(MOCK_AI_ARGS);
      const { prompt, max_tokens } = raw;
      if (typeof prompt !== "string" || !prompt.trim() || prompt.length > MOCK_AI_PROMPT_MAX) throw refused(MOCK_AI_ARGS);
      if (max_tokens !== undefined && (typeof max_tokens !== "number" || !Number.isInteger(max_tokens) || max_tokens < 1)) {
        throw refused(MOCK_AI_ARGS);
      }
      if (mode === "credits") throw refused(MOCK_AI_CREDITS);
      if (mode === "budget") throw refused(MOCK_AI_BUDGET);
      if (mode === "busy") throw refused(MOCK_AI_BUSY);
      if (mode === "refused") throw refused(MOCK_AI_REFUSED);
      const text = MOCK_AI_PREFIX + prompt.trim().slice(0, 80);
      const sent = prompt.length + (raw.data === undefined ? 0 : JSON.stringify(raw.data).length);
      return { text, usage: { tokens_in: Math.ceil(sent / 4), tokens_out: Math.ceil(text.length / 4) } };
    },
  };
}

/** STU-CF-R3 D. The most bytes of one file, as on Metorite. */
export const MOCK_FILE_MAX = 10_000_000;
/** STU-CF-R3 D. The refusal of an upload of the wrong shape: `FILE_ARGS_REASON` of the bridge. */
export const MOCK_FILE_ARGS =
  "cc.files.upload takes the object, the record id, the file field and one file: a File, a Blob or {name, bytes}.";
/** STU-CF-R3 D. The refusal of a bad name: `FILE_NAME_REASON` of the bridge. */
export const MOCK_FILE_NAME = "The name of a file holds 1 to 255 characters, with no slash and no control character.";
/** STU-CF-R3 D. The refusal of a file over {@link MOCK_FILE_MAX}: `FILE_SIZE_REASON` of the bridge. */
export const MOCK_FILE_SIZE = "A file holds at most 10,000,000 bytes, so pick a smaller file.";
/** STU-CF-R3 D. The refusal of an empty file: `FILE_EMPTY_REASON` of the bridge. */
export const MOCK_FILE_EMPTY = "The file is empty, so pick a file with content.";
/** STU-CF-R3 D. The refusal of a file of another type: `screen_files.TYPE_TEXT` of the gateway. */
export const MOCK_FILE_TYPE = "A file is a PDF, a PNG or a JPEG, and the content of this file is not one of them.";
/** STU-CF-R3 D. The refusal of a field that is not one file field: `screen_files.FIELD_TEXT`. */
export const MOCK_FILE_FIELD = "That field is not one file field of this object, so name a file field.";
/** STU-CF-R3 D. The refusal of an object with no plain update: `screen_files.NO_UPDATE_TEXT`. */
export const MOCK_FILE_NO_UPDATE = "This app declares no update of that object, so a screen cannot put a file into it.";

/** STU-CF-R3 D. The meta of one file that the mock keeps. The mock never keeps the bytes. */
export interface MockFile {
  id: string;
  name: string;
  mime: string;
  size_bytes: number;
  object: string;
  record: string;
  field: string;
}

/** STU-CF-R3 D. The files of each door. */
const FILES = new WeakMap<MockDoor, MockFile[]>();

/** STU-CF-R3 D. The meta of the files that the screen put through *door*, oldest first. */
export function mockFilesOf(door: MockDoor): MockFile[] {
  return (FILES.get(door) ?? []).map((f) => ({ ...f }));
}

const KEY = /^[a-z][a-z0-9_]{0,47}$/;
const BAD_NAME = /[/\\\p{Cc}\p{Cf}\p{Cs}\u2028\u2029]/u;
const MAGIC: readonly [readonly number[], string][] = [
  [[0x25, 0x50, 0x44, 0x46, 0x2d], "application/pdf"],
  [[0x89, 0x50, 0x4e, 0x47, 0x0d, 0x0a, 0x1a, 0x0a], "image/png"],
  [[0xff, 0xd8, 0xff], "image/jpeg"],
];

/** STU-CF-R3 D. The type of a file from its first bytes, or null, as the gateway reads it. */
export function mockSniff(bytes: Uint8Array): string | null {
  for (const [magic, mime] of MAGIC) {
    if (bytes.length >= magic.length && magic.every((b, i) => bytes[i] === b)) return mime;
  }
  return null;
}

/** STU-CF-R3 D. The name, the size and a reader of the bytes of a file argument, or null. */
function fileOf(raw: unknown): { name: string; size: number; read: () => Promise<Uint8Array> } | null {
  if (typeof Blob !== "undefined" && raw instanceof Blob) {
    const named = (raw as Blob & { name?: unknown }).name;
    return { name: typeof named === "string" && named ? named : "file", size: raw.size,
      read: async () => new Uint8Array(await raw.arrayBuffer()) };
  }
  if (isPlainObject(raw) && Object.keys(raw).every((k) => k === "name" || k === "bytes") && typeof raw.name === "string") {
    const bytes = raw.bytes;
    if (bytes instanceof ArrayBuffer) return { name: raw.name, size: bytes.byteLength, read: async () => new Uint8Array(bytes) };
    if (ArrayBuffer.isView(bytes)) {
      return { name: raw.name, size: bytes.byteLength,
        read: async () => new Uint8Array(bytes.buffer, bytes.byteOffset, bytes.byteLength) };
    }
  }
  return null;
}

/** STU-CF-R3 D. True for a name that Metorite keeps: 1 to 255 characters, not blank, no slash, no control. */
function nameOk(name: string): boolean {
  const n = [...name].length;
  return n >= 1 && n <= 255 && !!name.trim() && name !== "." && name !== ".." && !BAD_NAME.test(name);
}

/**
 * STU-CF-R3 D. `cc.files.upload` of the mock, on the rows of *door*. It keeps the meta of the file, and
 * a later file of the same field replaces it, as on Metorite.
 */
function mockFiles(door: MockDoor, manifest: MockManifest | undefined) {
  let next = 1;
  return {
    upload: async (...args: unknown[]) => {
      const [object, id, field, raw] = args;
      if (args.length !== 4 || typeof object !== "string" || !KEY.test(object) || !isId(id)
        || typeof field !== "string" || !KEY.test(field)) throw refused(MOCK_FILE_ARGS);
      const file = fileOf(raw);
      if (!file) throw refused(MOCK_FILE_ARGS);
      if (!nameOk(file.name)) throw refused(MOCK_FILE_NAME);
      if (file.size > MOCK_FILE_MAX) throw refused(MOCK_FILE_SIZE);
      if (file.size === 0) throw refused(MOCK_FILE_EMPTY);
      if (manifest) {
        const plain = (manifest.actions ?? []).some((a) => a.uses === `object:${object}.update` && isPlainAction(a));
        if (!plain) throw refused(MOCK_FILE_NO_UPDATE);
        const spec = (manifest.objects ?? []).find((o) => o.name === object)?.fields?.find((f) => f.key === field);
        if (!spec || spec.type !== "file" || spec.many === true || (spec.lines !== undefined && spec.lines !== null)) {
          throw refused(MOCK_FILE_FIELD);
        }
      }
      const mime = mockSniff(await file.read());
      if (!mime) throw refused(MOCK_FILE_TYPE);
      const stores = STORES.get(door);
      if (!stores?.get(object)?.rows.some((r) => r.id === id)) throw refused(GONE);
      const made: MockFile = { id: `f${next++}`, name: file.name, mime, size_bytes: file.size, object, record: id, field };
      applyWrite(stores, object, "update", id, { [field]: { id: made.id } });
      const kept = (FILES.get(door) ?? []).filter((f) => !(f.object === object && f.record === id && f.field === field));
      FILES.set(door, [...kept, made]);
      return { ok: true, file: { id: made.id, name: made.name, mime: made.mime, size_bytes: made.size_bytes } };
    },
  };
}

/** The refusal of a cursor that the mock did not make. */
export const MOCK_CURSOR_REASON = "That cursor belongs to another list. Start the list again with no cursor.";

/** The opaque cursor of the mock: base64url of `{o}`, where `o` is the offset of the next page. */
function mockCursor(offset: number): string {
  return btoa(JSON.stringify({ o: offset })).replace(/\+/g, "-").replace(/\//g, "_").replace(/=+$/, "");
}

/** The offset of *cursor*. A cursor that the mock did not make throws, as the real door refuses it. */
function mockOffset(cursor: unknown): number {
  if (cursor === undefined || cursor === null) return 0;
  let parsed: unknown;
  try {
    if (typeof cursor !== "string" || cursor.length > 200) throw new Error();
    parsed = JSON.parse(atob(cursor.replace(/-/g, "+").replace(/_/g, "/")));
  } catch {
    throw new Error(MOCK_CURSOR_REASON);
  }
  const o = (parsed as { o?: unknown } | null)?.o;
  if (typeof o !== "number" || !Number.isInteger(o) || o < 0) throw new Error(MOCK_CURSOR_REASON);
  return o;
}

/** A page of `cc.data(o).list`. The cursor of the mock is opaque, as the real one. */
function mockPage(rows: readonly MockRow[], query: Record<string, unknown> | undefined) {
  const limit = Math.min(typeof query?.limit === "number" && query.limit >= 1 ? Math.floor(query.limit) : 25, 100);
  const offset = mockOffset(query?.cursor);
  const page = rows.slice(offset, offset + limit).map(copy);
  const end = offset + page.length;
  return { rows: page, total: rows.length, atLeast: null, next: end < rows.length ? mockCursor(end) : null };
}

/** The most rows of one page of a `cc.records` list, as the real door gives. */
export const MOCK_RECORDS_PAGE = 50;

/** The refusal of a page size or a page that is not a whole number of 1 or more. */
export const MOCK_PAGE_REASON = "Send page and page_size as whole numbers of 1 or more.";

/** A whole number of 1 or more from *value*, as the door reads it, or *fallback* when it is absent. */
function wholeArg(value: unknown, fallback: number): number {
  if (value === undefined || value === null) return fallback;
  const n = typeof value === "number" ? value : typeof value === "string" && /^[0-9]{1,9}$/.test(value) ? Number(value) : NaN;
  if (!Number.isInteger(n) || n < 1) throw new Error(MOCK_PAGE_REASON);
  return n;
}

/**
 * One page of a `cc.records` list: `{rows, total}`, as the list of the app. The page size is at most
 * {@link MOCK_RECORDS_PAGE}, and `page` counts in that size. `truncated` is true when the mock lowered
 * the page size and the page is full. The calendar has no page: it cuts its rows to 50.
 */
function mockRecordsPage(kind: string, rows: MockRow[], args: Record<string, unknown> | undefined) {
  if (kind === "calendar") {
    const cut = rows.length > MOCK_RECORDS_PAGE;
    return { result: { rows: rows.slice(0, MOCK_RECORDS_PAGE) }, truncated: cut };
  }
  const asked = wholeArg(args?.page_size, MOCK_RECORDS_PAGE);
  const size = Math.min(asked, MOCK_RECORDS_PAGE);
  const page = wholeArg(args?.page, 1);
  const out = rows.slice((page - 1) * size, page * size);
  return { result: { rows: out, total: rows.length }, truncated: asked > size && out.length === size };
}

/**
 * The core writes of one kind of `cc.records` on *rows* (STU-CF-R3 B2). The mock has no click, so each
 * write runs at once and answers `{ok, id, record}`. A key off {@link MOCK_CORE_FIELDS} is refused.
 * With a manifest, a write needs a plain declared action `core:<app>.<kind>.<verb>`.
 */
function mockCoreWrites(kind: string, rows: MockRow[], manifest: MockManifest | undefined) {
  const spec = RECORD_WRITES[kind];
  if (!spec) return {};
  let next = rows.length + 1;
  const check = (verb: string, values: unknown) => {
    if (!isPlainObject(values)) throw refused(MOCK_BATCH_OP_REASON);
    const fields = MOCK_CORE_FIELDS[`${kind}.${verb}`] ?? [];
    if (Object.keys(values).some((k) => !fields.includes(k))) throw refused(MOCK_CORE_ARGS);
    if (verb === "create" && kind === "tasks" && (values.project_id == null || values.project_id === "")) {
      throw refused(MOCK_CORE_ARGS);
    }
    const uses = `core:${spec.app}.${kind}.${verb}`;
    if (manifest && !(manifest.actions ?? []).some((a) => a.uses === uses && isPlainAction(a))) {
      throw refused(MOCK_NOT_DECLARED);
    }
    return values;
  };
  const answer = (row: MockRow) => ({ ok: true, id: String(row.id), record: copy(row) });
  return {
    update: async (id: string, values: Record<string, unknown>) => {
      const patch = check("update", values);
      if (!isId(id)) throw refused(MOCK_BATCH_OP_REASON);
      const at = rows.findIndex((r) => r.id === id);
      if (at < 0) throw refused(GONE);
      // The door drops a value of null, so a null changes no field. `expected_version` is a header.
      const kept = Object.fromEntries(Object.entries(copy(patch)).filter(([k, v]) => v !== null && k !== "expected_version"));
      const merged: MockRow = { ...rows[at], ...kept, id: rows[at].id };
      rows[at] = merged;
      return answer(merged);
    },
    ...(spec.verbs.includes("create") ? {
      create: async (values: Record<string, unknown>) => {
        const kept = Object.fromEntries(Object.entries(copy(check("create", values))).filter(([, v]) => v !== null));
        const made: MockRow = { ...kept, id: `${kind[0]}${next++}` };
        rows.push(made);
        return answer(made);
      },
    } : {}),
  };
}

/** The reads of the screen SDK over the rows of *door* and *opts*, and the core writes of B2. */
function mockSdk(door: MockDoor, opts: MockSdkOptions) {
  const records: Record<string, unknown> = {};
  for (const [kind, withGet] of Object.entries(RECORD_KINDS)) {
    // Each install keeps its own copy, so a core write shows in the next read and changes no sample.
    const stored = (opts.records?.[kind] ?? []).map(copy);
    const rows = () => stored.map(copy);
    records[kind] = {
      list: async (args?: Record<string, unknown>) => mockRecordsPage(kind, rows(), args),
      ...(withGet ? {
        get: async (id: string) => {
          const found = rows().find((r) => r.id === id);
          if (!found) throw new Error(GONE);
          return { result: found, truncated: false };
        },
      } : {}),
      ...mockCoreWrites(kind, stored, opts.manifest),
    };
  }
  return {
    me: async (): Promise<MockViewer> => ({ ...(opts.viewer ?? MOCK_VIEWER) }),
    data: (object: string) => ({
      list: async (query?: Record<string, unknown>) =>
        mockPage(await door.read({ action: `object:${object}.list` }), query),
      get: async (id: string) => (await door.read({ action: `object:${object}.get`, args: { id } }))[0] ?? null,
      ...mockWrites(door, object, opts.manifest),
    }),
    ai: mockAi(opts.ai),
    files: mockFiles(door, opts.manifest),
    records,
  };
}

/** Put a mock door and the reads of the screen SDK on `window.cc` (or on *target*), and give the door back. */
export function installMockDoor(
  samples: Record<string, readonly MockRow[]>,
  target: { cc?: unknown } = globalThis as { cc?: unknown },
  opts: MockSdkOptions = {},
): MockDoor {
  const door = createMockDoor(samples);
  target.cc = { door, ...mockSdk(door, opts) };
  return door;
}
