/**
 * The logic of the Form block (`ai_studio.md` §5.1, slice STU-D2a), apart
 * from React so a test can drive it in the node environment.
 *
 * A draft is checked on blur and on submit with `fieldCheck.ts`. A submit
 * that passes goes through `door.run`, once: a second press while the first
 * is pending does nothing (DESIGN_SYSTEM.md §12, M3). The server stays the
 * authority. Its refusal of a field shows under that field.
 *
 * STU task 4848: a form whose `submit` is a logic action has its own inputs and a lines group
 * (`logicFormSpec`). It sends one body with a client key. `LogicState` holds the key rules.
 */
import { invalidate } from "@/lib/dataCache";
import { type Draft, draftToValue, emptyDraft, manyUnsupported, relationIds, valueToDraft } from "./blocks";
import { doorPrefix, type RunOptions, type StudioDataDoor } from "./dataDoor";
import { type FieldSpec, isBlank, validateRecord } from "./fieldCheck";
import { isSensitive, isWithheld, onlyTouched } from "./fieldLevel";
import { FORM_KEY, MAX_FORM_LINES, type FormInputDef, type ViewDef } from "./manifest";
import { ACTION_FAILED, pressOnce } from "./TypedActionButton";

export type Drafts = Record<string, Draft>;

/**
 * SHARE-2c-2. The draft of a tick that nobody pressed: not yes and not no. A sensitive tick starts with it when the
 * stored record shows no value, and on a new record that does not require it. So a save tells "not touched" from "No".
 */
const UNTOUCHED = "";

/**
 * Does a save send this field only when the member touched it? `stored` is true for a form over a stored record. A new
 * record has no value to lose, so there each field but a sensitive one goes out for a member as for the owner.
 */
const keeps = (f: FieldSpec, stored: boolean): boolean => (stored ? onlyTouched(f) : isSensitive(f));

/** A draft for each field, from the stored record when there is one. With `create`, `initial` holds prefilled values. */
export function initialDrafts(
  fields: readonly FieldSpec[],
  initial?: Record<string, unknown>,
  create = false,
): Drafts {
  const out: Drafts = {};
  for (const f of fields) {
    const open = keeps(f, !!initial && !create) && (initial ? initial[f.key] == null || isWithheld(f, initial[f.key]) : !f.required);
    out[f.key] = f.type === "checkbox" && open ? UNTOUCHED : initial ? valueToDraft(f, initial[f.key]) : emptyDraft(f);
  }
  return out;
}

/** What `leaveOut` reads beside the drafts. */
export interface LeaveOut {
  /** The record as the form opened on it, with what the form saved since. A later read can show or hide a value. */
  opened?: Record<string, unknown>;
  /** A new record. `initial` then holds prefilled values, and no stored ones. */
  create?: boolean;
  /** Keys that this member may not write. The form never checks them and never sends them (SHARE-1f). */
  locked?: ReadonlySet<string>;
}

/**
 * SHARE-2c-2. THE keys that a save leaves out: each locked key, and each sensitive field that the member did not
 * touch. A key that is left out gets no check, no "required" and no `null`, so the stored value stays.
 *
 * "Touched" compares the draft with the record as the form OPENED on it, and never with a later read. A value that
 * the form showed and the member emptied is a clear, also when a later read hides it. A blank that opened blank
 * is no clear.
 *
 * ⚠️ A member who reads the field (`reads`) sees no value as an empty field. But a read with no direct proof also
 * leaves out a personal value of an open object, for the owner too (`withheld_keys`), and the answer does not say
 * so. The form opens blank then, and a later read can show the value.
 *
 * One field is not touched and stays in: a required field that both reads show as empty. It gets the normal refusal.
 * SHARE-1f-2: with `can`, each field of a stored record obeys this rule (`onlyTouched`), not only a sensitive one.
 * On a new record (`create`, or no `initial`) only an untouched optional tick is left out, so a prefilled value goes. `checkForm` and `blurProblem` both ask this function.
 */
