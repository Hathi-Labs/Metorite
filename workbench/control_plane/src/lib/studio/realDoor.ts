/**
 * The real data door of a Studio package (`ai_studio.md` §14, slice STU-D2b-1).
 *
 * It is the first `StudioDataDoor` that talks to the gateway. It posts to
 * `/api/studio/apps/<package id>/actions/<action id>`. The package declares
 * each action in its manifest as `{id, uses}`, and the route takes the `id`.
 * A block names the verb, as `object:visit.list`, so the door maps the verb
 * to the declared id.
 *
 * ⚠️ THE READ GUARD. The BFF (`api/studio/[[...path]]`) signs the direct proof for
 * EVERY same-origin POST to `apps/<id>/actions/<id>`. It cannot tell a read from a
 * write. So a read that reached a write action would run as the member's own click.
 * Two guards hold, and each one alone is not enough.
 *
 * 1. The client guard: `door.read` accepts only `object:<name>.list`,
 *    `object:<name>.get`, `object:<name>.aggregate` (STU-D4b), `object:<name>.tree`
 *    (STU-D18-2b), `object:<name>.history` (STU-C4b) and `object:<name>.runs` (STU-D22c-2), and
 *    refuses every other source with no network call. It
 *    holds for the manifest that the page read at open. The door maps a verb to the
 *    action id of that manifest. A later draft can re-point an id at a write, and the
 *    page does not know until it reads the package again.
 * 2. The body marker: each `.get` body is `{id, read: true}`. The door ignores the
 *    marker for a get, and it refuses a body with that key for a create, an update and
 *    a delete (`_write_input` takes exactly the keys of the write). So a re-pointed id
 *    still cannot delete a record. A list body cannot name a delete either, because
 *    the list takes only filter, sort, limit and offset.
 * 3. The aggregate body: the door sends only `filter`, `group_by` and `measures` of
 *    `source.args` (`AGGREGATE_KEYS`). So an aggregate body never holds `id` or
 *    `data`, and a re-pointed id cannot match the keys of a write.
 * 4. The history body (STU-C4b): the door takes only `id`, `after` and `limit`, and refuses a
 *    `read` marker. So the body holds `id` and ALWAYS a `limit` (`historyBody`). A delete takes
 *    exactly `{id}`, an update `{id, data}`, so a re-pointed id still cannot match a write.
 * 5. The runs body (STU-D22c-2): the same rule as the history, with `RUNS_KEYS` (`runsBody`). The
 *    body holds `id` and ALWAYS a `limit`, so it is never the `{id}` of a delete.
 *
 * A page reads on mount, on focus and on refresh, and none of those may write.
 * Fence: `realDoor.test.ts`.
 *
 * ⚠️ A refusal never shows the raw text of an error. The member reads one of
 * the sentences below.
 *
 * Pure of React, so a test drives it in the node environment.
 */
import { WAITING_SENTENCE } from "./doorWords";
import {
  type ActionResult, type AskAnswer, type CoreAnswer, type CoreWriteBody, type DoorAnswer, type Row, type RunOptions, type ScreenSdkHost,
  type ScreenAiAnswer, type ScreenAiRequest, type ScreenFileAnswer, type ScreenUpload, type ScreenViewer, type ScreenWriteAnswer,
  type ScreenWriteOp, type StudioDataDoor, type StudioSource,
  withMeta, withRecordMeta,
} from "./dataDoor";
import { FILE_TOO_LARGE_SENTENCE, SCREEN_FILE_MAX_BYTES } from "./screenUpload";
import { capReport, MAX_REPORT_BODY_BYTES, type LayoutReport } from "./layoutReport";
import type { NavSection, PageDef, ViewDef } from "./manifest";
import { ACTION_FAILED } from "./TypedActionButton";
import { unknownActionMessage } from "./doorVet";
import { writeBody } from "./outsideKit/writeBody";

/** The one shape of a source that a read may name. */
const READ_SOURCE = /^object:[a-z][a-z0-9_]{0,47}\.(?:list|get|aggregate|tree|history|runs)$/;
/**
 * The keys of an aggregate body: the C2b input schema (`AGGREGATE_INPUT_KEYS` of
 * `gateway/routes/studio/invoke.py`). `realDoor.test.ts` holds the two equal.
 */
export const AGGREGATE_KEYS = ["filter", "group_by", "measures"] as const;
/**
 * The keys of a tree body: `TREE_INPUT_KEYS` of `gateway/routes/studio/invoke.py` (D18-2a).
 * `realDoor.test.ts` holds the two equal.
 */
export const TREE_KEYS = ["root_id", "depth", "limit"] as const;
/**
 * A write that a click may name. `render` (STU-D13d) makes the PDF of one record in one file field.
 * The door answers it with `{file, record}`, and the recordPdf block is its one caller.
 */
const WRITE_ACTION = /^object:[a-z][a-z0-9_]{0,47}\.(?:create|update|delete|render)$/;
/**
 * STU-L1c D3 (audit H2). The one shape of a write that a screen may ask for: a create, an update or a
 * delete of an object. No declared id, no `render` and no door op, because a declared id can name a
 * class A door op, which runs with no proof and no card.
 */
const ASK_ACTION = /^object:[a-z][a-z0-9_]{0,47}\.(?:create|update|delete)$/;
/**
 * STU-CF-R3 B1. A read of a core app as the viewer: `core:<app>.<kind>.<verb>`, as `_USES_RE` of
 * `acb_common/studio_manifest.py` reads it. The gateway serves only the reads of
 * `app_manifests.SCREEN_OPS`, each one a `sandbox` row, and only for an org on `STUDIO_SCREEN_SDK_ORGS`.
 */
const CORE_USES = /^core:[a-z][a-z0-9_]{0,31}\.[a-z][a-z0-9_]{0,31}\.[a-z][a-z0-9_]{0,31}$/;
/** STU-CF-R3 B1. A core READ: the verb is `list` or `get`. Only these reach a viewer of an install. */
const CORE_READ_USES = /^core:[a-z][a-z0-9_]{0,31}\.[a-z][a-z0-9_]{0,31}\.(?:list|get)$/;
/**
 * STU-CF-R3 B2. A core WRITE: the verb is `create` or `update`. The gateway runs only the writes of
 * `app_manifests.SCREEN_WRITE_OPS`, each one a `sandbox_write` row, and only for an org on
 * `STUDIO_SCREEN_SDK_ORGS`.
 */
const CORE_WRITE_USES = /^core:[a-z][a-z0-9_]{0,31}\.[a-z][a-z0-9_]{0,31}\.(?:create|update)$/;
/** STU-CF-R3 B2. The refusal of a core write that the app or the door refused. It holds no data. */
export const CORE_REFUSED_SENTENCE = "The app refused this change, so check the record and try again.";
/** STU-CF-R3 B2. The refusal of a core write whose values name a key that the door does not take. */
export const CORE_ARGS_SENTENCE =
  "A change sends only the fields that a screen may set on this record. It never names an org, a person or an agent.";
/**
 * STU-CF-R3 B2 review. A core write that timed out or got a 5xx: the app may have saved it
 * (`invoke.CORE_WRITE_UNKNOWN_TEXT`). A second click could make a second task, so the screen reloads first.
 */
export const CORE_UNKNOWN_SENTENCE =
  "The app did not answer in time. The change may have saved. Reload before you try again.";
/** STU-CF-R3 A1. The read of the viewer of a screen, through the BFF. Its 404 means the SDK is off. */
export const SCREEN_ME_URL = "/api/studio/screen/me";
/** STU-L1c D3. The canonical text of a request id (a UUID). */
const REQUEST_ID = /^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$/;
/** A declared action id (A2). */
const ACTION_ID = /^[a-z][a-z0-9_]{0,47}$/;
const PACKAGE_ID = /^[0-9a-fA-F-]{36}$/;
/** STU-E3-2a. A view id of the manifest grammar (`studio_manifest._DASHED`). */
const VIEW_ID = /^[a-z][a-z0-9_-]{0,47}$/;
/** STU-E3-2a. The header of the view id of a form submit (`STUDIO_VIEW_HEADER` of `lib/gateway.ts`). */
export const VIEW_HEADER = "X-Studio-View";

