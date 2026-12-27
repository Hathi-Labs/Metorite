/**
 * The levels of the fields of a manifest, and who reads a sensitive field (SHARE-2c-2). The twin of `package_levels`,
 * `readers`, `opened`, `more_roles`, `chat_opened` and `closed_objects` of `studio_sensitivity.py`. Pure, and it never throws on a value of another shape.
 *
 * The level of a formula, a roll-up or a lookup is the highest of the fields that it reads. A level that a manifest
 * leaves out stays, so `stored` holds the levels of the server. Fences: `manifestDiff.test.ts` and `draftProblems.test.ts`.
 */
type Raw = Record<string, unknown>;
/** The level of each field, by record type and field key. */
export type Levels = Record<string, Record<string, string>>;

const RANK = ["normal", "personal", "restricted"];
/** The role of a right that each member who reaches the app holds. The twin of `EVERY`. */
export const EVERY = "*";
/** The role of a right to the AI chat that only two roles or more give together. The twin of `MORE`. */
export const MORE = "+";

const isObject = (v: unknown): v is Raw => typeof v === "object" && v !== null && !Array.isArray(v);
const list = (v: unknown): Raw[] => (Array.isArray(v) ? v.filter(isObject) : []);
/** The own value of `m` at `key`. A record type can be named `constructor`, so no plain read. */
const at = <T>(m: Record<string, T> | undefined, key: string): T | undefined => (m && Object.hasOwn(m, key) ? m[key] : undefined);
const str = (v: unknown): string => (typeof v === "string" ? v : "");
export const rankOf = (level: unknown): number => (level == null ? 0 : RANK.includes(str(level)) ? RANK.indexOf(str(level)) : 2);

/** Each field that a formula names: every `ref` of its tree. */
function refs(node: unknown): string[] {
  if (Array.isArray(node)) return node.flatMap(refs);
  return isObject(node) ? [str(node.ref), ...Object.values(node).flatMap(refs)].filter(Boolean) : [];
}

/** The fields that fill the target of a rule: its own (`own`) and those of its source record type (`from`). */
function readsOf(r: Raw): { own: string[]; from: string[] } | null {
  if (r.kind === "formula") return { own: refs(r.expr), from: [] };
  if (r.kind === "rollup") return { own: [], from: [str(r.via), str(r.field), ...list(r.where).map((w) => str(w.field))] };
  if (r.kind === "lookup") {
    return { own: [str(r.as_of), ...list(r.match).map((m) => str(m.ref))],
      from: [str(r.field), str(r.valid_from), ...list(r.match).map((m) => str(m.field))] };
  }
  return null;
}

/** The level of each field of `objects`. A field that declares none takes the one of `stored`. */
export function packageLevels(objects: unknown, stored: Levels = {}): Levels {
  const rows = list(objects);
  const out: Levels = Object.create(null);
  for (const o of rows) {
    const own = (out[str(o.name)] ??= Object.create(null) as Record<string, string>);
    for (const f of list(o.fields)) {
      const key = str(f.key);
      own[key] = RANK[Math.max(rankOf(own[key]), rankOf(f.sensitivity ?? at(at(stored, str(o.name)), key)))];
    }
  }
  for (let grown = true; grown;) {
    grown = false;
    for (const o of rows) for (const r of list(o.rules)) {
      const own = out[str(o.name)];
      const reads = readsOf(r);
      if (!reads || own[str(r.target)] === undefined) continue;
      const most = Math.max(0, ...reads.own.map((k) => rankOf(own[k])), ...reads.from.map((k) => rankOf(out[str(r.source)]?.[k])));
      if (most > rankOf(own[str(r.target)])) { own[str(r.target)] = RANK[most]; grown = true; }
    }
  }
  return out;
}

type Rights = { role: string; key: string }[];
const names = (v: unknown): string[] => (Array.isArray(v) ? v.map(str) : []);

/** The keys with a level of each record type, or null when the app has none. */
function sensitiveKeys(rows: Raw[], levels: Levels): Map<string, string[]> | null {
  const out = new Map(rows.map((o) => {
    const own = at(levels, str(o.name)) ?? {};
    return [str(o.name), Object.keys(own).filter((k) => rankOf(own[k]) > 0)] as const;
  }));
  return [...out.values()].some((keys) => keys.length > 0) ? out : null;
}

