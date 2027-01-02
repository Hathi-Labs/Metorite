/**
 * The unknown action of a screen (STU-CF-R3, task 5554). Pure, and it imports nothing, so the frame
 * runtime and the doors of the page share it.
 *
 * A screen of Mira can invent an action name such as `ticket_list`. A door answers an invented read with no
 * rows, so nothing showed the fault. This names the fault in one sentence that starts with
 * {@link UNKNOWN_ACTION}. The frame (`screenRuntime.ts` `frameDoor`) writes it with `console.error`, and
 * the render check of the draft (`DraftScreenChecker`) fails a screen that logs an error.
 *
 * An action is known when it is `object:<o>.<verb>` of an object that the app declares, when it names
 * another kind of source (`integration:`, `logic:`, `workflow:`, `manifest:`, `mcp:`), when it is a core
 * read or a core write ({@link CORE_READS}, {@link CORE_WRITES}), when it is a read of an export of another app
 * ({@link isExportRead}), or when the app declares it by id. The shape test alone needs no context. The names of the
 * objects add the test of an object that the app does not hold.
 */

/** The start of each sentence of this module. The frame logs a refusal that starts with it. */
export const UNKNOWN_ACTION = "Unknown action";

/** The verbs of an object source that a door knows. */
const OBJECT_VERBS = ["list", "get", "aggregate", "tree", "history", "runs", "create", "update", "delete", "render"] as const;
const OBJECT_SOURCE = /^object:([a-z][a-z0-9_]{0,47})\.([a-z]+)$/;
/** The other kinds of source. A door of sample rows gives no row for them, and that is not a fault. */
const OTHER_SOURCE = /^(integration|logic|workflow|manifest|mcp):/;

/**
 * BRAIN-8b. The core reads: the reads of CRM records and project tasks that an app may run with the access
 * of the member. The ONE list of the page. It equals the `studio_op` rows of
 * `acb_common/app_manifests/{crm,projects}.py`. Fence: `tests/unit/test_studio_core_reads.py`.
 */
export const CORE_READS: readonly string[] = [
  "crm.list_leads", "crm.get_lead",
  "crm.list_deals", "crm.get_deal",
  "crm.list_contacts", "crm.get_contact",
  "crm.list_organizations", "crm.get_organization",
  "projects.list_tasks", "projects.get_task",
];

/** BRAIN-8b. Does `action` name a core read? */
export function isCoreRead(action: unknown): boolean {
  return typeof action === "string" && CORE_READS.includes(action);
}

/**
 * BRAIN-8c. The core writes: a change of one CRM deal and a new project task, each after an approval card. The
 * ONE list of the page. It equals the `studio_write` rows of `acb_common/app_manifests/{crm,projects}.py`, and
 * it is apart from {@link CORE_READS}. Fence: `tests/unit/test_studio_core_writes.py`.
 */
export const CORE_WRITES: readonly string[] = ["crm.update_deal", "projects.create_task"];

/** BRAIN-8c. Does `action` name a core write? */
export function isCoreWrite(action: unknown): boolean {
  return typeof action === "string" && CORE_WRITES.includes(action);
}

/**
 * BRAIN-9b. A read of an export of another app: `app:<package uuid>.<object>.list` or `.get`, and no other verb. The
 * ONE pattern of the page. It takes and refuses the same ids as `_USES_RE` of `acb_common/studio_manifest.py`. Fence:
 * `tests/unit/test_studio_exports.py`, which reads this literal.
 */
const EXPORT_READ = /^app:[0-9a-fA-F]{8}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{12}\.[a-z][a-z0-9_]{0,47}\.(?:list|get)$/;

/** BRAIN-9b. Does `action` name a read of an export of another app? */
export function isExportRead(action: unknown): boolean {
  return typeof action === "string" && EXPORT_READ.test(action);
}

/**
 * CONN-1 (task 7421). A read of a connected server: `mcp:<server>.<tool>`, as `_USES_RE` of
 * `acb_common/studio_manifest.py` names it. The ONE pattern of the page. The shape says nothing of the class: the gateway
 * runs a read only. Fence: `realDoor.connectionReads.test.ts`.
 */
const CONNECTION_READ = /^mcp:([a-z0-9][a-z0-9-]{0,48}[a-z0-9])\.[A-Za-z0-9_][A-Za-z0-9_-]{0,63}$/;