export const NOT_DECLARED_SENTENCE =
  "This app does not declare that action yet, so it cannot run here. Ask Mira to add the action to the app.";
export const NEEDS_CONNECTION_SENTENCE =
  "This app needs a connection first. Connect it on the card at the top of the app, then try again.";
export const NOT_OPEN_SENTENCE = "This action is not open on this page.";
export const APPROVAL_SENTENCE =
  "Direct edits are not on for your workspace yet, so this change was not saved.";
export { WAITING_SENTENCE };
export const GONE_SENTENCE = "That record is gone. Reload the list.";
export const UNPUBLISHED_SENTENCE = "This package has no such object yet. Publish the package first.";
export const SIGN_IN_SENTENCE = "Your session ended. Sign in again.";
/**
 * J2a. A viewer reads an app that another member owns, through an install. The door
 * refuses each write of a viewer with 403 `read_only`.
 */
export const READ_ONLY_SENTENCE = "You can read this app. Only its owner can change it.";

/**
 * What a failed read means for the member, from the sentence of `mapAnswer` (a cached read keeps
 * the sentence only). A 401 is `sign-in`. A 403 is `forbidden`. Any other failure is `null`.
 */
export function refusalOf(message: string | null | undefined): "sign-in" | "forbidden" | null {
  if (message === SIGN_IN_SENTENCE) return "sign-in";
  if (message === NOT_OPEN_SENTENCE || message === NOT_DECLARED_SENTENCE || message === READ_ONLY_SENTENCE) return "forbidden";
  return null;
}

/** Does `source` name a read? The only test the guard makes. */
export function isReadSource(action: unknown): action is string {
  return typeof action === "string" && READ_SOURCE.test(action);
}

/** One action that the manifest of the package declares. */
export interface DeclaredAction {
  id: string;
  uses: string;
  /** An action that fills values by itself. The door never uses it for a verb. */
  set?: unknown;
}

/**
 * The declared action id for each verb. An action with a `set` is left out,
 * because it writes values that the block did not send. The first plain
 * action for a verb wins.
 */
export function verbMap(actions: readonly DeclaredAction[] | undefined): Record<string, string> {
  const out: Record<string, string> = {};
  for (const a of actions ?? []) {
    if (!a || typeof a.id !== "string" || typeof a.uses !== "string") continue;
    if (a.set !== undefined && a.set !== null) continue;
    if (!ACTION_ID.test(a.id)) continue;
    if (!READ_SOURCE.test(a.uses) && !WRITE_ACTION.test(a.uses)) continue;
    if (!(a.uses in out)) out[a.uses] = a.id;
  }
  return out;
}

/**
 * J2a. The actions that a viewer may use: the reads (`list` and `get`) only. A page
 * builds the door of a viewer from them, so a write of a viewer never reaches the
 * network, and the blocks offer no edit.
 */
export function readActions(actions: readonly DeclaredAction[] | undefined): DeclaredAction[] {
  // STU-CF-R3 B1: a core read is class A, and the app's own route decides as the viewer.
  // STU-CF-R3 B2: a core write never reaches a viewer, so the door of a viewer holds no such action.
  return (actions ?? []).filter((a) => !!a && typeof a.uses === "string"
    && (READ_SOURCE.test(a.uses) || CORE_READ_USES.test(a.uses)));
}

/**
 * STU-CF-R3 B1 and B2. The declared action id of each core read and core write. The first action for a
 * `uses` wins. An action with a `set` is not plain, as in `verbMap`.
 */
export function coreMap(actions: readonly DeclaredAction[] | undefined): Record<string, string> {
  const out: Record<string, string> = {};
  for (const a of actions ?? []) {
    if (!a || typeof a.id !== "string" || typeof a.uses !== "string") continue;
    if (a.set !== undefined && a.set !== null) continue;
    if (!ACTION_ID.test(a.id) || !CORE_USES.test(a.uses)) continue;
    if (!(a.uses in out)) out[a.uses] = a.id;
  }
  return out;
}

/** STU-CF-R3 A1. The viewer of an answer of `/screen/me`: the four keys, as text, and no other key. */
export function viewerOf(body: unknown): ScreenViewer | null {
  if (!isObject(body) || typeof body.email !== "string" || !body.email) return null;
  const text = (v: unknown): string | null => (typeof v === "string" && v ? v : null);
  return { name: text(body.name) ?? body.email, email: body.email, role: text(body.role), org_name: text(body.org_name) };
}

const isObject = (v: unknown): v is Record<string, unknown> =>
  !!v && typeof v === "object" && !Array.isArray(v);

/**
 * STU-D14b-1. Put the `updated_by` and `updated_at` of a wire record on its row as the record
 * meta (`withRecordMeta`), never as data keys. Each row of the door gets the meta, with null for a
 * value that the record lacks. So a data key of the same name never stands in for it.
 */
function keepMeta(row: Row, rec: Record<string, unknown>): Row {
  return withRecordMeta(row, {
    updated_by: typeof rec.updated_by === "string" ? rec.updated_by : null,
    updated_at: typeof rec.updated_at === "string" ? rec.updated_at : null,
  });
}

/**
 * The rows of a list answer. A record is `{id, data:{...}, updated_by, updated_at}` on the wire.
 * A row is `{id, ...data}`, and `id` is the record id even when `data` holds a key `id`.
 * The row keeps `updated_by` and `updated_at` as its record meta (`recordMeta`), outside the
 * data keys. An answer with no `records` list gives `null`, so the caller can fail.
 */
export function flattenRecords(answer: unknown): Row[] | null {
  if (!isObject(answer) || !Array.isArray(answer.records)) return null;
  const rows: Row[] = [];
  for (const rec of answer.records) {
    if (!isObject(rec) || typeof rec.id !== "string") continue;
    rows.push(keepMeta({ ...(isObject(rec.data) ? rec.data : {}), id: rec.id }, rec));
  }
  return rows;
}

/** The row of a get answer, `{record:{id,data}}`, or null. */
export function flattenRecord(answer: unknown): Row | null {
  if (!isObject(answer) || !isObject(answer.record)) return null;
  return flattenRecords({ records: [answer.record] })?.[0] ?? null;
}

/**
 * REL-R1. The `names` of a get or a list answer, as `{id: title or null}`, or undefined.
 * An entry that is not text or null is dropped, so a block never reads a wrong type.
 */
export function answerNames(answer: unknown): Record<string, string | null> | undefined {
  if (!isObject(answer) || !isObject(answer.names)) return undefined;
  const out: Record<string, string | null> = {};
  for (const [id, title] of Object.entries(answer.names)) {
    if (id !== "__proto__" && (typeof title === "string" || title === null)) out[id] = title;
  }
  return out;
}

/** The body of an aggregate: the keys of `AGGREGATE_KEYS` of the args, and no other. */
export function aggregateBody(args: Record<string, unknown> | undefined): Record<string, unknown> {
  const out: Record<string, unknown> = {};
  for (const k of AGGREGATE_KEYS) if (args && args[k] !== undefined) out[k] = args[k];
  return out;
}

/** The keys of a history body: the C4a-2 input (`HISTORY_INPUT_KEYS` of `invoke.py`). */
export const HISTORY_KEYS = ["id", "after", "limit"] as const;
/** The page size of a history read. The door allows 1 to 25. */
export const HISTORY_LIMIT = 20;

/**
 * The body of a history read: `id`, `after` when a cursor is given, and ALWAYS a `limit`, so the
 * body is never the `{id}` of a delete (see the file header, guard 4).
 */
export function historyBody(args: Record<string, unknown> | undefined): Record<string, unknown> {
  const out: Record<string, unknown> = {};
  for (const k of HISTORY_KEYS) if (args && args[k] !== undefined && args[k] !== null) out[k] = args[k];
  if (typeof out.limit !== "number") out.limit = HISTORY_LIMIT;
  return out;
}

