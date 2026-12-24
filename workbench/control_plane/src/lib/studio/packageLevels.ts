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
  const out: Levels = {};
  for (const o of rows) {
    const own = (out[str(o.name)] ??= {});
    for (const f of list(o.fields)) {
      const key = str(f.key);
      own[key] = RANK[Math.max(rankOf(own[key]), rankOf(f.sensitivity ?? stored[str(o.name)]?.[key]))];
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

/** Who, beside the owner, reads a sensitive field of `o`: each role and key. `EVERY` stands for each member. */
export function readersOf(o: Raw, levels: Record<string, string> = {}): { role: string; key: string }[] {
  if (o.access == null) return Object.keys(levels).filter((k) => levels[k] === "personal").map((key) => ({ role: EVERY, key }));
  return list(o.access).flatMap((g) => (Array.isArray(g.reveal) ? g.reveal.map(str) : [])
    .filter((k) => rankOf(levels[k]) > 0 && !(Array.isArray(g.hide) && g.hide.includes(k)))
    .map((key) => ({ role: str(g.role), key })));
}
