/**
 * What a change does to an app, in plain words (`ai_studio.md` §14, slice G5). Pure.
 *
 * `diffManifests(before, after)` finds the changes between two manifests. Records are keyed by
 * `name`, fields by `key` inside their record, and views, actions, pages and workflows by `id`. So
 * a reorder is no change. `diffLines` turns the changes into short lines, with each name inside
 * « ». The IDE shows them in the change bar (after a change lands in the draft) and in the Publish
 * dialog (before a change goes live).
 *
 * A name comes from the manifest, and nobody can trust it. So a name loses its invisible and control
 * characters, loses « and », and stops at 36 characters (the rule of the chat card names).
 */
import { EDITOR, roleName } from "./appAccessModel";
import { stableJson } from "./dataDoor";
import { chatOpenedOf, closedOf, EVERY, type Levels, MORE, moreRolesOf, openedOf, packageLevels, rankOf, readersOf } from "./packageLevels";

export type ChangeKind =
  | "app-name" | "app-purpose"
  | "reveal-add" | "chat-add" | "more-roles" | "level-down" | "object-closes"
  | "object-add" | "object-remove" | "object-label" | "object-rules" | "object-access"
  | "field-add" | "field-remove" | "field-label" | "field-type" | "field-required" | "field-optional"
  | "field-options" | "field-other"
  | "view-add" | "view-remove" | "view-title" | "view-object" | "view-block" | "view-other"
  | "action-add" | "action-remove" | "action-other" | "record-actions-add" | "record-actions-remove"
  | "page-add" | "page-remove" | "page-other"
  | "workflow-add" | "workflow-remove" | "workflow-other"
  | "order" | "other-parts"
  | "export-add" | "export-remove" | "copy-add" | "copy-remove"
  | "send-add" | "send-remove"
  | "object-writer" | "object-final" | "object-not-final" | "object-notes" | "object-other"
  | "write-add" | "write-remove" | "write-other"
  | "part";

export interface Change {
  kind: ChangeKind;
  /** The thing that changed: a record, a field, a view, an action, a page, a workflow or a part. */
  name: string;
  /** The record that holds a field. */
  in?: string;
  /** The value before and after, for a rename or a retype. */
  from?: string;
  to?: string;
  /** The record actions that one line folds: list, get, create, update, delete. */
  verbs?: string[];
  /** The fields that one line of an export, or of the search by meaning, names. */
  fields?: string[];
}

export const MAX_NAME = 36;
const HIDDEN = /[\p{Cc}\p{Cf}\p{Zl}\p{Zp}\p{Co}\p{Cn}\p{Default_Ignorable_Code_Point}\u2800\uFFFC]/gu;

/** A name for a line: no hidden characters, no « or », one line, at most 36 characters. One parameter: callers map it. */
export const cleanName = (raw: unknown): string => cutName(raw, MAX_NAME);

function cutName(raw: unknown, max: number): string {
  const text = typeof raw === "string" ? raw : typeof raw === "number" ? String(raw) : "";
  const flat = text.replace(/\s+/g, " ").replace(HIDDEN, "").replace(/[«»]/g, "").trim();
  const chars = [...flat];
  return chars.length > max ? `${chars.slice(0, max - 1).join("")}…` : flat;
}

const isObject = (v: unknown): v is Record<string, unknown> => typeof v === "object" && v !== null && !Array.isArray(v);
const same = (a: unknown, b: unknown): boolean => stableJson(a ?? null) === stableJson(b ?? null);
const str = (v: unknown): string => (typeof v === "string" ? v : "");
const list = (v: unknown): Record<string, unknown>[] => (Array.isArray(v) ? v.filter(isObject) : []);

/** Index the items of a list by a key. The first item of a key wins. */
function byKey(items: Record<string, unknown>[], key: string): Map<string, Record<string, unknown>> {
  const out = new Map<string, Record<string, unknown>>();
  for (const it of items) {
    const k = str(it[key]);
    if (k && !out.has(k)) out.set(k, it);
  }
  return out;
}

/** What shows for a record or a field: its label, else its key. A label of hidden characters is no label. */
const shown = (item: Record<string, unknown>, key: string): string => cleanName(item.label) || cleanName(item[key]);

/**
 * {@link shown}, with the full key after it when another item of `items` shows the same label or has that label as its
 * key. So the owner can tell the two apart in a line that opens data.
 */