const rolesOf = (rows: Raw[]): string[] => [...new Set(rows.flatMap((o) => list(o.access).map((g) => str(g.role))))].sort();

/** What each field needs: one of the roles of EACH set. `EVERY` in a set asks for no role, and an empty set holds nobody. */
type Needs = Map<string, Map<string, Set<string>[]>>;

/** `key`, and each key that a formula or a lookup of it reads, through each one. The twin of `close_inputs`. */
function inputsOf(key: string, rules: Raw[]): Set<string> {
  const out = new Set([key]);
  for (const k of out) for (const r of rules) {
    if (r.kind !== "rollup" && str(r.target) === k) for (const read of readsOf(r)?.own ?? []) out.add(read);
  }
  return out;
}

/**
 * The one rule of who sees a field in the app, on a record that each grant of the member reads. Some role must show the
 * field, some role each field that a formula reads, and ONE role the whole source of a roll-up or a lookup. The door
 * decides it the same way. The twin of `_needs`. With `only`, it answers for those keys and no other.
 * With `chat`, it answers for the AI chat: no restricted value goes there, and an open record type gives it no
 * sensitive value.
 */
function needsOf(rows: Raw[], levels: Levels, only?: Map<string, string[]>, chat = false): Needs {
  const level = (name: string, key: string) => rankOf(at(at(levels, name), key));
  const objects = new Map(rows.map((o) => {
    const name = str(o.name);
    const rules = list(o.rules);
    const grants = o.access == null ? null : list(o.access).map((g) => {
      const no = names(g.hide), shown = names(g.reveal);
      const hides = (k: string) => no.includes(k) || (level(name, k) > 0 && !shown.includes(k));
      return { role: str(g.role), all: g.read === "all", hides };
    });
    // An open record type shows no restricted field to a member.
    const shut = (k: string) => (chat ? level(name, k) > (grants === null ? 0 : 1) : grants === null && level(name, k) > 1);
    return [name, { rules, grants, shut }] as const;
  }));
  const whole = (source: string, keys: string[]): Set<string> => {
    const o = objects.get(source);
    if (!o || keys.some(o.shut)) return new Set();
    if (!o.grants) return new Set([EVERY]);
    const all = [...new Set(keys.flatMap((k) => [...inputsOf(k, o.rules)]))];
    return new Set(o.grants.filter((g) => g.all && !all.some(g.hides)).map((g) => g.role));
  };
  return new Map([...objects].map(([name, o]) => {
    const each = new Map<string, Set<string>[]>();
    const one = (k: string): Set<string>[] => [
      o.shut(k) ? new Set<string>() : o.grants ? new Set(o.grants.filter((g) => !g.hides(k)).map((g) => g.role)) : new Set([EVERY]),
      ...o.rules.filter((r) => (r.kind === "rollup" || r.kind === "lookup") && str(r.target) === k)
        .map((r) => whole(str(r.source), readsOf(r)?.from ?? []))];
    const need = (k: string) => { if (!each.has(k)) each.set(k, one(k)); return each.get(k)!; };
    const keys = only ? only.get(name) ?? [] : Object.keys(at(levels, name) ?? {});
    return [name, new Map(keys.map((key) => [key, [...inputsOf(key, o.rules)].flatMap(need)]))];
  }));
}

/** True when a member with `roles` fills each need. The twin of `_shows`. */
const shows = (needs: Set<string>[], roles: readonly string[]): boolean => needs.every((q) => q.has(EVERY) || roles.some((r) => q.has(r)));

/**
 * Who, beside the owner, reads a sensitive field: each role and key, by record type. `EVERY` stands for each member,
 * and no role repeats a key of EVERY. A computed field shows only to a role that sees each value that fills it, as the
 * door decides it. An app with no level has no answer to give, so it costs one pass. The twin of `readers`.
 */
