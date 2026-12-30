/**
 * The Problems panel of the Studio IDE (`ai_studio.md` §6.3, slice G3a).
 *
 * No gateway route answers "what is wrong with this draft". The checker
 * (`validate_manifest`) runs inside the tools of Mira and at a save. So the panel runs a small
 * set of STRUCTURAL checks in the browser, on the draft that the page already holds. It is
 * a help to read, not the gate: the server check at a save and a publish stays the gate,
 * and a draft that passes here can still be refused there. The panel says so.
 * A bad or missing manifest gives one error and never a throw.
 */
import { FIELD_TYPE_LIST } from "./blocks";
import { CORE_COLUMNS } from "./coreColumns";
import { CORE_RELATION_TARGETS, CORE_TARGET_ALIASES, SYSTEM_OBJECT_TARGETS } from "./coreTargets";
import { isCoreRead } from "./doorVet";
import { MAX_SEARCH_FIELDS } from "./manifest";
import { packageLevels } from "./packageLevels";
import { type DeclaredAction, verbMap } from "./realDoor";

export type Severity = "error" | "warning";

export interface Problem {
  severity: Severity;
  /** A JSON path such as `$.objects[0].fields[1]`. */
  path: string;
  /** One sentence: what is wrong and what to do. */
  message: string;
}

export const PANEL_NOTE = "These are quick checks in your browser. The full check runs when Mira saves and when you publish.";
const ID_RE = /^[a-z][a-z0-9_-]{0,47}$/;
/**
 * The shape `<app>.<object>` of a dotted relation target. It is the twin of `RELATION_TO_PATTERN` in
 * `studio_fields.py`. Since REL-R4a a target of this shape passes only when the lists below hold it, or
 * when the stored draft holds it at the same field (a held target, `studio_fields.off_list_target`).
 */
export const OTHER_APP_TARGET_RE = /^[a-z]{1,32}\.[a-z][a-z0-9_]{0,47}$/;
/**
 * REL-R4a (`ai_studio.md` §3.1). The closed list of the core targets of a relation, the alias of a core
 * target, and the objects of a system package. Since REL-R4b they live in `coreTargets.ts`, a module
 * with no import, so `blocks.ts` reads them with no cycle. This file re-exports them.
 */
export { CORE_RELATION_TARGETS, CORE_TARGET_ALIASES, SYSTEM_OBJECT_TARGETS };
const TAKEN_TARGETS = new Set([...CORE_RELATION_TARGETS, ...Object.keys(CORE_TARGET_ALIASES), ...SYSTEM_OBJECT_TARGETS]);

/** True when a target has the dotted shape and no list takes it: A2 took it only before REL-R4a. */
const offListTarget = (to: unknown): to is string =>
  typeof to === "string" && OTHER_APP_TARGET_RE.test(to) && !TAKEN_TARGETS.has(to);

const heldKey = (object: string, key: string, to: string) => JSON.stringify([object, key, to]);

/**
 * The held targets of the stored app, the twin of `studio_manifest.held_targets`. *stored* is one stored
 * manifest, or a list of them. A manifest is never a list, so a list always means several.
 */
function heldTargets(stored: unknown): Set<string> {
  const out = new Set<string>();
  for (const doc of Array.isArray(stored) ? stored : [stored]) {
    if (!isObject(doc)) continue;
    for (const o of list(doc.objects)) {
      if (typeof o.name !== "string") continue;
      for (const f of list(o.fields)) {
        if (f.type === "relation" && typeof f.key === "string" && offListTarget(f.to)) out.add(heldKey(o.name, f.key, f.to));
      }
    }
  }
  return out;
}
const BLOCKS = new Set([
  "table", "form", "detail", "board", "chart", "stat", "calendar", "timeline", "mindMap", "processFlow",
  "checklist", "map", "markdown", "tree", "recordPdf", "code",
]);
/** What a chat can hold. A draft over it must change in Studio. */
export const CHAT_CAP = 24_000;

const isObject = (v: unknown): v is Record<string, unknown> => typeof v === "object" && v !== null && !Array.isArray(v);
const list = (v: unknown): Record<string, unknown>[] => (Array.isArray(v) ? v.filter(isObject) : []);
const text = (v: unknown): string => (typeof v === "string" ? v.trim() : "");

/**
 * The quick checks of a draft. *stored* is the stored app: the stored draft, or a list such as the
 * stored draft and the stored objects. A relation target outside the closed list passes at a field
 * where the stored app holds the same target (REL-R4a). The server reads the stored draft and the live
 * version, and it stays the gate.
 */