/** CONN-1. Does `action` name an action of a connected server? */
export function isConnectionRead(action: unknown): boolean {
  return typeof action === "string" && CONNECTION_READ.test(action);
}

/**
 * CONN-3 (task 7440). A read of an "Add API" connection: `integration:<name>.<op>`, as `_USES_RE` of
 * `acb_common/studio_manifest.py` names it. A tool of a workflow can have the same shape. The gateway tells them apart,
 * and the mark `connection=1` lets it run the read of an API only. Fence: `realDoor.apiReads.test.ts`.
 */
const API_READ = /^integration:([a-z][a-z0-9_]{0,47})\.[a-z][a-z0-9_]{0,47}$/;

/** CONN-3. Does `action` have the shape of a read of an "Add API" connection? */
export function isApiRead(action: unknown): boolean {
  return typeof action === "string" && API_READ.test(action);
}

/** CONN-1 and CONN-3. A read of a connection of the company, of either kind. The live preview takes the first kind only. */
export function isCompanyRead(action: unknown): boolean {
  return isConnectionRead(action) || isApiRead(action);
}

/** CONN-1. The server of an action of a connected server, or "" for each other action. CONN-3: `api:<name>` for an API. */
export function connectionServer(action: string): string {
  const api = API_READ.exec(action);
  return api ? `api:${api[1]}` : CONNECTION_READ.exec(action)?.[1] ?? "";
}

/** CONN-1 and CONN-3. The start of each code of the gateway for a read of a connection that failed. */
const CONNECTION_FAULT = /^(?:mcp|api)_/;

/** Is `code` a fault of a connection of the company? Its sentence says what to do, and the app itself is not busy. */
export function isConnectionFault(code: unknown): code is string {
  return typeof code === "string" && CONNECTION_FAULT.test(code);
}

export interface DoorContext {
  /** The names of the objects that the app declares. Absent: the test does not check the object. */
  objects?: Iterable<string>;
  /** The ids of the actions that the app declares. */
  actions?: Iterable<string>;
}

const TAIL = 'Read rows with door.read({action: "object:<name>.list"}) and change them with door.run("object:<name>.create", {data: {...}}).';

/** What the name `ticket_list` or `list_ticket` means: an object and a verb, or null. */
function guess(action: string): { object: string; verb: string } | null {
  const a = /^([a-z][a-z0-9_]*?)_(list|get|create|update|delete|read|save|add|new)$/.exec(action);
  const b = /^(list|get|create|update|delete|read|save|add|new)_([a-z][a-z0-9_]*)$/.exec(action);
  const [object, verb] = a ? [a[1], a[2]] : b ? [b[2], b[1]] : [null, null];
  if (!object || !verb) return null;
  const real = verb === "read" ? "list" : verb === "save" || verb === "add" || verb === "new" ? "create" : verb;
  return { object, verb: real };
}

/**
 * The sentence for an action that is unknown, or null when the action is known. Never throws.
 * The sentence names the action, and then the call that works.
 */
export function unknownActionMessage(action: unknown, ctx: DoorContext = {}): string | null {
  if (typeof action !== "string" || !action) return null;
  const declared = new Set(ctx.actions ?? []);
  if (declared.has(action)) return null;
  const quoted = `${UNKNOWN_ACTION} "${action.slice(0, 80)}".`;
  const obj = OBJECT_SOURCE.exec(action);
  if (obj) {
    if (!(OBJECT_VERBS as readonly string[]).includes(obj[2])) {
      return `${quoted} An object has these verbs: list, get, create, update, delete. Read rows with door.read({action: "object:${obj[1]}.list"}).`;
    }
    const names = ctx.objects ? [...ctx.objects] : null;
    if (names && !names.includes(obj[1])) {
      const have = names.length ? ` The app declares: ${names.slice(0, 8).join(", ")}.` : " The app declares no object.";
      return `${quoted} The app has no object "${obj[1]}".${have}`;
    }
    return null;
  }
  if (OTHER_SOURCE.test(action) || isCoreRead(action) || isCoreWrite(action) || isExportRead(action)) return null;
  const g = guess(action);
  if (g) {
    const call = g.verb === "list" || g.verb === "get"
      ? `Read rows with door.read({action: "object:${g.object}.${g.verb}"}).`
      : `Change rows with door.run("object:${g.object}.${g.verb}", {data: {...}}).`;
    return `${quoted} ${call}`;
  }
  return `${quoted} ${TAIL}`;
}