export function leaveOut(
  fields: readonly FieldSpec[], drafts: Drafts, initial?: Record<string, unknown>, opts: LeaveOut = {},
): ReadonlySet<string> {
  const out = new Set<string>();
  for (const f of fields) {
    if (opts.locked?.has(f.key)) out.add(f.key);
    if (!keeps(f, !!initial && !opts.create)) continue;
    const d = drafts[f.key] ?? emptyDraft(f);
    const noPress = f.type === "checkbox" && d === UNTOUCHED;
    if (!initial || opts.create) {
      if (noPress && !f.required) out.add(f.key);
      continue;
    }
    const was = (opts.opened ?? initial)[f.key];
    const shown = was != null && !isWithheld(f, was);
    const touched = shown ? !sameDraft(d, valueToDraft(f, was)) : !noPress && !isBlank(draftToValue(f, d));
    const refuse = f.required && !noPress && [was, initial[f.key]].every((v) => v == null && !isWithheld(f, v));
    if (!touched && !refuse) out.add(f.key);
  }
  return out;
}

/** REL-R2. The stored links of one relation field of an edit form. */
export interface StoredLinks {
  /** The ids that the form names and never shows: those of the record at the open, and now. */
  known: ReadonlySet<string>;
  /** The ids of the stored record now. "Keep the current link" puts them back. */
  stored: readonly string[];
}

/**
 * REL-R2. The stored links of each relation field. `opened` is the record as the form opened
 * on it: a later read can change a link while the draft still holds the old id. A field with
 * no stored link has no entry, so its control is the plain one.
 */
export function storedLinks(
  fields: readonly FieldSpec[], initial?: Record<string, unknown>, opened?: Record<string, unknown>,
): Record<string, StoredLinks> {
  const out: Record<string, StoredLinks> = {};
  for (const f of fields) {
    if (f.type !== "relation") continue;
    const stored = relationIds(initial?.[f.key]);
    const known = new Set([...relationIds(opened?.[f.key]), ...stored]);
    if (known.size > 0) out[f.key] = { known, stored };
  }
  return out;
}

const sameDraft = (a: Draft, b: Draft): boolean => JSON.stringify(a) === JSON.stringify(b);

/**
 * The record that the drafts stand for. A blank control leaves its key out.
 * With `initial` (an edit), a field whose draft is unchanged keeps its stored
 * value, so a datetime with seconds is not rewritten by a save.
 */
export function recordOf(
  fields: readonly FieldSpec[],
  drafts: Drafts,
  initial?: Record<string, unknown>,
): Record<string, unknown> {
  const out: Record<string, unknown> = {};
  for (const f of fields) {
    const d = drafts[f.key] ?? emptyDraft(f);
    if (initial && initial[f.key] != null && !isWithheld(f, initial[f.key]) && sameDraft(d, valueToDraft(f, initial[f.key]))) {
      out[f.key] = initial[f.key];
      continue;
    }
    const v = draftToValue(f, d);
    if (v !== undefined) out[f.key] = v;
  }
  return out;
}

/** The problem of one field on blur, or `null`. A field that the save leaves out has none. */
export function blurProblem(
  fields: readonly FieldSpec[], drafts: Drafts, key: string, initial?: Record<string, unknown>, opts?: LeaveOut,
): string | null {
  const f = fields.find((x) => x.key === key);
  if (!f || leaveOut([f], drafts, initial, opts).has(key)) return null;
  const r = validateRecord([f], recordOf([f], drafts));
  return r.ok ? null : r.problems[0].message;
}

export type FormCheck =
  | { ok: true; value: Record<string, unknown> }
  | { ok: false; errors: Record<string, string>; first: string | null };

/**
 * Check the whole form. `first` is the first bad field in form order.
 * A field with no control (`manyUnsupported`) is skipped. With `initial` (an
 * edit), a field that held a value and is now blank is sent as `null`, so a
 * merge on the server clears it. An unchanged `file` field is left out (D13d), and so is each key of `leaveOut`.
 */
