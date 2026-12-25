/**
 * The levels of the fields of a manifest, and who reads a sensitive field (SHARE-2c-2). The twin of `package_levels`,
 * `readers`, `opened` and `joined` of `studio_sensitivity.py`. Pure, and it never throws on a value of another shape.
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

/** `hidden`, and each formula and lookup target that reads a hidden key. The twin of `with_formulas`. */
function closed(hidden: Iterable<string>, rules: Raw[]): Set<string> {
  const out = new Set(hidden);
  for (let grown = true; grown;) {
    grown = false;
    for (const r of rules) {
      if (r.kind === "rollup" || out.has(str(r.target)) || !readsOf(r)?.own.some((k) => out.has(k))) continue;
      out.add(str(r.target)); grown = true;
    }
  }
  return out;
}

/** The keys with a level of each record type, or null when the app has none. */
function sensitiveKeys(rows: Raw[], levels: Levels): Map<string, string[]> | null {
  const out = new Map(rows.map((o) => {
    const own = at(levels, str(o.name)) ?? {};
    return [str(o.name), Object.keys(own).filter((k) => rankOf(own[k]) > 0)] as const;
  }));
  return [...out.values()].some((keys) => keys.length > 0) ? out : null;
}

const rolesOf = (rows: Raw[]): string[] => [...new Set(rows.flatMap((o) => list(o.access).map((g) => str(g.role))))].sort();

/**
 * The keys that each record type hides from a member with `roles`, on a record that each grant of the member reads.
 * Null is a record type that the member cannot read. The door decides it the same way. The twin of `_seen`.
 */
function hiddenFrom(rows: Raw[], levels: Levels, sensitive: Map<string, string[]>, roles: readonly string[]): Map<string, Set<string> | null> {
  // The hidden keys of each grant of the member. An open record type has one grant that hides each restricted field.
  const grants = new Map(rows.map((o) => {
    const name = str(o.name);
    const secret = sensitive.get(name) ?? [];
    return [name, o.access == null ? [{ all: true, hide: secret.filter((k) => at(at(levels, name), k) !== "personal") }]
      : list(o.access).filter((g) => roles.includes(str(g.role))).map((g) => {
        const shown = names(g.reveal);
        return { all: g.read === "all", hide: [...names(g.hide), ...secret.filter((k) => !shown.includes(k))] };
      })] as const;
  }));
  const rules = new Map(rows.map((o) => [str(o.name), list(o.rules)]));
  const shows = (source: string, keys: string[]) => (grants.get(source) ?? []).some((g) => {
    const no = closed(g.hide, rules.get(source) ?? []);
    return g.all && !keys.some((k) => no.has(k));
  });
  return new Map(rows.map((o) => {
    const mine = grants.get(str(o.name)) ?? [];
    if (mine.length === 0) return [str(o.name), null];
    const over = list(o.rules).filter((r) => (r.kind === "rollup" || r.kind === "lookup") && !shows(str(r.source), readsOf(r)?.from ?? [])).map((r) => str(r.target));
    return [str(o.name), closed([...mine[0].hide.filter((k) => mine.every((g) => g.hide.includes(k))), ...over], list(o.rules))];
  }));
}

/**
 * Who, beside the owner, reads a sensitive field: each role and key, by record type. `EVERY` stands for each member,
 * and no role repeats a key of EVERY. A computed field shows only to a role that sees each value that fills it, as the
 * door decides it. An app with no level has no answer to give, so it costs one pass. The twin of `readers`.
 */
export function readersOf(objects: unknown, levels: Levels): Map<string, Rights> {
  const rows = list(objects);
  const out = new Map<string, Rights>(rows.map((o) => [str(o.name), []]));
  const sensitive = sensitiveKeys(rows, levels);
  if (!sensitive) return out;
  for (const role of [EVERY, ...rolesOf(rows)]) {
    for (const [name, no] of hiddenFrom(rows, levels, sensitive, [role])) {
      if (!no) continue;
      const got = out.get(name)!;
      for (const key of sensitive.get(name) ?? []) {
        if (!no.has(key) && !got.some((p) => p.role === EVERY && p.key === key)) got.push({ role, key });
      }
    }
  }
  return out;
}

/**
 * The sensitive computed fields that no single role shows, and that a member with more than one role reads. Each row is
 * the record type, the field, one input of it that a role shows (or the field itself, for its `reveal`) and that role.
 * So a new row is a new right. The twin of `joined`.
 */
export function joinedOf(objects: unknown, levels: Levels): Set<string> {
  const rows = list(objects);
  const out = new Set<string>();
  const sensitive = sensitiveKeys(rows, levels);
  const roles = rolesOf(rows);
  if (!sensitive || roles.length < 2) return out;
  const filled = rows.flatMap((o) => list(o.rules).flatMap((r) => {
    const reads = readsOf(r);
    return reads && sensitive.get(str(o.name))?.includes(str(r.target)) ? [{ o, r, reads, key: str(r.target) }] : [];
  }));
  if (filled.length === 0) return out;
  const one = new Map([EVERY, ...roles].map((role) => [role, hiddenFrom(rows, levels, sensitive, [role])]));
  const both = hiddenFrom(rows, levels, sensitive, roles);
  const sees = (role: string, name: string, key: string) => {
    const no = one.get(role)?.get(name);
    return no != null && at(at(levels, name), key) !== undefined && !no.has(key);
  };
  for (const { o, r, reads, key } of filled) {
    const name = str(o.name);
    if (both.get(name)?.has(key) !== false || [...one.keys()].some((role) => sees(role, name, key))) continue;
    const add = (input: string, role: string) => out.add(JSON.stringify([name, key, input, role]));
    for (const g of list(o.access)) if (names(g.reveal).includes(key) && !names(g.hide).includes(key)) add(key, str(g.role));
    const inputs = [...reads.own.map((k) => [name, k]), ...reads.from.map((k) => [str(r.source), k])];
    for (const [from, k] of inputs) for (const role of roles) if (sees(role, from, k) && !sees(EVERY, from, k)) add(`${from}.${k}`, role);
  }
  return out;
}
