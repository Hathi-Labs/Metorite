/**
 * The values of the record that started the workflow, in a Studio write step
 * (WS-STU BRAIN-5d-2, `ai_studio_rows/BRAIN-5.md`).
 *
 * The owner picks a field of that record, and the step stores the whole value
 * `{{trigger.record.<key>}}` in `data`, with the ONE app and list that it comes
 * from in `source`. The gateway decides (`record_values.py`), and this file
 * says before the publish what the gateway refuses at the run. The types, the
 * events and the kinds of rule come from the catalog (`record_write.values`),
 * and so do the words of a secret name. The editor holds no list of its own.
 * BRAIN-5g-2: a link to a CRM record copies too, by the kinds of `values.links`.
 *
 * Every rule here is a pure function. Without `record_write.values` in the
 * catalog no caller comes here, so the editor stays as before. Fences:
 * `recordValues.test.ts`, and `recordValues.json`, which the test of the
 * gateway reads too (`test_workflows_node_offer.py`).
 */

import { isLines, labelOf } from "@/lib/studio/blocks";
import { pluralOf } from "@/lib/studio/blockState";
import { corePickTarget } from "@/lib/studio/corePick";
import type { FieldSpec } from "@/lib/studio/fieldCheck";
import { isSensitive } from "@/lib/studio/fieldLevel";
import type { Drafts } from "@/lib/studio/formModel";
import { fieldSpecs, isLinesField } from "@/lib/studio/packagePreview";
import { StudioOff, getLivePackage, type ObjectRow, type PackageDetail } from "@/lib/studio/realDoor";

import { filterOf, isStudio, pickerRead } from "./eventTriggers";
import {
  CARD_HIDES, LITERAL_ONLY_MESSAGE, SOURCE_KEY, cardHides, fieldsFor, hasRef, referenceKey, takenHidden, type WriteOffer,
} from "./studioWrite";
import type { RecordValueRules, RecordWrite, TriggerSpec } from "./types";

/** The one app and the one list that the values of a step come from. */
export interface ValueSource {
  package_id: string;
  object: string;
}

// -- the one form of a value ----------------------------------------------------

const OBJECT_NAME = /^[a-z][a-z0-9_]{0,47}$/;
const PACKAGE_ID = /^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$/i;

export const recordReference = (key: string): string => `{{trigger.record.${key}}}`;

/** The source that a step names, or null: `record_refs.source_of`. */
export function sourceOf(value: unknown): ValueSource | null {
  if (!value || typeof value !== "object" || Array.isArray(value)) return null;
  const { package_id, object } = value as Record<string, unknown>;
  if (Object.keys(value).length !== 2 || typeof package_id !== "string" || typeof object !== "string") return null;
  return PACKAGE_ID.test(package_id) && OBJECT_NAME.test(object) ? { package_id: package_id.toLowerCase(), object } : null;
}

export const sameSource = (a: ValueSource | null, b: ValueSource | null): boolean =>
  !!a && !!b && a.package_id === b.package_id && a.object === b.object;

// -- what starts the workflow -----------------------------------------------------

/** What the triggers of the workflow can give to a step. */
export interface ValueTriggers {
  /** The apps and lists that a trigger names whole. The picker offers these only. */
  sources: ValueSource[];
  /** A trigger with no app, or with no kind of record, and what it does name. */
  wide: { package_id: string; object: string }[];
  /** A deleted record starts the workflow too. It has no values. */
  deletes: boolean;
  /** A schedule starts the workflow too. It has no record. */
  schedules: boolean;
}

/** The value of the `op` filter that each event has. A trigger with both runs only when they agree. */
export const OP_OF: Record<string, string> = {
  "studio.record.created": "create",
  "studio.record.updated": "update",
  "studio.record.deleted": "delete",
};
const DELETED = "studio.record.deleted";