/** The keys of a runs body: the D22c-1 input (`RUNS_INPUT_KEYS` of `invoke.py`). `after` is a run id. */
export const RUNS_KEYS = ["id", "after", "limit"] as const;
/** The page size of a runs read. The door allows 1 to 50. */
export const RUNS_LIMIT = 20;

/**
 * The body of a runs read: `id`, `after` when a cursor is given, and ALWAYS a `limit`, so the body
 * is never the `{id}` of a delete (see the file header, guard 5).
 */
export function runsBody(args: Record<string, unknown> | undefined): Record<string, unknown> {
  const out: Record<string, unknown> = {};
  for (const k of RUNS_KEYS) if (args && args[k] !== undefined && args[k] !== null) out[k] = args[k];
  if (typeof out.limit !== "number") out.limit = RUNS_LIMIT;
  return out;
}

/** The body of a tree read: the keys of `TREE_KEYS` of the args, and no other. */
export function treeBody(args: Record<string, unknown> | undefined): Record<string, unknown> {
  const out: Record<string, unknown> = {};
  for (const k of TREE_KEYS) if (args && args[k] !== undefined) out[k] = args[k];
  return out;
}

/** The key of a tree row that holds the id of its parent in the read, or null. */
export const TREE_PARENT = "__parent";
/** The key of a tree row that holds its level in the read. A root is level 1. */
export const TREE_LEVEL = "__level";

/**
 * The rows of a tree answer, `{nodes:[{record:{id,data}, level, parent_id}], truncated}`.
 * A row is `{...data, id, __parent, __level}`, with the record meta as in `flattenRecords`.
 * `__parent` is the `parent_id` of the node, the
 * parent that the viewer reads (the door cuts a hidden subtree), or null for a root.
 * An answer with no `nodes` list gives `null`, so the caller can fail. A node with no
 * string id is left out.
 */
export function flattenTree(answer: unknown): Row[] | null {
  if (!isObject(answer) || !Array.isArray(answer.nodes)) return null;
  const rows: Row[] = [];
  for (const node of answer.nodes) {
    if (!isObject(node) || !isObject(node.record) || typeof node.record.id !== "string") continue;
    const data = isObject(node.record.data) ? node.record.data : {};
    const parent = typeof node.parent_id === "string" && node.parent_id !== "" ? node.parent_id : null;
    rows.push(keepMeta(
      { ...data, id: node.record.id, [TREE_PARENT]: parent, [TREE_LEVEL]: typeof node.level === "number" ? node.level : 1 },
      node.record,
    ));
  }
  return rows;
}

const text = (v: unknown): string | null => (typeof v === "string" && v.trim() ? v : null);

/** `fieldErrors` of the gateway is a list of `{field, message}`. The Form reads a map. */
function fieldMap(raw: unknown, single?: { field: unknown; message: unknown }): Record<string, string> {
  const out: Record<string, string> = {};
  if (Array.isArray(raw)) {
    for (const e of raw) {
      if (isObject(e) && typeof e.field === "string" && text(e.message) && !(e.field in out)) {
        out[e.field] = e.message as string;
      }
    }
  } else if (isObject(raw)) {
    for (const [k, v] of Object.entries(raw)) if (text(v)) out[k] = v as string;
  }
  if (single && typeof single.field === "string" && text(single.message) && !(single.field in out)) {
    out[single.field] = single.message as string;
  }
  return out;
}

/** The detail of an error body: an object, or a string wrapped as a message. */
function detailOf(body: unknown): Record<string, unknown> {
  const d = isObject(body) ? body.detail : undefined;
  if (isObject(d)) return d;
  return typeof d === "string" ? { message: d } : {};
}

/**
 * The store words a rule refusal as "Rule `name` of object `obj`: <message>".
 * The Form and the Board already say "Refused by <rule>:", so keep only the
 * message of the rule.
 */
export function ownMessage(message: string | null): string | null {
  if (message === null) return null;
  const m = /^Rule `[^`]+` of object `[^`]+`: ([\s\S]+)$/.exec(message);
  return m ? m[1] : message;
}

/** The sentence of a 503 that carries a wait. */
export function busySentence(retryAfter: string | null | undefined): string {
  const n = retryAfter ? Number.parseInt(retryAfter, 10) : NaN;
  const wait = Number.isFinite(n) && n > 0 && n <= 60 ? ` in ${n} second${n === 1 ? "" : "s"}` : " in a moment";
  return `This app is busy now. Try again${wait}.`;
}

/** The codes of a 409 or a 413 whose `message` the member reads as the door wrote it (STU-D13d). */
const OWN_SENTENCE_CODES: ReadonlySet<string> = new Set([
  "record_changed", "app_changed", "not_published", "render_too_large",
]);

/**
 * The answer of a write, as the blocks read it (`formModel.ts`, THE REFUSAL
 * CONTRACT). `status` is the HTTP status. `body` is the parsed JSON, or `{}`.
 */
export function mapAnswer(status: number, body: unknown, retryAfter?: string | null): ActionResult {
  // A 202 means a card waits and nothing is written, so it is not a save.
  if (status === 202) return { ok: false, message: WAITING_SENTENCE };
  if (status >= 200 && status < 300) return { ok: true, data: body };
  const d = detailOf(body);
  if (status === 422) {
    const rule = text(d.rule);
    const message = rule ? ownMessage(text(d.message)) : text(d.message);
    const fieldErrors = fieldMap(d.fieldErrors, { field: d.field, message: d.message });
    return {
      ok: false,
      message: message ?? ACTION_FAILED,
      data: { fieldErrors, ...(rule ? { rule } : {}), ...(message ? { message } : {}) },
    };
  }
  if (status === 503) return { ok: false, message: busySentence(retryAfter) };
  if (status === 403) {
    if (d.code === "approval_required") return { ok: false, message: APPROVAL_SENTENCE };
    if (d.code === "read_only") return { ok: false, message: READ_ONLY_SENTENCE };
    return { ok: false, message: d.code === "not_declared" ? NOT_DECLARED_SENTENCE : NOT_OPEN_SENTENCE };
  }
  if (status === 401) return { ok: false, message: SIGN_IN_SENTENCE };
  if (status === 409 && d.code === "needs_connection") return { ok: false, message: NEEDS_CONNECTION_SENTENCE };
  if (status === 404) return { ok: false, message: d.code === "object_missing" ? UNPUBLISHED_SENTENCE : GONE_SENTENCE };
  // STU-D13d. A render refusal that the member can act on shows the door's own sentence. Each of
  // these sentences is a constant of the gateway that holds no record value (`invoke.py`,
  // `record_document.py`). Each other code keeps the plain sentence.
  if ((status === 409 || status === 413) && typeof d.code === "string" && OWN_SENTENCE_CODES.has(d.code)) {
    return { ok: false, message: text(d.message) ?? ACTION_FAILED };
  }
  if (status === 429) return { ok: false, message: busySentence(retryAfter) };
  return { ok: false, message: ACTION_FAILED };
}

export interface RealDoorOptions {
  /** The package uuid. */
  packageId: string;
  /** The `actions` of the package manifest. */
  actions: readonly DeclaredAction[] | undefined;
  /** For a test. Default: the global `fetch`. */
  fetchImpl?: typeof fetch;
}

/** The URL of one declared action of a package, through the BFF. */
export function actionUrl(packageId: string, actionId: string): string {
  return `/api/studio/apps/${packageId}/actions/${actionId}`;
}

/** STU-L1c D3. Is `action` a write that a screen may ask for? */
export function isAskAction(action: unknown): action is string {
  return typeof action === "string" && ASK_ACTION.test(action);
}

/** STU-L1c D3. The `mapAnswer` of an answer, with its status and the refusal code of the door. */
export function doorAnswer(status: number, body: unknown, retryAfter?: string | null): DoorAnswer {
  const code = detailOf(body).code;
  return { ...mapAnswer(status, body, retryAfter), status, ...(typeof code === "string" ? { code } : {}) };
}

