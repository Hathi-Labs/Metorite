/**
 * The data door of a Studio page (`ai_studio.md` §5.2, slice STU-D1).
 *
 * A generative-UI node may carry `props.source`, a read the page runs
 * through its door. A page supplies the door with `StudioDataContext` (`dataContext.tsx`). Chat
 * supplies none, so the context holds `null` there. Then `source` is
 * ignored, and the node draws from its own props as it always did.
 *
 * This file holds the seam and the pure helpers. `GenerativeUINode.tsx`
 * holds the one renderer that reads them. Fence: `dataDoor.test.ts`.
 */
import { text } from "@/lib/genUiText";
import { type RelationNames, fieldGrid, parseFields } from "./blocks";

/** One row of a source. The block reads the keys it needs. */
export type Row = Record<string, unknown>;

/**
 * What a list answer says about the records it left out. The door attaches it to the
 * rows it returns, as a hidden property, so `read` keeps its `Row[]` result and the one
 * cache. A block reads it with `moreLine`.
 */
export interface RowsMeta {
  /** The count of all matching records, when the store gives it. */
  total?: number;
  /** The store counted this far and stopped. */
  atLeast?: number;
  /** A tree read stopped at its cap. The rows are the first nodes only (D18-2b). */
  truncated?: boolean;
  /**
   * REL-R1. The title of each record that a relation cell of the answer names:
   * `{<record id>: <title or null>}`. A null means the viewer may not read the record, or
   * it is not there, and a block then shows "Restricted". A core target has no entry.
   */
  names?: RelationNames;
}
const META = Symbol.for("studio.rowsMeta");

/** Attach the paging facts of an answer to its rows. Returns the same array. */
export function withMeta(rows: Row[], meta: RowsMeta): Row[] {
  if (meta.total === undefined && meta.atLeast === undefined && meta.names === undefined && meta.truncated !== true) return rows;
  Object.defineProperty(rows, META, { value: meta, enumerable: false, configurable: true });
  return rows;
}

/** The paging facts of an answer, or null when it has none. The count of the rail reads them. */
export function rowsMeta(rows: readonly unknown[] | null | undefined): RowsMeta | null {
  return (rows as unknown as Record<symbol, RowsMeta | undefined> | null | undefined)?.[META] ?? null;
}

/**
 * STU-D14b-1. Who changed a record last, and when. The store stamps both from the session (R5).
 * A null means the answer did not carry the value.
 */
export interface RecordMeta {
  updated_by: string | null;
  updated_at: string | null;
}
const RECORD_META = Symbol.for("studio.recordMeta");

/**
 * Attach the record meta to ONE row, as a hidden property. Returns the same row.
 *
 * ⚠️ IDENTITY. The meta is not a data key. A data key `updated_by` of the record cannot spoof it,
 * because a reader takes the meta from this accessor only. The property is a symbol and it is not
 * enumerable, so `Object.keys`, `JSON.stringify` and a spread `{...row}` never hold it. So a form
 * that posts a copy of a row never posts an identity key. A copy that must keep the meta calls
 * this again. Fence: `dataDoor.test.ts`, `realDoor.test.ts`.
 */
export function withRecordMeta<R extends Row>(row: R, meta: RecordMeta): R {
  const value: RecordMeta = {
    updated_by: typeof meta.updated_by === "string" ? meta.updated_by : null,
    updated_at: typeof meta.updated_at === "string" ? meta.updated_at : null,
  };
  Object.defineProperty(row, RECORD_META, { value: Object.freeze(value), enumerable: false, configurable: true });
  return row;
}

/** The record meta of a row, or null when the door attached none (a sample door, an aggregate row). */
export function recordMeta(row: unknown): RecordMeta | null {
  if (!row || typeof row !== "object") return null;
  return (row as Record<symbol, RecordMeta | undefined>)[RECORD_META] ?? null;
}

/**
 * REL-R2. The names of several answers as one map, or undefined when no answer has one. A
 * title of a later answer wins. A null never replaces a title, because a page names at most
 * 200 ids and answers null for the rest.
 */
export function mergeNames(...all: (RelationNames | undefined)[]): RelationNames | undefined {
  let out: Record<string, string | null> | undefined;
  for (const names of all) {
    if (!names) continue;
    out ??= {};
    for (const [id, title] of Object.entries(names)) {
      if (title !== null || !Object.hasOwn(out, id)) out[id] = title;
    }
  }
  return out;
}

