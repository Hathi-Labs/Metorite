import type { FormTab } from "../urlState";
import { cleanDesign, colorIssue } from "./design";
import { hasChoices, isKit, KIT_TYPES, ruleProblem } from "./kit";
import { landingProblems } from "./landing";
import { mailIssues, tidy as tidyMail } from "./mailModel";
import { normaliseOrigin } from "./origins";
import type {
  FieldMapping,
  Form,
  FormField,
  FormFieldType,
  FormIn,
  FormsLists,
  OwnerRule,
  TargetField,
  ThankYou,
} from "./types";

/** What the editor holds: the keys of `FormIn`. The cap is null while the input is empty. */
export type FormModel = Omit<FormIn, "daily_cap"> & { daily_cap: number | null };

export const NAME_MAX = 80;
export const LABEL_MAX = 80;
export const MESSAGE_MAX = 300;
export const URL_MAX = 500;
export const CAP_MIN = 1;
export const CAP_MAX = 10000;
export const CAP_DEFAULT = 500;
export const DEFAULT_THANKS = "Thank you. We will be in touch.";
/** A source tag, as the server's `TAG_RE`: lower-case, and it starts with a letter or a digit. */
export const SOURCE_TAG_PATTERN = /^[a-z0-9][a-z0-9_-]{0,39}$/;
export const SOURCE_RULE = "Use small letters, digits, - and _, up to 40 characters. Start with a letter or a digit.";

export const TYPE_LABELS: Record<FormFieldType, string> = {
  text: "Short text",
  email: "Email",
  phone: "Phone",
  textarea: "Long text",
  select: "Dropdown list",
  checkbox: "Tick box",
  number: "Number",
  date: "Date",
  multiselect: "Choose many",
  rating: "Rating (1 to 5)",
};

export const TYPES = Object.keys(TYPE_LABELS) as FormFieldType[];

/** The types that the editor offers for a question. One that it has now is always there (WF-3d). */
export const typesFor = (kit: boolean, now: FormFieldType): FormFieldType[] => TYPES.filter((t) => kit || t === now || !KIT_TYPES.includes(t));

/** A question of these types shows no example text. */
export const takesExample = (type: FormFieldType): boolean => type !== "checkbox" && !isKit(type);

// A deal target names the record first: `contact.email`, `company.name`, `deal.amount`.
const GROUPS: Record<string, string> = { contact: "Contact", company: "Company", deal: "Deal", lead: "Lead" };

/** A module that the company made (WF-2c). Its target id starts with `m_`. */
export const isModuleTarget = (targetId: string): boolean => targetId.startsWith("m_");
/** The name of a module that this form still names, and that is not there any more. */
export const GONE_PLACE = "A module that is gone";

/** The record that a CRM field belongs to: "Lead", "Contact", "Company", "Deal" or the name of a module. */
export function groupOf(targetId: string, fieldKey: string, label = ""): string {
  const module = isModuleTarget(targetId);
  const head = targetId === "deal" || module ? fieldKey.split(".")[0] : targetId;
  return GROUPS[head] ?? (module ? label || GONE_PLACE : targetId);
}

export const sameMapping = (a: FieldMapping | null, b: FieldMapping | null): boolean =>
  !!a && !!b && a.target_id === b.target_id && a.field_key === b.field_key;

/** Each field that an answer fills: its own, and the one of the person beside it (WF-2d). */
export const placesOf = (m: FieldMapping | null): string[] => (m ? [m.field_key, ...(m.also ? [m.also] : [])] : []);

const targetOf = (lists: Pick<FormsLists, "targets">, id: string) => lists.targets.find((t) => t.target_id === id);

export function findMappable(lists: Pick<FormsLists, "targets">, mapping: FieldMapping | null): TargetField | undefined {
  return mapping ? targetOf(lists, mapping.target_id)?.fields.find((f) => f.field_key === mapping.field_key) : undefined;
}

/** True when the pick of a CRM field is the one that the field has now. Then nothing changes, and the second place (`also`) stays. */
export function isSamePick(current: FieldMapping | null, picked: string): boolean {
  return picked === (current?.field_key ?? "");
}