function told(items: Record<string, unknown>[], item: Record<string, unknown>, key: string): string {
  const word = shown(item, key);
  const full = cutName(item[key], 99);
  const same = (w: string) => w.toLowerCase() === word.toLowerCase();
  const twin = items.some((o) => str(o[key]) !== str(item[key]) && (same(shown(o, key)) || same(cleanName(o[key]))));
  return twin && word !== full ? `${word} (${full})` : word;
}
const viewShown = (v: Record<string, unknown>): string => cleanName(str(v.title) || str(v.id));
const actionShown = (a: Record<string, unknown>): string => cleanName(str(a.title) || str(a.id));

const HANDLED = new Set(["studio", "kind", "id", "name", "purpose", "objects", "actions", "views", "pages", "workflows", "exports"]);
const PART_WORDS: Record<string, string> = {
  connections: "connections", team: "team", skill: "skill of the app", shell: "shell settings",
  contributes: "contributions", extends: "base app", slots: "slots", needs: "needs", overrides: "overrides", nav: "rail",
};

/**
 * True when the items that both lists hold stand in another order. The app draws these lists in
 * manifest order (views and pages in `pageModel.ts`, records and fields in the Data tab, actions in
 * the Explorer), so a move is a real change. An add or a remove moves no common item.
 */
function reordered(before: unknown, after: unknown, key: string): boolean {
  const b = list(before).map((x) => str(x[key])).filter(Boolean);
  const a = list(after).map((x) => str(x[key])).filter(Boolean);
  const inA = new Set(a);
  const inB = new Set(b);
  const bs = b.filter((k) => inA.has(k));
  const as = a.filter((k) => inB.has(k));
  return bs.length === as.length && bs.some((k, i) => k !== as[i]);
}

/** Compare two lists of items with a key. `add`, `remove` and `both` make the changes. */
function compareKeyed(
  before: Record<string, unknown>[], after: Record<string, unknown>[], key: string,
  on: { add: (a: Record<string, unknown>) => void; remove: (b: Record<string, unknown>) => void; both: (b: Record<string, unknown>, a: Record<string, unknown>) => void },
): void {
  const b = byKey(before, key);
  const a = byKey(after, key);
  for (const [k, item] of a) if (!b.has(k)) on.add(item);
  for (const [k, item] of b) if (!a.has(k)) on.remove(item);
  for (const [k, item] of a) {
    const old = b.get(k);
    if (old && !same(old, item)) on.both(old, item);
  }
}

function diffFields(out: Change[], obj: string, before: unknown, after: unknown): void {
  compareKeyed(list(before), list(after), "key", {
    add: (f) => out.push({ kind: "field-add", name: shown(f, "key"), in: obj }),
    remove: (f) => out.push({ kind: "field-remove", name: shown(f, "key"), in: obj }),
    both: (b, a) => {
      const name = shown(a, "key");
      if (str(b.label) !== str(a.label)) out.push({ kind: "field-label", name, in: obj, from: cleanName(str(b.label) || str(b.key)), to: name });
      if (b.type !== a.type) out.push({ kind: "field-type", name, in: obj, from: cleanName(b.type), to: cleanName(a.type) });
      if (!!b.required !== !!a.required) out.push({ kind: a.required ? "field-required" : "field-optional", name, in: obj });
      if (!same(b.options, a.options)) out.push({ kind: "field-options", name, in: obj });
      // Another property changed (relation target, many, hot). Say so once.
      const rest = (f: Record<string, unknown>) => ({ ...f, label: 0, type: 0, required: 0, options: 0 });
      if (!same(rest(b), rest(a))) out.push({ kind: "field-other", name, in: obj });
    },
  });
}

/**
 * SHARE-2c-2. What a publish opens: each new right to a sensitive field, and each level that goes down. The twin of
 * `raw_opened` of `studio_sensitivity.py`. It compares the rights and not the text of the grants, so a record type that
 * loses its `access` and a `hide` that goes show too. The lines come first, so no cut hides one.
 */