/**
 * REL-R2. The rows of the loaded pages and of the next page, as one list. The paging facts are
 * those of the next page. The names are those of every page.
 */
export function joinPages(loaded: readonly Row[], page: readonly Row[]): Row[] {
  const names = mergeNames(rowsMeta(loaded)?.names, rowsMeta(page)?.names);
  return withMeta([...loaded, ...page], { ...rowsMeta(page), ...(names ? { names } : {}) });
}

/** The one line that says some records are not loaded, or null when the rows are all of them. */
export function moreLine(rows: readonly unknown[] | null | undefined): string | null {
  const meta = (rows as unknown as Record<symbol, RowsMeta | undefined> | null | undefined)?.[META];
  if (!rows || !meta) return null;
  const shown = rows.length;
  if (typeof meta.total === "number" && meta.total > shown) {
    return `Showing the first ${shown} of ${meta.total} records.`;
  }
  if (typeof meta.atLeast === "number" && meta.atLeast > shown) {
    return `Showing the first ${shown} of at least ${meta.atLeast} records.`;
  }
  return null;
}

/** What a page reads: a named action and its arguments. */
export interface StudioSource {
  action: string;
  args?: Record<string, unknown>;
}

/** What a typed action returns. */
export interface ActionResult {
  ok: boolean;
  message?: string;
  data?: unknown;
}

/**
 * The address of the image of one stored file, or null (STU-D19a). The Gallery reads it.
 * ⚠️ Only the sample door (`sampleDoor.ts`) has one, and it gives images that ship in this
 * repo. No Studio route serves the bytes of a file yet (D24), so the real door has none, and a
 * live card draws its placeholder. `realDoor.test.ts` fails when the real door gets one.
 */
export type FileAddress = (fileId: string) => string | null;

/** The page's side of the seam. */
export interface StudioDataDoor {
  /** The app id plus "draft" or "live". It scopes the cache keys of this door. */
  scope: string;
  read(source: StudioSource): Promise<Row[]>;
  /**
   * ONE-2. True for a door of SAMPLE rows that may reach no live data (the app pane of the Studio
   * IDE). A relation picker of a CRM or core target then offers sample names and reads nothing
   * (`relationPick.ts` `pickerOf`). Absent: the picker reads its live list, as before.
   */
  sample?: boolean;
  /** The image address of a file, for the Gallery. Optional: a door with none draws no image. */
  fileAddress?: FileAddress;
  /**
   * Run a typed action. ⚠️ `action` and `args` are written by a model.
   * The server side of the door (B2) must refuse an id that the package did
   * not declare, with 403. The client check is only a courtesy.
   *
   * STU-E3-2a: `opts.view` is the id of the form view that sends its submit. Only a form view sets
   * it. A dialog with no view, a row action and a board move send none. The real door sends it as
   * `X-Studio-View`, and the gateway checks it against the manifest. A door that has no use for it
   * ignores it.
   */
  run(action: string, args?: Record<string, unknown>, opts?: RunOptions): Promise<ActionResult>;
  /**
   * STU-L1c D3. Ask the member to approve one write of a custom screen: the door posts with `ask=1`,
   * and the gateway opens ONE request (a card) and runs nothing. It takes only
   * `object:<name>.create`, `.update` and `.delete`. Optional, because only the real door asks.
   */
  ask?(action: string, args?: Record<string, unknown>): Promise<AskAnswer>;
  /**
   * STU-L1c D3. Spend one approved request: the door posts no body with `request_id=<id>`, and the
   * gateway runs the stored write once. Only the parent calls it, with an id from its own ask.
   */
  spend?(action: string, requestId: string): Promise<DoorAnswer>;
  /**
   * STU-CF-R3 A1 and B1. The host of the screen SDK: `cc.me`, `cc.data` and `cc.records`. Only the
   * real door has one. With none, each of those methods of a screen gets one fixed refusal.
   */
  sdk?: ScreenSdkHost;
  /**
   * STU-CF-R3. The sentence of an action that this door does not know (`doorVet.ts`), or null. The
   * dispatcher of a screen asks it before a read and before a write. A sentence refuses the call with
   * the sentence as its reason, and the frame writes it with `console.error`, so the render check of
   * the draft fails a screen that invents an action. Optional: a door with none vets nothing.
   */
  vet?(action: string): string | null;
}