/** The CRM fields a form field of this type may map to, for this target. */
export function mappableFor(lists: Pick<FormsLists, "targets">, type: FormFieldType, target: string): TargetField[] {
  return targetOf(lists, target)?.fields.filter((f) => f.types.includes(type)) ?? [];
}

/** The same list, grouped by record, in the order the server gives. */
export function groupedMappable(
  lists: Pick<FormsLists, "targets">,
  type: FormFieldType,
  target: string,
): { label: string; fields: TargetField[] }[] {
  const groups: { label: string; fields: TargetField[] }[] = [];
  for (const f of mappableFor(lists, type, target)) {
    const label = groupOf(target, f.field_key, targetOf(lists, target)?.label);
    const hit = groups.find((g) => g.label === label);
    if (hit) hit.fields.push(f);
    else groups.push({ label, fields: [f] });
  }
  return groups;
}

// ── Building ───────────────────────────────────────────────────────────────

export function nextFieldKey(fields: readonly FormField[]): string {
  const top = fields.reduce((n, f) => {
    const m = /^f(\d+)$/.exec(f.key);
    return m ? Math.max(n, Number(m[1])) : n;
  }, 0);
  return `f${top + 1}`;
}

export type CommonField = "name" | "email" | "phone" | "company" | "message";
export const COMMON_FIELDS: { id: CommonField; label: string }[] = [
  { id: "name", label: "Name" },
  { id: "email", label: "Email" },
  { id: "phone", label: "Phone" },
  { id: "company", label: "Company" },
  { id: "message", label: "Message" },
];

/** A ready field for a common need, mapped for the target of the form. */
export function commonField(which: CommonField, target: string, fields: readonly FormField[]): FormField {
  const lead = target === "lead";
  const key = nextFieldKey(fields);
  const to = (field_key: string): FieldMapping => ({ target_id: target, field_key });
  const person = (column: string) => to(lead ? column : `contact.${column}`);
  switch (which) {
    case "name":
      return { key, label: "Name", type: "text", required: true, maps_to: person("last_name") };
    case "email":
      return { key, label: "Email", type: "email", required: true, maps_to: person("email") };
    case "phone":
      return { key, label: "Phone", type: "phone", required: false, maps_to: person("phone") };
    case "company":
      return { key, label: "Company", type: "text", required: false, maps_to: isModuleTarget(target) ? null : to(lead ? "organization_name" : "company.name") };
    case "message":
      return { key, label: "Message", type: "textarea", required: false, maps_to: lead ? to("description") : null };
  }
}

export function newField(fields: readonly FormField[]): FormField {
  return { key: nextFieldKey(fields), label: "", type: "text", required: false, maps_to: null };
}

/** A new form: a Lead, Name and Email, and the first owner. */
export function blankModel(lists: Pick<FormsLists, "owners">): FormModel {
  const first = commonField("name", "lead", []);
  const second = commonField("email", "lead", [first]);
  return {
    name: "",
    target: "lead",
    lead_pipeline_id: null,
    deal_pipeline_id: null,
    deal_stage_id: null,
    fields: [first, second],
    owner_rule: { kind: "member", email: lists.owners[0]?.email ?? "" },
    allowed_origins: [],
    thank_you: { kind: "message", text: DEFAULT_THANKS },
    show_marketing_box: true,
    source_tags: [],
    daily_cap: CAP_DEFAULT,
    privacy_contact: null,
    campaign_id: null,
    closes_at: null,
    design: {},
    landing: null,
    routing: null,
    confirmation_mail: null,
  };
}

