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
 *    action id of that manifest. A later publish can re-point an id at a write, and the
 *    page does not know until it reads the package again. A draft cannot (STU-RUN-2, task
 *    6019): the gateway runs the published version, for the owner too.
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
 * 6. The core reads (BRAIN-8b): `isCoreRead` of `doorVet.ts` names the ten reads of CRM records and tasks,
 *    and guard 1 lets them pass too. The door refuses the keys `id` and `data` in their arguments with no
 *    network call (`coreBody`), so a re-pointed id cannot match a write.
 * 7. The exports of another app (BRAIN-9b): `isExportRead` of `doorVet.ts` names the list and the get, and guard 1 lets
 *    them pass too. A get sends exactly `{id, read: true}`, the marker of guard 2. A list sends only the keys of
 *    `EXPORT_LIST_KEYS`. The door sends nothing when the arguments hold any other key (`exportBody`). Fence:
 *    `realDoor.exportReads.test.ts`.
 *
 * 8. The connection reads (CONN-1, task 7421): `isConnectionRead` of `doorVet.ts` names `mcp:<server>.<tool>`, and guard 1
 *    lets it pass too. The arguments are free, because the tool names them, so their keys cannot be checked. The door
 *    ALWAYS sends `?connection=1`, and with it the gateway runs an `mcp:` action and no other. So a re-pointed id cannot
 *    write. The answer names its server, and an answer of another server is a fault. Fence:
 *    `realDoor.connectionReads.test.ts`, and `test_studio_connection_reads_r8.py` for the gateway half. The door sends
 *    nothing while the package answer does not say that the org reads connections (`connectionReads`).
 *    CONN-3 (task 7440): `isApiRead` names `integration:<name>.<op>`, a read of an "Add API" connection, and it takes the
 *    same path with the same mark. The answer names `api:<name>`. Fence: `realDoor.apiReads.test.ts`.
 *
 * A page reads on mount, on focus and on refresh, and none of those may write.
 * Fence: `realDoor.test.ts`.
 *
 * STU-FILE Q6 (task 5774). Three file methods, which only the PARENT page calls:
 *  - `upload(object, field, file)` posts the bytes of one picked file to the upload route, as
 *    `application/octet-stream`, with the name in the query. The BFF signs no proof for it.
 *  - `file(ref)` reads the serve route. It refuses an answer with no `Content-Disposition`, and a file past
 *    `MAX_FILE_BYTES`: it checks `Content-Length` first, and it stops a read that goes past the cap.
 *  - `fileUrl(ref)` gives the serve URL.
 * `fileRef.ts` checks each part against its grammar and builds each path. This file builds none.
 * The door still has no Gallery address. `writeBody` refuses a write that holds bytes.
 *
 * STU-MAPS MAPS-2 D6 (task 6250): `route(request)` posts one road route to `/api/maps/route` (`fetchRoute`). It is
 * the one door that asks the route service. The live preview door passes the sample route of its base door.
 * MAPS-3b D5 (task 6452): `place(request)` posts one place lookup to `/api/maps/place` (`fetchPlace`) in the same way.
 *
 * ⚠️ A refusal never shows the raw text of an error. The member reads one of
 * the sentences below.
 *
 * Pure of React, so a test drives it in the node environment.
 */
import { fetchPlace, fetchRoute } from "@/lib/maps/host";
import type { PlaceDoor } from "@/lib/maps/place";
import type { RouteDoor } from "@/lib/maps/route";
import type { PlaceAnswer, PlaceRequest, RouteRequest, RouteResult } from "@/lib/maps/types";
import { type HostSentence, READ_ONLY_SENTENCE, WAITING_SENTENCE } from "./doorWords";
import { type MemberCan, parseCan } from "./memberCan";
import {
  type ActionResult, type AskAnswer, type DoorAnswer, type Row, type RunOptions, type StudioDataDoor, type StudioSource,
  isClickAction,
  withMeta, withRecordMeta,
  ASSET_NAME, type AssetBytes,
} from "./dataDoor";
import { capReport, MAX_REPORT_BODY_BYTES, type LayoutReport } from "./layoutReport";
import type { NavSection, PageDef, ViewDef } from "./manifest";
import { ACTION_FAILED } from "./TypedActionButton";
import { connectionServer, isApiRead, isCompanyRead, isConnectionFault, isConnectionRead, isCoreRead, isCoreWrite, isExportRead, unknownActionMessage } from "./doorVet";
import { UNSURE_SENTENCE } from "./screenMemberWords";
import { BytesInWriteError, holdsBytes, writeBody } from "./outsideKit/writeBody";
import {
  FILE_TOO_LARGE_TO_READ, FileRefError, MAX_FILE_BYTES, NOT_A_FILE, UUID_PART, dispositionName, servePath, uploadPath,
  type FileBytes, type FileRef, type UploadedFile,
} from "./fileRef";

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
 * class A door op, which runs with no proof and no card. BRAIN-8c adds the two core writes by their exact
 * names ({@link isCoreWrite}), and no other door op.
 */
const ASK_ACTION = /^object:[a-z][a-z0-9_]{0,47}\.(?:create|update|delete)$/;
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
export { READ_ONLY_SENTENCE, WAITING_SENTENCE };
export const GONE_SENTENCE = "That record is gone. Reload the list.";
/**
 * STU-FILE-12 (task 6454). The 404 of `door.file` and `door.download`. The serve route gives ONE 404 body for a file
 * that is gone and for a file that this member may not open (`routes/studio/files.py`), so the sentence names both.
 * The record sentence above was false here: the record is there, and only the file is not.
 */
export const FILE_GONE_SENTENCE = "You cannot open this file. It is gone, or you do not have access to it. Reload the page.";
export const UNPUBLISHED_SENTENCE = "This package has no such object yet. Publish the package first.";
export const SIGN_IN_SENTENCE = "Your session ended. Sign in again.";
/** BRAIN-8b. The 403 of a core read: the CRM or Projects does not open its records to this member. */
export const CORE_DENIED_SENTENCE = "You do not have access to these records. Ask an admin of your workspace for access.";
/** BRAIN-8b. The arguments of a core read hold a key of a write. */
export const CORE_ARGS_SENTENCE = "This screen asks for these records in a way that is not open. Ask Mira to fix the screen.";

