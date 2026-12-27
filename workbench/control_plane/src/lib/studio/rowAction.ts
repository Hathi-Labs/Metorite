/**
 * The row action of a Studio table view (`ai_studio.md` §14 D33, STU task 4849). Pure: no React.
 *
 * A table view may name `row_actions` in its manifest. Each one draws a button on each row. The
 * button runs a declared action of the app, with each arg bound to a field of that row
 * (`row.<field>`). A2 (`_check_row_actions` in `studio_manifest.py`) holds the grammar. This file
 * reads it again and fails closed: a row action it cannot read draws no button.
 *
 * - A member who may not run the write sees no button (`mayRun`). The door still checks each run.
 * - An action that can write asks first, also when a manifest forgot `confirm`.
 * - The args come from the row that the member sees. A run never comes from a read.
 * - OPM-1e-4: `subject` names the row in the question by a chosen field, and a relation by its
 *   title, never its id. `confirm_text` says what the act changes, in place of the default.
 */
import { type RelationNames, displayValue, parseFields } from "./blocks";
import type { FieldSpec } from "./fieldCheck";
import { isSensitive, isWithheld } from "./fieldLevel";
import { MAX_CONFIRM_TEXT_CHARS, MAX_FIXED_CHARS, MAX_ROW_FIXED, ROW_RESERVED_NAMES, type ViewDef } from "./manifest";
import { type Rights, mayRun } from "./memberCan";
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
  /** OPM-1e-4. The field that names the row in the question. */
  subject?: FieldSpec;
  /** OPM-1e-4. The question text in place of the default sentence. */
  confirmText?: string;
  /** SHARE-2c-2. The bound fields that are sensitive. The run leaves out an arg whose value the server kept back. */
  sensitive?: string[];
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

/** OPM-1e-4. A question text: one line of plain text, at most `MAX_CONFIRM_TEXT_CHARS`. */
const CONTROL = /[\u0000-\u001f\u007f-\u009f\u2028\u2029]/;
function questionText(raw: unknown): string | null | undefined {
  if (raw === undefined || raw === null) return undefined;
  if (typeof raw !== "string" || !raw.trim() || [...raw].length > MAX_CONFIRM_TEXT_CHARS || CONTROL.test(raw)) return null;
  return raw.trim();
}

/** OPM-1e-4. The field spec of `subject` (`row.<field>`), undefined when there is none, null when it cannot be read. */
function subjectField(raw: unknown, fields: ReadonlySet<string>, specs: readonly FieldSpec[] | undefined): FieldSpec | null | undefined {
  if (raw === undefined || raw === null) return undefined;
  const m = typeof raw === "string" ? BINDING.exec(raw) : null;
  if (!m || (m[1] !== "id" && !fields.has(m[1]))) return null;
  if (m[1] === "id") return { key: "id", type: "text" };
  // With no spec, the type of the field is unknown, so the question keeps its default subject.
  return specs?.find((f) => f.key === m[1]);
}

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
 * The row actions that this member may run on a table view. A viewer gets only a write that `mayRun` opens
 * (SHARE-1f-2), and no action shows that the door of the page does not hold. `fields` are the keys of the object of the table.
 */
export function rowActionsFor(
  view: Pick<ViewDef, "row_actions">,
  ctx: Rights & { actions: readonly DeclaredAction[] },
  fields: readonly string[],
  /** OPM-1e-4. The field specs of the object, so `subject` knows the type of its field. */
  specs?: readonly FieldSpec[],
): RowAction[] {
  if (!Array.isArray(view.row_actions)) return [];
  const keys = new Set(fields);
  const out: RowAction[] = [];
  for (const def of view.row_actions) {
    if (!def || typeof def !== "object") continue;
    const declared = ctx.actions.find((a) => a.id === def.action);
    const label = typeof def.label === "string" ? def.label.trim() : "";
    const args = bindings(def.args, keys);
    const fixed = args ? constants(def.fixed, args) : null;
    const subject = subjectField(def.subject, keys, specs);
    const text = questionText(def.confirm_text);
    if (!declared || !label || !args || !fixed || subject === null || text === null) continue;
    if (!mayRun(ctx, declared, [...Object.keys(args), ...Object.keys(fixed)])) continue;
    const sensitive = Object.values(args).filter((k) => {
      const s = specs?.find((f) => f.key === k);
      return isSensitive(s) || s?.reads === false;
    });
    out.push({
      action: declared.id, label, args, fixed, confirm: def.confirm === true || rowActionWrites(declared.uses),
      ...(subject ? { subject } : {}), ...(text ? { confirmText: text } : {}),
      ...(sensitive.length ? { sensitive } : {}),
    });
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
    const subject = o.subject === undefined ? undefined : parseFields([o.subject])[0];
    const text = questionText(o.confirmText);
    if ((o.subject !== undefined && !subject) || text === null) return [];
    return [{
      action: o.action, label: o.label, args: bound, fixed, confirm: o.confirm !== false,
      ...(subject ? { subject } : {}), ...(text ? { confirmText: text } : {}),
      ...(Array.isArray(o.sensitive) ? { sensitive: o.sensitive.filter((k): k is string => typeof k === "string") } : {}),
    }];
  });
}

/**
 * The body of one run: the constants, then each arg with the value of its field in `row`. A
 * missing value is null. SHARE-2c-2: an arg of a sensitive field whose value the server kept back is
 * left out, because null would say that the field is empty.
 */
export function rowArgs(spec: RowAction, row: Row): Record<string, unknown> {
  const out: Record<string, unknown> = { ...(spec.fixed ?? {}) };
  for (const [arg, field] of Object.entries(spec.args)) {
    if (spec.sensitive?.includes(field) && isWithheld({ sensitivity: "restricted" }, row[field])) continue;
    out[arg] = row[field] ?? null;
  }
  return out;
}

/**
 * OPM-1e-4. The words that name `row` by the `subject` field of `spec`, or null when it has none
 * or the value is empty. A relation reads its title from `names`, never its id (`displayValue`).
 */
export function rowActionSubject(spec: RowAction, row: Row, names?: RelationNames): string | null {
  // SHARE-2c-2: a sensitive subject names no row, as a sensitive title does not.
  if (!spec.subject || isSensitive(spec.subject) || isWithheld(spec.subject, row[spec.subject.key])) return null;
  const text = displayValue(spec.subject, row[spec.subject.key], names).trim();
  return text || null;
}

/**
 * The words of the question. They name the act and say that the app checks it. OPM-1e-4: a
 * `confirmText` of the manifest takes the place of the default sentence.
 */
export function rowActionCopy(label: string, subject: string | null, confirmText?: string | null): {
  heading: string; subject: string | null; body: string; confirmLabel: string;
} {
  return {
    heading: `${label}?`,
    subject,
    body: confirmText?.trim() || `This runs “${label}” on this row. The app checks the change before it keeps it.`,
    confirmLabel: label,
  };
}