/** The editable part of a form from the server. */
export function modelOf(form: Form | FormModel): FormModel {
  const model: FormModel = {
    name: form.name,
    target: form.target,
    lead_pipeline_id: form.lead_pipeline_id ?? null,
    deal_pipeline_id: form.deal_pipeline_id ?? null,
    deal_stage_id: form.deal_stage_id ?? null,
    fields: form.fields,
    owner_rule: form.owner_rule,
    allowed_origins: form.allowed_origins ?? [],
    thank_you: form.thank_you,
    show_marketing_box: form.show_marketing_box,
    source_tags: form.source_tags ?? [],
    daily_cap: form.daily_cap,
    privacy_contact: form.privacy_contact ?? null,
    campaign_id: form.campaign_id ?? null,
    closes_at: form.closes_at ?? null,
    design: form.design ?? {},
    // No key while landing pages are off: then a save sends none, and the server keeps its page.
    landing: form.landing,
    routing: form.routing ?? null,
    confirmation_mail: form.confirmation_mail ?? null,
  };
  return JSON.parse(JSON.stringify(model)) as FormModel;
}

// ── Editing ────────────────────────────────────────────────────────────────

export const patchModel = (m: FormModel, patch: Partial<FormModel>): FormModel => ({ ...m, ...patch });

export function addField(m: FormModel, field: FormField): FormModel {
  return { ...m, fields: [...m.fields, field] };
}

export function removeField(m: FormModel, key: string): FormModel {
  return { ...m, fields: m.fields.filter((f) => f.key !== key) };
}

export function patchField(m: FormModel, key: string, patch: Partial<FormField>): FormModel {
  return { ...m, fields: m.fields.map((f) => (f.key === key ? { ...f, ...patch } : f)) };
}

/** Move a field by one place. At an edge it returns the same model. */
export function moveField(m: FormModel, key: string, dir: -1 | 1): FormModel {
  const at = m.fields.findIndex((f) => f.key === key);
  const to = at + dir;
  if (at < 0 || to < 0 || to >= m.fields.length) return m;
  const fields = [...m.fields];
  [fields[at], fields[to]] = [fields[to], fields[at]];
  return { ...m, fields };
}

/**
 * A new type. A mapping that does not fit the new type is cleared, and a
 * dropdown list gets a first option so it is never empty by accident.
 */
export function setType(m: FormModel, key: string, type: FormFieldType, lists: Pick<FormsLists, "targets">): FormModel {
  return {
    ...m,
    fields: m.fields.map((f) => {
      if (f.key !== key) return f;
      const fit = findMappable(lists, f.maps_to)?.types.includes(type) ?? false;
      const next: FormField = { ...f, type, maps_to: fit ? f.maps_to : null };
      if (hasChoices(type)) next.options = f.options?.length ? f.options : ["Option 1"];
      else delete next.options;
      if (!takesExample(type)) delete next.placeholder;
      return next;
    }),
  };
}

/** Map a field. A second field on the same CRM field is a validation message, not a silent swap. */
export function setMapping(m: FormModel, key: string, maps_to: FieldMapping | null): FormModel {
  return patchField(m, key, { maps_to });
}

type DealPipelines = FormsLists["pipelines"];

/**
 * The stages that a Deal form may start a deal in, by position. A won or a
 * lost stage is not one: publish refuses it with `stage_closed` (CRM-FORMS
 * S7, B2), so the picker never offers it.
 */
export function openStages(pipeline: DealPipelines[number] | undefined): DealPipelines[number]["stages"] {
  return [...(pipeline?.stages ?? [])]
    .filter((s) => s.type !== "won" && s.type !== "lost")
    .sort((a, b) => a.position - b.position);
}

/** The pipeline and its first open stage for a Deal form. */
export function dealPlace(
  lists: Pick<FormsLists, "pipelines">,
  pipelineId?: string | null,
): { deal_pipeline_id: string | null; deal_stage_id: string | null } {
  const sorted = [...lists.pipelines].sort((a, b) => a.position - b.position);
  const pipeline = sorted.find((p) => p.id === pipelineId) ?? sorted.find((p) => p.is_default) ?? sorted[0];
  const stage = openStages(pipeline)[0];
  return { deal_pipeline_id: pipeline?.id ?? null, deal_stage_id: stage?.id ?? null };
}

/**
 * Each question of a form, mapped to a module (WF-2c). The first email, phone and name question find the person.
 * Any other question goes to the field of the module with its own words. One with no such field stays in "Answers".
 */