function diffOpened(before: unknown, after: unknown, stored?: Levels): Change[] {
  const was = packageLevels(before, stored);
  const now = packageLevels(after, was);
  const could = readersOf(before, was);
  const can = readersOf(after, now);
  const chat = chatOpenedOf(before, was, after, now);
  // No single line can name a member who reads a computed field only with two roles together.
  const more: Change[] = moreRolesOf(before, was, after, now).size > 0 ? [{ kind: "more-roles", name: "" }] : [];
  // A loss too (SHARE-2c-2c): a member with no role no longer sees the records of an open record type that closes.
  const byName = byKey(list(after), "name");
  for (const name of closedOf(before, was, after, now)) more.push({ kind: "object-closes", name: shown(byName.get(name)!, "name") });
  return [...byKey(list(after), "name")].flatMap(([name, o]) => {
    const fields = byKey(list(o.fields), "key");
    const word = (k: string) => shown(fields.get(k) ?? { key: k }, "key");
    const reveals = openedOf(could.get(name) ?? [], can.get(name) ?? [])
      .map((p): Change => ({ kind: "reveal-add", name: word(p.key), in: shown(o, "name"), ...(p.role === EVERY ? {} : { to: cleanName(p.role) }) }));
    const lower = Object.entries(now[name]).filter(([k, level]) => rankOf(level) < rankOf(was[name]?.[k]))
      .map(([k, level]): Change => ({ kind: "level-down", name: word(k), in: shown(o, "name"), from: was[name][k], to: level }));
    // Task 6886. The role read the field in the app before. Now its AI chat reads it too.
    const chats = (chat.get(name) ?? [])
      .map((p): Change => ({ kind: "chat-add", name: word(p.key), in: shown(o, "name"), ...(p.role === MORE ? {} : { to: cleanName(p.role) }) }));
    return [...reveals, ...lower, ...chats];
  }).concat(more);
}

/** The keys of some fields, by the name of their record type. */
type Keys = ReadonlyMap<string, ReadonlySet<string>>;
type ListKind = "export-add" | "export-remove" | "copy-add" | "copy-remove" | "send-add" | "send-remove";

/** A line for each record type with fields of `one` that `other` does not hold, with the labels of `m`. */
function fieldLines(kind: ListKind, one: Keys, other: Keys, m: Record<string, unknown> | null): Change[] {
  return [...one].flatMap(([object, keys]) => {
    const fresh = [...keys].filter((k) => !other.get(object)?.has(k));
    if (fresh.length === 0) return [];
    const objects = list(m?.objects);
    const o = byKey(objects, "name").get(object) ?? { name: object };
    const fields = list(o.fields);
    const held = byKey(fields, "key");
    return [{ kind, name: told(objects, o, "name"), fields: fresh.map((k) => told(fields, held.get(k) ?? { key: k }, "key")) }];
  });
}

/**
 * BRAIN-10f. The fields whose text goes to the vendor of the embeddings, for the search by meaning. The twin of
 * `opted_in` of `gateway/studio/record_vectors.py`: the record type also stands in `shell.search`.
 */
export function sentOf(m: Record<string, unknown> | null): Keys {
  const shell = isObject(m?.shell) ? m.shell : {};
  const listed = new Set(Array.isArray(shell.search) ? shell.search : []);
  const out = new Map<string, Set<string>>();
  for (const [name, o] of byKey(list(m?.objects), "name")) {
    if (!listed.has(name) || !isObject(o.search) || o.search.semantic !== true || !Array.isArray(o.search.fields)) continue;
    out.set(name, new Set(o.search.fields.filter((k): k is string => typeof k === "string")));
  }
  return out;
}

/** BRAIN-10f. The fields whose text a version starts or stops to send to an outside AI service. No cut hides a start (`OPENS`). */
function diffSent(before: Record<string, unknown> | null, after: Record<string, unknown>): Change[] {
  const was = sentOf(before);
  const now = sentOf(after);
  return [...fieldLines("send-add", now, was, after), ...fieldLines("send-remove", was, now, before)];
}

/** The part line of an export that changed in another way than its fields. */
const EXPORT_PART = "list of what other apps can read";

/**
 * BRAIN-9d. What the app gives to other apps: one line for each record type, with each field that comes or goes, and one
 * for the fields that they can keep a copy of (`copy: true`, BRAIN-9c). These
 * lines stand with the ones of `diffOpened`, before the rest, and no cut hides a new one (`OPENS`). The twin on an install is
 * `_export_lines` of `studio_consent.py`.
 */