export function checkDraft(manifest: unknown, stored?: unknown): Problem[] {
  if (!isObject(manifest)) {
    return [{ severity: "error", path: "$", message: "The draft is not a manifest. Ask Mira to rebuild it." }];
  }
  const out: Problem[] = [];
  const err = (path: string, message: string) => out.push({ severity: "error", path, message });
  const warn = (path: string, message: string) => out.push({ severity: "warning", path, message });

  if (manifest.studio !== 1) err("$.studio", "The `studio` value must be the whole number 1.");
  if (!ID_RE.test(text(manifest.id))) err("$.id", "The app id is lowercase letters, digits, - and _, and starts with a letter.");
  if (manifest.kind !== "system") {
    if (!text(manifest.name)) err("$.name", "The app needs a name. Ask Mira to name it.");
    if (!text(manifest.purpose)) err("$.purpose", "The app needs a purpose line. Ask Mira to write one.");
  }

  const objects = list(manifest.objects);
  const names = new Set<string>();
  objects.forEach((o, i) => {
    const at = `$.objects[${i}]`;
    const name = text(o.name);
    if (!name) err(`${at}.name`, "An object needs a name.");
    else if (names.has(name)) err(`${at}.name`, `Two objects are named ${name}. Rename one.`);
    names.add(name);
    const fields = list(o.fields);
    if (fields.length === 0) warn(`${at}.fields`, `The ${name || "object"} object has no field yet.`);
    const keys = new Set<string>();
    fields.forEach((f, j) => {
      const fat = `${at}.fields[${j}]`;
      const key = text(f.key);
      if (!key) err(`${fat}.key`, "A field needs a key.");
      else if (keys.has(key)) err(`${fat}.key`, `Two fields are named ${key} in ${name || "this object"}. Rename one.`);
      keys.add(key);
      const type = text(f.type);
      if (!FIELD_TYPE_LIST.includes(type as never)) err(`${fat}.type`, `The field type ${type || "(none)"} is not one Studio knows.`);
      if ((type === "select" || type === "multiSelect") && !(Array.isArray(f.options) && f.options.length > 0)) {
        warn(`${fat}.options`, `The ${key || "select"} field has no options yet.`);
      }
      if (type === "relation" && !text(f.to)) err(`${fat}.to`, `The ${key || "relation"} field names no object to link to.`);
    });
  });
  // A relation may point at an object later in the list, so check after all names are known. The rule is
  // `studio_fields._check_to`: a declared object, a core target, the alias, an object of a system package,
  // or a held target. It reads the raw text, as the server does.
  const held = heldTargets(stored);
  objects.forEach((o, i) => list(o.fields).forEach((f, j) => {
    const to = typeof f.to === "string" ? f.to : "";
    if (text(f.type) !== "relation" || !text(to) || names.has(to) || TAKEN_TARGETS.has(to)) return;
    if (offListTarget(to) && held.has(heldKey(String(o.name), String(f.key), to))) return;
    err(`$.objects[${i}].fields[${j}].to`, OTHER_APP_TARGET_RE.test(to)
      ? `The field links to ${to}, which is no core target. Link to an object of this app or to ${[...TAKEN_TARGETS].join(", ")}.`
      : `The field links to ${to}, and the app has no such object.`);
  }));
  checkAccess(manifest, objects, err);
  checkSensitivity(objects, err);
  checkExports(manifest, objects, err);
  checkSearch(manifest, objects, err);
  checkRestrictedReads(manifest, objects, err);
  checkNotes(objects, list(manifest.actions), err);

  const actions = list(manifest.actions);
  const actionIds = new Set<string>();
  actions.forEach((a, i) => {
    const at = `$.actions[${i}]`;
    const id = text(a.id);
    if (!id) err(`${at}.id`, "An action needs an id.");
    else if (actionIds.has(id)) err(`${at}.id`, `Two actions are named ${id}. Rename one.`);
    actionIds.add(id);
    const uses = text(a.uses);
    if (!uses) err(`${at}.uses`, `The ${id || "action"} action names nothing to run.`);
    const m = /^object:([a-z][a-z0-9_]*)\./.exec(uses);
    if (m && !names.has(m[1])) err(`${at}.uses`, `The ${id || "action"} action works on ${m[1]}, and the app has no such object.`);
  });

  const viewIds = new Set<string>();
  list(manifest.views).forEach((v, i) => {
    const at = `$.views[${i}]`;
    const id = text(v.id);
    if (!id) err(`${at}.id`, "A view needs an id.");
    else if (viewIds.has(id)) err(`${at}.id`, `Two views are named ${id}. Rename one.`);
    viewIds.add(id);
    const block = text(v.block);
    if (!BLOCKS.has(block)) err(`${at}.block`, `The view block ${block || "(none)"} is not one Studio knows.`);
    const object = text(v.object);
    if (object && !names.has(object)) err(`${at}.object`, `The ${id || "view"} view shows ${object}, and the app has no such object.`);
    // STU task 4848: a form whose submit is a logic action reads no object. It draws its own inputs.
    const submit = text(v.submit);
    const logicForm = block === "form" && !!submit && actions.some((a) => text(a.id) === submit && text(a.uses).startsWith("logic:"));
    if (block === "recordPdf") {
      checkRecordPdf(at, id, v, objects, actions, err);
    } else if (block === "code") {
      // L1b D1: a code view names its screen, and the server refuses it with no screen.
      if (!text(v.screen)) err(`${at}.screen`, `The ${id || "view"} view is a code view, and it names no screen.`);
    } else if (checkCoreView(at, id, block, v, actions, err)) {
      return;
    } else if (!object && !isObject(v.source) && block !== "markdown" && !logicForm) {
      warn(`${at}.object`, `The ${id || "view"} view has no object or source, so it shows nothing yet.`);
    }
    checkCard(at, id, block, v, objects, err);
  });

  if (objects.length === 0) warn("$.objects", "The app holds no object yet. Ask Mira what it should track.");
  for (const o of objects) {
    const name = text(o.name);
    if (name && !actions.some((a) => text(a.uses) === `object:${name}.list`)) {
      warn("$.actions", `The ${name} object has no list action, so its records cannot show.`);
    }
  }

  checkHeaderCounts(manifest, names, actions, warn);

  const size = JSON.stringify(manifest).length;
  if (size > CHAT_CAP) warn("$", `The draft is ${size} characters. Mira can edit ${CHAT_CAP}. Start a new, smaller app, and add the parts to it one at a time.`);
  return out;
}