function moduleFields(fields: readonly FormField[], target: string, lists: Partial<Pick<FormsLists, "targets">>): FormField[] {
  const open = [...(targetOf({ targets: lists.targets ?? [] }, target)?.fields ?? [])];
  const take = (fits: (t: TargetField) => boolean): TargetField | undefined => {
    const at = open.findIndex(fits);
    return at < 0 ? undefined : open.splice(at, 1)[0];
  };
  return fields.map((f) => {
    const was = (f.maps_to?.field_key ?? "").split(".").pop() ?? "";
    const words = f.label.trim().toLowerCase();
    const person = f.type === "email" ? "email" : f.type === "phone" ? "phone" : /^(first|last)_name$/.test(was) ? was : "";
    const hit =
      (person ? take((t) => t.field_key === `contact.${person}` && t.types.includes(f.type)) : undefined) ??
      (words ? take((t) => !t.field_key.startsWith("contact.") && t.label.trim().toLowerCase() === words && t.types.includes(f.type)) : undefined);
    return { ...f, maps_to: hit ? { target_id: target, field_key: hit.field_key } : null };
  });
}

/** Switch the place of the answers. A mapping of the old place is cleared, and a module maps each question that it can. */
export function setTarget(m: FormModel, target: string, lists: Pick<FormsLists, "pipelines"> & Partial<Pick<FormsLists, "targets">>): FormModel {
  if (target === m.target) return m;
  if (isModuleTarget(target)) {
    // A module has no pipeline and no rules.
    return { ...m, target, lead_pipeline_id: null, deal_pipeline_id: null, deal_stage_id: null, routing: null, fields: moduleFields(m.fields, target, lists) };
  }
  const place = target === "deal" ? dealPlace(lists) : { deal_pipeline_id: null, deal_stage_id: null };
  return {
    ...m,
    ...place,
    target,
    lead_pipeline_id: null,
    fields: m.fields.map((f) => (f.maps_to && f.maps_to.target_id !== target ? { ...f, maps_to: null } : f)),
  };
}

/** One option for each line, trimmed, with no blank line. */
export function optionsOfText(text: string): string[] {
  return text.split(/\r?\n/).map((s) => s.trim()).filter(Boolean);
}

/** What the API takes: trimmed, with no empty placeholder and options only on a dropdown list. */
export function toInput(m: FormModel): FormIn {
  const { confirmation_mail: mail, ...rest } = m;
  return {
    ...rest,
    // A null would clear the stored mail. Leave the key out when there is no block (S13d).
    ...(mail ? { confirmation_mail: tidyMail(mail) } : {}),
    name: m.name.trim(),
    owner_rule:
      m.owner_rule.kind === "member"
        ? { kind: "member", email: m.owner_rule.email }
        : { kind: "round_robin", emails: [...m.owner_rule.emails] },
    allowed_origins: [...m.allowed_origins],
    source_tags: [...m.source_tags],
    thank_you:
      m.thank_you.kind === "message"
        ? { kind: "message", text: m.thank_you.text.trim() }
        : { kind: "redirect", url: m.thank_you.url.trim() },
    fields: m.fields.map((f) => {
      const out: FormField = { key: f.key, label: f.label.trim(), type: f.type, required: f.required, maps_to: f.maps_to };
      const ph = f.placeholder?.trim();
      if (ph && takesExample(f.type)) out.placeholder = ph;
      if (f.show_if) out.show_if = { key: f.show_if.key, is: f.show_if.is };
      if (hasChoices(f.type)) out.options = (f.options ?? []).map((o) => o.trim()).filter(Boolean);
      return out;
    }),
    daily_cap: m.daily_cap ?? CAP_DEFAULT,
    privacy_contact: m.privacy_contact?.trim() || null,
    design: cleanDesign(m.design),
    routing: m.routing ? { ...m.routing, rules: m.routing.rules.map((r) => ({ ...r, choice: r.choice.trim() })) } : null,
  };
}

/** Has the member changed anything since the baseline? */
export function isDirty(model: FormModel, baseline: FormModel): boolean {
  return JSON.stringify(toInput(model)) !== JSON.stringify(toInput(baseline));
}