/** STU-CF-R3 A1. Who views a screen. It holds no org id, no tenant id and no user id. */
export interface ScreenViewer {
  name: string;
  email: string;
  role: string | null;
  org_name: string | null;
}

/** STU-CF-R3 B1. The answer of one core read: the JSON of the app, cut to 50 rows and 256 KiB. */
export interface CoreAnswer {
  result: unknown;
  truncated: boolean;
}

/**
 * STU-CF-R3 A1 and B1. What the parent of a screen frame reads for the new methods of `window.cc`.
 * The session of the viewer decides each answer, and no value comes from the frame.
 */
export interface ScreenSdkHost {
  /** The viewer of the session, or null when `STUDIO_SCREEN_SDK_ORGS` leaves the org out. */
  me(): Promise<ScreenViewer | null>;
  /** One read of a core app as the viewer. `uses` is `core:<app>.<kind>.<verb>`. */
  core(uses: string, args: Record<string, unknown>): Promise<CoreAnswer>;
  /**
   * STU-CF-R3 A2. The direct writes of a screen on the app's own objects, all or none, in ONE call
   * to `POST /studio/apps/<id>/screen/writes`. Only the dispatcher calls it, and only after a click
   * of the viewer. It throws a `DoorReadError` with the sentence of the refusal, and with the index
   * of the op that the gateway refused.
   */
  write?(ops: readonly ScreenWriteOp[]): Promise<ScreenWriteAnswer>;
  /**
   * STU-CF-R3 B2. One write of a core app as the viewer: `uses` is `core:<app>.<kind>.<verb>` of a
   * declared action. `body` is `{id, values}` for an update and `{values}` for a create. It posts the
   * action route, and the BFF signs the proof. Only the dispatcher calls it, and only after a click of
   * the viewer. It throws a `DoorReadError` with one fixed sentence, and no data of the app.
   */
  coreWrite?(uses: string, body: CoreWriteBody): Promise<CoreAnswer>;
  /**
   * STU-CF-R3 C. ONE model call as the viewer, to `POST /studio/apps/<id>/screen/ai`. The BFF signs
   * the proof. Only the dispatcher calls it, and only after a click of the viewer. The server picks
   * the model. It throws a `DoorReadError` with one fixed sentence, such as the credits sentence.
   */
  ai?(req: ScreenAiRequest): Promise<ScreenAiAnswer>;
  /**
   * STU-CF-R3 D. Put ONE file into a `file` field of one record of the app, as the viewer, to
   * `POST /studio/apps/<id>/screen/files`. The BFF signs the proof and passes the bytes. Only the
   * dispatcher calls it, and only after a click of the viewer. The gateway decides the type by the
   * magic bytes. It throws a `DoorReadError` with one fixed sentence.
   */
  upload?(req: ScreenUpload): Promise<ScreenFileAnswer>;
}

/** STU-CF-R3 D. One file that a screen puts into a file field, after the bridge read its bytes. */
export interface ScreenUpload {
  object: string;
  id: string;
  field: string;
  name: string;
  bytes: Uint8Array<ArrayBuffer>;
}

/** STU-CF-R3 D. The file that the gateway kept: its id, its name, the type of its bytes and its size. */
export interface ScreenFileAnswer {
  file: { id: string; name: string; mime: string; size_bytes: number };
}

/** STU-CF-R3 C. What a screen asks the AI: the prompt, the data that it reads, and a cap on the answer. */
export interface ScreenAiRequest {
  prompt: string;
  data?: unknown;
  max_tokens?: number;
}

/** STU-CF-R3 C. The answer of the AI as plain text, and the tokens that the call used. */
export interface ScreenAiAnswer {
  text: string;
  usage: { tokens_in: number; tokens_out: number };
}

/** STU-CF-R3 B2. The body of one core write: the id of the record for an update, and the values. */
export interface CoreWriteBody {
  id?: string;
  values: Record<string, unknown>;
}