/** BRAIN-8b-2. The keys that a table of a core list never holds: `_NO_CORE_KEYS` of `studio_manifest.py`. */
const NO_CORE_KEYS = ["object", "fields", "row_actions", "actions", "submit", "emphasis", "cover", "card", "sort", "group_by", "start", "end"];

/**
 * BRAIN-8b-2. The problems of a view whose source action uses a core read, at the paths of `core_view_problems` in
 * `studio_manifest.py`. True when the view is one, so no other check of an object view runs.
 */
function checkCoreView(
  at: string,
  id: string,
  block: string,
  v: Record<string, unknown>,
  actions: Record<string, unknown>[],
  err: (path: string, message: string) => void,
): boolean {
  const source = isObject(v.source) ? v.source : {};
  const uses = text(source.action) ? text(actions.find((a) => text(a.id) === text(source.action))?.uses) : "";
  if (!isCoreRead(uses)) return false;
  const known = (CORE_COLUMNS[uses] ?? []).map((c) => c[0]);
  const name = id || "view";
  if (block !== "table" || known.length === 0) {
    err(`${at}.source.action`, `The ${name} view cannot show ${uses}. Only a table view shows a list of CRM records or project tasks.`);
    return true;
  }
  const holds = (x: unknown) => (Array.isArray(x) ? x.length > 0 : isObject(x) ? Object.keys(x).length > 0 : Boolean(x));
  for (const key of NO_CORE_KEYS) {
    if (holds(v[key])) err(`${at}.${key}`, `The ${name} view shows ${uses}, so it takes no ${key}. Remove it.`);
  }
  for (const key of ["object", "args"]) {
    if (holds(source[key])) err(`${at}.source.${key}`, `The ${name} view shows ${uses}, so its source takes no ${key}. Remove it.`);
  }
  const columns = Array.isArray(v.columns) ? v.columns : [];
  if (columns.length === 0) err(`${at}.columns`, `The ${name} view names no column. Use: ${known.join(", ")}.`);
  columns.forEach((c, i) => {
    if (!known.includes(String(c))) err(`${at}.columns[${i}]`, `${String(c)} is no column of ${uses}. Use: ${known.join(", ")}.`);
    else if (columns.indexOf(c) !== i) err(`${at}.columns[${i}]`, `The ${name} view names the column ${String(c)} two times. Remove one.`);
  });
  return true;
}

/**
 * True when the door takes `object:<name>.list` from these actions (`verbMap`), so a header count of
 * that object shows. The Pages tab reads the same rule (task 4365), so the two never disagree.
 */
export function countCanShow(actions: unknown, name: string): boolean {
  const list = Array.isArray(actions) ? actions : [];
  return !!verbMap(list as unknown as DeclaredAction[])[`object:${name}.list`];
}