/**
 * STU-CF-R3 B2. The sentence of a refused core write. Each one is a constant: a refusal of the app
 * keeps its status, and the gateway drops its body (`invoke.CORE_WRITE_REFUSED`). A key that the
 * door refuses gets {@link CORE_ARGS_SENTENCE}. Each other refusal gets the sentence of `mapAnswer`
 * for its status and code, and never a text of the app.
 */
export function coreWriteRefusal(status: number, body: unknown, retryAfter?: string | null): string {
  const d = detailOf(body);
  if (status === 422 && d.code === "bad_args") return CORE_ARGS_SENTENCE;
  // The door, the BFF or the network gave no answer of the app, so the write may have saved.
  if (d.code === "write_unknown" || status === 0 || status === 502 || status === 504) return CORE_UNKNOWN_SENTENCE;
  if (d.code === "app_refused") return status === 404 ? GONE_SENTENCE : CORE_REFUSED_SENTENCE;
  if (status === 422 || status === 409 || status === 412 || status === 413) return CORE_REFUSED_SENTENCE;
  return mapAnswer(status, body, retryAfter).message ?? ACTION_FAILED;
}

/** A read that failed. The message is a plain sentence, and `status` is the HTTP status. */
export class DoorReadError extends Error {
  /** STU-CF-R3 A2. The index of the op of a screen batch that the door refused, when one did. */
  readonly index?: number;
  constructor(message: string, readonly status: number, index?: number) {
    super(message);
    this.name = "DoorReadError";
    if (typeof index === "number") this.index = index;
  }
}

/** STU-CF-R3 A2. The route of the direct writes of a custom screen, through the BFF. */
export function screenWritesUrl(packageId: string): string {
  return `/api/studio/apps/${packageId}/screen/writes`;
}

/** STU-CF-R3 C. The route of `cc.ai.complete` of a custom screen, through the BFF. */
export function screenAiUrl(packageId: string): string {
  return `/api/studio/apps/${packageId}/screen/ai`;
}

/** STU-CF-R3 C. The refusal while `STUDIO_SCREEN_AI_ORGS` leaves the org out: the route is 404. */
export const AI_OFF_SENTENCE = "This screen cannot ask the AI here yet.";
/**
 * STU-CF-R3 C. The org has no AI credits: the 402 of the Router. The words of
 * `acb_llm.routed.OUT_OF_CREDITS`. Fence: `test_studio_screen_ai.py`.
 */
export const AI_CREDITS_SENTENCE =
  "Your organization is out of AI credits. An admin can add credits in Settings, Billing.";
/** STU-CF-R3 C. The viewer used the monthly AI cap of this app: `screen_ai.BUDGET_TEXT`. */
export const AI_BUDGET_SENTENCE = "This app used all of your AI for this month. It opens again next month.";
/**
 * STU-CF-R3 C. Another AI call of this viewer is still in flight, and its reservation fills the month
 * for now: `screen_ai.BUSY_TEXT`. The month is not full, so the sentence does not say "next month".
 */
export const AI_BUSY_SENTENCE = "Another AI request of yours is still running. Try again in a minute.";
/** STU-CF-R3 C. The AI gave no answer in time, or no answer at all. */
export const AI_DOWN_SENTENCE = "The AI did not answer, so try again in a minute.";
/**
 * STU-CF-R3 C. The Router refused the call: the per-run breaker (403) or an unknown tier (400). It is
 * not an outage, so the sentence does not ask for a retry. `screen_ai.AI_REFUSED_TEXT` of the gateway.
 */
export const AI_REFUSED_SENTENCE = "The AI refused this request. Do not send it again. Tell an admin of your company.";

/**
 * STU-CF-R3 C. The sentence of a refused AI call. Each one is a constant. A 422 and a 403 keep the
 * sentence of `mapAnswer`, which is the fixed text of the gateway.
 */
export function aiRefusal(status: number, body: unknown, retryAfter?: string | null): string {
  const d = detailOf(body);
  if (status === 404) return AI_OFF_SENTENCE;
  if (status === 402) return AI_CREDITS_SENTENCE;
  if (status === 429 && d.code === "ai_budget_exhausted") return AI_BUDGET_SENTENCE;
  if (status === 429 && d.code === "ai_busy") return AI_BUSY_SENTENCE;
  if (status === 403 && d.code === "ai_refused") return AI_REFUSED_SENTENCE;
  if (status === 0 || status === 502 || status === 503 || status === 504) return AI_DOWN_SENTENCE;
  return mapAnswer(status, body, retryAfter).message ?? ACTION_FAILED;
}

/** STU-CF-R3 D. The route of `cc.files.upload` of a custom screen, through the BFF. */
export function screenFilesUrl(packageId: string): string {
  return `/api/studio/apps/${packageId}/screen/files`;
}

/**
 * STU-CF-R3 D. The upload got no answer of the app: the network, the BFF or the gateway failed. The
 * file may be kept, so the sentence asks the viewer to look before a second upload.
 */
export const FILE_UNKNOWN_SENTENCE = "The upload got no answer. Look at the record before you upload the file again.";

/**
 * STU-CF-R3 D. The sentence of a refused upload. Each one is a constant: a 413 is the size sentence of
 * the BFF and the gateway, no answer is {@link FILE_UNKNOWN_SENTENCE}, and each other refusal keeps the
 * sentence of `mapAnswer`, which is the fixed text of the gateway.
 */
export function fileRefusal(status: number, body: unknown, retryAfter?: string | null): string {
  if (status === 413) return FILE_TOO_LARGE_SENTENCE;
  if (status === 0 || status === 502 || status === 504) return FILE_UNKNOWN_SENTENCE;
  return mapAnswer(status, body, retryAfter).message ?? ACTION_FAILED;
}

/** STU-CF-R3 A2. The most ops of one screen batch: `MAX_WRITES_PER_BATCH` of `studio_rules.py`. */
export const SCREEN_BATCH_MAX = 50;
/** STU-CF-R3 A2. The refusal of a batch of no op or of more than {@link SCREEN_BATCH_MAX} ops. */
export const BATCH_SIZE_SENTENCE = `A batch holds 1 to ${SCREEN_BATCH_MAX} writes, so split it into batches of ${SCREEN_BATCH_MAX} or fewer.`;
const SCREEN_VERBS = new Set(["create", "update", "delete"]);