// ── Validation ─────────────────────────────────────────────────────────────

export type IssueSection = "look" | "landing" | "name" | "target" | "routing" | "fields" | "owner" | "origins" | "thanks" | "consent" | "tags" | "mail" | "closes";
export type Issue = { section: IssueSection; message: string; fieldKey?: string };

// ── The four steps (WF-3a, task 6089) ──────────────────────────────────────

/** The step of the editor that holds the part of the form of each section. Design is `edit`, and Publish is `embed`. */
export const STEP_OF: Record<IssueSection, Exclude<FormTab, "results">> = {
  look: "edit",
  landing: "edit",
  name: "edit",
  fields: "edit",
  target: "answers",
  routing: "answers",
  owner: "answers",
  thanks: "answers",
  mail: "answers",
  consent: "answers",
  origins: "embed",
  tags: "embed",
  closes: "embed",
};

/** The step of the privacy contact: its field is under the limits. */
export const PRIVACY_STEP: FormTab = STEP_OF.consent;

/**
 * The step to open after a refused save: the one on screen when it holds a problem, else the step of the
 * first problem. With no problem it is the step on screen.
 */
export function stepToShow(issues: readonly Issue[], current: FormTab): FormTab {
  if (issues.length === 0 || issues.some((i) => STEP_OF[i.section] === current)) return current;
  return STEP_OF[issues[0].section];
}

/**
 * A last day that the member picked and that is already past. The form would go live and shut at once.
 * Only a day that differs from the saved one counts, so an old closed form still saves.
 */
export function pastCloseIssue(m: Pick<FormModel, "closes_at">, baseline: Pick<FormModel, "closes_at">, now: Date = new Date()): Issue | null {
  const day = closesDay(m.closes_at);
  if (!day || m.closes_at === baseline.closes_at) return null;
  return day < now.toISOString().slice(0, 10) ? { section: "closes", message: "This day is past. The form would close at once. Pick a day that has not come." } : null;
}

/**
 * Each CRM field of the target that the CRM needs: a form that publishes must have a required question that saves to it.
 * A publish without it gets 422 `required_unmapped`, so the editor says it first.
 */
export function requiredIssues(m: Pick<FormModel, "target" | "fields">, lists: Pick<FormsLists, "targets">): Issue[] {
  return missingFields(m, lists).map((crm) => ({ section: "fields", message: `The CRM needs ${crm}. Add a required question that saves to it, then publish.` }));
}

/** The names of those CRM fields, such as "the Lead's phone". */
export function missingFields(m: Pick<FormModel, "target" | "fields">, lists: Pick<FormsLists, "targets">): string[] {
  const target = targetOf(lists, m.target);
  if (!target) return [];
  return target.fields
    .filter((need) => need.required && !m.fields.some((f) => f.required && !f.show_if && f.maps_to && placesOf(f.maps_to).includes(need.field_key)))
    .map((need) => `${groupOf(m.target, need.field_key, target.label)} ${need.label.toLowerCase()}`);
}

/** The date of a `closes_at` for an input of type date. */
export const closesDay = (closes: string | null): string => (closes && /^\d{4}-\d{2}-\d{2}/.test(closes) ? closes.slice(0, 10) : "");

/** The `closes_at` of a day that the member picked: the end of that day, in UTC. An empty day clears it. */
export const closesAtOf = (day: string): string | null => (/^\d{4}-\d{2}-\d{2}$/.test(day) ? `${day}T23:59:00Z` : null);

const LEAD_IDENTITY = new Set(["first_name", "last_name", "email", "phone"]);
const DEAL_IDENTITY = new Set(["contact.first_name", "contact.last_name", "contact.email"]);

export const isHttpsUrl = (value: string): boolean => {
  if (!value || value.length > URL_MAX || /\s/.test(value)) return false;
  try {
    const u = new URL(value);
    return u.protocol === "https:" && u.hostname.length > 0;
  } catch {
    return false;
  }
};