/**
 * STU-AF7b. A header count reads `object:<name>.list` through the door. With no action that the door
 * takes for that verb (`verbMap`), the page draws no count and says nothing. A2 does not refuse it,
 * so this warning tells the author. An object that the app does not have is the refusal of A2.
 */
function checkHeaderCounts(
  manifest: Record<string, unknown>,
  names: ReadonlySet<string>,
  actions: Record<string, unknown>[],
  warn: (path: string, message: string) => void,
): void {
  const pages = Array.isArray(manifest.pages) ? manifest.pages : [];
  pages.forEach((p, i) => {
    if (!isObject(p) || !isObject(p.header) || !isObject(p.header.count)) return;
    const name = text(p.header.count.object);
    if (!names.has(name) || countCanShow(actions, name)) return;
    warn(`$.pages[${i}].header.count.object`,
      `The header count of the ${text(p.id) || "unnamed"} page does not show. Add an action that uses object:${name}.list.`);
  });
}

/**
 * STU-D13d. A `recordPdf` view names its object, one `file` field with no `many`, and the object has
 * an action that uses `object:<object>.render`. These are the five problems of `_check_record_pdf` in
 * `studio_manifest.py`, at the same paths. An object or a field that the app does not have gets its
 * own problem, so this check skips it.
 */
function checkRecordPdf(
  at: string,
  id: string,
  v: Record<string, unknown>,
  objects: Record<string, unknown>[],
  actions: Record<string, unknown>[],
  err: (path: string, message: string) => void,
): void {
  const name = text(v.object) || (isObject(v.source) ? text(v.source.object) : "");
  if (!name) {
    err(`${at}.object`, `The ${id || "PDF"} view names no object. Name the object of its record.`);
    return;
  }
  const object = objects.find((o) => text(o.name) === name);
  if (!object) return;
  const fields = Array.isArray(v.fields) ? v.fields : [];
  if (fields.length === 0) {
    err(`${at}.fields`, `The ${id || "PDF"} view names no file field. Name one file field.`);
  } else if (fields.length > 1) {
    err(`${at}.fields`, `The ${id || "PDF"} view names ${fields.length} fields. Keep the file field only.`);
  } else {
    const field = list(object.fields).find((f) => text(f.key) === text(fields[0]));
    if (field && text(field.type) !== "file") {
      err(`${at}.fields[0]`, `The ${text(field.key)} field is not a file field. Name a file field.`);
    } else if (field && field.many === true) {
      err(`${at}.fields[0]`, `The ${text(field.key)} field holds many files. Name a file field that holds one.`);
    }
  }
  if (!actions.some((a) => text(a.uses) === `object:${name}.render`)) {
    err(at, `The ${id || "PDF"} view needs an action that uses object:${name}.render.`);
  }
}

/**
 * STU-LOOK-2c. `emphasis: "card"` sits on a table view. `cover` sits with it and names a file field of
 * the view's object. These are the problems of `_check_card` in `studio_manifest.py`, at the same paths.
 * An object that the app does not have gets its own problem, so this check skips it.
 */
function checkCard(
  at: string,
  id: string,
  block: string,
  v: Record<string, unknown>,
  objects: Record<string, unknown>[],
  err: (path: string, message: string) => void,
): void {
  if (v.emphasis !== undefined && v.emphasis !== null && v.emphasis !== "card") {
    err(`${at}.emphasis`, `The ${id || "view"} view has an emphasis that Studio does not know. The one value is "card".`);
  } else if (v.emphasis !== undefined && v.emphasis !== null && block !== "table") {
    err(`${at}.emphasis`, `The ${id || "view"} view is not a table, so it cannot draw cards. Remove emphasis, or use a table view.`);
  }
  if (v.cover === undefined || v.cover === null) return;
  if (v.emphasis !== "card") {
    err(`${at}.cover`, `A cover sits on a card list. Add emphasis "card" to the ${id || "view"} view, or remove the cover.`);
    return;
  }
  const own = text(v.object);
  const src = isObject(v.source) ? text(v.source.object) : "";
  if (own && src && own !== src) return;
  const name = own || src;
  if (!name) {
    err(`${at}.object`, `The ${id || "view"} view has a cover, so it names its object. Add the object.`);
    return;
  }
  const object = objects.find((o) => text(o.name) === name);
  if (!object) return;
  const cover = text(v.cover);
  const field = list(object.fields).find((f) => text(f.key) === cover);
  if (!field) err(`${at}.cover`, `The cover ${cover || "(none)"} is not a field of ${name}.`);
  else if (text(field.type) !== "file") err(`${at}.cover`, `The ${cover} field is not a file field. Name a file field for the cover.`);
}