export function createRealDoor(opts: RealDoorOptions): StudioDataDoor {
  if (!PACKAGE_ID.test(opts.packageId)) throw new Error("A package id is a uuid.");
  const verbs = verbMap(opts.actions);
  const cores = coreMap(opts.actions);
  const declared = new Set((opts.actions ?? []).map((a) => a?.id).filter((x): x is string => typeof x === "string"));
  const fetchImpl: typeof fetch = opts.fetchImpl ?? ((...a: Parameters<typeof fetch>) => fetch(...a));

  async function post(
    actionId: string, body: Record<string, unknown> | null, view?: string, query?: string,
  ): Promise<{ status: number; body: unknown; wait: string | null }> {
    // STU-E3-2a: a form view sends its id. The BFF signs it into the proof (`studioDirectHeaders`).
    // STU-L1c: an ask or a spend sends no view, and a spend sends no body.
    const headers: Record<string, string> = body === null ? {} : { "Content-Type": "application/json" };
    if (typeof view === "string" && VIEW_ID.test(view)) headers[VIEW_HEADER] = view;
    const url = actionUrl(opts.packageId, actionId) + (query ? `?${query}` : "");
    const res = await fetchImpl(url, {
      method: "POST",
      headers,
      ...(body === null ? {} : { body: JSON.stringify(body) }),
    });
    const parsed: unknown = await res.json().catch(() => ({}));
    return { status: res.status, body: parsed, wait: res.headers?.get?.("Retry-After") ?? null };
  }

  // STU-CF-R3 A1. One read of the viewer for each door. An answer, or the 404 of an org that is off,
  // stays. A failed read does not, so the next call tries again.
  let viewer: Promise<ScreenViewer | null> | null = null;
  const sdk: ScreenSdkHost = {
    me() {
      viewer ??= (async () => {
        const res = await fetchImpl(SCREEN_ME_URL, { method: "GET" });
        if (res.status === 404) return null;
        const body: unknown = await res.json().catch(() => ({}));
        const found = res.status === 200 ? viewerOf(body) : null;
        if (!found) throw new DoorReadError(mapAnswer(res.status, body, null).message ?? ACTION_FAILED, res.status);
        return found;
      })();
      const now = viewer;
      now.catch(() => { if (viewer === now) viewer = null; });
      return now;
    },
    // STU-CF-R3 B1. A core read is a declared action of class A. The gateway maps it to one `sandbox`
    // row and runs that route as the viewer, so the app's own rules decide.
    async core(uses: string, args: Record<string, unknown>): Promise<CoreAnswer> {
      if (!CORE_READ_USES.test(uses)) throw new DoorReadError(NOT_OPEN_SENTENCE, 0);
      const id = cores[uses];
      if (!id) throw new DoorReadError(NOT_DECLARED_SENTENCE, 403);
      const out = await post(id, args);
      if (out.status < 200 || out.status >= 300) {
        throw new DoorReadError(mapAnswer(out.status, out.body, out.wait).message ?? ACTION_FAILED, out.status);
      }
      const b = isObject(out.body) ? out.body : {};
      return { result: b.result ?? null, truncated: b.truncated === true };
    },
    // STU-CF-R3 B2. One core write as the viewer: a declared action of class B, posted with no `ask`,
    // so the BFF signs the proof. The gateway maps it to one `sandbox_write` row and runs that route as
    // the viewer. A refusal gives one fixed sentence, and no data of the app reaches the frame.
    async coreWrite(uses: string, body: CoreWriteBody): Promise<CoreAnswer> {
      if (!CORE_WRITE_USES.test(uses)) throw new DoorReadError(NOT_OPEN_SENTENCE, 0);
      const id = cores[uses];
      if (!id) throw new DoorReadError(NOT_DECLARED_SENTENCE, 403);
      const sent: Record<string, unknown> = { values: body.values };
      if (body.id !== undefined) sent.id = body.id;
      // A fetch that throws got no answer, so the write may have saved.
      const out = await post(id, sent).catch(() => ({ status: 0, body: {}, wait: null }));
      if (out.status !== 200) throw new DoorReadError(coreWriteRefusal(out.status, out.body, out.wait), out.status);
      const b = isObject(out.body) ? out.body : {};
      return { result: b.result ?? null, truncated: b.truncated === true };
    },
    // STU-CF-R3 C. ONE model call as the viewer. The body holds the prompt, the data and the cap of
    // the answer, and never a model or a tier: the server picks it. The BFF signs the proof.
    async ai(req: ScreenAiRequest): Promise<ScreenAiAnswer> {
      const sent: Record<string, unknown> = { prompt: req.prompt };
      if (req.data !== undefined) sent.data = req.data;
      if (req.max_tokens !== undefined) sent.max_tokens = req.max_tokens;
      let res: Response;
      try {
        res = await fetchImpl(screenAiUrl(opts.packageId), {
          method: "POST",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify(sent),
        });
      } catch {
        throw new DoorReadError(AI_DOWN_SENTENCE, 0);
      }
      const parsed: unknown = await res.json().catch(() => ({}));
      if (res.status === 200 && isObject(parsed) && typeof parsed.text === "string") {
        const u = isObject(parsed.usage) ? parsed.usage : {};
        const n = (v: unknown) => (typeof v === "number" && Number.isFinite(v) ? v : 0);
        return { text: parsed.text, usage: { tokens_in: n(u.tokens_in), tokens_out: n(u.tokens_out) } };
      }
      const said = aiRefusal(res.status, parsed, res.headers?.get?.("Retry-After") ?? null);
      // A 503 of the AI is not a busy door: keep its sentence (`doorRefusal` turns a 503 into runtime_busy).
      throw new DoorReadError(said, res.status === 503 ? 502 : res.status);
    },
    // STU-CF-R3 D. ONE file into a file field, as the viewer. The body is the bytes, and the query names
    // the object, the record, the field and the name. The BFF signs the proof and caps the size. The
    // gateway decides the type by the magic bytes, so the page sends no type of the file.
    async upload(req: ScreenUpload): Promise<ScreenFileAnswer> {
      if (req.bytes.byteLength > SCREEN_FILE_MAX_BYTES) throw new DoorReadError(FILE_TOO_LARGE_SENTENCE, 413);
      const query = new URLSearchParams({ object: req.object, id: req.id, field: req.field, name: req.name });
      let res: Response;
      try {
        res = await fetchImpl(`${screenFilesUrl(opts.packageId)}?${query.toString()}`, {
          method: "POST",
          headers: { "Content-Type": "application/octet-stream" },
          body: req.bytes,
        });
      } catch {
        throw new DoorReadError(FILE_UNKNOWN_SENTENCE, 0);
      }
      const parsed: unknown = await res.json().catch(() => ({}));
      const file = isObject(parsed) && isObject(parsed.file) ? parsed.file : null;
      if (res.status === 200 && file && typeof file.id === "string") {
        return {
          file: {
            id: file.id,
            name: typeof file.name === "string" ? file.name : req.name,
            mime: typeof file.mime === "string" ? file.mime : "",
            size_bytes: typeof file.size_bytes === "number" ? file.size_bytes : req.bytes.byteLength,
          },
        };
      }
      const status = res.status === 200 ? 502 : res.status;
      throw new DoorReadError(fileRefusal(status, parsed, res.headers?.get?.("Retry-After") ?? null), status);
    },
    // STU-CF-R3 A2. The direct writes of a screen: ONE post of every op, all or none. Each op names a
    // verb of an object, and the door maps it to the declared plain action of the manifest, as `run`
    // does. The BFF signs the proof (`studioActionPath`). No op reaches the network when one of them
    // names no declared action.
    async write(ops: readonly ScreenWriteOp[]): Promise<ScreenWriteAnswer> {
      if (!Array.isArray(ops) || ops.length < 1 || ops.length > SCREEN_BATCH_MAX) {
        throw new DoorReadError(BATCH_SIZE_SENTENCE, 0);
      }
      const body: Record<string, unknown>[] = [];
      ops.forEach((op, i) => {
        const id = op && SCREEN_VERBS.has(op.verb) ? verbs[`object:${op.object}.${op.verb}`] : undefined;
        if (!id) throw new DoorReadError(NOT_DECLARED_SENTENCE, 403, i);
        body.push({ action: id, ...(op.id !== undefined ? { id: op.id } : {}), ...(op.data !== undefined ? { data: op.data } : {}) });
      });
      const res = await fetchImpl(screenWritesUrl(opts.packageId), {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ ops: body }),
      });
      const parsed: unknown = await res.json().catch(() => ({}));
      if (res.status !== 200) {
        const index = detailOf(parsed).index;
        const said = mapAnswer(res.status, parsed, res.headers?.get?.("Retry-After") ?? null).message ?? ACTION_FAILED;
        throw new DoorReadError(said, res.status, typeof index === "number" && Number.isInteger(index) ? index : undefined);
      }
      const rows = isObject(parsed) && Array.isArray(parsed.writes) ? parsed.writes : [];
      return {
        writes: rows.filter(isObject).map((w) => ({
          object: typeof w.object === "string" ? w.object : "",
          op: typeof w.op === "string" ? w.op : "",
          id: typeof w.id === "string" ? w.id : null,
        })),
      };
    },
  };

  return {
    scope: `${opts.packageId}:live`,
    sdk,

    // STU-CF-R3: an action that is no object verb, no other source kind and no declared id is a fault of the screen.
    vet: (action: string) => unknownActionMessage(action, { actions: declared }),

    async read(source: StudioSource): Promise<Row[]> {
      // THE READ GUARD. No other source reaches the network (see the file header).
      if (!isReadSource(source?.action)) throw new DoorReadError(NOT_OPEN_SENTENCE, 0);
      const id = verbs[source.action];
      if (!id) throw new DoorReadError(NOT_DECLARED_SENTENCE, 403);
      // The marker is the second guard (see the file header). Only a get carries it.
      const isGet = source.action.endsWith(".get");
      const isAggregate = source.action.endsWith(".aggregate");
      const isTree = source.action.endsWith(".tree");
      const isHistory = source.action.endsWith(".history");
      const isRuns = source.action.endsWith(".runs");
      // A tree body holds `root_id`, `depth` and `limit` only, as the aggregate body holds its keys.
      const out = await post(id, isGet ? { ...(source.args ?? {}), read: true }
        : isAggregate ? aggregateBody(source.args)
          : isTree ? treeBody(source.args)
            : isHistory ? historyBody(source.args)
              : isRuns ? runsBody(source.args) : (source.args ?? {}));
      if (out.status < 200 || out.status >= 300) {
        const failed = mapAnswer(out.status, out.body, out.wait);
        throw new DoorReadError(failed.message ?? ACTION_FAILED, out.status);
      }
      if (source.action.endsWith(".get")) {
        const one = flattenRecord(out.body);
        if (!one) throw new DoorReadError(GONE_SENTENCE, 404);
        return withMeta([one], { names: answerNames(out.body) });
      }
      // An aggregate answers ONE row, the C2b result, as `parseAggregate` reads it.
      if (isAggregate) {
        if (!isObject(out.body) || !Array.isArray(out.body.measures)) throw new DoorReadError(ACTION_FAILED, 502);
        return [out.body];
      }
      // A tree answers its nodes, each with the id of its parent in the read.
      if (isTree) {
        const nodes = flattenTree(out.body);
        if (!nodes) throw new DoorReadError(ACTION_FAILED, 502);
        return withMeta(nodes, { truncated: isObject(out.body) && out.body.truncated === true });
      }
      // A history answers ONE row, `{history, next}`, as `parseHistory` reads it.
      if (isHistory) {
        if (!isObject(out.body) || !Array.isArray(out.body.history)) throw new DoorReadError(ACTION_FAILED, 502);
        return [out.body];
      }
      // The runs answer ONE row, `{runs, next}`, as `parseRuns` reads it.
      if (isRuns) {
        if (!isObject(out.body) || !Array.isArray(out.body.runs)) throw new DoorReadError(ACTION_FAILED, 502);
        return [out.body];
      }
      const rows = flattenRecords(out.body);
      if (!rows) throw new DoorReadError(ACTION_FAILED, 502);
      const b = isObject(out.body) ? out.body : {};
      return withMeta(rows, {
        ...(typeof b.total === "number" ? { total: b.total } : {}),
        ...(typeof b.total_at_least === "number" ? { atLeast: b.total_at_least } : {}),
        names: answerNames(b),
      });
    },

    async run(action: string, args?: Record<string, unknown>, runOpts?: RunOptions): Promise<ActionResult> {
      // A write is a verb of an object, or an action that the package declares.
      let id: string | undefined;
      if (WRITE_ACTION.test(action)) id = verbs[action];
      else if (declared.has(action)) id = action;
      if (!id) return { ok: false, message: WRITE_ACTION.test(action) ? NOT_DECLARED_SENTENCE : NOT_OPEN_SENTENCE };
      try {
        // STU-CF-R3: a screen passes a bare row or {id, ...fields}. The server takes {data}, {id, data} and {id}.
        const out = await post(id, writeBody(action, args), runOpts?.view);
        return mapAnswer(out.status, out.body, out.wait);
      } catch {
        return { ok: false, message: ACTION_FAILED };
      }
    },

    // STU-L1c D3. The ask of a custom screen. The query holds `ask=1`, so the BFF signs no proof
    // (D1), and the gateway opens one card and runs nothing.
    async ask(action: string, args?: Record<string, unknown>): Promise<AskAnswer> {
      if (!isAskAction(action)) return { ok: false, message: NOT_OPEN_SENTENCE, status: 0 };
      const id = verbs[action];
      if (!id) return { ok: false, message: NOT_DECLARED_SENTENCE, status: 0 };
      try {
        const out = await post(id, writeBody(action, args), undefined, "ask=1");
        if (out.status === 202) {
          const b = isObject(out.body) ? out.body : {};
          if (typeof b.request_id !== "string" || !REQUEST_ID.test(b.request_id)) {
            return { ok: false, message: ACTION_FAILED, status: 202 };
          }
          return { state: "awaiting", requestId: b.request_id, expiresAt: typeof b.expires_at === "string" ? b.expires_at : null };
        }
        return doorAnswer(out.status, out.body, out.wait);
      } catch {
        return { ok: false, message: ACTION_FAILED, status: 0 };
      }
    },

    // STU-L1c D3. The spend of one approved request. No body: the gateway reads none, and runs the
    // call that it stored at the ask.
    async spend(action: string, requestId: string): Promise<DoorAnswer> {
      if (!isAskAction(action)) return { ok: false, message: NOT_OPEN_SENTENCE, status: 0 };
      const id = verbs[action];
      if (!id) return { ok: false, message: NOT_DECLARED_SENTENCE, status: 0 };
      if (typeof requestId !== "string" || !REQUEST_ID.test(requestId)) return { ok: false, message: ACTION_FAILED, status: 0 };
      try {
        const out = await post(id, null, undefined, `request_id=${requestId}`);
        return doorAnswer(out.status, out.body, out.wait);
      } catch {
        return { ok: false, message: ACTION_FAILED, status: 0 };
      }
    },
  };
}