function diffExports(before: Record<string, unknown> | null, after: Record<string, unknown>): Change[] {
  const given = (m: Record<string, unknown> | null, copy = false) => {
    const out = new Map<string, Set<string>>();
    for (const e of list(m?.exports)) {
      if (copy && e.copy !== true) continue;
      const held = out.get(str(e.object)) ?? new Set<string>();
      for (const k of Array.isArray(e.fields) ? e.fields : []) held.add(str(k));
      out.set(str(e.object), held);
    }
    return out;
  };
  const was = given(before);
  const now = given(after);
  const kept = given(before, true);
  const keeps = given(after, true);
  /** The copy that ends for a field that other apps still read. For a field that goes, `export-remove` says it. */
  const ends = new Map([...kept].map(([o, keys]) => [o, new Set([...keys].filter((k) => now.get(o)?.has(k)))] as const));
  const out = [...fieldLines("export-add", now, was, after), ...fieldLines("copy-add", keeps, kept, after),
    ...fieldLines("export-remove", was, now, before), ...fieldLines("copy-remove", ends, keeps, before)];
  // Another property of an export that both hold.
  const rest = (m: Record<string, unknown> | null, held: typeof was) =>
    list(m?.exports).filter((e) => held.has(str(e.object))).map((e) => ({ ...e, fields: 0, copy: e.copy === true ? undefined : e.copy }));
  if (before && !same(rest(before, now), rest(after, was))) out.push({ kind: "part", name: EXPORT_PART });
  return out;
}

/** The one module that writes the records, or "". A broken value is no module, and {@link otherKeys} says its change. */
const moduleOf = (o?: Record<string, unknown>): string => cutName(str(o?.writer), 99);
const isFinal = (o?: Record<string, unknown>): boolean => o?.append_only === true;

/** The names of a list, in one order. Another value stays as it is. */
const names = (v: unknown): unknown => (Array.isArray(v) ? v.map((k) => stableJson(k ?? null)).sort() : (v ?? []));

/** The grants of `access` in one form, as `same_access` of `studio_access.py` compares them. Null for a broken list, which a publish refuses. */
function grantsOf(access: unknown): Record<string, unknown>[] | null {
  const grants = list(access);
  const roles = new Set(grants.map((g) => str(g.role)));
  if (!Array.isArray(access) || grants.length !== access.length || roles.size !== grants.length || roles.has("")) return null;
  if (grants.some((g) => g.write !== undefined && g.write !== null && g.write !== "all")) return null;
  const rows = (read: unknown) => (isObject(read) && typeof read.where === "string" ? { ...read, where: read.where.replace(/\s+/g, "") } : read);
  return grants.map((g): Record<string, unknown> => ({ ...g, read: rows(g.read), hide: names(g.hide), reveal: names(g.reveal) }))
    .sort((x, y) => (str(x.role) < str(y.role) ? -1 : 1));
}

/**
 * What each role can write, as text: a role writes only the records that it reads, and no field that it does not see (`hide`, and a sensitive one with no `reveal`).
 * Only {@link EDITOR} writes a record type with no `access` (`scope_for` of `studio_access.py`). Null for a broken `access`.
 */
function writersOf(o: Record<string, unknown>): Map<string, string> | null {
  if (o.access === undefined || o.access === null) return new Map([[EDITOR, ""]]);
  const grants = grantsOf(o.access);
  return grants && new Map(grants.filter((g) => g.write === "all").map((g) => [str(g.role), stableJson([g.read ?? null, g.hide, g.reveal])]));
}

/** The lines of the write right in `access` (C8a) of a record type that both versions hold. */
function diffWriteGrants(name: string, b: Record<string, unknown>, a: Record<string, unknown>): Change[] {
  const was = writersOf(b);
  const now = writersOf(a);
  if (!was || !now) return [];
  const word = (role: string) => (role === EDITOR ? roleName(role) : cleanName(role));
  const out: Change[] = [];
  for (const [role, what] of now) {
    if (!was.has(role)) out.push({ kind: "write-add", name, to: word(role), from: moduleOf(a) });
    else if (was.get(role) !== what) out.push({ kind: "write-other", name, to: word(role) });
  }
  for (const role of was.keys()) if (!now.has(role)) out.push({ kind: "write-remove", name, to: word(role) });
  return out;
}

/** `access` with no write right, for the line about who can see. {@link diffWriteGrants} says the write right, and it says nothing when one of the two is broken. */
function seers(one: Record<string, unknown>, other: Record<string, unknown>): unknown {
  const grants = writersOf(one) && writersOf(other) ? grantsOf(one.access) : null;
  return grants ? grants.map((g) => ({ ...g, write: 0 })) : one.access;
}