/**
 * D22b-1. The four fields of a notes object: the type and the parts that each holds. The twin of
 * `studio_fields.NOTES_FIELDS`. `on` must also name the parent by its bare name.
 */
const NOTES_FIELDS: Record<string, { type: string; parts: Record<string, unknown> }> = {
  on: { type: "relation", parts: { hot: true, required: true } },
  body: { type: "longText", parts: { required: true } },
  author: { type: "person", parts: { hot: true, fill: "author" } },
  at: { type: "datetime", parts: { hot: true, fill: "created" } },
};

/** D22b-1. The one value of `fill` that each type takes, the twin of `studio_fields.FILL_KINDS`. */
const FILL_KINDS: Record<string, string> = { person: "author", datetime: "created" };

/**
 * D22b-1. The quick checks of a notes object, the twin of `studio_manifest._check_notes` and
 * `_check_notes_actions`. A notes object names another object, is append-only, holds no rules and no
 * access, and holds the four fields. Only a notes object takes `fill`. No action changes or deletes a
 * note, and no `set` names a filled field.
 */
function checkNotes(
  objects: Record<string, unknown>[],
  actions: Record<string, unknown>[],
  err: (path: string, message: string) => void,
): void {
  const byName = new Map(objects.map((o) => [text(o.name), o]));
  const notes = new Set<string>();
  const filled = new Map<string, Set<string>>();
  objects.forEach((o, i) => {
    const at = `$.objects[${i}]`;
    const name = text(o.name);
    const fields = list(o.fields);
    filled.set(name, new Set(fields.filter((f) => f.fill != null).map((f) => text(f.key))));
    // The twin of `studio_fields._check_fill`: one fill value for each of two types, and a filled field
    // takes no `required` and no `many`, because the store fills it.
    fields.forEach((f, j) => {
      if (f.fill == null) return;
      const fat = `${at}.fields[${j}]`;
      if (FILL_KINDS[text(f.type)] !== f.fill) {
        err(`${fat}.fill`, "Only a person field takes fill author, and only a datetime field takes fill created.");
        return;
      }
      for (const flag of ["required", "many"]) {
        if (f[flag] === true) err(`${fat}.${flag}`, `A filled field takes no ${flag}. The store fills it.`);
      }
    });
    if (o.notes_of == null) {
      fields.forEach((f, j) => {
        if (f.fill != null) err(`${at}.fields[${j}].fill`, "Only a notes object takes fill. Add notes_of, or remove it.");
      });
      return;
    }
    notes.add(name);
    const parentName = text(o.notes_of);
    const parent = byName.get(parentName);
    if (!parent || parentName === name) {
      err(`${at}.notes_of`, "A notes object names another object of this app.");
      return;
    }
    if (o.access != null || parent.access != null) err(`${at}.notes_of`, "A notes object and its parent take no access yet. Remove the access.");
    if (o.append_only !== true) err(`${at}.append_only`, "A notes object is append-only. Set append_only to true.");
    if (list(o.rules).length > 0) err(`${at}.rules`, "A notes object takes no rules. Remove them.");
    const keys = fields.map((f) => text(f.key));
    if (keys.length !== 4 || !Object.keys(NOTES_FIELDS).every((k) => keys.includes(k))) {
      err(`${at}.fields`, "A notes object holds exactly four fields: on, body, author and at. Remove each other field.");
      return;
    }
    for (const f of fields) {
      const want = NOTES_FIELDS[text(f.key)];
      const bad = text(f.type) !== want.type || f.many === true
        || Object.entries(want.parts).some(([part, value]) => f[part] !== value)
        || (f.key === "on" && (text(f.to) !== parentName || f.lines != null));
      if (bad) {
        err(`${at}.fields`, `The ${text(f.key)} field of a notes object has the wrong shape. Ask Mira to rebuild it.`);
        return;
      }
    }
  });
  actions.forEach((a, i) => {
    const m = /^object:([a-z][a-z0-9_]*)\.([a-z_]+)$/.exec(text(a.uses));
    if (!m) return;
    if (notes.has(m[1]) && (m[2] === "update" || m[2] === "delete")) {
      err(`$.actions[${i}].uses`, `Records of the notes object ${m[1]} never change or go. Remove this action.`);
    }
    const set = isObject(a.set) ? Object.keys(a.set) : [];
    for (const key of set) {
      if (filled.get(m[1])?.has(key)) err(`$.actions[${i}].set.${key}`, `The store fills the ${key} field. Remove it from set.`);
    }
  });
}