export function checkForm(
  fields: readonly FieldSpec[],
  drafts: Drafts,
  initial?: Record<string, unknown>,
  opts?: LeaveOut,
): FormCheck {
  const left = leaveOut(fields, drafts, initial, opts);
  const drawn = fields.filter((f) => !manyUnsupported(f) && !left.has(f.key));
  const r = validateRecord(drawn, recordOf(drawn, drafts, initial));
  if (r.ok) {
    const value = { ...r.value };
    if (initial) {
      for (const f of drawn) {
        // SHARE-2c-2: a sensitive value that the form showed clears, also when a later read hides it.
        if (initial[f.key] == null && (!onlyTouched(f) || opts?.opened?.[f.key] == null)) continue;
        // D13d point 7: a render deletes the old file row, so the stored id can be stale.
        // An unchanged file leaves the written record, and a merge keeps it on the server.
        if (f.type === "file" && initial[f.key] != null && sameDraft(drafts[f.key] ?? emptyDraft(f), valueToDraft(f, initial[f.key]))) {
          delete value[f.key];
        } else if (!(f.key in value)) value[f.key] = null;
      }
    }
    return { ok: true, value };
  }
  const errors: Record<string, string> = {};
  for (const p of r.problems) if (!(p.field in errors)) errors[p.field] = p.message;
  const first = fields.find((f) => f.key in errors)?.key ?? null;
  return { ok: false, errors, first };
}

export type SendResult =
  | { kind: "busy" }
  | {
    kind: "sent";
    ok: boolean;
    message: string | null;
    fieldErrors: Record<string, string>;
    /** The rule that refused the write, or null. */
    rule?: string | null;
  };

/*
 * THE REFUSAL CONTRACT (D2a; D2b and B2c must meet it)
 *
 * A door that refuses a write answers `{ ok: false, message, data }` with
 *   data = { fieldErrors?: { <field key>: <one sentence> }, rule?: string, message?: string }
 * The store refuses in three shapes, and B2c maps each to that answer:
 *   FieldError(field, msg)                    -> fieldErrors[field] = msg
 *   RuleViolation(rule, msg)                  -> rule, message
 *   ConstraintViolation(rule, object, msg)    -> rule, message
 * The Form shows a field sentence under its field. A `rule` shows in the
 * status line as "Refused by <rule>: <message>". A `fieldErrors` key that
 * names no field of the form joins the status line, and is never dropped.
 */
export interface Refusal {
  fieldErrors: Record<string, string>;
  rule: string | null;
  message: string | null;
}

export function readRefusal(data: unknown): Refusal {
  const o = data && typeof data === "object" && !Array.isArray(data) ? (data as Record<string, unknown>) : {};
  const fieldErrors: Record<string, string> = {};
  const raw = o.fieldErrors;
  if (raw && typeof raw === "object" && !Array.isArray(raw)) {
    for (const [k, v] of Object.entries(raw)) if (typeof v === "string" && v.trim()) fieldErrors[k] = v;
  }
  const text = (v: unknown) => (typeof v === "string" && v.trim() ? v : null);
  return { fieldErrors, rule: text(o.rule), message: text(o.message) };
}

/** The sentences for the status line: a rule, and each error that names no field. */
export function statusLines(
  fields: readonly FieldSpec[],
  out: { message: string | null; fieldErrors: Record<string, string>; rule?: string | null },
  /** OPM-1e-3. More keys that show at their own input: the line inputs of a logic form. */
  placed: Readonly<Record<string, true>> = {},
): string[] {
  const known = new Set([...fields.map((f) => f.key), ...Object.keys(placed)]);
  const lines: string[] = [];
  if (out.rule) lines.push(`Refused by ${out.rule}: ${out.message ?? ACTION_FAILED}`);
  for (const [k, v] of Object.entries(out.fieldErrors)) if (!known.has(k)) lines.push(`${k}: ${v}`);
  if (lines.length === 0 && !Object.keys(out.fieldErrors).some((k) => known.has(k))) {
    lines.push(out.message ?? ACTION_FAILED);
  }
  return lines;
}

