/**
 * The condition of a record trigger: "Only when Status becomes Approved"
 * (WS-STU BRAIN-5f-2, `ai_studio_rows/BRAIN-5.md`).
 *
 * The filter of the trigger holds `when: {field, value}`. The gateway decides
 * (`record_condition.py`), and this file says before the save what the gateway
 * refuses. The types and the events come from the catalog
 * (`record_write.condition`). The closed fields are those of the value picker
 * (`recordValues.sourceView`), so the editor holds no second list of rules.
 *
 * ⚠️ A condition never leaves in silence. A trigger that lost its condition
 * starts at EACH change, so a pick of another app, list or event keeps `when`
 * and shows why it does not fit. A field with no value yet is stored with an
 * empty value, and the gateway refuses that save.
 *
 * Every rule here is a pure function. Fences: `recordCondition.test.ts`, and
 * `recordCondition.json`, which `test_workflows_node_offer.py` reads too.
 */

import { displayValue } from "@/lib/studio/blocks";
import { checkValue, isBlank, type FieldSpec } from "@/lib/studio/fieldCheck";

import { filterOf, isStudio, patchAt } from "./eventTriggers";
import { OP_OF, type ClosedCause, type SourceField, type SourceView } from "./recordValues";
import type { RecordConditionRules, TriggerSpec } from "./types";

/** The key inside the filter: `record_condition.WHEN`. */
export const WHEN = "when";

export interface Condition {
  field: string;
  value: unknown;
}

const isRecord = (v: unknown): v is Record<string, unknown> => !!v && typeof v === "object" && !Array.isArray(v);
const rawFilter = (t: TriggerSpec): Record<string, unknown> => (isRecord(t.config.filter) ? t.config.filter : {});

/** True when the filter holds the key, also with a value that nobody can read: `record_condition.has`. */
export const hasCondition = (t: TriggerSpec): boolean => Object.hasOwn(rawFilter(t), WHEN);

/** The condition of the trigger, or null for none and for one in another shape. */
export function conditionOf(t: TriggerSpec): Condition | null {
  const when = rawFilter(t)[WHEN];
  if (!isRecord(when) || Object.keys(when).length !== 2 || typeof when.field !== "string" || !Object.hasOwn(when, "value")) return null;
  return { field: when.field, value: when.value };
}

/** Set the condition of one trigger, or take it out with null. Every other key stays as it was. */
export function setCondition(triggers: TriggerSpec[], index: number, when: Condition | null): TriggerSpec[] {
  const t = triggers[index];
  if (!t) return triggers;
  const filter = Object.fromEntries(Object.entries(rawFilter(t)).filter(([k]) => k !== WHEN));
  if (when) filter[WHEN] = { field: when.field, value: when.value };
  const config = { ...t.config };
  if (Object.keys(filter).length === 0) delete config.filter;
  else config.filter = filter;
  return patchAt(triggers, index, { config });
}

// -- which trigger takes a condition ------------------------------------------------

export const CREATED = "studio.record.created";

/** The event of the trigger, when a condition can stand on it: the event check of `record_condition.problem`. */
function takesEvent(t: TriggerSpec, rules: RecordConditionRules): boolean {
  const type = String(t.config.event_type ?? "").trim();
  const { op } = filterOf(t);
  return isStudio(t) && rules.events.includes(type) && (op === "" || op === OP_OF[type]) && !Object.hasOwn(rawFilter(t), "timer");
}

export const NEEDS_LIST = "A condition needs one app and one kind of record. Pick both above, or remove the condition.";
export const NEEDS_EVENT = "Only a created or an updated record can meet a condition. Pick one of these two events above, or remove the condition.";
/** What each member reads, and what the owner can do about it. */
export const NO_READ = "The condition is in a form that the workflow cannot read, so this event starts nothing.";
export const NO_READ_FORM = `${NO_READ} Remove it, then set it again.`;
/** The hint for an owner with one app and one kind of record, and an event that takes no condition. */
export const EVENT_HINT = "To start only when a field gets one value, pick “Record updated” or “Record created” above.";

/** Why the trigger takes no condition at all, or null: `record_condition.problem`, with no look at the fields. */
export function shapeProblem(t: TriggerSpec, rules: RecordConditionRules): string | null {
  const { package_id, object } = filterOf(t);
  if (!package_id.trim() || !object.trim()) return NEEDS_LIST;
  return takesEvent(t, rules) ? null : NEEDS_EVENT;
}

// -- the fields -------------------------------------------------------------------------

/** `record_condition._unfit`: one value of a type that a condition takes. */
const testable = (spec: FieldSpec | null, rules: RecordConditionRules): spec is FieldSpec =>
  !!spec && !spec.many && rules.types.includes(spec.type);

/** The fields that the owner can pick. */
export const conditionFields = (view: SourceView, rules: RecordConditionRules): SourceField[] =>
  view.problem ? [] : view.fields.filter((f) => f.cause === null && testable(f.spec, rules));

