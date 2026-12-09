/**
 * The prop names of the studio kit (STU-CF-R3, task 5554). Mira writes the names of shadcn and
 * Tremor, such as `rows`, `onChange` and `activeNav`. One table per part maps each of them to the
 * name that the part reads. A name that is in neither list logs ONE `console.error` for that part
 * and name, so the browser console of the author names the wrong name. The render check of the draft
 * (`DraftScreenChecker`, a later PR) is to fail a screen that logs one.
 *
 * Pure: no React import.
 */

export interface PartSpec {
  /** Another name, as `{ rows: "data" }`. It sets the kit name when the screen left that one out. */
  aliases: Readonly<Record<string, string>>;
  /** The names that the part reads itself, or reads with its own code. */
  known: readonly string[];
  /** The end of the message: what to write instead. */
  hint: string;
  /** A better message for one name that Mira is known to write. */
  hints?: Readonly<Record<string, string>>;
}

const PASS_NAMES: ReadonlySet<string> = new Set(["className", "children", "key", "ref", "style", "id"]);
const reported = new Set<string>();

/** For a test: forget what was reported. */
export function resetKitPropReports(): void {
  reported.clear();
}

/** The props with each alias moved to its kit name. An unknown name logs once, and stays out of the result. */
export function kitProps<P extends object>(part: string, raw: P, spec: PartSpec): P {
  const out: Record<string, unknown> = {};
  const given = raw as Record<string, unknown>;
  for (const name of Object.keys(given)) {
    const value = given[name];
    if (PASS_NAMES.has(name) || name.startsWith("aria-") || name.startsWith("data-") || spec.known.includes(name)) {
      out[name] = value;
      continue;
    }
    const kit = spec.aliases[name];
    if (kit) {
      if (given[kit] === undefined && out[kit] === undefined) out[kit] = value;
      continue;
    }
    const id = `${part}.${name}`;
    if (!reported.has(id)) {
      reported.add(id);
      console.error(`${part}: unknown prop "${name}". ${spec.hints?.[name] ?? spec.hint}`);
    }
  }
  return out as P;
}

/** A list item that may be a plain string: `"Open"` is `{ id: "Open", label: "Open" }`. */
export function itemOf<T extends { id?: unknown; label?: unknown }>(
  item: unknown,
  idNames: readonly string[],
  labelNames: readonly string[],
): T {
  if (typeof item === "string" || typeof item === "number") return { id: String(item), label: String(item) } as T;
  const o = (item ?? {}) as Record<string, unknown>;
  const pick = (names: readonly string[]) => names.map((n) => o[n]).find((v) => v !== undefined && v !== null);
  const id = pick(idNames);
  const label = pick(labelNames) ?? id;
  return { ...o, id: id === undefined ? undefined : String(id), label: label === undefined ? undefined : String(label) } as T;
}

/** The keys of one list item (a Timeline entry, a column, a view), and the other names that map to them. */
export interface ItemSpec {
  /** The keys that the part reads itself. `data`, `meta` and `payload` always pass: they hold the screen's own record. */
  known: readonly string[];
  /** Another key, as `{ title: "what" }`. It sets the kit key when the item left that one out. */
  aliases: Readonly<Record<string, string>>;
  /** The end of the message: what to write instead. */
  hint: string;
}

const ITEM_PASS: ReadonlySet<string> = new Set(["data", "meta", "payload", "raw"]);

/**
 * The items of a list prop with each alias key moved to its kit key. An item key that is in neither list logs
 * ONE `console.error` for that part and key, as `Timeline: unknown item key "at". Use {...}.` The Studio render
 * check fails a screen that logs one. A text or number item passes as it is.
 */
export function kitItems<T = Record<string, unknown>>(part: string, list: unknown, spec: ItemSpec): T[] {
  if (!Array.isArray(list)) return [];
  return list.map((item) => {
    if (typeof item !== "object" || item === null || Array.isArray(item)) return item as T;
    const given = item as Record<string, unknown>;
    const out: Record<string, unknown> = {};
    for (const key of Object.keys(given)) {
      if (spec.known.includes(key) || ITEM_PASS.has(key)) {
        out[key] = given[key];
        continue;
      }
      const kit = spec.aliases[key];
      if (kit) {
        if (given[kit] === undefined && out[kit] === undefined) out[kit] = given[key];
        continue;
      }
      const id = `${part}.item.${key}`;
      if (!reported.has(id)) {
        reported.add(id);
        console.error(`${part}: unknown item key "${key}". ${spec.hint}`);
      }
    }
    // A known key that comes after an alias in the object still wins.
    for (const key of Object.keys(given)) if (spec.known.includes(key) && given[key] !== undefined) out[key] = given[key];
    return out as T;
  });
}