export interface SendOutcome {
  /** The drafts to show next. */
  drafts: Drafts;
  errors: Record<string, string>;
  /** One short sentence for a toast, or null. */
  toast: string | null;
  /** The line under the button, or null. */
  status: { ok: boolean; text: string } | null;
  /** The key to focus, or null. */
  focus: string | null;
}

/**
 * What the form shows after a send. A save that worked says so in a toast,
 * empties the form (a new record) and focuses the first field, so the member
 * cannot save the same record twice by mistake. A refusal keeps the values.
 */
export function afterSend(
  fields: readonly FieldSpec[],
  drafts: Drafts,
  out: Extract<SendResult, { kind: "sent" }>,
  opts: { savedMessage: string; reset: boolean },
): SendOutcome {
  if (out.ok) {
    return {
      drafts: opts.reset ? initialDrafts(fields) : drafts,
      errors: {},
      toast: opts.savedMessage,
      status: null,
      focus: opts.reset ? (fields[0]?.key ?? null) : null,
    };
  }
  // A refusal: each known field shows its own sentence. The rest go in the line.
  const known = new Set(fields.map((f) => f.key));
  const mine = Object.fromEntries(Object.entries(out.fieldErrors).filter(([k]) => known.has(k)));
  const firstBad = fields.find((f) => f.key in mine)?.key ?? null;
  const lines = statusLines(fields, out);
  return {
    drafts,
    errors: mine,
    toast: null,
    status: lines.length > 0 ? { ok: false, text: lines.join(" ") } : null,
    focus: firstBad,
  };
}

/**
 * Send a checked record through the door. A second call while one is pending is `busy`. STU-E3-2a:
 * `opts.view` is the id of the form view that sends it. A dialog with no view sends none.
 */
export async function sendRecord(
  door: StudioDataDoor,
  action: string,
  value: Record<string, unknown>,
  busy: { current: boolean },
  extra?: Record<string, unknown>,
  opts?: RunOptions,
): Promise<SendResult> {
  return sendArgs(door, action, { ...extra, data: value }, busy, opts);
}

/**
 * Send one body through the door, once. A second call while one is pending is `busy`. The
 * record form sends `{ data }` (`sendRecord`). A form of a logic action sends its own body
 * (STU task 4848). A refusal shows the words of the door: no code of the server maps to text here.
 */
export async function sendArgs(
  door: StudioDataDoor,
  action: string,
  args: Record<string, unknown>,
  busy: { current: boolean },
  opts?: RunOptions,
): Promise<SendResult> {
  let result: SendResult = { kind: "busy" };
  await pressOnce(busy, async () => {
    try {
      // STU-E3-2a: only a form view passes a view id, so each other send calls the door as before.
      const res = opts?.view ? await door.run(action, args, { view: opts.view }) : await door.run(action, args);
      if (res && res.ok === true) {
        invalidate(doorPrefix(door));
        result = { kind: "sent", ok: true, message: typeof res.message === "string" ? res.message : null, fieldErrors: {} };
        return;
      }
      const refusal = readRefusal(res?.data);
      const own = res && typeof res.message === "string" && res.message.trim() ? res.message : null;
      // A rule refusal carries its own sentence in `data.message`.
      const message = (refusal.rule ? refusal.message ?? own : own) ?? ACTION_FAILED;
      result = { kind: "sent", ok: false, message, fieldErrors: refusal.fieldErrors, rule: refusal.rule };
    } catch {
      result = { kind: "sent", ok: false, message: ACTION_FAILED, fieldErrors: {} };
    }
  });
  return result;
}

// --- STU task 4848: a form that submits to a logic action ----------------------------------

/** The input shows only when the select input `field` holds one of `values`. */
export interface ShownWhen {
  field: string;
  values: readonly string[];
}

/** One group of own inputs: the form itself, or the row of its lines group. */
export interface LogicGroup {
  fields: FieldSpec[];
  /** The condition of each input that has one, by input key. */
  when: Readonly<Record<string, ShownWhen>>;
}