/**
 * STU-I11b. The one MCP read of a draft, as `_USES_RE` of `acb_common/studio_manifest.py` names it:
 * `mcp:<server>.<tool>`. The server is `MCP_SERVER_NAME`, and the tool is `MCP_TOOL_NAME`.
 */
const MCP_READ = /^mcp:[a-z0-9][a-z0-9-]{0,48}[a-z0-9]\.[A-Za-z0-9_][A-Za-z0-9_-]{0,63}$/;

export interface LivePreviewDoorOptions {
  /** The package uuid. */
  packageId: string;
  /** The `actions` of the draft. Only a plain action whose `uses` is the MCP read opens the read. */
  actions: readonly DeclaredAction[] | undefined;
  /** The refusing door of the app pane. It takes every other read and every run. */
  base: StudioDataDoor;
  /** Called once for each read that the gateway answers with `live_from`, with the server key. */
  onLive: (server: string) => void;
  /**
   * Called once for each read that went to the network and gave no live answer: an empty read or a
   * thrown one, with the server of the source. A read that never went to the network does not call it.
   */
  onNotLive?: (server: string) => void;
  /** For a test. Default: the global `fetch`. */
  fetchImpl?: typeof fetch;
}

/**
 * STU-I11b. The door of the app pane of the Studio IDE when the working copy is the stored draft.
 *
 * ⚠️ THE ONE EXCEPTION. The app pane sends nothing, with one exception: a `read` whose source is
 * `mcp:<server>.<tool>`, when the draft declares a plain action (no `set`) with exactly that `uses`.
 * That read posts to the action route with `?preview=1`, so the gateway runs the live read of I11a
 * (class A, behind `STUDIO_LIVE_PREVIEW_ORGS`) and writes nothing. The BFF signs a proof for EVERY
 * POST to the action route, and a POST with no `preview=1` is a real write. So the URL ALWAYS holds
 * `preview=1`. Every other read, every `run`, and each `object:`, `integration:`, `logic:`,
 * `workflow:` and `manifest:` source goes to `base`. The door has no `ask` and no `spend`.
 *
 * A 200 with `live_from.server` gives ONE row `{result, truncated}` and calls `onLive`. A 200 with
 * no `live_from` (a simulated answer) and a 403 `source_not_open` (the flag off) give no row. Each
 * other status throws a `DoorReadError` with the plain sentence of `mapAnswer`.
 */