/** `<field> = $me`, the one row rule of C8a (`studio_access._WHERE_RE`). */
const WHERE_RE = /^\s*([a-z][a-z0-9_]{0,47})\s*=\s*\$me\s*$/;

/**
 * C8a. The row rules of each object, as `studio_access.check_access_fit` checks them: a grant names
 * a declared role, its read is `all` or a `where` on a person field, and that field is hot. The
 * server check stays the gate.
 */
function checkAccess(
  manifest: Record<string, unknown>,
  objects: Record<string, unknown>[],
  err: (path: string, message: string) => void,
): void {
  const roles = new Set((Array.isArray(manifest.roles) ? manifest.roles : []).map(text));
  // Fix round 4 (rule 19): the field of each line object that links a line to its record.
  const vias = new Map<string, Set<string>>();
  objects.forEach((o) => {
    list(o.fields).forEach((f) => {
      const child = text(f.lines) ? text(f.to) : "";
      if (child) vias.set(child, (vias.get(child) ?? new Set<string>()).add(text(f.lines)));
    });
  });
  objects.forEach((o, i) => {
    const fields = new Map(list(o.fields).map((f) => [text(f.key), f]));
    list(o.access).forEach((g, k) => {
      const at = `$.objects[${i}].access[${k}]`;
      const role = text(g.role);
      if (!roles.has(role)) err(`${at}.role`, `The role ${role || "(none)"} is not in the roles of the app.`);
      const hides = Array.isArray(g.hide) ? g.hide.map(text) : [];
      const via = hides.find((h) => vias.get(text(o.name))?.has(h));
      if (via) err(`${at}.hide`, `The field ${via} links each line to its record, so a grant cannot hide it.`);
      if (g.read === "all") return;
      const where = isObject(g.read) && typeof g.read.where === "string" ? WHERE_RE.exec(g.read.where) : null;
      if (!where) {
        err(`${at}.read`, "A read is all, or a where that names a person field: employee = $me.");
        return;
      }
      const field = fields.get(where[1]);
      if (!field || text(field.type) !== "person" || field.many === true) {
        err(`${at}.read`, `The row rule reads ${where[1]}, and it is not a person field of this object.`);
      } else if (field.hot !== true) {
        err(`${at}.read`, `The row rule reads ${where[1]}, so the field must be hot. Turn it hot.`);
      }
    });
  });
  // Fix round 1: the lines of a table with access need their own access (`_check_open_lines`).
  const index = new Map(objects.map((o, i) => [text(o.name), i]));
  const flagged = new Set<string>();
  objects.forEach((o) => {
    if (!Array.isArray(o.access)) return;
    list(o.fields).forEach((f) => {
      const child = text(f.lines) ? text(f.to) : "";
      const ci = index.get(child);
      if (ci === undefined || flagged.has(child) || Array.isArray(objects[ci].access)) return;
      flagged.add(child);
      err(`$.objects[${ci}]`, `The ${child} object is the lines of ${text(o.name)}, which has access. Give it access too.`);
    });
  });
}

/** SHARE-2a. The levels of a field, the twin of `studio_fields.SENSITIVITIES`. */
const SENSITIVITIES = ["normal", "personal", "restricted"];

/** The fields that a rule reads by key: the twin of `Rule.hot_keys` for the four kinds that take a level. */
function keyedBy(rule: Record<string, unknown>, restricted: boolean): string[] {
  const kind = text(rule.kind);
  const part = (v: unknown) => (isObject(v) ? text(v.field) : "");
  const keys = (v: unknown) => (Array.isArray(v) ? v.map(text) : []);
  if (kind === "hierarchy") return [text(rule.field)];
  if (kind === "timer") return [text(rule.field), part(rule.pause), text(rule.person)];
  if (kind === "unique" && restricted) return keys(rule.fields);
  if (kind === "group_sum_min" && restricted) return [text(rule.field), ...keys(rule.group_by)];
  return [];
}

/**
 * SHARE-2a. The declared level of each field, and the `reveal` of each grant, the twin of
 * `studio_sensitivity.level_problems` for a level that the draft declares. The server also checks a level
 * that a computed field takes from its inputs, and the stored levels. The cases of both twins are in
 * `tests/fixtures/studio_sensitivity_cases.json`.
 */