/** The lines group: rows of the same inputs, sent as `<key>: [{...}]`, at most `max` rows. */
export interface LogicLines extends LogicGroup {
  key: string;
  label: string;
  max: number;
}

/** The form of a logic action: its own inputs and an optional lines group. */
export interface LogicFormSpec extends LogicGroup {
  lines: LogicLines | null;
}

function groupOf(inputs: readonly FormInputDef[] | undefined): LogicGroup {
  const fields: FieldSpec[] = [];
  const when: Record<string, ShownWhen> = {};
  for (const i of inputs ?? []) {
    fields.push({
      key: i.key, type: i.type,
      ...(i.label ? { label: i.label } : {}),
      ...(i.required ? { required: true } : {}),
      ...(i.options ? { options: i.options } : {}),
      ...(i.to ? { to: i.to } : {}),
    });
    if (i.when && i.when.values.length > 0) when[i.key] = { field: i.when.field, values: i.when.values };
  }
  return { fields, when };
}

/** The spec of a form of a logic action, from the `inputs` and `lines` of its view. */
export function logicFormSpec(view: Pick<ViewDef, "inputs" | "lines">): LogicFormSpec {
  const top = groupOf(view.inputs);
  const l = view.lines;
  const lines = l && Array.isArray(l.fields) && l.fields.length > 0
    ? { ...groupOf(l.fields), key: l.key || "lines", label: l.label?.trim() || "Lines", max: Math.min(MAX_FORM_LINES, Math.max(1, l.max || 1)) }
    : null;
  return { ...top, lines };
}

/**
 * True when the input `key` of a group shows. The `when` field is read in the same group first
 * (`own`), then in the form (`top`). An input with no condition always shows.
 */
export function isShown(group: LogicGroup, key: string, own: Drafts, top: Drafts): boolean {
  const w = group.when[key];
  if (!w) return true;
  const ownHas = group.fields.some((f) => f.key === w.field);
  const value = ownHas ? own[w.field] : top[w.field];
  return typeof value === "string" && w.values.includes(value);
}

/** The inputs of a group that show now, in their order. */
export function shownFields(group: LogicGroup, own: Drafts, top: Drafts): FieldSpec[] {
  return group.fields.filter((f) => isShown(group, f.key, own, top));
}

/** A new client key: one UUID for each open form (`operations_apps.md` §5.6 item 9). */
export function newFormKey(): string {
  const c = globalThis.crypto;
  if (c && typeof c.randomUUID === "function") return c.randomUUID();
  const b = new Uint8Array(16);
  c.getRandomValues(b);
  b[6] = (b[6] & 0x0f) | 0x40;
  b[8] = (b[8] & 0x3f) | 0x80;
  const h = Array.from(b, (x) => x.toString(16).padStart(2, "0")).join("");
  return `${h.slice(0, 8)}-${h.slice(8, 12)}-${h.slice(12, 16)}-${h.slice(16, 20)}-${h.slice(20)}`;
}

/** One row of the lines group. `id` keeps the row the same row in React when a row above goes. */
export interface LogicRow {
  id: number;
  drafts: Drafts;
}

/**
 * The state of a form of a logic action. `key` is the client key of the next submit. It stays
 * on a resend after a refusal, a lost answer or a 503, so the module posts once. A success or an
 * edit makes a new one.
 */
export interface LogicState {
  drafts: Drafts;
  rows: LogicRow[];
  key: string;
  /** The id of the next new row. */
  next: number;
}

/** The state of a new form: empty inputs, one empty row when the form has lines, a new key. */
export function initialLogicState(spec: LogicFormSpec, makeKey: () => string = newFormKey): LogicState {
  const rows = spec.lines ? [{ id: 0, drafts: initialDrafts(spec.lines.fields) }] : [];
  return { drafts: initialDrafts(spec.fields), rows, key: makeKey(), next: rows.length };
}