/**
 * BRAIN-9b. The 404 of a read of an export of another app. The door gives ONE 404 for each miss (no install, a paused or
 * an archived app, no export, no such record), so the sentence names no cause.
 */
export const EXPORT_GONE_SENTENCE = "You cannot open these records. They are gone, or you do not have access to them.";

/** BRAIN-8c. The arguments of a core write hold a key or a value that is not open. */
export const CORE_WRITE_ARGS_SENTENCE = "This change holds a value that cannot be saved. Check the values, or ask Mira to fix the screen.";

/**
 * What a failed read means for the member, from the sentence of `mapAnswer` (a cached read keeps
 * the sentence only). A 401 is `sign-in`. A 403 is `forbidden`. Any other failure is `null`.
 */
export function refusalOf(message: string | null | undefined): "sign-in" | "forbidden" | null {
  if (message === SIGN_IN_SENTENCE) return "sign-in";
  if (message === NOT_OPEN_SENTENCE || message === NOT_DECLARED_SENTENCE || message === READ_ONLY_SENTENCE
    || message === CORE_DENIED_SENTENCE) return "forbidden";
  return null;
}

/** Does `source` name a read? The only test the guard makes. */
export function isReadSource(action: unknown): action is string {
  return typeof action === "string"
    && (READ_SOURCE.test(action) || isCoreRead(action) || isExportRead(action) || isCompanyRead(action));
}

/** One action that the manifest of the package declares. */
export interface DeclaredAction {
  id: string;
  uses: string;
  /**
   * CONN-3. True when the manifest names the "Add API" connection that `uses` reads (`manifestDetail`). A tool of a
   * workflow has the same shape, `integration:<name>.<op>`, and no such connection. So without this mark it is no read.
   */
  apiRead?: true;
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
    if (!isReadSource(a.uses) && !WRITE_ACTION.test(a.uses) && !isCoreWrite(a.uses)) continue;
    if (!(a.uses in out)) out[a.uses] = a.id;
  }
  return out;
}

/**
 * J2a. The actions that a viewer may use: the reads only. A core read is one (BRAIN-8b), and so is a read of an
 * export of another app (BRAIN-9b), and of a connected server (CONN-1). A page
 * builds the door of a viewer from them, so a write of a viewer never reaches the
 * network, and the blocks offer no edit.
 */
export function readActions(actions: readonly DeclaredAction[] | undefined): DeclaredAction[] {
  return (actions ?? []).filter((a) => !!a && isDeclaredRead(a));
}

/** CONN-3. Does the declared action *a* read? A tool of a workflow with the shape of an API read does not. */
function isDeclaredRead(a: DeclaredAction): boolean {
  return isReadSource(a.uses) && (!isApiRead(a.uses) || a.apiRead === true);
}

/** CONN-1 and CONN-3. Does the declared action *a* read a connection of the company? */
export function readsCompany(a: DeclaredAction): boolean {
  return isConnectionRead(a.uses) || (isApiRead(a.uses) && a.apiRead === true);
}

/**
 * BRAIN-8c. The actions of the door of a viewer: the reads, and the core writes. A core write is never a write of
 * the app's own store, and it runs only after an approval card, with the access of the viewer (owner answer of
 * 2026-12-23, task 6612). A write of an object stays out, so a viewer still changes no record of the app.
 */