export function readersOf(objects: unknown, levels: Levels, chat = false): Map<string, Rights> {
  const rows = list(objects);
  const out = new Map<string, Rights>(rows.map((o) => [str(o.name), []]));
  const sensitive = sensitiveKeys(rows, levels);
  if (!sensitive) return out;
  const needs = needsOf(rows, levels, sensitive, chat);
  for (const role of [EVERY, ...rolesOf(rows)]) for (const [name, own] of needs) for (const [key, need] of own) {
    if (shows(need, role === EVERY ? [] : [role]) && (role === EVERY || !shows(need, []))) out.get(name)!.push({ role, key });
  }
  return out;
}

/**
 * The sensitive fields that some member with more than one role reads in `after` and not in `before`, when no line of a
 * role names that member. Each row is a record type and a field. `was` and `now` hold the levels. The most that such a
 * member can hold is each role out of one need of `before` that nobody of them fills, less each role that reads the
 * field alone now, because that one has its own line. So it is exact. The twin of `more_roles`.
 */
export function moreRolesOf(before: unknown, was: Levels, after: unknown, now: Levels, chat = false): Set<string> {
  const out = new Set<string>();
  const rows = list(after);
  const roles = rolesOf(rows);
  const sensitive = sensitiveKeys(rows, now);
  if (!sensitive || roles.length < 2) return out;
  const old = needsOf(list(before), was, undefined, chat);
  // For the AI chat, only a member who read the field in the app before: no line of the app names that one.
  // A role that only `before` names counts there: it gave the app right, and it gives nothing now.
  const inApp = chat ? needsOf(list(before), was) : null;
  const gone = rolesOf(list(before)).filter((r) => !roles.includes(r));
  for (const [name, own] of needsOf(rows, now, sensitive, chat)) for (const [key, need] of own) {
    if (shows(need, [])) continue;
    const rest = roles.filter((r) => !shows(need, [r]));
    const nobody = [new Set<string>()];
    if ((old.get(name)?.get(key) ?? nobody).some((q) => {
      const most = rest.filter((r) => !q.has(r));
      return !q.has(EVERY) && shows(need, most) && (inApp === null || shows(inApp.get(name)?.get(key) ?? nobody, [...most, ...gone.filter((r) => !q.has(r))]));
    })) out.add(JSON.stringify([name, key]));
  }
  return out;
}

/** The rights of `after` that no right of `before` gave. The twin of `opened`. */
export function openedOf(before: Rights, after: Rights): Rights {
  const had = new Set(before.map((p) => `${p.role} ${p.key}`));
  return after.filter((p) => !had.has(`${p.role} ${p.key}`) && !had.has(`${EVERY} ${p.key}`));
}

/**
 * Task 6886. The sensitive fields that the AI chat of a member reads in `after` and not in `before`, by record type, when
 * no line of `openedOf` says that the role reads the field now. The first `access` of an open record type does that to a
 * personal field. `MORE` stands for a member with more than one role. The twin of `chat_opened`.
 */
export function chatOpenedOf(before: unknown, was: Levels, after: unknown, now: Levels): Map<string, Rights> {
  const [appWas, appNow, chatWas, chatNow] = [readersOf(before, was), readersOf(after, now), readersOf(before, was, true), readersOf(after, now, true)];
  const both = [...moreRolesOf(before, was, after, now, true)].map((r) => JSON.parse(r) as [string, string]);
  return new Map([...chatNow].map(([name, rights]) => {
    const said = openedOf(appWas.get(name) ?? [], appNow.get(name) ?? []);
    const fresh = openedOf(chatWas.get(name) ?? [], rights)
      .filter((p) => !said.some((q) => q.key === p.key && (q.role === p.role || q.role === EVERY)));
    return [name, [...fresh, ...both.filter(([o]) => o === name).map(([, key]) => ({ role: MORE, key }))]];
  }));
}

/**
 * The record types that each member reads in `before` and that take an `access` in `after`. A member with no role there
 * then reads no record. Only for an app with a level. The twin of `closed_objects`.
 */
export function closedOf(before: unknown, was: Levels, after: unknown, now: Levels): string[] {
  const old = list(before), rows = list(after);
  if (!sensitiveKeys(old, was) && !sensitiveKeys(rows, now)) return [];
  const open = new Set(old.filter((o) => o.access == null).map((o) => str(o.name)));
  return [...new Set(rows.filter((o) => o.access != null).map((o) => str(o.name)))].filter((n) => open.has(n)).sort();
}
