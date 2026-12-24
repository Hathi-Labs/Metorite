/**
 * The levels of the fields of a manifest, and who reads a sensitive field (SHARE-2c-2). The twin of `package_levels`,
 * `readers` and `opened` of `studio_sensitivity.py`. Pure, and it never throws on a value of another shape.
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

/**
 * Who, beside the owner, reads a sensitive field: each role and key, by record type. `EVERY` stands for each member,
 * and no role repeats a key of EVERY. A computed field shows only to a role that sees each value that fills it, as the
 * door decides it. The twin of `readers`.
 */
export function readersOf(objects: unknown, levels: Levels): Map<string, Rights> {
  const rows = list(objects);
  const sensitive = (o: Raw) => { const own = at(levels, str(o.name)) ?? {}; return Object.keys(own).filter((k) => rankOf(own[k]) > 0); };
  const out = new Map<string, Rights>(rows.map((o) => [str(o.name), []]));
  const roles = [EVERY, ...[...new Set(rows.flatMap((o) => list(o.access).map((g) => str(g.role))))].sort()];
  for (const role of roles) {
    // The hidden keys of each grant of the role. An open record type has one grant that hides each restricted field.
    const grants = new Map(rows.map((o) => [str(o.name), o.access == null ? [{ all: true, hide: sensitive(o).filter((k) => at(at(levels, str(o.name)), k) !== "personal") }]
      : list(o.access).filter((g) => str(g.role) === role).map((g) => ({
        all: g.read === "all", hide: [...names(g.hide), ...sensitive(o).filter((k) => !names(g.reveal).includes(k))] }))]));
    const rules = new Map(rows.map((o) => [str(o.name), list(o.rules)]));
    const shows = (source: string, keys: string[]) => (grants.get(source) ?? []).some((g) => {
      const no = closed(g.hide, rules.get(source) ?? []);
      return g.all && !keys.some((k) => no.has(k));
    });
    for (const o of rows) {
      const mine = grants.get(str(o.name)) ?? [];
      if (mine.length === 0) continue;
      const over = list(o.rules).filter((r) => (r.kind === "rollup" || r.kind === "lookup") && !shows(str(r.source), readsOf(r)?.from ?? [])).map((r) => str(r.target));
      const no = closed([...mine[0].hide.filter((k) => mine.every((g) => g.hide.includes(k))), ...over], list(o.rules));
      const got = out.get(str(o.name))!;
      for (const key of sensitive(o)) {
        if (!no.has(key) && !got.some((p) => p.role === EVERY && p.key === key)) got.push({ role, key });
      }
    }
  }
  return out;
}