/**
 * Task 6867. Who can write the records of each record type: `writer` and `append_only` (OPM-1a), and the write right of
 * `access`. A new record type says the first two also, because a publish cannot turn `append_only` off again. The lines stand
 * with the ones of `diffOpened`, before the rest, and no cut of the publish box hides one (`OPENS`). The twin on a restore
 * is `_rev_write_lines` of `studio_tools.py`.
 */
function diffWrites(before: unknown, after: unknown): Change[] {
  const objects = list(after);
  const was = byKey(list(before), "name");
  return [...byKey(objects, "name")].flatMap(([key, a]) => {
    const b = was.get(key);
    if (b && same(b, a)) return [];
    const name = told(objects, a, "name");
    const out: Change[] = [];
    if (moduleOf(b) !== moduleOf(a)) out.push({ kind: "object-writer", name, from: moduleOf(b), to: moduleOf(a) });
    if (isFinal(b) !== isFinal(a)) out.push({ kind: isFinal(a) ? "object-final" : "object-not-final", name });
    return b ? [...out, ...diffWriteGrants(name, b, a)] : out;
  });
}

/** True when a key with no line of its own changed, or when its value is broken, so no line says it. */
function otherKeys(b: Record<string, unknown>, a: Record<string, unknown>, searchSaid: boolean): boolean {
  /** An empty list and a key that is not there are the same, and so is a false `append_only`. */
  const value = (v: unknown, k: string) => ((k === "append_only" && v === false) || (Array.isArray(v) && v.length === 0) ? null : v);
  const said: Record<string, boolean> = {
    name: true, label: true, fields: true, rules: true, access: true, search: searchSaid,
    writer: moduleOf(b) !== moduleOf(a), append_only: isFinal(b) !== isFinal(a), notes_of: str(b.notes_of) !== str(a.notes_of),
  };
  return [...new Set([...Object.keys(b), ...Object.keys(a)])].some((k) => !(Object.hasOwn(said, k) && said[k]) && !same(value(b[k], k), value(a[k], k)));
}

function diffObjects(out: Change[], before: unknown, after: unknown, searchSaid: (object: string) => boolean): void {
  compareKeyed(list(before), list(after), "name", {
    add: (o) => out.push({ kind: "object-add", name: shown(o, "name") }),
    remove: (o) => out.push({ kind: "object-remove", name: shown(o, "name") }),
    both: (b, a) => {
      const name = shown(a, "name");
      if (str(b.label) !== str(a.label)) out.push({ kind: "object-label", name: cleanName(str(b.label) || str(b.name)), from: cleanName(str(b.label) || str(b.name)), to: cleanName(str(a.label) || str(a.name)) });
      diffFields(out, name, b.fields, a.fields);
      if (reordered(b.fields, a.fields, "key")) out.push({ kind: "order", name: `the fields of ${q(name)}` });
      if (!same(b.rules ?? [], a.rules ?? [])) out.push({ kind: "object-rules", name });
      if (!same(seers(b, a), seers(a, b))) out.push({ kind: "object-access", name });
      if (str(b.notes_of) !== str(a.notes_of)) {
        const parent = (v: unknown, items: Record<string, unknown>[]) => (str(v) ? told(items, byKey(items, "name").get(str(v)) ?? { name: v }, "name") : "");
        out.push({ kind: "object-notes", name: told(list(after), a, "name"), from: parent(b.notes_of, list(before)), to: parent(a.notes_of, list(after)) });
      }
      if (otherKeys(b, a, searchSaid(str(a.name)))) out.push({ kind: "object-other", name: told(list(after), a, "name") });
    },
  });
}

function diffViews(out: Change[], before: unknown, after: unknown): void {
  compareKeyed(list(before), list(after), "id", {
    add: (v) => out.push({ kind: "view-add", name: viewShown(v) }),
    remove: (v) => out.push({ kind: "view-remove", name: viewShown(v) }),
    both: (b, a) => {
      const name = viewShown(a);
      if (str(b.title) !== str(a.title)) out.push({ kind: "view-title", name: viewShown(b), from: viewShown(b), to: viewShown(a) });
      if (str(b.object) !== str(a.object)) out.push({ kind: "view-object", name, from: cleanName(b.object), to: cleanName(a.object) });
      if (b.block !== a.block) out.push({ kind: "view-block", name, from: cleanName(b.block), to: cleanName(a.block) });
      const rest = (v: Record<string, unknown>) => ({ ...v, title: 0, object: 0, block: 0 });
      if (!same(rest(b), rest(a))) out.push({ kind: "view-other", name });
    },
  });
}