/** An edit of one input of the form. An edit makes a new key. */
export function editInput(state: LogicState, key: string, d: Draft, makeKey: () => string = newFormKey): LogicState {
  return { ...state, drafts: { ...state.drafts, [key]: d }, key: makeKey() };
}

/** An edit of one input of the row at `index`. An edit makes a new key. */
export function editRow(
  state: LogicState, index: number, key: string, d: Draft, makeKey: () => string = newFormKey,
): LogicState {
  const rows = state.rows.map((r, i) => (i === index ? { ...r, drafts: { ...r.drafts, [key]: d } } : r));
  return { ...state, rows, key: makeKey() };
}

/** Add an empty row, up to the cap of the group. A change of the rows makes a new key. */
export function addRow(state: LogicState, spec: LogicFormSpec, makeKey: () => string = newFormKey): LogicState {
  if (!spec.lines || state.rows.length >= spec.lines.max) return state;
  const row = { id: state.next, drafts: initialDrafts(spec.lines.fields) };
  return { ...state, rows: [...state.rows, row], next: state.next + 1, key: makeKey() };
}

/** Remove the row at `index`. The last row stays, so the form always shows one. */
export function removeRow(state: LogicState, index: number, makeKey: () => string = newFormKey): LogicState {
  if (state.rows.length <= 1 || index < 0 || index >= state.rows.length) return state;
  return { ...state, rows: state.rows.filter((_, i) => i !== index), key: makeKey() };
}

/** The error key, and the control id part, of one input of one row. A field key holds no `-`. */
export const rowFieldKey = (lines: string, index: number, key: string): string => `${lines}-${index}-${key}`;

/**
 * The value of a logic body. The store writes a relation as `{ id }`, and a logic module takes
 * the record id itself (`PostLine.item` of `ops_post_stock`), so a relation sends its id.
 */
function logicValues(fields: readonly FieldSpec[], value: Record<string, unknown>): Record<string, unknown> {
  const out: Record<string, unknown> = { ...value };
  for (const f of fields) {
    if (f.type !== "relation" || !(f.key in out)) continue;
    const v = out[f.key];
    const idOf = (x: unknown) => (x && typeof x === "object" && "id" in x ? (x as { id: unknown }).id : x);
    out[f.key] = Array.isArray(v) ? v.map(idOf) : idOf(v);
  }
  return out;
}

export type LogicCheck =
  | { ok: true; body: Record<string, unknown> }
  | { ok: false; errors: Record<string, string>; first: string | null };

/**
 * Check the inputs that show, and make the body: the inputs, the rows as `<lines key>: [...]`
 * and the client key as `key`. A hidden input is not checked and not sent. Its draft stays, so
 * the value comes back when the input shows again.
 */
export function checkLogicForm(spec: LogicFormSpec, state: LogicState): LogicCheck {
  const errors: Record<string, string> = {};
  let first: string | null = null;
  const top = checkForm(shownFields(spec, state.drafts, state.drafts), state.drafts);
  if (!top.ok) {
    Object.assign(errors, top.errors);
    first = top.first;
  }
  const rows: Record<string, unknown>[] = [];
  if (spec.lines) {
    const lines = spec.lines;
    state.rows.forEach((row, i) => {
      const r = checkForm(shownFields(lines, row.drafts, state.drafts), row.drafts);
      if (r.ok) {
        rows.push(logicValues(lines.fields, r.value));
        return;
      }
      for (const [k, v] of Object.entries(r.errors)) errors[rowFieldKey(lines.key, i, k)] = v;
      if (first === null && r.first) first = rowFieldKey(lines.key, i, r.first);
    });
  }
  if (Object.keys(errors).length > 0) return { ok: false, errors, first };
  const body: Record<string, unknown> = logicValues(spec.fields, top.ok ? top.value : {});
  if (spec.lines) body[spec.lines.key] = rows;
  body[FORM_KEY] = state.key;
  return { ok: true, body };
}

export interface LogicOutcome {
  state: LogicState;
  errors: Record<string, string>;
  toast: string | null;
  status: { ok: boolean; text: string } | null;
  /** The input to focus: a field key, a `rowFieldKey`, or null. */
  focus: string | null;
}