/** STU-CF-R3 A2. One write of a screen: the verb of an object of the app, and its id or its data. */
export interface ScreenWriteOp {
  object: string;
  verb: "create" | "update" | "delete";
  id?: string;
  data?: Record<string, unknown>;
}

/** STU-CF-R3 A2. The answer of the writes that ran: the object, the op and the id of each, in order. */
export interface ScreenWriteAnswer {
  writes: { object: string; op: string; id: string | null }[];
}

/**
 * STU-L1c D3. An answer of `ask` or `spend` that is not a card: the `ActionResult` of `mapAnswer`,
 * with the HTTP status and the refusal code of the door. `status` is 0 when no network call ran.
 */
export interface DoorAnswer extends ActionResult {
  state?: undefined;
  status: number;
  code?: string;
}

/** STU-L1c D3. A request that waits for the member, from a 202 of the door. */
export interface AskAwaiting {
  state: "awaiting";
  requestId: string;
  expiresAt: string | null;
}

/** STU-L1c D3. The answer of `ask`: a card that waits, or the answer of the door. */
export type AskAnswer = AskAwaiting | DoorAnswer;

/** STU-E3-2a. The options of one `run`. */
export interface RunOptions {
  /** The id of the form view that sends its submit. */
  view?: string;
}

/** JSON with sorted keys at every depth. Null stays. Two equal reads give one string. */
export function stableJson(v: unknown): string {
  if (Array.isArray(v)) return "[" + v.map(stableJson).join(",") + "]";
  if (isObject(v)) {
    return "{" + Object.keys(v).sort()
      .filter((k) => v[k] !== undefined)
      .map((k) => JSON.stringify(k) + ":" + stableJson(v[k])).join(",") + "}";
  }
  return JSON.stringify(v === undefined ? null : v);
}

/** The cache key prefix of a door. `invalidate` with it drops all reads of the door. */
export const doorPrefix = (door: StudioDataDoor): string => "studio:" + door.scope + ":";

/** The cache key of one read through a door. */
export function sourceKey(door: StudioDataDoor, source: StudioSource): string {
  return doorPrefix(door) + source.action + ":" + stableJson(source.args ?? {});
}

const isObject = (v: unknown): v is Record<string, unknown> =>
  !!v && typeof v === "object" && !Array.isArray(v);

/** Read `props.source`, or `null` when it is not a valid source. */
export function parseSource(raw: unknown): StudioSource | null {
  if (!isObject(raw)) return null;
  const action = typeof raw.action === "string" ? raw.action.trim() : "";
  if (!action) return null;
  return { action, args: isObject(raw.args) ? raw.args : undefined };
}

/**
 * The kinds that bind: a `table`, and the `dataGrid`, `board`, `chart`, `sparkTrend` and
 * `gallery` templates (D1, D3, D4, D19a). The gallery binds on a page only. The chat catalog
 * has no `gallery` template.
 */
export function bindsSource(type: string, props: Record<string, unknown>): boolean {
  if (parseSource(props.source) === null) return false;
  if (type === "table") return true;
  return type === "template"
    && (props.name === "dataGrid" || props.name === "board" || props.name === "chart" || props.name === "sparkTrend"
      || props.name === "gallery");
}

/** A button's action: the old sentence, or a typed action. */
export type ParsedAction =
  | { kind: "text"; text: string }
  | {
    kind: "typed";
    id: string;
    args?: Record<string, unknown>;
    message?: string;
    /** What chat sends when no `message` exists: the text of the object, else the id. */
    sentence: string;
  };

/**
 * Read `props.action`. A string stays a string. An object with a string `id`
 * is typed. An object with no `id` reads as text, as it did before: models
 * send objects in string slots (`text()` picks `text ?? label ?? value`).
 */
export function parseAction(raw: unknown): ParsedAction | null {
  if (isObject(raw)) {
    const id = typeof raw.id === "string" ? raw.id.trim() : "";
    if (!id) {
      const sentence = text(raw);
      return sentence ? { kind: "text", text: sentence } : null;
    }
    const message = typeof raw.message === "string" && raw.message.trim() ? raw.message : undefined;
    return {
      kind: "typed",
      id,
      args: isObject(raw.args) ? raw.args : undefined,
      message,
      sentence: message ?? (text(raw) || id),
    };
  }
  const sentence = text(raw);
  return sentence ? { kind: "text", text: sentence } : null;
}