/**
 * The record actions of a record type: the ones that `complete_record_actions` adds
 * (`packages/acb_skills/acb_skills/studio_tools.py`, `RECORD_OPS`). Each has `uses` of the form
 * `object:<record>.<verb>`. The match reads `uses`, never the id, so a renamed id still folds.
 */
export const RECORD_VERBS = ["list", "get", "create", "update", "delete"] as const;
const VERB_WORDS: Record<string, string> = { list: "list", get: "open", create: "create", update: "change", delete: "delete" };
const RECORD_USES = /^object:([^.]+)\.(list|get|create|update|delete)$/;
const recordUse = (a: Record<string, unknown>): { object: string; verb: string } | null => {
  const m = RECORD_USES.exec(str(a.uses));
  return m ? { object: m[1], verb: m[2] } : null;
};

/** One change for each record type whose record actions came or went, in the order of the first action. */
function foldRecordActions(items: Record<string, unknown>[], objects: unknown, kind: "record-actions-add" | "record-actions-remove"): Change[] {
  const labels = new Map(list(objects).map((o) => [str(o.name), shown(o, "name")]));
  const byObject = new Map<string, Set<string>>();
  for (const a of items) {
    const u = recordUse(a);
    if (!u) continue;
    if (!byObject.has(u.object)) byObject.set(u.object, new Set());
    byObject.get(u.object)!.add(u.verb);
  }
  return [...byObject].map(([obj, have]) => ({
    kind, name: labels.get(obj) ?? cleanName(obj), verbs: RECORD_VERBS.filter((v) => have.has(v)),
  }));
}

function diffActions(out: Change[], before: unknown, after: unknown, beforeObjects: unknown, afterObjects: unknown): void {
  const b = byKey(list(before), "id");
  const a = byKey(list(after), "id");
  const added = [...a].filter(([k]) => !b.has(k)).map(([, v]) => v);
  const removed = [...b].filter(([k]) => !a.has(k)).map(([, v]) => v);
  out.push(...foldRecordActions(added, afterObjects, "record-actions-add"));
  out.push(...foldRecordActions(removed, beforeObjects, "record-actions-remove"));
  for (const x of added) if (!recordUse(x)) out.push({ kind: "action-add", name: actionShown(x) });
  for (const x of removed) if (!recordUse(x)) out.push({ kind: "action-remove", name: actionShown(x) });
  for (const [k, item] of a) {
    const old = b.get(k);
    if (old && !same(old, item)) out.push({ kind: "action-other", name: actionShown(item) });
  }
}

function diffSimple(out: Change[], before: unknown, after: unknown, key: "page" | "workflow"): void {
  const shownBy = (x: Record<string, unknown>) => (key === "workflow" ? cleanName(str(x.id)) : actionShown(x));
  compareKeyed(list(before), list(after), "id", {
    add: (x) => out.push({ kind: `${key}-add` as ChangeKind, name: shownBy(x) }),
    remove: (x) => out.push({ kind: `${key}-remove` as ChangeKind, name: shownBy(x) }),
    both: (_b, a) => out.push({ kind: `${key}-other` as ChangeKind, name: shownBy(a) }),
  });
}

/**
 * The changes from `before` to `after`. `before` null is a first version: every record, view and action is an add.
 * `levels` holds the stored field levels of `before`, because a manifest can leave out a level that the server keeps.
 */