export function validate(m: FormModel, lists: FormsLists): Issue[] {
  const out: Issue[] = [];
  const color = colorIssue(m.design);
  if (color) out.push({ section: "look", message: color });
  for (const message of landingProblems(m.landing)) out.push({ section: "landing", message });
  const name = m.name.trim();
  if (!name) out.push({ section: "name", message: "Give the form a name." });
  else if (name.length > NAME_MAX) out.push({ section: "name", message: `The name has ${NAME_MAX} letters at most.` });

  // Where it goes.
  if (!targetOf(lists, m.target)) {
    out.push({
      section: "target",
      message: isModuleTarget(m.target)
        ? "The module that this form sends answers to is gone. Pick another place."
        : "This kind of record is not available for forms. Pick another one.",
    });
  } else if (m.target === "deal") {
    const pipeline = lists.pipelines.find((p) => p.id === m.deal_pipeline_id);
    if (!pipeline) out.push({ section: "target", message: "Pick the pipeline for the new deals." });
    else if (!pipeline.stages.some((s) => s.id === m.deal_stage_id)) {
      out.push({ section: "target", message: "Pick the stage where new deals start." });
    }
  }

  // Fields.
  if (m.fields.length === 0) out.push({ section: "fields", message: "Add at least one field." });
  const seen: FormField[] = [];
  for (const [at, f] of m.fields.entries()) {
    const label = f.label.trim();
    const bad = (message: string) => out.push({ section: "fields", fieldKey: f.key, message });
    if (!label) bad("Every field needs a label.");
    else if (label.length > LABEL_MAX) bad(`The label "${label.slice(0, 20)}…" is too long. Use ${LABEL_MAX} letters at most.`);
    const rule = ruleProblem(m, at);
    if (rule) bad(rule);
    if (hasChoices(f.type) && optionsCount(f) === 0) bad(`"${label || TYPE_LABELS[f.type]}" needs at least one option.`);
    if (!f.maps_to) continue;
    const hit = findMappable(lists, f.maps_to);
    if (!hit || f.maps_to.target_id !== m.target) {
      bad(`"${label || "A field"}" saves to a CRM field that this form cannot fill.`);
      continue;
    }
    const crm = `${groupOf(m.target, hit.field_key, targetOf(lists, m.target)?.label)} ${hit.label.toLowerCase()}`;
    if (!hit.types.includes(f.type)) {
      bad(`"${label || "A field"}" is a ${TYPE_LABELS[f.type].toLowerCase()} field. It cannot fill ${crm}.`);
    }
    if (f.maps_to.also) {
      // The second place, a column of the person: it takes the type of the field too.
      const person = findMappable(lists, { ...f.maps_to, field_key: f.maps_to.also });
      if (!person || !person.types.includes(f.type)) {
        bad(`"${label || "A field"}" is a ${TYPE_LABELS[f.type].toLowerCase()} field. It cannot also fill ${person ? `the person's ${person.label.toLowerCase()}` : "a field of the person"}.`);
      }
    }
    const places = placesOf(f.maps_to);
    const first = seen.find((o) => placesOf(o.maps_to).some((p) => places.includes(p)));
    if (first) {
      bad(`"${first.label.trim() || "A field"}" and "${label || "another field"}" fill the same CRM field (${crm}). Each CRM field takes one answer.`);
    } else seen.push(f);
    if (hit.required && f.required && f.show_if) bad(`The CRM needs ${crm}, so "${label || "this field"}" must always show.`);
    if (hit.required && !f.required) bad(`The CRM needs ${crm}. Make "${label || "this field"}" required.`);
  }
  const identity = (set: Set<string>) => m.fields.some((f) => f.maps_to?.target_id === m.target && set.has(f.maps_to.field_key));
  if (m.target === "lead" && !identity(LEAD_IDENTITY)) {
    out.push({ section: "fields", message: "A Lead needs a name, an email or a phone. Map one field to the Lead's name, email or phone." });
  } else if (m.target === "deal" && !identity(DEAL_IDENTITY)) {
    out.push({ section: "fields", message: "A Deal needs the contact's name or email. Map one field to the Contact's name or email." });
  }

  // Owner.
  if (m.owner_rule.kind === "member") {
    if (!m.owner_rule.email) out.push({ section: "owner", message: "Pick the member who owns new submissions." });
  } else if (m.owner_rule.emails.length < 2) {
    out.push({ section: "owner", message: "Taking turns needs at least two members. Pick two or more." });
  }

  // Websites.
  for (const o of m.allowed_origins) {
    if (normaliseOrigin(o) !== o) out.push({ section: "origins", message: `"${o}" is not an https website address.` });
  }

  // The day that it stops.
  if (m.closes_at && !closesDay(m.closes_at)) out.push({ section: "closes", message: "Pick a day for the form to close, or clear it." });

  // Source tags.
  for (const t of m.source_tags) {
    if (!SOURCE_TAG_PATTERN.test(t)) out.push({ section: "tags", message: `"${t}" is not a tag. ${SOURCE_RULE}` });
  }

  // After the visitor sends it.
  if (m.thank_you.kind === "message") {
    const t = m.thank_you.text.trim();
    if (!t) out.push({ section: "thanks", message: "Write the message that the visitor sees." });
    else if (t.length > MESSAGE_MAX) out.push({ section: "thanks", message: `The message has ${MESSAGE_MAX} letters at most.` });
  } else if (!isHttpsUrl(m.thank_you.url.trim())) {
    out.push({ section: "thanks", message: "The web page must start with https:// and have no spaces. Use 500 letters at most." });
  }

  // Limits and the privacy contact.
  const cap = m.daily_cap;
  if (cap !== null && (!Number.isInteger(cap) || cap < CAP_MIN || cap > CAP_MAX)) {
    out.push({ section: "consent", message: `The daily cap is a whole number from ${CAP_MIN} to ${CAP_MAX}. Leave it empty for ${CAP_DEFAULT}.` });
  }
  const contact = m.privacy_contact?.trim();
  if (contact && !/^[^\s@]+@[^\s@]+\.[^\s@]+$/.test(contact)) {
    out.push({ section: "consent", message: "The privacy contact is an email address." });
  }
  for (const i of mailIssues(m.confirmation_mail)) out.push({ section: "mail", message: i.message });
  return out;
}

const optionsCount = (f: FormField) => (f.options ?? []).map((o) => o.trim()).filter(Boolean).length;

/** The words under "Where do submissions go?" */
export function targetSentence(
  m: Pick<FormModel, "target" | "deal_pipeline_id" | "deal_stage_id"> & Partial<Pick<FormModel, "fields">>,
  lists: Pick<FormsLists, "pipelines"> & Partial<Pick<FormsLists, "targets">>,
): string {
  if (m.target === "lead") return "Each submission becomes a Lead.";
  if (isModuleTarget(m.target)) {
    const label = targetOf({ targets: lists.targets ?? [] }, m.target)?.label;
    if (!label) return "New answers wait in Results until you pick another place.";
    const asks = m.fields?.some((f) => placesOf(f.maps_to).some((p) => p === "contact.email" || p === "contact.phone"));
    return `Each submission becomes a record in ${label}. ${asks ? "It links to the contact of the person." : "Ask for an email or a phone to link it to a contact."}`;
  }
  const pipeline = lists.pipelines.find((p) => p.id === m.deal_pipeline_id);
  const stage = pipeline?.stages.find((s) => s.id === m.deal_stage_id);
  return `Each submission finds or makes the contact and the company, then opens a Deal in ${pipeline?.name ?? "the pipeline"}, ${stage?.name ?? "the first stage"}.`;
}

export type { OwnerRule, ThankYou };

/** What the footer says. A new form is "not saved yet" until the first save, and Save stays on. */
export type SaveNote = "not_saved" | "dirty" | "clean";
export function saveNote(saved: boolean, dirty: boolean): SaveNote {
  return !saved ? "not_saved" : dirty ? "dirty" : "clean";
}

/** Can the Save button act? A new form always can. A saved form needs an edit. */
export function canSave(saved: boolean, dirty: boolean): boolean {
  return !saved || dirty;
}