const CLOSED: Record<ClosedCause, (label: string) => string> = {
  computed: (label) => `The app computes ${label}, and a condition cannot test a computed field.`,
  sensitive: (label) => `${label} is a sensitive field, and a condition cannot test it.`,
  secret: (label) => `The name of ${label} says that it holds a secret, so a condition cannot test it.`,
  unread: (label) => `You may not read ${label} in the app, and the condition reads the record as you.`,
};
export const LIST_CLOSED = "You cannot read this kind of record in the app now, so this event starts nothing. Pick another one above, or remove the condition.";
const PICK_FIELD = "So this event starts nothing. Pick another field, or remove the condition.";
const PICK_VALUE = "So this event starts nothing. Pick another value, or remove the condition.";

/** A stored condition that the gateway refuses. `value` is true when the field is good and only its value is not. */
export interface Misfit {
  text: string;
  value: boolean;
}

/**
 * Why the condition of the trigger cannot start the workflow, or null. *view* is
 * undefined while the app is not read. A condition with no value yet is no
 * misfit: the form asks for the value.
 */
export function conditionProblem(t: TriggerSpec, view: SourceView | undefined, rules: RecordConditionRules): Misfit | null {
  if (!hasCondition(t)) return null;
  const when = conditionOf(t);
  if (!when) return { text: NO_READ_FORM, value: false };
  const shape = shapeProblem(t, rules);
  if (shape) return { text: shape, value: false };
  if (!view) return null;
  if (view.problem) return { text: LIST_CLOSED, value: false };
  const field = view.fields.find((f) => f.key === when.field);
  if (!field) return { text: `The ${view.listing} has no field “${when.field}” now. ${PICK_FIELD}`, value: false };
  if (field.cause) return { text: `${CLOSED[field.cause](field.label)} ${PICK_FIELD}`, value: false };
  if (!testable(field.spec, rules)) {
    return { text: `A condition cannot test ${field.label}, because of the kind of value that it holds. ${PICK_FIELD}`, value: false };
  }
  if (isBlank(when.value) || fitsField(field.spec, when.value)) return null;
  return { text: `“${plainValue(when.value)}” is not a value of ${field.label} now. ${PICK_VALUE}`, value: true };
}

/** `studio_rules._fit_atom`: the value is one that the store keeps, letter for letter. */
export function fitsField(spec: FieldSpec, value: unknown): boolean {
  const checked = checkValue(spec, value);
  return checked.ok && checked.value === value;
}

// -- the words ----------------------------------------------------------------------------

/** A value with no field at hand, such as for a member who reads no app. */
export const plainValue = (value: unknown): string =>
  typeof value === "boolean" ? (value ? "Yes" : "No")
    : typeof value === "string" || typeof value === "number" ? String(value) : "a value that nobody can read";

/** "becomes" for a change. A new record has no value before, so it "is" the value. */
export const verbOf = (t: TriggerSpec): string => (String(t.config.event_type ?? "").trim() === CREATED ? "is" : "becomes");

/** The condition as one sentence. With no *field* it names the key of the field, and it starts no read. */
export function conditionText(t: TriggerSpec, field?: SourceField): string {
  const when = conditionOf(t);
  if (!when) return NO_READ;
  const said = field?.spec ? displayValue(field.spec, when.value) || plainValue(when.value) : plainValue(when.value);
  return `Only when ${field ? field.label : `the field “${when.field}”`} ${verbOf(t)} “${said}”.`;
}

/** What the server does with the value, in one line. The words are those of `record_condition._became`. */
export const meaningNote = (t: TriggerSpec): string =>
  verbOf(t) === "is"
    ? "A new record starts the workflow only when it is saved with this value. This event does not hear a later change."
    : "The change itself must give the field this value. A record that already has it starts nothing.";

/** Point 7. `record_condition.refusal_at_write` asks the enabled triggers as they are at the write. */
export const WAITING_NOTE =
  "If you add or change this condition, an approval card of this event that already waits writes nothing after your yes, unless its change meets a condition of this workflow.";

/**
 * True when `WAITING_NOTE` is true for the trigger at *index*. An event that is off
 * asks nothing at the write. Another event that is on, hears the same change and has
 * no condition lets each card write (`event_trigger_matches`), so the note does not show.
 */
export function endsWaitingCards(triggers: TriggerSpec[], index: number): boolean {
  const own = triggers[index];
  if (!own?.enabled) return false;
  const type = String(own.config.event_type ?? "").trim();
  const at = filterOf(own);
  const same = (theirs: string, ours: string | undefined) => theirs === "" || theirs === ours;
  return !triggers.some((t, i) => {
    if (i === index || t.kind !== "event" || !t.enabled || !isStudio(t) || hasCondition(t) || Object.hasOwn(rawFilter(t), "timer")) return false;
    const f = filterOf(t);
    return same(String(t.config.event_type ?? "").trim(), type) && same(f.package_id, at.package_id)
      && same(f.object, at.object) && same(f.op, OP_OF[type]);
  });
}

/** The first row of the field list: the trigger with no condition. */
export const noConditionLabel = (t: TriggerSpec): string => (verbOf(t) === "is" ? "Each new record" : "Each change");