export function valueTriggers(triggers: readonly TriggerSpec[], rules: RecordValueRules): ValueTriggers {
  const out: ValueTriggers = { sources: [], wide: [], deletes: false, schedules: false };
  for (const t of triggers) {
    if (!t.enabled) continue;
    if (t.kind === "schedule") out.schedules = true;
    if (t.kind !== "event" || !isStudio(t)) continue;
    const type = String(t.config.event_type ?? "");
    const filter = filterOf(t);
    const op = filter.op.trim();
    const starts = (event: string) => (type === "" || type === event) && (op === "" || op === OP_OF[event]);
    if (starts(DELETED)) out.deletes = true;
    if (!rules.events.some(starts)) continue;
    const named = { package_id: filter.package_id.trim().toLowerCase(), object: filter.object.trim() };
    if (!named.package_id || !named.object) out.wide.push(named);
    else if (!out.sources.some((s) => sameSource(s, named))) out.sources.push(named);
  }
  return out;
}

/** True when a trigger can start the workflow with a record of *source*. */
export const gives = (t: ValueTriggers, source: ValueSource): boolean =>
  t.sources.some((s) => sameSource(s, source))
  || t.wide.some((w) => (!w.package_id || w.package_id === source.package_id) && (!w.object || w.object === source.object));

/** Why the step offers no field of the record, or null when it does. */
export function noPickerReason(t: ValueTriggers): string | null {
  if (t.sources.length > 0) return null;
  if (t.wide.length > 0) {
    return "The step cannot offer the fields of the record yet, because the trigger does not name one app and one kind of record. "
      + "Open the trigger and pick both. Until then, type fixed values.";
  }
  if (t.deletes) return "Only a deleted record starts this workflow, and a deleted record has no values. So type fixed values here.";
  if (t.schedules) return "Only a schedule starts this workflow, so there is no record to take a value from. Type fixed values here.";
  return "No record change starts this workflow, so there is no record to take a value from. Type fixed values here.";
}

// -- the source app ----------------------------------------------------------------

/** Why a field of a record is closed to a workflow: the five tests of `Source.refused`, less the unknown key. */
export type ClosedCause = "computed" | "sensitive" | "secret" | "unread";

/** One field of the source, with the reason that a step may not take it. */
export interface SourceField {
  key: string;
  label: string;
  spec: FieldSpec | null;
  /** The condition of a trigger has its own words for it (`recordCondition.ts`). */
  cause: ClosedCause | null;
  refusal: string | null;
}

/** One source as the form shows it: the names, the fields, and why it gives nothing. */
export interface SourceView extends ValueSource {
  app: string;
  listing: string;
  fields: SourceField[];
  problem: string | null;
}

export const SOURCE_GONE = "The app that the value comes from is gone, or you cannot open it now.";
const LIST_GONE = "The app that the value comes from does not have this kind of record now.";
const LIST_CLOSED = "The app that the value comes from does not show this kind of record to the members who installed it.";

/** The app of each source, or null for an app that the owner cannot open. A read that broke throws, so a retry can help. */
export async function readSourceApps(
  ids: readonly string[], read: (id: string) => Promise<PackageDetail> = getLivePackage,
): Promise<Record<string, PackageDetail | null>> {
  const found = await Promise.all(ids.map(async (id) => [id, await pickerRead(read(id)).catch((e: unknown) => {
    if (e instanceof StudioOff) return null;
    throw e;
  })] as const));
  return Object.fromEntries(found);
}

/** The keys that a rule of the app computes: `StudioObject.computed`, by the kinds that the gateway sent. */
const computedBy = (rules: ObjectRow["rules"] | undefined, kinds: readonly string[]): ReadonlySet<unknown> =>
  new Set((rules ?? []).filter((r) => kinds.includes(String(r?.kind))).map((r) => r.target));

/** `search._reads_declared`: an installed app gives values only from a list that it shows. */
const showsList = (detail: PackageDetail, object: string): boolean =>
  detail.actions.some((a) => a.uses === `object:${object}.list` || a.uses === `object:${object}.get`);

const STEP_REFUSAL: Record<ClosedCause, (label: string) => string> = {
  computed: (label) => `The app computes ${label}, and a step cannot take a computed field.`,
  sensitive: (label) => `${label} is a sensitive field. The approval card never shows it, so a step cannot take it.`,
  secret: (label) => `The name of ${label} says that it holds a secret. The approval card never shows it, so a step cannot take it.`,
  unread: (label) => `You may not read ${label} in the app, so a step that runs as you cannot take it.`,
};

