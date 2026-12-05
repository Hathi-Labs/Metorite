/**
 * The row action of a Studio table view (`ai_studio.md` §14 D33, STU task 4849). Pure: no React.
 *
 * A table view may name `row_actions` in its manifest. Each one draws a button on each row. The
 * button runs a declared action of the app, with each arg bound to a field of that row
 * (`row.<field>`). A2 (`_check_row_actions` in `studio_manifest.py`) holds the grammar. This file
 * reads it again and fails closed: a row action it cannot read draws no button.
 *
 * - A viewer who may not write sees no button. The door still checks each run.
 * - An action that can write asks first, also when a manifest forgot `confirm`.
 * - The args come from the row that the member sees. A run never comes from a read.
 */
import { MAX_FIXED_CHARS, MAX_ROW_FIXED, ROW_RESERVED_NAMES, type ViewDef } from "./manifest";
import type { DeclaredAction } from "./realDoor";
import type { Row } from "./dataDoor";

export interface RowAction {
  /** The id of a declared action. */
  action: string;
  label: string;
  /** Arg name to row field. */
  args: Record<string, string>;
  /** Constant body values. The bound args go over them, and no name is in both. */
  fixed: Record<string, Fixed>;
  /** The button asks before it runs. */
  confirm: boolean;
}

type Fixed = string | number | boolean;
const NAME = /^[a-z][a-z0-9_]{0,47}$/;
const RESERVED: ReadonlySet<string> = new Set(ROW_RESERVED_NAMES);
/** A body name that a row action may send. */
const bodyName = (name: string) => NAME.test(name) && !RESERVED.has(name);

/** The constants of one row action, or null when one cannot be read or collides with an arg. */
function constants(raw: unknown, args: Readonly<Record<string, string>>): Record<string, Fixed> | null {
  if (raw === undefined || raw === null) return {};
  if (typeof raw !== "object" || Array.isArray(raw)) return null;
  const entries = Object.entries(raw as Record<string, unknown>);
  if (entries.length > MAX_ROW_FIXED) return null;
  const out: Record<string, Fixed> = {};
  for (const [name, v] of entries) {
    const ok = typeof v === "boolean" || (typeof v === "number" && Number.isFinite(v))
      || (typeof v === "string" && v.length <= MAX_FIXED_CHARS);
    if (!bodyName(name) || Object.hasOwn(args, name) || !ok) return null;
    out[name] = v as Fixed;
  }
  return out;
}
const BINDING = /^row\.([a-z][a-z0-9_]{0,47})$/;
/** The object ops of class A (`OBJECT_OP_CLASSES` of `studio_manifest.py`). Each other op writes. */
const READ_OBJECT_OP = /^object:[a-z][a-z0-9_]{0,47}\.(?:list|get|aggregate|tree|history|runs)$/;
const OBJECT_OP = /^object:/;
const LOGIC = /^logic:/;

/** True when a run of `uses` can write, as far as the client can tell. */
export function rowActionWrites(uses: string): boolean {
  return LOGIC.test(uses) || (OBJECT_OP.test(uses) && !READ_OBJECT_OP.test(uses));
}

/** The args of one row action, or null when one arg cannot be read. */
function bindings(raw: unknown, fields: ReadonlySet<string>): Record<string, string> | null {
  if (!raw || typeof raw !== "object" || Array.isArray(raw)) return null;
  const out: Record<string, string> = {};
  for (const [arg, binding] of Object.entries(raw as Record<string, unknown>)) {
    const m = typeof binding === "string" ? BINDING.exec(binding) : null;
    if (!bodyName(arg) || !m || (m[1] !== "id" && !fields.has(m[1]))) return null;
    out[arg] = m[1];
  }
  return Object.keys(out).length > 0 ? out : null;
}

/**
 * The row actions that this member may run on a table view. A viewer gets none, and so does an
 * action that the door of the page does not hold. `fields` are the keys of the object of the table.
 */
export function rowActionsFor(
  view: Pick<ViewDef, "row_actions">,
  ctx: { actions: readonly DeclaredAction[]; owner: boolean },
  fields: readonly string[],
): RowAction[] {
  if (!ctx.owner || !Array.isArray(view.row_actions)) return [];
  const keys = new Set(fields);
  const out: RowAction[] = [];
  for (const def of view.row_actions) {
    if (!def || typeof def !== "object") continue;
    const declared = ctx.actions.find((a) => a.id === def.action);
    const label = typeof def.label === "string" ? def.label.trim() : "";
    const args = bindings(def.args, keys);
    const fixed = args ? constants(def.fixed, args) : null;
    if (!declared || !label || !args || !fixed) continue;
    out.push({ action: declared.id, label, args, fixed, confirm: def.confirm === true || rowActionWrites(declared.uses) });
  }
  return out;
}

/** Read the row actions back from the data of a table node. A bad item is dropped. */
export function parseRowActions(raw: unknown): RowAction[] {
  if (!Array.isArray(raw)) return [];
  return raw.flatMap((x): RowAction[] => {
    if (!x || typeof x !== "object") return [];
    const o = x as Record<string, unknown>;
    if (typeof o.action !== "string" || typeof o.label !== "string" || !o.label.trim()) return [];
    const args = o.args && typeof o.args === "object" && !Array.isArray(o.args) ? o.args as Record<string, unknown> : null;
    if (!args) return [];
    const clean = Object.entries(args).filter((e): e is [string, string] => bodyName(e[0]) && typeof e[1] === "string");
    if (clean.length === 0) return [];
    const bound = Object.fromEntries(clean);
    const fixed = constants(o.fixed, bound);
    if (!fixed) return [];
    return [{ action: o.action, label: o.label, args: bound, fixed, confirm: o.confirm !== false }];
  });
}

/**
 * The body of one run: the constants, then each arg with the value of its field in `row`. A
 * missing value is null.
 */
export function rowArgs(spec: RowAction, row: Row): Record<string, unknown> {
  const out: Record<string, unknown> = { ...(spec.fixed ?? {}) };
  for (const [arg, field] of Object.entries(spec.args)) out[arg] = row[field] ?? null;
  return out;
}

/** The words of the question. They name the act and say that the app checks it. */
export function rowActionCopy(label: string, subject: string | null): {
  heading: string; subject: string | null; body: string; confirmLabel: string;
} {
  return {
    heading: `${label}?`,
    subject,
    body: `This runs “${label}” on this row. The app checks the change before it keeps it.`,
    confirmLabel: label,
  };
}