export function viewerActions(actions: readonly DeclaredAction[] | undefined): DeclaredAction[] {
  return (actions ?? []).filter((a) => !!a && (isDeclaredRead(a) || isCoreWrite(a.uses)));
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
 * Task 6781. The `files` of a get or a list answer: `{id: {name, mime}}`, or undefined. An entry with another shape
 * is dropped.
 */
export function answerFiles(answer: unknown): Record<string, { name: string; mime: string }> | undefined {
  if (!isObject(answer) || !isObject(answer.files)) return undefined;
  const out: Record<string, { name: string; mime: string }> = {};
  for (const [id, f] of Object.entries(answer.files)) {
    if (UUID_PART.test(id) && isObject(f) && typeof f.name === "string" && typeof f.mime === "string") {
      out[id] = { name: f.name, mime: f.mime };
    }
  }
  return out;
}

/**
 * REL-R1. The `names` of a get or a list answer, as `{id: title or null}`, or undefined.
 * An entry that is not text or null is dropped, so a block never reads a wrong type.
 */
export function answerNames(answer: unknown): Record<string, string | null> | undefined {
  const files = answerFiles(answer);
  if (!isObject(answer) || (!isObject(answer.names) && !files)) return undefined;
  // Task 6781: a file name goes in the same map, so each block that names a link names a file too. Both keys are UUIDs.
  const out: Record<string, string | null> = Object.fromEntries(Object.entries(files ?? {}).map(([id, f]) => [id, f.name]));
  for (const [id, title] of Object.entries(isObject(answer.names) ? answer.names : {})) {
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

/** BRAIN-8b. The most rows of one page of a core read: `MAX_ROWS` of `routes/studio/door_op.py`. */
export const CORE_PAGE = 50;
/** BRAIN-8b. A screen asks for more rows than one page of the door holds. */
export const CORE_PAGE_SENTENCE = `One page holds at most ${CORE_PAGE} rows. Ask Mira to fix the screen.`;
/** BRAIN-8b. The rows of the page are over the byte cap of one answer, and no smaller page of the door has them all. */
export const CORE_BIG_SENTENCE = "These records are too large to show together. Ask Mira to show fewer on one page.";
/** BRAIN-8b. The values of `near` that run no near pass: `_NEAR_WORDS` of `routes/crm/records.py`. */
const NEAR_OFF: ReadonlySet<string> = new Set(["", "false", "0", "no", "off"]);
/** BRAIN-8b. The most reads that put one cut page together. */
export const CORE_PARTS = 5;

/**
 * BRAIN-8b. The body of a core read, or null when the arguments hold a key of a write (`id`, `data`).
 * A write of an object takes exactly `{data}`, `{id, data}` or `{id}`, so this body never matches one.
 */
export function coreBody(args: Record<string, unknown> | undefined): Record<string, unknown> | null {
  const out = { ...(args ?? {}) };
  return "id" in out || "data" in out ? null : out;
}

/** BRAIN-9b. The keys of a list of an export: `LIST_INPUT_KEYS` of `gateway/routes/studio/invoke.py`. */
export const EXPORT_LIST_KEYS: readonly string[] = ["filter", "sort", "limit", "offset"];
/** BRAIN-9b. The most rows of one page of an export: `PAGE_MAX` of `acb_common/paging.py`. The door gives 25 by default. */
export const EXPORT_PAGE = 100;
/** BRAIN-9b. A screen asks for more rows than one page of an export holds. */
export const EXPORT_PAGE_SENTENCE = `One page holds at most ${EXPORT_PAGE} rows. Ask Mira to fix the screen.`;

/**
 * BRAIN-9b. The body of a read of an export, or null when the arguments hold a key that the read does not take. A get
 * is exactly `{id, read: true}`. ⚠️ `{id}` alone is the body of a delete, so the marker stops an old tab whose action id
 * now names one.
 */
export function exportBody(action: string, args: Record<string, unknown> | undefined): Record<string, unknown> | null {
  const given = args ?? {};
  if (action.endsWith(".get")) {
    return typeof given.id === "string" && Object.keys(given).length === 1 ? { id: given.id, read: true } : null;
  }
  return Object.keys(given).every((k) => EXPORT_LIST_KEYS.includes(k)) ? { ...given } : null;
}

/** BRAIN-8b. The rows of the `rows` list of a CRM or a Projects answer, or null. */
export function coreRows(result: unknown): Row[] | null {
  if (!isObject(result) || !Array.isArray(result.rows)) return null;
  return result.rows.filter((r): r is Row => isObject(r) && typeof r.id === "string");
}

/**
 * BRAIN-8b. The smaller pages that hold the same rows as page `page` of `size` rows, when `fits` rows fit in
 * one answer. The part size divides `size`, so the paging of the screen stays as the screen counts it. Null
 * when more than `CORE_PARTS` reads are necessary.
 */
export function corePages(page: number, size: number, fits: number): { size: number; pages: number[] } | null {
  let part = Math.min(size, Math.floor(fits));
  while (part > 1 && size % part !== 0) part -= 1;
  const count = size / part;
  if (!(part >= 1) || part >= size || count > CORE_PARTS) return null;
  return { size: part, pages: Array.from({ length: count }, (_, i) => (page - 1) * count + 1 + i) };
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

/**
 * STU-FILE Q2 and Q5. The codes of a refused upload whose `message` the member reads as the gateway wrote
 * it. Each sentence is a constant of the route that names the limit and the next step, and no value.
 * `too_many_staged` is the cap on files picked and not saved (PR 4249). Without it the member read a general
 * sentence (task 6454).
 */
const UPLOAD_OWN_CODES: ReadonlySet<string> = new Set([
  "file_too_large", "file_type", "file_invalid", "field_invalid", "files_off", "store_unavailable",
  "residency_refused", "storage_quota_exhausted", "access_denied", "package_paused", "upload_rate",
  "too_many_staged",
]);

/** STU-FILE Q2. The sentence of a refused upload: the own sentence of the route, else the door words. */
export function uploadRefusal(status: number, body: unknown, retryAfter?: string | null): string {
  const d = detailOf(body);
  if (typeof d.code === "string" && UPLOAD_OWN_CODES.has(d.code) && text(d.message)) return d.message as string;
  return mapAnswer(status, body, retryAfter).message ?? ACTION_FAILED;
}

/** Read at most `cap` bytes of an answer. A longer answer throws, and the rest is never read. */
async function boundedBytes(res: Response, cap: number): Promise<ArrayBuffer> {
  const reader = res.body?.getReader?.();
  if (!reader) {
    const whole = await res.arrayBuffer();
    if (whole.byteLength > cap) throw new DoorReadError(FILE_TOO_LARGE_TO_READ, 413);
    return whole;
  }
  const parts: Uint8Array[] = [];
  let total = 0;
  for (;;) {
    const { done, value } = await reader.read();
    if (done) break;
    total += value.byteLength;
    if (total > cap) {
      await reader.cancel().catch(() => undefined);
      throw new DoorReadError(FILE_TOO_LARGE_TO_READ, 413);
    }
    parts.push(value);
  }
  const out = new Uint8Array(total);
  let at = 0;
  for (const p of parts) {
    out.set(p, at);
    at += p.byteLength;
  }
  return out.buffer;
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

/** CONN-1. The query of each connection read (guard 8 of the file header): `connection_read.MARKER` of the gateway. */
export const CONNECTION_QUERY = "connection=1";

/**
 * CONN-1. The sentence of a connection read that gave no answer. The gateway writes one plain sentence for each cause
 * (`routes/studio/connection_read.py`), and it names the connection and who can act. So these codes show it as it came.
 * Each other code keeps the sentence of `mapAnswer`: `source_not_open` is the switch that is off.
 */
export function connectionRefusal(status: number, body: unknown, retryAfter?: string | null): string {
  const d = detailOf(body);
  const own = d.code === "needs_connection" || d.code === "connection_not_open" || isConnectionFault(d.code);
  return (own ? text(d.message) : undefined) ?? mapAnswer(status, body, retryAfter).message ?? ACTION_FAILED;
}

export interface RealDoorOptions {
  /** The package uuid. */
  packageId: string;
  /** The `actions` of the package manifest. */
  actions: readonly DeclaredAction[] | undefined;
  /** For a test. Default: the global `fetch`. */
  fetchImpl?: typeof fetch;
  /**
   * STU-LAND (task 5554, review P0a of PR 4156): the code-first fact of the org. On, a write sends the body
   * shape of `writeBody` ({data}, {id, data} or {id}). Off, it sends the arguments as they came, as on main.
   */
  codeFirst?: boolean;
  /**
   * CONN-1. True when the package answer says that the org reads connections (`PackageDetail.connectionReads`). Not
   * true, the door sends nothing for an `mcp:` source or for a read of an API (CONN-3), as before CONN-1. The gateway still decides each read.
   */
  connectionReads?: boolean;
}

/** The URL of one declared action of a package, through the BFF. */
export function actionUrl(packageId: string, actionId: string): string {
  return `/api/studio/apps/${packageId}/actions/${actionId}`;
}

/** STU-ART. The most bytes of one stored graphic (`gateway/studio/art.py` MAX_ASSET_BYTES). */
export const MAX_ASSET_BYTES = 600_000;

/** STU-ART. The bytes of one graphic through the BFF, or null when the app has none of that name. */
async function readAsset(
  fetchImpl: typeof fetch, packageId: string, name: string, view: "draft" | "live",
): Promise<AssetBytes | null> {
  if (!ASSET_NAME.test(name)) return null;
  let res: Response;
  try {
    res = await fetchImpl(`/api/studio/packages/${packageId}/assets/${name}?view=${view}`, { method: "GET" });
  } catch {
    throw new DoorReadError(ACTION_FAILED, 0);
  }
  if (res.status === 404) return null;
  if (!res.ok) throw new DoorReadError(ACTION_FAILED, res.status);
  const mime = (res.headers.get("Content-Type") ?? "").split(";")[0].trim().toLowerCase();
  if (mime !== "image/webp") {
    await res.body?.cancel?.().catch(() => undefined);
    throw new DoorReadError(ACTION_FAILED, 502);
  }
  return { mime, bytes: await boundedBytes(res, MAX_ASSET_BYTES) };
}

/** STU-ART. `door.asset` over the draft of a package. The preview doors of the IDE use it. */
export function draftAsset(
  packageId: string, fetchImpl: typeof fetch = (...a: Parameters<typeof fetch>) => fetch(...a),
): (name: string) => Promise<AssetBytes | null> {
  return async (name) => (PACKAGE_ID.test(packageId) ? readAsset(fetchImpl, packageId, name, "draft") : null);
}

/** STU-L1c D3. Is `action` a write that a screen may ask for? */
export function isAskAction(action: unknown): action is string {
  return typeof action === "string" && (ASK_ACTION.test(action) || isCoreWrite(action));
}

/** BRAIN-8c. The codes that the gateway gives itself on a core write. Their words are for an agent. */
const GATEWAY_CODES: ReadonlySet<string> = new Set([
  "approval_required", "not_declared", "not_in_catalog", "read_only", "outside_agent", "no_person_present",
  "class_x", "source_not_open", "bad_input", "body_too_large", "not_found",
  "request_awaiting", "request_expired", "request_spent", "request_closed", "request_mismatch",
]);

/**
 * BRAIN-8c. Why the CRM or Projects refused, in fixed words of ours. The screen gets these words and no other, because
 * a sentence of the CRM can name a record, and a screen that declares no core read must not learn that name.
 */
export const CORE_REFUSED_SENTENCE = "This change was refused, so nothing was saved.";
export const CORE_NO_ACCESS_SENTENCE = "You cannot change this record. You do not have access to it, or it is gone.";
export const CORE_REFUSED_BY_CODE: Readonly<Record<string, string>> = Object.freeze({
  record_changed: "This record changed after the card was made, so ask for the change again.",
  stage_not_in_pipeline: "This stage is not in the pipeline of the deal, so choose another stage.",
  project_archived: "This project is archived, so it takes no new task.",
  project_holds_no_tasks: "A space or a folder holds no tasks. Choose a project in it.",
  payload_too_large: "This change is too large for the card to show. Make it smaller.",
});

/**
 * BRAIN-8c. The answer of an ask or a spend of a core write. `message` goes to the screen, so it is always a fixed
 * sentence of ours. `host` is the sentence of the CRM or of Projects, for the card only. A result that nobody knows
 * gets {@link UNSURE_SENTENCE}.
 */
function coreAnswer(status: number, body: unknown, retryAfter?: string | null): DoorAnswer {
  const out = doorAnswer(status, body, retryAfter);
  if (out.ok) return out;
  const { code } = out;
  const answer = (message: string, host?: string | null): DoorAnswer & HostSentence =>
    ({ ok: false, status, ...(code === undefined ? {} : { code }), message, ...(host ? { host } : {}) });
  if (code === "result_unknown") return answer(UNSURE_SENTENCE);
  if (code === "bad_args") return answer(CORE_WRITE_ARGS_SENTENCE);
  const refused = status >= 400 && status < 500 && status !== 401 && status !== 429;
  // Each sentence of `mapAnswer` for these is a constant of this file.
  if (!refused || code === undefined) return answer(status === 422 ? CORE_REFUSED_SENTENCE : out.message ?? ACTION_FAILED);
  const named = Object.hasOwn(CORE_REFUSED_BY_CODE, code) ? CORE_REFUSED_BY_CODE[code] : undefined;
  if (GATEWAY_CODES.has(code) || code.startsWith("request_")) {
    return answer(status === 422 || status === 409 || status === 413 ? CORE_REFUSED_SENTENCE : out.message ?? ACTION_FAILED);
  }
  return answer(named ?? (status === 403 || status === 404 ? CORE_NO_ACCESS_SENTENCE : CORE_REFUSED_SENTENCE),
    text(detailOf(body).message));
}

/** STU-L1c D3. The `mapAnswer` of an answer, with its status and the refusal code of the door. */
export function doorAnswer(status: number, body: unknown, retryAfter?: string | null): DoorAnswer {
  const code = detailOf(body).code;
  return { ...mapAnswer(status, body, retryAfter), status, ...(typeof code === "string" ? { code } : {}) };
}

/**
 * A read that failed. The message is a plain sentence, and `status` is the HTTP status. `code` is the refusal code of the
 * gateway, for a read of a connection of the company only (CONN-1).
 */
export class DoorReadError extends Error {
  constructor(message: string, readonly status: number, readonly code?: string) {
    super(message);
    this.name = "DoorReadError";
  }
}

/** The rows of a list answer, with its counts and its names as the rows meta. An answer with no `records` list throws. */
function listRows(answer: unknown): Row[] {
  const rows = flattenRecords(answer);
  if (!rows) throw new DoorReadError(ACTION_FAILED, 502);
  const b = isObject(answer) ? answer : {};
  return withMeta(rows, {
    ...(typeof b.total === "number" ? { total: b.total } : {}),
    ...(typeof b.total_at_least === "number" ? { atLeast: b.total_at_least } : {}),
    names: answerNames(b),
    files: answerFiles(b),
  });
}

export function createRealDoor(opts: RealDoorOptions): StudioDataDoor & RouteDoor & PlaceDoor {
  if (!PACKAGE_ID.test(opts.packageId)) throw new Error("A package id is a uuid.");
  const verbs = verbMap(opts.actions);
  // CONN-3. The tools of a workflow that have the shape of an API read. The door reads none of them.
  const tools = new Set((opts.actions ?? []).filter((a) => !!a && isApiRead(a.uses) && a.apiRead !== true).map((a) => a.uses));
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

  // STU-L1e (task 6191). One click write: the query `click=<key>`, no `ask` and no `request_id`, so the BFF
  // signs the direct proof (L1c D1). The gateway writes one row for a key (`click_write.py`).
  async function clickRun(action: string, args: Record<string, unknown> | undefined, key: string): Promise<DoorAnswer> {
    if (!isClickAction(action) || typeof key !== "string" || !REQUEST_ID.test(key)) return { ok: false, message: NOT_OPEN_SENTENCE, status: 403 };
    const id = verbs[action];
    if (!id) return { ok: false, message: NOT_DECLARED_SENTENCE, status: 403 };
    try {
      const out = await post(id, opts.codeFirst ? writeBody(action, args) : args ?? {}, undefined, `click=${key}`);
      return doorAnswer(out.status, out.body, out.wait);
    } catch (err) {
      if (err instanceof BytesInWriteError) return { ok: false, message: err.message, status: 400 };
      // Task 6499: status 0 says that the answer was lost, so the card model can ask again with the same key.
      return { ok: false, message: ACTION_FAILED, status: 0 };
    }
  }

  // BRAIN-8b. One core read. A 403 of the CRM or of Projects gets one fixed sentence, and each other failure
  // gets the sentence of `mapAnswer`.
  async function corePost(id: string, body: Record<string, unknown>): Promise<Record<string, unknown>> {
    const out = await post(id, body);
    if (out.status < 200 || out.status >= 300) {
      const code = detailOf(out.body).code;
      const denied = out.status === 403 && typeof code !== "string";
      throw new DoorReadError(denied ? CORE_DENIED_SENTENCE : mapAnswer(out.status, out.body, out.wait).message ?? ACTION_FAILED, out.status);
    }
    return isObject(out.body) ? out.body : {};
  }

  // BRAIN-8b. The rows of a core read. A get gives one row. A list gives its page, with the count of all rows.
  // When the byte cap of the door cut the page, the door reads the same page again in smaller parts.
  // The bridge to a code screen drops the hidden facts of the rows (`withMeta`). So a list is whole, or the read
  // fails with a sentence. It never gives a page with rows missing. A cut record holds the plain key `truncated`.
  async function coreRead(action: string, id: string, args: Record<string, unknown> | undefined): Promise<Row[]> {
    const body = coreBody(args);
    if (!body) throw new DoorReadError(CORE_ARGS_SENTENCE, 0);
    // The door lowers a larger page to 50 rows, and a screen that counts on its own size then misses rows.
    if (Number(body.page_size) > CORE_PAGE) throw new DoorReadError(CORE_PAGE_SENTENCE, 0);
    const first = await corePost(id, body);
    if (action.includes(".get_")) {
      if (!isObject(first.result) || typeof first.result.id !== "string") throw new DoorReadError(ACTION_FAILED, 502);
      return [first.truncated === true ? { ...first.result, truncated: true } : first.result];
    }
    const rows = coreRows(first.result);
    if (!rows) throw new DoorReadError(ACTION_FAILED, 502);
    const total = (first.result as Record<string, unknown>).total;
    const meta = typeof total === "number" ? { total } : {};
    const size = Math.min(CORE_PAGE, Math.trunc(Number(body.page_size ?? CORE_PAGE)));
    if (first.truncated !== true) return withMeta(rows, meta);
    // The near pass of the CRM answers page 1 only, so smaller parts of it lose rows. It can also add up to 5
    // rows to a full page. The row cap then takes only those, and each exact row of the page is there.
    const near = !NEAR_OFF.has(String(body.near ?? "").trim().toLowerCase());
    if (near && typeof first.page_size_fits !== "number" && rows.length >= size) return withMeta(rows, meta);
    const plan = typeof first.page_size_fits === "number" && !near
      ? corePages(Math.max(1, Math.trunc(Number(body.page ?? 1))), size, first.page_size_fits) : null;
    if (!plan) throw new DoorReadError(CORE_BIG_SENTENCE, 0);
    const all = new Map<string, Row>();
    for (const page of plan.pages) {
      const part = await corePost(id, { ...body, page, page_size: plan.size });
      const got = coreRows(part.result);
      if (!got) throw new DoorReadError(ACTION_FAILED, 502);
      // A part is under the row cap, so `truncated` means that the byte cap took a row of it.
      if (part.truncated === true) throw new DoorReadError(CORE_BIG_SENTENCE, 0);
      // A record that moved between two reads comes one time.
      for (const r of got) all.set(String(r.id), r);
      if (got.length < plan.size) break;
    }
    return withMeta([...all.values()], meta);
  }

  // BRAIN-9b. One read of an export of another app, in the wire shape of an object list or get. It makes one call and
  // never tries again. The rows hold no name of a related record, because an export gives no relation.
  async function exportRead(action: string, id: string, args: Record<string, unknown> | undefined): Promise<Row[]> {
    const body = exportBody(action, args);
    if (!body) throw new DoorReadError(CORE_ARGS_SENTENCE, 0);
    // The door lowers a larger page to 100 rows with no word, and a screen that counts on its own size then misses rows.
    if (Number(body.limit) > EXPORT_PAGE) throw new DoorReadError(EXPORT_PAGE_SENTENCE, 0);
    const out = await post(id, body);
    if (out.status === 404) throw new DoorReadError(EXPORT_GONE_SENTENCE, 404);
    if (out.status < 200 || out.status >= 300) {
      throw new DoorReadError(mapAnswer(out.status, out.body, out.wait).message ?? ACTION_FAILED, out.status);
    }
    if (action.endsWith(".get")) {
      const one = flattenRecord(out.body);
      if (!one) throw new DoorReadError(ACTION_FAILED, 502);
      return [one];
    }
    return listRows(out.body);
  }

  // CONN-1. One read of a connected server. It makes one call and never tries again. The answer is ONE row,
  // `{result, truncated}`, the row of the live preview (STU-I11b). A refusal always throws, so a screen never shows
  // "no rows" for a read that did not run.
  async function connectionRead(action: string, id: string, args: Record<string, unknown> | undefined): Promise<Row[]> {
    const out = await post(id, args ?? {}, undefined, CONNECTION_QUERY);
    if (out.status < 200 || out.status >= 300) {
      const code = detailOf(out.body).code;
      throw new DoorReadError(connectionRefusal(out.status, out.body, out.wait), out.status, isConnectionFault(code) ? code : undefined);
    }
    const from = isObject(out.body) && isObject(out.body.live_from) ? out.body.live_from.server : undefined;
    // The gateway resolves the live version. An answer of another server is not the answer of this source.
    // CONN-3b: the answer of an API is its JSON, so it can be a list, a text, a number or null. Only an answer with no
    // `result` at all is a failure.
    const whole = isObject(out.body) && (isApiRead(action) ? out.body.result !== undefined : isObject(out.body.result));
    if (!isObject(out.body) || !whole || from !== connectionServer(action)) {
      throw new DoorReadError(ACTION_FAILED, 502);
    }
    return [{ result: out.body.result, truncated: out.body.truncated === true }];
  }

  return {
    scope: `${opts.packageId}:live`,

    // STU-CF-R3: an action that is no object verb, no other source kind and no declared id is a fault of the screen.
    vet: (action: string) => unknownActionMessage(action, { actions: declared }),

    async read(source: StudioSource): Promise<Row[]> {
      // THE READ GUARD. No other source reaches the network (see the file header).
      if (!isReadSource(source?.action)) throw new DoorReadError(NOT_OPEN_SENTENCE, 0);
      if (isCompanyRead(source.action) && (opts.connectionReads !== true || tools.has(source.action))) throw new DoorReadError(NOT_OPEN_SENTENCE, 0);
      const id = verbs[source.action];
      if (!id) throw new DoorReadError(NOT_DECLARED_SENTENCE, 403);
      if (isCoreRead(source.action)) return coreRead(source.action, id, source.args);
      if (isExportRead(source.action)) return exportRead(source.action, id, source.args);
      if (isCompanyRead(source.action)) return connectionRead(source.action, id, source.args);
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
        return withMeta([one], { names: answerNames(out.body), files: answerFiles(out.body) });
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
      return listRows(out.body);
    },

    async run(action: string, args?: Record<string, unknown>, runOpts?: RunOptions): Promise<ActionResult> {
      // STU-L1e: a click write is a create or an update of an object, with one key and no view. Each
      // other action with a key sends nothing, so a click never deletes, renders or runs a declared id.
      if (runOpts?.click !== undefined) return clickRun(action, args, runOpts.click);
      // A write is a verb of an object, or an action that the package declares.
      // BRAIN-8c: a core write runs only after a card (`ask`, then `spend`). So `run` sends nothing for one, by
      // its name or by the id of the action that uses it.
      if (isCoreWrite(action) || (opts.actions ?? []).some((a) => a?.id === action && isCoreWrite(a.uses))) {
        return { ok: false, message: NOT_OPEN_SENTENCE };
      }
      let id: string | undefined;
      if (WRITE_ACTION.test(action)) id = verbs[action];
      else if (declared.has(action)) id = action;
      if (!id) return { ok: false, message: WRITE_ACTION.test(action) ? NOT_DECLARED_SENTENCE : NOT_OPEN_SENTENCE };
      try {
        // STU-CF-R3, dark by STU-LAND: a screen passes a bare row or {id, ...fields}. The server takes {data},
        // {id, data} and {id}. Off the code-first fact the body is main's: the arguments as they came.
        const out = await post(id, opts.codeFirst ? writeBody(action, args) : args ?? {}, runOpts?.view);
        return mapAnswer(out.status, out.body, out.wait);
      } catch (err) {
        // STU-FILE Q6: a write that holds a file sends nothing.
        if (err instanceof BytesInWriteError) return { ok: false, message: err.message };
        return { ok: false, message: ACTION_FAILED };
      }
    },

    // STU-L1c D3. The ask of a custom screen. The query holds `ask=1`, so the BFF signs no proof
    // (D1), and the gateway opens one card and runs nothing.
    async ask(action: string, args?: Record<string, unknown>): Promise<AskAnswer> {
      if (!isAskAction(action)) return { ok: false, message: NOT_OPEN_SENTENCE, status: 0 };
      const id = verbs[action];
      if (!id) return { ok: false, message: NOT_DECLARED_SENTENCE, status: 0 };
      const core = isCoreWrite(action);
      try {
        if (core && holdsBytes(args)) throw new BytesInWriteError();
        const out = await post(id, opts.codeFirst ? writeBody(action, args) : args ?? {}, undefined, "ask=1");
        if (out.status === 202) {
          const b = isObject(out.body) ? out.body : {};
          if (typeof b.request_id !== "string" || !REQUEST_ID.test(b.request_id)) {
            return { ok: false, message: ACTION_FAILED, status: 202 };
          }
          return { state: "awaiting", requestId: b.request_id, expiresAt: typeof b.expires_at === "string" ? b.expires_at : null };
        }
        return (core ? coreAnswer : doorAnswer)(out.status, out.body, out.wait);
      } catch (err) {
        if (err instanceof BytesInWriteError) return { ok: false, message: err.message, status: 0 };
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
        return (isCoreWrite(action) ? coreAnswer : doorAnswer)(out.status, out.body, out.wait);
      } catch {
        return { ok: false, message: ACTION_FAILED, status: 0 };
      }
    },

    // STU-FILE Q6. The upload of one file that the parent picked. `uploadPath` checks the object and the
    // field and encodes each part. The body is the file itself, so the parent holds no copy of the bytes.
    async upload(object: string, field: string, file: Blob & { name?: string }): Promise<UploadedFile> {
      const name = typeof file.name === "string" ? file.name : "";
      let res: Response;
      try {
        // `uploadPath` checks each part first, so a bad part throws before any fetch.
        res = await fetchImpl(uploadPath(opts.packageId, object, field, name), {
          method: "POST", headers: { "Content-Type": "application/octet-stream" }, body: file,
        });
      } catch (err) {
        if (err instanceof FileRefError) throw err;
        throw new DoorReadError(ACTION_FAILED, 0);
      }
      const body: unknown = await res.json().catch(() => ({}));
      if (res.status !== 201 && res.status !== 200) {
        throw new DoorReadError(uploadRefusal(res.status, body, res.headers?.get?.("Retry-After") ?? null), res.status);
      }
      const b = isObject(body) ? body : {};
      if (typeof b.id !== "string" || !UUID_PART.test(b.id) || typeof b.name !== "string" || typeof b.mime !== "string"
        || typeof b.size_bytes !== "number") {
        throw new DoorReadError(ACTION_FAILED, 502);
      }
      return { id: b.id, name: b.name, mime: b.mime, size: b.size_bytes };
    },

    // STU-FILE Q6 and Q7. The bytes of one file. Only an answer of the serve route passes: it always
    // sends a Content-Disposition. Content-Length comes first, then a read that stops at the cap.
    async file(ref: FileRef): Promise<FileBytes> {
      let res: Response;
      try {
        // `servePath` checks each part first, so a bad part throws before any fetch.
        res = await fetchImpl(servePath(opts.packageId, ref), { method: "GET" });
      } catch (err) {
        if (err instanceof FileRefError) throw err;
        throw new DoorReadError(ACTION_FAILED, 0);
      }
      if (!res.ok) {
        const body: unknown = await res.json().catch(() => ({}));
        if (res.status === 404) throw new DoorReadError(FILE_GONE_SENTENCE, 404);
        throw new DoorReadError(mapAnswer(res.status, body, res.headers?.get?.("Retry-After") ?? null).message ?? ACTION_FAILED, res.status);
      }
      const disposition = res.headers.get("Content-Disposition");
      if (!disposition) {
        await res.body?.cancel?.().catch(() => undefined);
        throw new DoorReadError(NOT_A_FILE, 502);
      }
      const length = res.headers.get("Content-Length");
      if (length !== null && !(Number(length) <= MAX_FILE_BYTES)) {
        await res.body?.cancel?.().catch(() => undefined);
        throw new DoorReadError(FILE_TOO_LARGE_TO_READ, 413);
      }
      const bytes = await boundedBytes(res, MAX_FILE_BYTES);
      const mime = (res.headers.get("Content-Type") ?? "").split(";")[0].trim().toLowerCase() || "application/octet-stream";
      return { name: dispositionName(disposition) ?? "file", mime, size: bytes.byteLength, bytes };
    },

    fileUrl: (ref: FileRef): string => servePath(opts.packageId, ref),
    // STU-ART: a live app reads the map of the live version.
    asset: (name: string): Promise<AssetBytes | null> => readAsset(fetchImpl, opts.packageId, name, "live"),
    // STU-MAPS MAPS-2 D6: the one door that asks the route service. The gateway holds the flag and the caps.
    route: (request: RouteRequest): Promise<RouteResult> => fetchRoute(request, fetchImpl),
    // STU-MAPS MAPS-3b D5: the one door that looks up a place.
    place: (request: PlaceRequest): Promise<PlaceAnswer> => fetchPlace(request, fetchImpl),
  };
}

export interface LivePreviewDoorOptions {
  /** The package uuid. */
  packageId: string;
  /** The `actions` of the draft. Only a plain action whose `uses` is the MCP read opens the read. */
  actions: readonly DeclaredAction[] | undefined;
  /** The refusing door of the app pane. It takes every other read and every run, and gives its sample route and place. */
  base: StudioDataDoor & RouteDoor & PlaceDoor;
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
export function createLivePreviewDoor(opts: LivePreviewDoorOptions): StudioDataDoor & RouteDoor & PlaceDoor {
  const { base } = opts;
  const fetchImpl: typeof fetch = opts.fetchImpl ?? ((...a: Parameters<typeof fetch>) => fetch(...a));
  const ids = new Map<string, string>();
  for (const a of opts.actions ?? []) {
    if (!a || typeof a.id !== "string" || typeof a.uses !== "string") continue;
    if (a.set !== undefined && a.set !== null) continue;
    if (!ACTION_ID.test(a.id) || !isConnectionRead(a.uses)) continue;
    if (!ids.has(a.uses)) ids.set(a.uses, a.id);
  }
  const open = PACKAGE_ID.test(opts.packageId);

  return {
    scope: `${base.scope}:live`,
    sample: true,
    vet: base.vet,
    // Round 4 (task 5554): the preview's viewer is the sample viewer of its base door, never the signed-in
    // member. Without it every "My …" view of a preview read the session's address and showed nothing.
    me: base.me,
    // Task 6001: a test door stays a test door under the live read, so a screen write still runs on memory.
    ...((base as { test?: unknown }).test === true ? { test: true as const } : {}),
    // STU-MAPS MAPS-2 D6: the route of the base door, a straight sample line. The app pane asks no route service.
    ...(base.route ? { route: base.route } : {}),
    // STU-MAPS MAPS-3b D5: the sample place of the base door.
    ...(base.place ? { place: base.place } : {}),
    // STU-ART: the preview shows the graphics of the draft, which only the owner reads.
    ...(open ? { asset: draftAsset(opts.packageId, fetchImpl) } : {}),

    async read(source: StudioSource): Promise<Row[]> {
      const action = source?.action;
      const id = open && isConnectionRead(action) ? ids.get(action) : undefined;
      if (!id) return base.read(source);
      const server = connectionServer(action);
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
      if (from !== connectionServer(source.action)) return [];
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
 * package id and the text of the actions. CONN-1: *connectionReads* is that of the package answer.
 */
export function createDoorKeeper(
  make: (opts: RealDoorOptions) => StudioDataDoor = createRealDoor,
): (packageId: string, actions: readonly DeclaredAction[] | undefined, codeFirst?: boolean, connectionReads?: boolean) => StudioDataDoor {
  let key = "";
  let door: StudioDataDoor | null = null;
  return (packageId, actions, codeFirst = false, connectionReads = false) => {
    const next = `${packageId}\u0000${JSON.stringify(actions ?? [])}\u0000${codeFirst ? 1 : 0}${connectionReads ? 1 : 0}`;
    if (door === null || next !== key) {
      door = make({ packageId, actions, codeFirst, connectionReads });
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
    /** SHARE-2b. The stored level of a sensitive field. A normal field has none. */
    sensitivity?: string | null;
    /** BRAIN-5d-2. What the store fills the field with on a create. Each other field has none. */
    fill?: string | null;
    /** SHARE-1f-2. No write of this member sets the field (`withClosed`). The gateway never sends it. */
    closed?: boolean;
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
  /** SHARE-1f-2. What a viewer may do on each object. Absent for the owner, and while the flag is off. */
  can?: MemberCan;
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
   * REL-R4c-3. The names of ALL the objects that the manifest declares: the published version (or the
   * draft, in the Studio IDE) for the owner, the installed version for a viewer. It is the twin of `_declared_objects` in `invoke.py`, so a bare
   * `task`, `person` or `project` that it does not hold is a core target (`coreKindOf`). `objects`
   * is not the same: it holds the published rows. Absent: the form keeps the id box of such a target.
   */
  objectNames?: string[];
  /** CONN-1. True when the gateway opens the reads of a connected server for the org. Absent for each other org. */
  connectionReads?: boolean;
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
  /**
   * STU-CF-R3. True for an owner's app that was never published (`status` is `draft`). It has no object rows, so the app
   * page reads it on the preview door with its own samples. Absent for a live app and for a viewer.
   */
  draft?: boolean;
  /**
   * The published version that the answer names: `live_version` for the owner, and `version` (the installed
   * one) for a viewer. Absent while nothing is live.
   */
  liveVersion?: number;
  /**
   * STU-RUN-2 (task 6019). True only when the gateway says that this answer IS the published version of the
   * owner's app (`?live=1`): its manifest, its tables and its actions. A view that says "Live" draws nothing else.
   */
  live?: boolean;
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

/**
 * BRAIN-1. The apps that the member can open: their own, then the ones that an install gives them. The gateway
 * leaves the installed ones out while `STUDIO_APP_INDEX_ORGS` leaves the org out.
 */
export async function listSeenApps(fetchImpl: typeof fetch = fetch): Promise<{ id: string; name: string; mine: boolean }[]> {
  const body = await getJson("/api/studio/packages?scope=seen", fetchImpl);
  const rows = (key: "packages" | "installed", mine: boolean) => {
    const raw = isObject(body) && Array.isArray(body[key]) ? (body[key] as unknown[]) : [];
    return raw.filter(isObject).map((p) => ({ id: String(p.id), name: String(p.name ?? ""), mine }));
  };
  const own = rows("packages", true);
  return [...own, ...rows("installed", false).filter((p) => !own.some((o) => o.id === p.id))];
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
  return packageDetail(id, await getJson(`/api/studio/packages/${id}`, fetchImpl));
}

/**
 * The app as it RUNS (STU-RUN-2, task 6019): the published version, for the owner too. The query says "live" and
 * names no version, because the gateway reads the number itself. The owner of an app with no published version gets
 * the draft, with `draft` true. An answer that has a published version and does not say `live` comes from an older
 * gateway and holds the draft, so it is a failed read: the draft never stands in for the live app.
 */
export async function getLivePackage(id: string, fetchImpl: typeof fetch = fetch): Promise<PackageDetail> {
  if (!PACKAGE_ID.test(id)) throw new StudioOff();
  const detail = packageDetail(id, await getJson(`/api/studio/packages/${id}?live=1`, fetchImpl));
  if (detail.access === "owner" && detail.liveVersion !== undefined && !detail.live) throw new PackageReadError(ACTION_FAILED, 502);
  return detail;
}

/** The detail of one answer of the package route. */
function packageDetail(id: string, body: unknown): PackageDetail {
  const pkg = isObject(body) && isObject(body.package) ? body.package : {};
  const objects = isObject(body) && Array.isArray(body.objects) ? (body.objects.filter(isObject) as unknown as ObjectRow[]) : [];
  const access = packageAccess(pkg);
  const can = access === "viewer" ? parseCan(pkg.can, pkg.core === true) : undefined;
  const reads = isObject(body) && body.connection_reads === true;
  const detail = { ...manifestDetail(id, String(pkg.name ?? ""), access, pkg.manifest, objects), ...(can ? { can } : {}),
    ...(reads ? { connectionReads: true } : {}) };
  // STU-RUN-2: the published version of the owner's app. It holds no draft hash and no draft manifest.
  if (access === "owner" && pkg.live === true && typeof pkg.version === "number" && pkg.version > 0) {
    return { ...detail, live: true, liveVersion: pkg.version };
  }
  // LOOK-4c-2: the owner's frame names the hash of its manifest. The draft pane (ONE-2) mounts no probe.
  const hash = access === "owner" && typeof pkg.manifest_hash === "string" && MANIFEST_HASH.test(pkg.manifest_hash)
    ? pkg.manifest_hash : null;
  const withHash = hash ? { ...detail, draftHash: hash } : detail;
  const version = access === "owner" ? pkg.live_version : pkg.version;
  const withVersion = typeof version === "number" && version > 0 ? { ...withHash, liveVersion: version } : withHash;
  const withDraft = access === "owner" && pkg.status === "draft" ? { ...withVersion, draft: true } : withVersion;
  return access === "owner" && pkg.manifest !== undefined ? { ...withDraft, manifest: pkg.manifest } : withDraft;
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
  const named = new Set((Array.isArray(manifest.connections) ? manifest.connections : []).map((c) => (isObject(c) ? c.name : c)));
  const actions = Array.isArray(manifest.actions)
    ? (manifest.actions.filter(isObject) as unknown as DeclaredAction[]).map((a) =>
      (isApiRead(a.uses) && named.has(connectionServer(a.uses)) ? { ...a, apiRead: true as const } : a)) : [];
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