/** One source, as `open_source` and `Source.refused` take it. */
export function sourceView(source: ValueSource, detail: PackageDetail | null, recordWrite: RecordWrite): SourceView {
  const none = { ...source, app: detail?.name || "an app", listing: "record", fields: [] };
  if (!detail) return { ...none, problem: SOURCE_GONE };
  const object = detail.objects.find((o) => o.name === source.object);
  if (!object) return { ...none, problem: LIST_GONE };
  const listing = object.label || object.name;
  if (detail.access !== "owner" && !showsList(detail, object.name)) return { ...none, listing, problem: LIST_CLOSED };
  const computed = computedBy(object.rules, recordWrite.values?.computing ?? []);
  const unread = detail.can && Object.hasOwn(detail.can, object.name) ? detail.can[object.name].unread : null;
  const specs = new Map(fieldSpecs(object).map((f) => [f.key, f]));
  return {
    ...source, app: detail.name || "an app with no name", listing, problem: null,
    fields: object.fields.map((f) => {
      const spec = specs.get(f.key) ?? null;
      const label = f.label || f.key;
      const cause = computed.has(f.key) ? "computed"
        : isSensitive({ sensitivity: f.sensitivity ?? undefined }) ? "sensitive"
        : cardHides({ key: f.key }, recordWrite.secret_names) ? "secret"
        : unread?.includes(f.key) ? "unread" : null;
      return { key: f.key, label, spec, cause, refusal: cause && STEP_REFUSAL[cause](label) };
    }),
  };
}

export const OTHER_KIND = "does not hold the same kind of value as this field, and a workflow converts no value.";

/** `record_links.link_kind`: the kind of the CRM record that a link names, or null for each other field. */
export function linkKind(f: FieldSpec | null, rules: RecordValueRules): string | null {
  const links = rules.links;
  if (!f?.to || !links?.types.includes(f.type) || isLinesField(f)) return null;
  return Object.hasOwn(links.kinds, f.to) ? links.kinds[f.to] : null;
}

/** `RecordValues._fit`: one type and one `many`, and a type that copies or two links to one kind. */
const fits = (from: FieldSpec | null, to: FieldSpec, rules: RecordValueRules): boolean => {
  if (!from || from.type !== to.type || !!from.many !== !!to.many) return false;
  const kind = linkKind(to, rules);
  return rules.types.includes(to.type) || (kind !== null && kind === linkKind(from, rules));
};

/** The word of a kind that the gateway sent: "company", or "companies" for a field of more than one. */
const kindWord = (kind: string, many = false): string => {
  const label = corePickTarget(kind)?.label;
  if (!label) return many ? "CRM records" : "CRM record";
  return many ? pluralOf(label) : label.toLowerCase();
};

/** What a picked link gives, as "the same company", or null for a field that is no link. */
export function sameWords(f: FieldSpec | null, rules: RecordValueRules): string | null {
  const kind = linkKind(f, rules);
  return kind && `the same ${kindWord(kind, !!f?.many)}`;
}

/** The line under a taken link: what the card shows, and what stops the step (`LINK_CLOSED`). */
export function linkNote(f: FieldSpec | null, rules: RecordValueRules): string | null {
  const kind = linkKind(f, rules);
  if (!kind) return null;
  return f?.many
    ? `The approval card shows the names of the ${kindWord(kind, true)} before you say yes. If you cannot open one of them in the CRM, the step stops.`
    : `The approval card shows the name of the ${kindWord(kind)} before you say yes. If you cannot open that ${kindWord(kind)} in the CRM, the step stops.`;
}

/** Why the field *from* gives no value to the field *to*, or null when it fits. */
function kindProblem(label: string, from: FieldSpec | null, to: FieldSpec, rules: RecordValueRules): string | null {
  if (fits(from, to, rules)) return null;
  if (!from || from.type !== to.type || !rules.links?.types.includes(to.type)) return `${label} ${OTHER_KIND}`;
  const [has, wants] = [linkKind(from, rules), linkKind(to, rules)];
  if (has && wants && has !== wants) {
    return `${label} links to a ${kindWord(has)}, and this field links to a ${kindWord(wants)}. A step cannot change one into the other.`;
  }
  if (has && wants) {
    return from.many
      ? `${label} can hold more than one ${kindWord(has)}, and this field holds only one.`
      : `${label} holds only one ${kindWord(has)}, and this field can hold more than one. A step cannot change one into the other.`;
  }
  const words = [...new Set(Object.values(rules.links.kinds))].map((k) => `a ${kindWord(k)}`);
  return `A step cannot copy the link of ${label} to this field. It copies only a link to ${words.slice(0, -1).join(", ")} or ${words.at(-1)} in the CRM.`;
}