/**
 * What a form of a logic action shows after a send. `state` is the CURRENT state, read after the
 * answer, and `opts.sentKey` is the key of the body that went. The status line shows the `message`
 * of the door as it came (the refusal contract above).
 *
 * - A failure keeps the current values and key. With no edit while the send was pending, that is
 *   the sent key, so a resend of the same values is the same post. An edit while pending already
 *   made a newer key, and it stays.
 * - A success with no edit while pending empties the form and makes a new key.
 * - A success after an edit while pending keeps the newer edit and its newer key. The edit is a
 *   new intent, so the form never wipes it.
 */
export function afterLogicSend(
  spec: LogicFormSpec,
  state: LogicState,
  out: Extract<SendResult, { kind: "sent" }>,
  opts: { savedMessage: string; sentKey?: string },
  makeKey: () => string = newFormKey,
): LogicOutcome {
  if (out.ok && opts.sentKey !== undefined && state.key !== opts.sentKey) {
    return { state, errors: {}, toast: opts.savedMessage, status: null, focus: null };
  }
  if (out.ok) {
    return {
      state: initialLogicState(spec, makeKey), errors: {}, toast: opts.savedMessage, status: null,
      focus: spec.fields[0]?.key ?? (spec.lines ? rowFieldKey(spec.lines.key, 0, spec.lines.fields[0].key) : null),
    };
  }
  const shown = shownFields(spec, state.drafts, state.drafts);
  const known = new Set(shown.map((f) => f.key));
  // An edit while the send was pending may have moved the rows, so a line then shows in the status line.
  const same = opts.sentKey === undefined || state.key === opts.sentKey;
  const placed = logicFieldErrors(spec, state, out.fieldErrors, same);
  const mine = Object.fromEntries(Object.entries(placed.errors).filter(([k]) => known.has(k) || k in placed.rows));
  const lines = statusLines(shown, { ...out, fieldErrors: placed.errors }, placed.rows);
  const order = [...shown.map((f) => f.key), ...Object.keys(placed.rows)];
  return {
    state, errors: mine, toast: null,
    status: lines.length > 0 ? { ok: false, text: lines.join(" ") } : null,
    focus: order.find((k) => k in mine) ?? null,
  };
}

/** The door names an input of a line as `<lines key>.<index>.<key>` (OPM-1e-3, the `bad_input` of a logic module). */
const LINE_FIELD = /^([a-z][a-z0-9_]*)\.(\d{1,3})\.([a-z][a-z0-9_]*)$/;

/**
 * OPM-1e-3. Place each `fieldErrors` key of a logic refusal. A key of an input of a line that
 * shows now becomes its `rowFieldKey`, so the sentence shows under that input of that line.
 * `rows` holds those keys. A line input that does not show, or any line input when `same` is
 * false (the rows changed after the send), keeps a key that `statusLines` words as "Line <n>".
 * Each other key stays as it came.
 */
export function logicFieldErrors(
  spec: LogicFormSpec, state: LogicState, fieldErrors: Record<string, string>, same = true,
): { errors: Record<string, string>; rows: Record<string, true> } {
  const errors: Record<string, string> = {};
  const rows: Record<string, true> = {};
  for (const [k, v] of Object.entries(fieldErrors)) {
    const m = LINE_FIELD.exec(k);
    const lines = spec.lines;
    if (!m || !lines || m[1] !== lines.key) {
      errors[k] = v;
      continue;
    }
    const i = Number(m[2]);
    const row = state.rows[i];
    const shown = same && row ? shownFields(lines, row.drafts, state.drafts).some((f) => f.key === m[3]) : false;
    if (shown) {
      const key = rowFieldKey(lines.key, i, m[3]);
      errors[key] = v;
      rows[key] = true;
    } else {
      if (!(`Line ${i + 1}` in errors)) errors[`Line ${i + 1}`] = v;
    }
  }
  return { errors, rows };
}