export function createLivePreviewDoor(opts: LivePreviewDoorOptions): StudioDataDoor {
  const { base } = opts;
  const fetchImpl: typeof fetch = opts.fetchImpl ?? ((...a: Parameters<typeof fetch>) => fetch(...a));
  const ids = new Map<string, string>();
  for (const a of opts.actions ?? []) {
    if (!a || typeof a.id !== "string" || typeof a.uses !== "string") continue;
    if (a.set !== undefined && a.set !== null) continue;
    if (!ACTION_ID.test(a.id) || !MCP_READ.test(a.uses)) continue;
    if (!ids.has(a.uses)) ids.set(a.uses, a.id);
  }
  const open = PACKAGE_ID.test(opts.packageId);

  return {
    scope: `${base.scope}:live`,
    sample: true,
    vet: base.vet,

    async read(source: StudioSource): Promise<Row[]> {
      const action = source?.action;
      const id = open && typeof action === "string" && MCP_READ.test(action) ? ids.get(action) : undefined;
      if (!id) return base.read(source);
      // `MCP_READ` holds the shape, so the server is the part between `mcp:` and the first dot.
      const server = (action as string).slice(4).split(".")[0];
      try {
        const rows = await liveRead(source, id);
        if (rows.length === 0) opts.onNotLive?.(server);
        return rows;
      } catch (e) {
        opts.onNotLive?.(server);
        throw e;
      }
    },

    run(action: string, args?: Record<string, unknown>, runOpts?: RunOptions): Promise<ActionResult> {
      return base.run(action, args, runOpts);
    },
  };

  async function liveRead(source: StudioSource, id: string): Promise<Row[]> {
    let status: number;
    let body: unknown;
    let wait: string | null;
    try {
      const res = await fetchImpl(actionUrl(opts.packageId, id) + "?preview=1", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify(source.args ?? {}),
      });
      status = res.status;
      body = await res.json().catch(() => ({}));
      wait = res.headers?.get?.("Retry-After") ?? null;
    } catch {
      throw new DoorReadError(ACTION_FAILED, 0);
    }
    if (status >= 200 && status < 300) {
      const from = isObject(body) && isObject(body.live_from) ? body.live_from.server : undefined;
      if (!isObject(body) || typeof from !== "string") return [];
      // The gateway resolves the stored draft. A server that is not the server of the source is no answer.
      if (from !== (source.action as string).slice(4).split(".")[0]) return [];
      opts.onLive(from);
      return [{ result: body.result, truncated: body.truncated === true }];
    }
    if (status === 403 && detailOf(body).code === "source_not_open") return [];
    throw new DoorReadError(mapAnswer(status, body, wait).message ?? ACTION_FAILED, status);
  }
}

/**
 * Keep one door while the actions stay the same (STU-D2b fix round 1, P2-B). A page
 * reads the package again on focus, and the read gives a new object each time. A new
 * door would reset the edit store and the delete flow, so the door is keyed on the
 * package id and the text of the actions.
 */
export function createDoorKeeper(
  make: (opts: RealDoorOptions) => StudioDataDoor = createRealDoor,
): (packageId: string, actions: readonly DeclaredAction[] | undefined) => StudioDataDoor {
  let key = "";
  let door: StudioDataDoor | null = null;
  return (packageId, actions) => {
    const next = `${packageId}\u0000${JSON.stringify(actions ?? [])}`;
    if (door === null || next !== key) {
      door = make({ packageId, actions });
      key = next;
    }
    return door;
  };
}

// --- the package routes (GET only) -----------------------------------------

export interface PackageSummary {
  id: string;
  name: string;
  status: string;
  live_version: number | null;
  /** The last change, as the gateway writes it. Null when the answer has none. */
  updated_at: string | null;
  /** The purpose of the app, as its manifest says it. Empty when the answer has none. */
  description?: string;
  /** The stamp of the app logo (STU-LOGO), or "" for none. */
  logo?: string;
}

export interface ObjectRow {
  id: string;
  name: string;
  label: string | null;
  fields: Array<{
    key: string; type: string; label: string | null; required: boolean; many: boolean;
    options: string[] | null; to: string | null; hot: boolean;
    // STU-C14: the bounds of a rating, the units of a quantity, the format of a barcode.
    min?: number | null; max?: number | null; units?: string[] | null; format?: string | null;
    // STU-C15a: the parts of an autonumber.
    prefix?: string | null; pad?: number | null; reset?: string | null;
    // STU-C23a: the code system of a coded field.
    system?: string | null;
    // STU-C24a: the ranges and conversions of a quantity.
    normal?: { low?: string | null; high?: string | null } | null;
    critical?: { low?: string | null; high?: string | null } | null;
    conversions?: Array<{ from: string; to: string; factor: string }> | null;
    /** C13. A lines relation names the field of its line object that points back. */
    lines?: string | null;
  }>;
  rules: Array<Record<string, unknown>>;
  /** STU-AF5c. The record page of the manifest object (`RecordDef`). The store row has none, so `getPackage` copies it. */
  record?: { tabs?: unknown[] } | null;
  /** STU-D22b-2. The parent of a notes object (D22b-1). The store row has none, so `getPackage` copies it. */
  notes_of?: string | null;
}

/**
 * Who reads the package (J2a). `owner` is the member who owns it. `viewer` is a member
 * who reads the installed version of an app that another member owns. A viewer
 * writes nothing, deletes nothing and opens no IDE.
 */
export type PackageAccess = "owner" | "viewer";

export interface PackageDetail {
  id: string;
  name: string;
  access: PackageAccess;
  actions: DeclaredAction[];
  objects: ObjectRow[];
  /** The views and the pages of the manifest (AF-1). Empty when the manifest has none. */
  views: ViewDef[];
  pages: PageDef[];
  /** The rail of the manifest (AF-2a). Empty when the manifest has none. */
  nav: NavSection[];
  /** The `access` of each object of the manifest, by object name (C8a). Absent when the answer has none. */
  objectAccess?: Record<string, Record<string, unknown>[] | null>;
  /**
   * REL-R4c-3. The names of ALL the objects that the manifest declares: the draft for the owner, the
   * installed version for a viewer. It is the twin of `_declared_objects` in `invoke.py`, so a bare
   * `task`, `person` or `project` that it does not hold is a core target (`coreKindOf`). `objects`
   * is not the same: it holds the published rows. Absent: the form keeps the id box of such a target.
   */
  objectNames?: string[];
  /** STU-UX-1. The line that the manifest states for the app (`purpose`). Absent when it has none. */
  purpose?: string;
  /**
   * LOOK-4c-2. The `manifest_hash` of the draft that this answer holds, for the owner only. A viewer
   * answer names the hash of the installed version, which is no draft, so it stays out.
   */
  draftHash?: string;
  /**
   * STU-CF-R3. The draft manifest as the gateway sent it, for the owner only. The draft check reads the objects, their
   * `samples` and the action ids from it, so it draws a screen on the same rows as the app pane. A viewer's answer has none.
   */
  manifest?: unknown;
}

/** A `manifest_hash`: 64 hexadecimal digits. */
export const MANIFEST_HASH = /^[0-9a-f]{64}$/;

/**
 * The access of a package answer. The owner's answer names no `access`. Each other
 * value reads as a viewer, so an answer that this page does not know offers no write.
 */
export function packageAccess(pkg: Record<string, unknown>): PackageAccess {
  return pkg.access === undefined || pkg.access === "owner" ? "owner" : "viewer";
}

/** The studio is off for this org (404 on each route), or the member is out. */
export const STUDIO_OFF = "studio_off";
export class StudioOff extends Error {
  constructor() { super(STUDIO_OFF); }
}

/**
 * A package route answered with a status that is not 2xx and not 404. The message
 * stays the plain sentence, and `status` lets a caller tell a refusal (401, 403)
 * from a fault (STU-F5a: the records card draws no card on a 403).
 */