/** The write that gets the values. */
export type Target = Pick<WriteOffer, "verb" | "object">;

/**
 * Why no step sets the field *key*, with a fixed value or a taken one, or null.
 * The card refuses both: `_value_lines` for a computed field, and `_said` for a
 * field that the store fills.
 */
export function closedTarget(target: Target, key: string, rules: RecordValueRules): string | null {
  const row = target.object.fields.find((f) => f.key === key);
  const label = row?.label || key;
  if (computedBy(target.object.rules, rules.computing).has(key)) return `The app computes ${label}, so a step cannot set it.`;
  return row?.fill || row?.type === "autonumber" ? `The app fills ${label} by itself, so a step cannot set it.` : null;
}

/** The fields of the form, and each closed field that the stored step sets. So the form can say why, and drop it. */
export function targetFields(target: WriteOffer, data: unknown, rules: RecordValueRules): FieldSpec[] {
  const open = new Set(fieldsFor(target).map((f) => f.key));
  return fieldSpecs(target.object).filter((f) => open.has(f.key)
    || (isData(data) && Object.hasOwn(data, f.key) && !isLinesField(f) && closedTarget(target, f.key, rules) !== null));
}

/** Does the stored step set the field *key*? */
export const holdsValue = (config: Record<string, unknown>, key: string): boolean =>
  isData(config.data) && Object.hasOwn(config.data, key);

export const REMOVE_FIELD = "Remove the field from this step.";

/** Why no value of the record reaches the field *to*, or null: the field is closed, or a card hides it. */
function targetProblem(target: Target, to: FieldSpec, recordWrite: RecordWrite, rules: RecordValueRules): string | null {
  const closed = closedTarget(target, to.key, rules);
  if (closed) return `${closed} ${target.verb === "update" ? REMOVE_FIELD : "Leave it out."}`;
  if (!cardHides(to, recordWrite.secret_names)) return null;
  return `${CARD_HIDES} ${target.verb === "update" ? REMOVE_FIELD : takenHidden(to)}`;
}

/** The fields of *view* that the owner can pick for the field *to*. */
export function offeredFields(view: SourceView | null, to: FieldSpec, target: Target, recordWrite: RecordWrite): SourceField[] {
  const rules = recordWrite.values;
  if (!view || view.problem || !rules || targetProblem(target, to, recordWrite, rules)) return [];
  return view.fields.filter((f) => !f.refusal && fits(f.spec, to, rules));
}

/**
 * Give a lost focus to the control of the field *key*. "Fixed value" can take its own list off the
 * screen, when the next source has no field of that kind. The focus then falls to `<body>`, and a
 * keyboard starts again at the top of the page. A focus that is somewhere else stays there.
 */
export function focusLostList(
  doc: { activeElement: unknown; body: unknown; querySelector(s: string): unknown; getElementById(id: string): { focus(): void } | null },
  key: string,
): void {
  if (!key || (doc.activeElement && doc.activeElement !== doc.body)) return;
  const label = doc.querySelector(`[data-field="${key}"] label`) as { htmlFor: string } | null;
  if (label) doc.getElementById(label.htmlFor)?.focus();
}

// -- the values that a step takes ----------------------------------------------------

/** A value that the step takes. `key` is null for a stored value that the step cannot read. */
export interface TakenValue {
  key: string | null;
  source: ValueSource | null;
}
/** The taken value of each target key. A key that is not here holds a fixed value. */
export type Taken = Readonly<Record<string, TakenValue>>;

const isData = (v: unknown): v is Record<string, unknown> => !!v && typeof v === "object" && !Array.isArray(v);

const TEXT_BOX: ReadonlySet<string> = new Set(["text", "longText", "number", "url", "email", "phone", "duration", "percent", "rating"]);
/** True when the control of the field is a box of text, so a stored `{{` shows in it. */
const inBox = (f: FieldSpec): boolean => TEXT_BOX.has(f.type) || isLines(f);