/** Can the button do anything? Chat needs `onAction`. A page door needs nothing else. */
export function actionDisabled(
  action: ParsedAction | null,
  door: StudioDataDoor | null,
  onAction?: (message: string) => void,
): boolean {
  if (!action) return true;
  if (action.kind === "typed" && door) return false;
  return !onAction;
}

/**
 * Press a button in chat. A string goes to `onAction`, as before. A typed
 * action with no door goes to `onAction(message ?? text ?? id)`. With a door,
 * `TypedActionButton` handles the press, so this does nothing.
 */
export function pressAction(
  action: ParsedAction | null,
  door: StudioDataDoor | null,
  onAction?: (message: string) => void,
): void {
  if (!action) return;
  if (action.kind === "text") {
    onAction?.(action.text);
    return;
  }
  // On a page, `TypedActionButton` runs the action and owns its states.
  // This path is for chat: the card reaches the member as a sentence.
  if (door) return;
  onAction?.(action.sentence);
}

/**
 * The words of a browser for a request that did not arrive: Chrome, Firefox and Safari
 * (the iPhone says "Load failed"). Each one starts the message, so a rule text of an app
 * that holds such a word in the middle gets no Retry.
 */
const NETWORK_FAULT = /^(?:failed to fetch|load failed|networkerror|network request failed|the network connection was lost|the internet connection appears to be offline|the request timed out|signal timed out)/i;

/**
 * Can the member try the read again? The door words a wait or a network fault with
 * "Try again", and nothing else can change by a retry (a 404, a 403, a sign-in). A
 * generic fault with no sentence can be tried again. A request that did not arrive
 * keeps the words of the browser (`NETWORK_FAULT`), and a retry can pass.
 */
export function canRetryRead(error: string | null | undefined): boolean {
  return !error || /try again/i.test(error) || NETWORK_FAULT.test(error);
}

/** What a bound block draws. */
export type BoundView = "loading" | "error" | "empty" | "rows";

/** The pure state-to-view choice. Rows already read stay on screen. */
export function boundView(state: {
  data: Row[] | undefined | null;
  loading: boolean;
  error: string | null;
}): BoundView {
  if (Array.isArray(state.data)) return state.data.length > 0 ? "rows" : "empty";
  // A door that answers with a non-array is a failure, not a long wait.
  if (state.error || (!state.loading && state.data !== undefined && state.data !== null)) return "error";
  return "loading";
}

/**
 * Door rows as `dataGrid` data. The template reads `{ id?, cells }` rows
 * and a `columns` list. A door row is keyed by column name, so each cell is
 * the row value under that column. A row that has `cells` already stays as
 * it is. Without `columns`, the keys of the first row name them (`id` aside).
 * With `fields`, `fieldGrid` (`blocks.ts`) builds the columns, the kinds and the cells.
 * The names of the linked records come from the rows. A caller that builds a new row list
 * passes the names of the rows that it read.
 */
export function gridData(
  data: Record<string, unknown>,
  rows: Row[],
  names: RelationNames | undefined = rowsMeta(rows)?.names,
): Record<string, unknown> {
  // A Table of a Studio object names its `fields` (STU-D2a). A column is a
  // field: its label, its cell kind and its words come from the field type.
  const fields = parseFields(data.fields);
  if (fields.length > 0) return { openBase: "", ...data, ...fieldGrid(fields, rows, names) };
  let columns = Array.isArray(data.columns) ? data.columns.map((c) => text(c)) : [];
  const clean = rows.filter((r) => r && typeof r === "object");
  if (columns.length === 0 && clean.length > 0) {
    columns = Object.keys(clean[0]).filter((k) => k !== "id" && k !== "cells");
  }
  const mapped = clean.map((r) => {
    if (Array.isArray(r.cells)) return r;
    const cell = (c: string) => {
      const v = r[c];
      return v === null || v === undefined || typeof v === "object" ? "" : (v as string | number);
    };
    return { ...(r.id !== undefined ? { id: r.id } : {}), cells: columns.map(cell) };
  });
  // A bound grid holds ids of any kind. The default `openBase` links tasks.
  return { openBase: "", ...data, columns, rows: mapped };
}