export function diffManifests(before: unknown, after: unknown, levels?: Levels): Change[] {
  const out: Change[] = [];
  const a = isObject(after) ? after : {};
  const b = isObject(before) ? before : null;
  out.push(...diffOpened(b?.objects, a.objects, levels));
  out.push(...diffExports(b, a));
  out.push(...diffSent(b, a));
  out.push(...diffWrites(b?.objects, a.objects));
  if (!b) {
    for (const o of list(a.objects)) out.push({ kind: "object-add", name: shown(o, "name") });
    for (const v of list(a.views)) out.push({ kind: "view-add", name: viewShown(v) });
    diffActions(out, [], a.actions, null, a.objects);
    return out;
  }
  if (str(b.name) !== str(a.name)) out.push({ kind: "app-name", name: cleanName(b.name), from: cleanName(b.name), to: cleanName(a.name) });
  if (str(b.purpose) !== str(a.purpose)) out.push({ kind: "app-purpose", name: "purpose" });
  const sentWas = sentOf(b);
  const sentNow = sentOf(a);
  /** `diffSent` says the change of `search` already. An order of the fields is no change there. */
  const searchSaid = (o: string) => !same([...(sentWas.get(o) ?? [])].sort(), [...(sentNow.get(o) ?? [])].sort());
  diffObjects(out, b.objects, a.objects, searchSaid);
  if (reordered(b.objects, a.objects, "name")) out.push({ kind: "order", name: "the record types" });
  diffViews(out, b.views, a.views);
  if (reordered(b.views, a.views, "id")) out.push({ kind: "order", name: "the views" });
  diffActions(out, b.actions, a.actions, b.objects, a.objects);
  diffSimple(out, b.pages, a.pages, "page");
  if (reordered(b.pages, a.pages, "id")) out.push({ kind: "order", name: "the pages" });
  if (reordered(b.actions, a.actions, "id")) out.push({ kind: "order", name: "the actions" });
  diffSimple(out, b.workflows, a.workflows, "workflow");
  for (const key of [...new Set([...Object.keys(b), ...Object.keys(a)])].sort()) {
    if (HANDLED.has(key)) continue;
    if (!same(b[key], a[key])) out.push({ kind: "part", name: PART_WORDS[key] ?? cleanName(key) });
  }
  // The backstop: the manifests differ, and no rule above found a line. Say so, so a change never reads as "no change".
  if (out.length === 0 && stableJson(b) !== stableJson(a)) out.push({ kind: "other-parts", name: "" });
  return out;
}

const q = (s: string) => `«${s}»`;
/** `MORE_ROLES` of `studio_sensitivity.py` as an item of the list: a new right that only two roles together give. */
export const MORE_ROLES = "a member with more than one role can read more";

/** The words of `NO_ROLE_LOSES` of `studio_sensitivity.py`, after the name of a record type that closes. */
export const NO_ROLE_LOSES = "a person with no role for it no longer sees its records";