/** *data* with no value of the record, and with no `{{` that a control cannot show. The drafts start from it. */
export function fixedData(fields: readonly FieldSpec[], data: unknown): unknown {
  if (!isData(data)) return data;
  const box = new Set(fields.filter(inBox).map((f) => f.key));
  return Object.fromEntries(Object.entries(data).filter(([k, v]) => referenceKey(v) === null && (box.has(k) || !hasRef(v))));
}

/**
 * The taken values of a stored step. A `{{` that the control of its field cannot
 * show (a tick, a date) is here too, with no key. Else the form would drop it in
 * silence. A text box shows its own `{{`, so it stays a draft.
 */
export function storedTaken(fields: readonly FieldSpec[], config: Record<string, unknown>, drafts: Drafts): Taken {
  const data = isData(config.data) ? config.data : {};
  const source = sourceOf(config[SOURCE_KEY]);
  const out: Record<string, TakenValue> = {};
  for (const f of fields) {
    const key = referenceKey(data[f.key]);
    if (key !== null) out[f.key] = { key, source };
    else if (hasRef(data[f.key]) && !(inBox(f) && hasRef(drafts[f.key]))) out[f.key] = { key: null, source: null };
  }
  return out;
}

/** The source of the next save: that of a taken value which a trigger gives, else the one that the owner chose. */
export function activeSource(taken: Taken, triggers: ValueTriggers, chosen: ValueSource | null): ValueSource | null {
  const held = Object.values(taken).find((v) => v.key !== null && v.source && gives(triggers, v.source));
  if (held) return held.source;
  return triggers.sources.find((s) => sameSource(s, chosen)) ?? triggers.sources[0] ?? null;
}

export const BAD_FORM =
  "This value is in a form that the step cannot read. Take the whole value of one field from the list, or type a fixed value with no {{ marks.";
export const NO_SOURCE = "The step does not name the app that this value comes from. Pick the field again, or use a fixed value.";
export const OTHER_APP = "This value comes from another app than the one whose records start this workflow. Pick the field again, or use a fixed value.";
export const OTHER_LIST = "This value comes from another kind of record than the one that starts this workflow. Pick the field again, or use a fixed value.";
export const NO_TRIGGER = "No trigger of this workflow gives this value now. Use a fixed value, or change the trigger.";
const PICK_OTHER = "Pick another field, or use a fixed value.";

const FROM_LIST = /(Take the whole value of one field from the list|Pick the field again|Pick another field), or (\w)/;
/** *text* for a field with no list beside it: it names no list. */
export const withoutList = (text: string): string => text.replace(FROM_LIST, (_, _way, first: string) => first.toUpperCase());

/** Why the gateway refuses one taken value, or null. *view* is undefined while the app of the source is not read. */
export function takenProblem(
  to: FieldSpec, value: TakenValue, triggers: ValueTriggers, active: ValueSource | null,
  view: SourceView | undefined, target: Target, recordWrite: RecordWrite, rules: RecordValueRules,
): string | null {
  const closed = targetProblem(target, to, recordWrite, rules);
  if (closed) return closed;
  if (value.key === null) return BAD_FORM;
  if (!value.source) return NO_SOURCE;
  if (!gives(triggers, value.source)) {
    const known = [...triggers.sources, ...triggers.wide];
    if (known.length === 0) return NO_TRIGGER;
    return known.some((s) => !s.package_id || s.package_id === value.source?.package_id) ? OTHER_LIST : OTHER_APP;
  }
  if (active && !sameSource(active, value.source)) return OTHER_LIST;
  if (!view) return null;
  if (view.problem) return `${view.problem} Use a fixed value.`;
  const field = view.fields.find((f) => f.key === value.key);
  if (!field) return `The ${view.listing} has no field "${value.key}" now. ${PICK_OTHER}`;
  if (field.refusal) return `${field.refusal} ${PICK_OTHER}`;
  const kind = kindProblem(field.label, field.spec, to, rules);
  return kind && `${kind} ${PICK_OTHER}`;
}