export class PackageReadError extends Error {
  constructor(message: string, readonly status: number) {
    super(message);
    this.name = "PackageReadError";
  }
}

async function getJson(url: string, fetchImpl: typeof fetch = fetch): Promise<unknown> {
  const res = await fetchImpl(url);
  if (res.status === 404) throw new StudioOff();
  if (!res.ok) throw new PackageReadError(ACTION_FAILED, res.status);
  return res.json().catch(() => ({}));
}

// The key rule of the live doors lives in `./liveKey` (no import, so the shell
// can reach it through `lib/assistantWrites.ts`). It stays exported from here.
export { isLiveDoorKey } from "./liveKey";

export async function listPackages(fetchImpl: typeof fetch = fetch): Promise<PackageSummary[]> {
  const body = await getJson("/api/studio/packages", fetchImpl);
  const raw = isObject(body) && Array.isArray(body.packages) ? body.packages : [];
  return raw.filter(isObject).map((p) => ({
    id: String(p.id), name: String(p.name ?? ""), status: String(p.status ?? ""),
    live_version: typeof p.live_version === "number" ? p.live_version : null,
    updated_at: typeof p.updated_at === "string" ? p.updated_at : null,
    description: typeof p.description === "string" ? p.description : "",
    logo: typeof p.logo === "string" ? p.logo : "",
  }));
}

/** One package in the admin view (J4). The gateway names the owner, and holds no manifest and no reason text. */
export interface OrgPackage extends PackageSummary {
  owner_email: string;
  mine: boolean;
  /** Action calls through the door. It is not a workflow run. */
  action_calls: number;
  /** True when the count stopped at its cap, so the real number is larger. */
  action_calls_capped: boolean;
  last_error: { action: string | null; outcome: string; at: string | null } | null;
}

/** The answer of `GET /api/studio/packages?scope=org`. `admin` is the gateway's word, never a guess. */
export interface OrgPackages {
  admin: boolean;
  packages: OrgPackage[];
  truncated: boolean;
}

/** The admin view. A caller without the right gets `admin: false` and their own packages, so the UI shows no view. */
export async function listOrgPackages(fetchImpl: typeof fetch = fetch): Promise<OrgPackages> {
  const body = await getJson("/api/studio/packages?scope=org", fetchImpl);
  const o = isObject(body) ? body : {};
  const raw = Array.isArray(o.packages) ? o.packages : [];
  const admin = o.admin === true;
  const packages = !admin ? [] : raw.filter(isObject).map((p): OrgPackage => {
    const e = isObject(p.last_error) ? p.last_error : null;
    return {
      id: String(p.id), name: String(p.name ?? ""), status: String(p.status ?? ""),
      live_version: typeof p.live_version === "number" ? p.live_version : null,
      updated_at: typeof p.updated_at === "string" ? p.updated_at : null,
      description: typeof p.description === "string" ? p.description : "",
      owner_email: String(p.owner_email ?? ""), mine: p.mine === true,
      action_calls: typeof p.action_calls === "number" ? p.action_calls : 0,
      action_calls_capped: p.action_calls_capped === true,
      last_error: e && typeof e.outcome === "string"
        ? { action: typeof e.action === "string" ? e.action : null, outcome: e.outcome, at: typeof e.at === "string" ? e.at : null }
        : null,
    };
  });
  return { admin, packages, truncated: admin && o.truncated === true };
}

export async function getPackage(id: string, fetchImpl: typeof fetch = fetch): Promise<PackageDetail> {
  if (!PACKAGE_ID.test(id)) throw new StudioOff();
  const body = await getJson(`/api/studio/packages/${id}`, fetchImpl);
  const pkg = isObject(body) && isObject(body.package) ? body.package : {};
  const objects = isObject(body) && Array.isArray(body.objects) ? (body.objects.filter(isObject) as unknown as ObjectRow[]) : [];
  const access = packageAccess(pkg);
  const detail = manifestDetail(id, String(pkg.name ?? ""), access, pkg.manifest, objects);
  // LOOK-4c-2: the owner's frame names the hash of its manifest. The draft pane (ONE-2) mounts no probe.
  const hash = access === "owner" && typeof pkg.manifest_hash === "string" && MANIFEST_HASH.test(pkg.manifest_hash)
    ? pkg.manifest_hash : null;
  const withHash = hash ? { ...detail, draftHash: hash } : detail;
  return access === "owner" && pkg.manifest !== undefined ? { ...withHash, manifest: pkg.manifest } : withHash;
}

/**
 * The detail of a package from its manifest and its object rows. Pure. `getPackage` gives the rows of
 * the store. The app pane of the Studio IDE (ONE-2, `lib/studio/draftFrame.ts`) gives rows that it
 * makes from the DRAFT manifest, so both read the manifest the same way.
 */
export function manifestDetail(
  id: string, name: string, access: PackageAccess, raw: unknown, objects: readonly ObjectRow[],
): PackageDetail {
  const manifest = isObject(raw) ? raw : {};
  const actions = Array.isArray(manifest.actions) ? (manifest.actions.filter(isObject) as unknown as DeclaredAction[]) : [];
  const views = Array.isArray(manifest.views) ? (manifest.views.filter(isObject) as unknown as ViewDef[]) : [];
  const pages = Array.isArray(manifest.pages) ? (manifest.pages.filter(isObject) as unknown as PageDef[]) : [];
  const nav = Array.isArray(manifest.nav) ? (manifest.nav.filter(isObject) as unknown as NavSection[]) : [];
  const objectAccess: Record<string, Record<string, unknown>[] | null> = {};
  const records = new Map<string, NonNullable<ObjectRow["record"]>>();
  const notesOf = new Map<string, string>();
  const objectNames: string[] = [];
  for (const o of Array.isArray(manifest.objects) ? manifest.objects.filter(isObject) : []) {
    if (typeof o.name !== "string") continue;
    objectAccess[o.name] = Array.isArray(o.access) ? o.access.filter(isObject) : null;
    objectNames.push(o.name);
    if (isObject(o.record)) records.set(o.name, o.record as NonNullable<ObjectRow["record"]>);
    if (typeof o.notes_of === "string" && o.notes_of) notesOf.set(o.name, o.notes_of);
  }
  // STU-AF5c: the record page reads `record` from the row, so the manifest's value goes on it by name.
  // STU-D22b-2: the same for `notes_of`, so the Activity tab finds the comments of a record.
  const rows = objects.map((row) => {
    const record = records.get(row.name);
    const notes = notesOf.get(row.name);
    return record || notes ? { ...row, ...(record ? { record } : {}), ...(notes ? { notes_of: notes } : {}) } : row;
  });
  const purpose = typeof manifest.purpose === "string" && manifest.purpose.trim() ? manifest.purpose.trim() : undefined;
  return { id, name, access, actions, objects: rows, views, pages, nav, objectAccess, objectNames, ...(purpose ? { purpose } : {}) };
}

/**
 * LOOK-4c-2. One `PUT /packages/{id}/layout-report` of `{based_on, report}`. It never throws and
 * never retries, and no caller shows the answer. A bad id, a bad hash or a body over the cap sends
 * nothing.
 */
export async function sendLayoutReport(
  id: string, basedOn: string, report: LayoutReport, fetchImpl: typeof fetch = fetch,
): Promise<"stored" | "skipped" | "failed"> {
  if (!PACKAGE_ID.test(id) || !MANIFEST_HASH.test(basedOn)) return "skipped";
  const body = JSON.stringify({ based_on: basedOn, report: capReport(report) });
  if (new TextEncoder().encode(body).length > MAX_REPORT_BODY_BYTES) return "skipped";
  try {
    const res = await fetchImpl(`/api/studio/packages/${id}/layout-report`, {
      method: "PUT", headers: { "Content-Type": "application/json" }, body,
    });
    return res.ok ? "stored" : "failed";
  } catch {
    return "failed";
  }
}