/** One change as a plain line, with no capital and no full stop. */
export function changeLine(c: Change, first = false): string {
  const n = q(c.name);
  const inn = c.in ? ` in ${q(c.in)}` : "";
  switch (c.kind) {
    case "app-name": return `renames the app from ${q(c.from ?? "")} to ${q(c.to ?? "")}`;
    case "app-purpose": return "changes the purpose of the app";
    case "reveal-add": return c.to === undefined ? `lets every member who reaches the app read the sensitive field ${n}${inn}`
      : `lets the role ${q(c.to)} read the sensitive field ${n}${inn}`;
    case "chat-add": return `lets ${c.to === undefined ? "a member with more than one role" : `the role ${q(c.to)}`} read the sensitive field ${n}${inn} in the AI chat too`;
    case "more-roles": return MORE_ROLES;
    case "object-closes": return `closes ${n}: ${NO_ROLE_LOSES}`;
    case "level-down": return `protects ${n}${inn} less: it goes from ${c.from} to ${c.to}`;
    case "object-add": return first ? `makes the record type ${n}` : `adds the record type ${n}`;
    case "object-remove": return `removes the record type ${n}`;
    case "object-label": return `renames the record type ${q(c.from ?? "")} to ${q(c.to ?? "")}`;
    case "object-rules": return `changes the rules of ${n}`;
    case "object-access": return `changes who can see ${n}`;
    case "object-writer": return `changes who can write to ${n}: ${!c.from ? `only the module ${q(c.to ?? "")} from now on`
      : c.to ? `the module ${q(c.to)}, and no longer ${q(c.from)}` : `no longer only the module ${q(c.from)}`}`;
    case "object-final": return `makes each saved record of ${n} final: nobody can change or delete it`;
    case "object-not-final": return `stops keeping the saved records of ${n} final`;
    case "write-add": return `lets the role ${q(c.to ?? "")} write to ${n}${c.from ? ` through the module ${q(c.from)}` : ""}`;
    case "write-remove": return `stops the role ${q(c.to ?? "")} from writing to ${n}`;
    case "write-other": return `changes what the role ${q(c.to ?? "")} can write in ${n}`;
    case "object-notes": return !c.from ? `makes ${n} hold the comments of ${q(c.to ?? "")}`
      : c.to ? `makes ${n} hold the comments of ${q(c.to)}, and no longer of ${q(c.from)}` : `stops ${n} from holding the comments of ${q(c.from)}`;
    case "object-other": return `changes other settings of ${n}`;
    case "field-add": return `adds the field ${n} to ${q(c.in ?? "")}`;
    case "field-remove": return `removes the field ${n} from ${q(c.in ?? "")}`;
    case "field-label": return `renames the field ${q(c.from ?? "")} to ${q(c.to ?? "")}${inn}`;
    case "field-type": return `changes the type of ${n}${inn} from ${q(c.from ?? "")} to ${q(c.to ?? "")}`;
    case "field-required": return `makes the field ${n}${inn} required`;
    case "field-optional": return `makes the field ${n}${inn} optional`;
    case "field-options": return `changes the options of ${n}${inn}`;
    case "field-other": return `changes the field ${n}${inn}`;
    case "view-add": return first ? `makes the view ${n}` : `adds the view ${n}`;
    case "view-remove": return `removes the view ${n}`;
    case "view-title": return `renames the view ${q(c.from ?? "")} to ${q(c.to ?? "")}`;
    case "view-object": return `moves the view ${n} to the record type ${q(c.to ?? "")}`;
    case "view-block": return `changes the view ${n} from ${q(c.from ?? "")} to ${q(c.to ?? "")}`;
    case "view-other": return `changes the view ${n}`;
    case "action-add": return first ? `makes the action ${n}` : `adds the action ${n}`;
    case "action-remove": return `removes the action ${n}`;
    case "action-other": return `changes the action ${n}`;
    case "page-add": return `adds the page ${n}`;
    case "page-remove": return `removes the page ${n}`;
    case "page-other": return `changes the page ${n}`;
    case "workflow-add": return `adds the workflow ${n}`;
    case "workflow-remove": return `removes the workflow ${n}`;
    case "workflow-other": return `changes the workflow ${n}`;
    case "record-actions-add": return `${first ? "makes" : "adds"} the record actions of ${n} (${(c.verbs ?? []).map((v) => VERB_WORDS[v] ?? v).join(", ")})`;
    case "record-actions-remove": return `removes the record actions of ${n} (${(c.verbs ?? []).map((v) => VERB_WORDS[v] ?? v).join(", ")})`;
    case "order": return `changes the order of ${c.name}`;
    case "other-parts": return "changes other parts of the app";
    case "export-add": return `lets other apps read ${(c.fields ?? []).map(q).join(", ")} in ${n}`;
    case "export-remove": return `stops other apps from reading ${(c.fields ?? []).map(q).join(", ")} in ${n}`;
    case "copy-add": return `lets other apps keep a copy of ${(c.fields ?? []).map(q).join(", ")} in ${n}`;
    case "copy-remove": return `stops new copies of ${(c.fields ?? []).map(q).join(", ")} in ${n} by other apps`;
    case "send-add": return `sends the text of ${(c.fields ?? []).map(q).join(", ")} in each record of ${n} to an outside AI service, so that search finds it by meaning`;
    case "send-remove": return `stops sending the text of ${(c.fields ?? []).map(q).join(", ")} in ${n} to an outside AI service`;
    case "part": return `changes the ${c.name}`;
  }
}

/** The changes that can let somebody read more, a vendor too, and each change of who writes. No cut hides one of them. Add each new kind that opens data. */
const OPENS: ReadonlySet<ChangeKind> = new Set<ChangeKind>(["reveal-add", "chat-add", "more-roles", "level-down", "object-access", "export-add", "copy-add", "send-add", "object-writer", "object-final", "object-not-final", "write-add", "write-remove", "write-other"]);

/** The first `limit` changes, and after them only the ones of {@link OPENS}. */
const shownOf = (changes: Change[], limit: number): Change[] => changes.filter((c, i) => i < limit || OPENS.has(c.kind));

/** How many changes `diffLines` shows. */
export const shownCount = (changes: Change[], limit: number): number => shownOf(changes, limit).length;

/**
 * At most `limit` lines, then "and N more changes". Each change that opens data shows, past `limit` too. `first` words a
 * first version ("makes ...").
 */
export function diffLines(changes: Change[], limit = 12, first = false): string[] {
  const lines = shownOf(changes, limit).map((c) => changeLine(c, first));
  const more = changes.length - lines.length;
  if (more > 0) lines.push(`and ${more} more change${more === 1 ? "" : "s"}`);
  return lines;
}