/** What the form says in the place of the control. It never shows an id. *to* is the field that gets the value. */
export function takenWords(
  value: TakenValue, view: SourceView | undefined, to: FieldSpec, rules: RecordValueRules,
): { title: string; from: string } {
  if (value.key === null) return { title: "A value that the step cannot read", from: "" };
  if (!view || view.problem) return { title: `The field "${value.key}"`, from: "From the record that starts the workflow" };
  const field = view.fields.find((f) => f.key === value.key);
  const label = field?.label ?? `The field "${value.key}"`;
  const same = field && fits(field.spec, to, rules) ? sameWords(field.spec, rules) : null;
  return { title: same ? `${label} (${same})` : label, from: `From the ${view.listing} in ${view.app} that starts the workflow` };
}

/** The line under a value whose empty record value stops the run (`EMPTY_REQUIRED`), or null. */
export function emptyNote(to: FieldSpec, value: TakenValue, view: SourceView | undefined): string | null {
  const from = view?.fields.find((f) => f.key === value.key);
  return to.required && from?.spec && !from.spec.required
    ? `${labelOf(to)} is required. So a record with no value here stops the run.` : null;
}

// -- the words of the form -------------------------------------------------------------

/** Point 5: the record of a change is always fixed. */
export const FIXED_RECORD_NOTE = "A step always changes one fixed record. The record cannot come from the trigger, so pick it here.";

export const sourceName = (view: SourceView): string => `${view.listing} in ${view.app}`;

/** The line above the values, when the owner can pick a field. */
export const pickNote = (view: SourceView): string =>
  `Type a fixed value, or take it from the ${sourceName(view)} that starts the workflow. The list beside a value holds only the fields that can give it.`;

/** BRAIN-5g-2. The link leaves the app, and the name of the record does not. */
export const LINK_READERS = "The name of a linked record shows only to a person who may open it in the CRM.";

/** BRAIN-5d-2 point 4. What the owner must know before the values leave the app. */
export const whoReads = (target: string, from = "the app that they come from"): string =>
  `This step copies values from the record. People who can read ${target || "the app that gets them"} can then read these values, also when they cannot open ${from}.`;

/** The starts that cannot give the values of a step, or null. The run then stops. */
export function otherStarts(t: ValueTriggers, active: ValueSource | null): string | null {
  const others = [
    t.schedules ? "a schedule" : "",
    t.deletes ? "a deleted record" : "",
    t.wide.length > 0 || t.sources.some((s) => !sameSource(s, active)) ? "another kind of record" : "",
  ].filter(Boolean);
  if (others.length === 0) return null;
  const list = others.length === 1 ? others[0] : `${others.slice(0, -1).join(", ")} or ${others[others.length - 1]}`;
  return `A run that ${list} starts stops at this step, because it does not have these values.`;
}

// -- the save ----------------------------------------------------------------------------

type Edit =
  | { ok: true; patch: { data: Record<string, unknown>; record_id?: undefined } }
  | { ok: false; errors: Record<string, string>; message?: string | null };

export const NOT_READ = "The form has not read the app that the values come from. Wait a moment, then try again.";

/**
 * One submit with taken values. *edit* checks the fixed values (`dataEdit`,
 * `updateEdit`) and never sees a taken one. A refused value saves nothing, and
 * the form shows *problems* at each draw, so `errors` holds the fixed values only. The patch names the source while a value uses it, and drops it after the last one.
 */
export function withTaken<E extends Edit>(
  edit: E, taken: Taken, problems: Record<string, string>, source: ValueSource | null, read: boolean,
): Edit {
  if (!edit.ok) {
    const errors = Object.fromEntries(Object.entries(edit.errors).map(([k, t]) => [k, t === LITERAL_ONLY_MESSAGE ? BAD_FORM : t]));
    return { ok: false, errors, message: edit.message };
  }
  if (Object.keys(problems).length > 0) return { ok: false, errors: {}, message: null };
  const keys = Object.entries(taken);
  if (keys.length > 0 && !read) return { ok: false, errors: {}, message: NOT_READ };
  const patch = {
    ...edit.patch,
    data: { ...edit.patch.data, ...Object.fromEntries(keys.map(([to, v]) => [to, recordReference(v.key ?? "")])) },
    [SOURCE_KEY]: keys.length > 0 && source ? { ...source } : undefined,
  };
  return { ok: true, patch };
}