function checkSensitivity(objects: Record<string, unknown>[], err: (path: string, message: string) => void): void {
  const vias = new Set(objects.flatMap((o) => list(o.fields).filter((f) => text(f.lines)).map((f) => `${text(f.to)}.${text(f.lines)}`)));
  objects.forEach((o, i) => {
    const name = text(o.name);
    const grants = list(o.access);
    const wheres = new Set(grants.map((g) => (isObject(g.read) ? WHERE_RE.exec(String(g.read.where))?.[1] : undefined)));
    const fields = list(o.fields);
    fields.forEach((f, j) => {
      const level = f.sensitivity;
      if (level == null || level === "normal") return;
      const key = text(f.key);
      const no = (why: string) => err(`$.objects[${i}].fields[${j}].sensitivity`, `The ${key} field ${why}`);
      if (!SENSITIVITIES.includes(level as string)) return no("has a level that Studio does not know. Use normal, personal or restricted.");
      const restricted = level === "restricted";
      if (text(f.type) === "file") no("is a file field, so it takes no level. Remove it.");
      if (text(f.lines)) no("is a lines field, so it takes no level. Remove it.");
      if (vias.has(`${name}.${key}`)) no("links each line to its record, so it takes no level. Remove it.");
      if (wheres.has(key)) no("is read by a row rule, so it takes no level. Remove it.");
      if (restricted && !Array.isArray(o.access)) no(`is restricted, so ${name} needs access.`);
      if (restricted && f.hot === true) no("is restricted, so it cannot be hot. Turn it cold.");
      const rule = list(o.rules).find((r) => keyedBy(r, restricted).includes(key));
      if (rule) no(`has a level, and the rule ${text(rule.name)} reads it. Remove the rule or the level.`);
    });
    const known = new Set(fields.map((f) => text(f.key)));
    grants.forEach((g, k) => {
      if (g.reveal == null) return;
      const at = `$.objects[${i}].access[${k}].reveal`;
      if (!Array.isArray(g.reveal)) return err(at, "The reveal of a grant is a list of field keys of this object.");
      const keys = g.reveal.map(text);
      const bad = keys.find((r) => !known.has(r));
      if (bad !== undefined) err(at, `The field ${bad || "(none)"} of reveal is not a field of this object.`);
      else if (new Set(keys).size !== keys.length) err(at, "The reveal of a grant names each field once.");
    });
  });
}

/**
 * BRAIN-9a and SHARE-2a. No export gives a field with a level, the twin of
 * `studio_sensitivity.export_problems`. A computed field takes the level of its inputs (`packageLevels`). The
 * server also checks the stored levels, which a draft can leave out.
 * BRAIN-9c: `copy` is true or absent, the twin of the validator of `ExportDef`.
 */
function checkExports(
  manifest: Record<string, unknown>, objects: Record<string, unknown>[], err: (path: string, message: string) => void,
): void {
  const levels = packageLevels(objects);
  list(manifest.exports).forEach((e, i) => {
    if (Object.hasOwn(e, "copy") && e.copy !== true) err(`$.exports[${i}].copy`, "The copy key of an export takes the value true only. For no copy, leave the key out.");
    (Array.isArray(e.fields) ? e.fields : []).forEach((raw, j) => {
      const level = levels[text(e.object)]?.[text(raw)];
      if (level !== "personal" && level !== "restricted") return;
      err(`$.exports[${i}].fields[${j}]`, `The ${text(raw)} field of ${text(e.object)} is ${level}, so no export gives it. Remove it from exports.`);
    });
  });
}

/** BRAIN-10a. The field types that hold a text to embed, the twin of `SEARCH_FIELD_TYPES`. */
const SEARCH_FIELD_TYPES = ["text", "longText", "richText"];
const SEARCH_KEY_RE = /^[a-z][a-z0-9_]{0,47}$/;

/**
 * BRAIN-10a. The opt-in of an object to the search by meaning, the twin of `SearchDef`, `_check_search` and
 * `studio_sensitivity.search_problems`. The server also checks the stored levels, which a draft can leave out,
 * and the flag of the organization. The cases of both twins are in `tests/fixtures/studio_search_meaning_cases.json`.
 */
function checkSearch(manifest: Record<string, unknown>, objects: Record<string, unknown>[], err: (path: string, message: string) => void): void {
  const shell = isObject(manifest.shell) ? manifest.shell : {};
  const listed: unknown[] = Array.isArray(shell.search) ? shell.search : [];
  const levels = packageLevels(objects);
  // The server reads the rules below only when the shape of the whole manifest is right. A level that it does
  // not know is a wrong shape too, and `checkSensitivity` names it.
  let shape = objects.every((o) => list(o.fields).every((f) => f.sensitivity == null || SENSITIVITIES.includes(f.sensitivity as string)));
  objects.forEach((o, i) => {
    if (o.search == null) return;
    const at = `$.objects[${i}].search`;
    const no = (path: string, message: string) => {
      shape = false;
      err(path, message);
    };
    if (!isObject(o.search)) return no(at, "The search of an object holds fields and semantic.");
    for (const key of Object.keys(o.search)) {
      if (key !== "fields" && key !== "semantic") no(`${at}.${key}`, `The search of an object takes no ${key}. Remove it.`);
    }
    if (o.search.semantic !== true) no(`${at}.semantic`, "The semantic key takes the value true only. For no search by meaning, remove search.");
    const keys: unknown[] = Array.isArray(o.search.fields) ? o.search.fields : [];
    if (keys.length < 1 || keys.length > MAX_SEARCH_FIELDS) return no(`${at}.fields`, `The search of ${text(o.name)} names 1 to ${MAX_SEARCH_FIELDS} fields.`);
    keys.forEach((key, j) => {
      if (typeof key !== "string" || !SEARCH_KEY_RE.test(key)) no(`${at}.fields[${j}]`, "A field of search is the key of a field, such as notes.");
    });
  });
  if (!shape) return;
  objects.forEach((o, i) => {
    if (!isObject(o.search)) return;
    const at = `$.objects[${i}].search`;
    const name = text(o.name);
    const keys: unknown[] = Array.isArray(o.search.fields) ? o.search.fields : [];
    if (!listed.includes(name)) err(at, `The ${name} object is not in shell.search. Add it there, or remove search.`);
    const fields = list(o.fields);
    keys.forEach((raw, j) => {
      const fat = `${at}.fields[${j}]`;
      const key = text(raw);
      const field = fields.find((f) => text(f.key) === key);
      const level = levels[name]?.[key];
      if (keys.indexOf(raw) !== j) err(fat, `The search names the ${key} field twice.`);
      if (!key || !field) return err(fat, `The field ${key || "(none)"} of search is not a field of ${name}.`);
      if (!SEARCH_FIELD_TYPES.includes(text(field.type)) || field.many === true) {
        err(fat, `The ${key} field is not one text. Name a text, longText or richText field without many.`);
      }
      if (level === "personal" || level === "restricted") {
        err(fat, `The ${key} field of ${name} is ${level}, so no search by meaning reads it. Remove it from search.`);
      }
    });
  });
}

/**
 * SHARE-2c-2. No view filters, sorts, groups or measures a restricted field, the twin of `field_reads` and
 * `read_problems` of `studio_sensitivity.py`. A computed field takes the level of the fields that it reads
 * (`packageLevels`). The server also checks the stored levels, which a draft can leave out.
 */
function checkRestrictedReads(manifest: Record<string, unknown>, objects: Record<string, unknown>[], err: (path: string, message: string) => void): void {
  if (!objects.some((o) => list(o.fields).some((f) => f.sensitivity === "restricted"))) return;
  const levels = packageLevels(objects);
  const uses = new Map(list(manifest.actions).reverse().map((a) => [text(a.id), text(a.uses)]));
  (Array.isArray(manifest.views) ? manifest.views : []).forEach((v: unknown, i) => {
    if (!isObject(v)) return;
    const source = isObject(v.source) ? v.source : {};
    const args = isObject(source.args) ? source.args : {};
    const object = /^object:([^.]+)/.exec(uses.get(text(source.action)) ?? "")?.[1] ?? (text(source.object) || text(v.object));
    const no = (at: string, key: unknown, act: string) => {
      if (levels[object]?.[text(key)] === "restricted") err(`$.views[${i}].${at}`, `The view ${text(v.id)} has a ${act} on ${text(key)}, which is restricted. That works for no person. Remove it.`);
    };
    no("sort", v.sort, "sort");
    no("group_by", v.group_by, "group");
    // The screen asks the door for the days that the calendar shows.
    if (v.block === "calendar") no("start", v.start, "filter");
    for (const [key, act] of [["filter", "filter"], ["sort", "sort"], ["group_by", "group"], ["measures", "measure"]]) {
      const part = args[key];
      if (Array.isArray(part)) part.forEach((x, j) => { if (isObject(x)) no(`source.args.${key}[${j}].field`, x.field, act); });
      else if (isObject(part)) no(`source.args.${key}.field`, part.field, act);
    }
  });
}

export function countProblems(problems: readonly Problem[]): { errors: number; warnings: number } {
  const errors = problems.filter((p) => p.severity === "error").length;
  return { errors, warnings: problems.length - errors };
}

/** The panel header: "0 errors · 1 warning". */
export function problemsLine(problems: readonly Problem[]): string {
  const { errors, warnings } = countProblems(problems);
  return `${errors} error${errors === 1 ? "" : "s"} · ${warnings} warning${warnings === 1 ? "" : "s"}`;
}
