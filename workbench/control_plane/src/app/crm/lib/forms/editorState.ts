// ── The pure logic of the form editor (CRM-FORMS-UI, task 4934) ────────────
//
// No React here. Each function takes a model and returns a new one, so the
// rules are unit tested without a browser. The editor holds one `FormModel`,
// shows `validate(...)` as plain messages and saves `toDraft(...)`.

import { isAllowedDomain } from "./embedBridge";
import type {
  FieldTarget,
  FormDef,
  FormDraft,
  FormField,
  FormFieldKind,
  FormStatus,
  FormTarget,
  FormsLists,
  MappableField,
  OwnerRule,
  ThankYou,
} from "./types";

export type FormModel = Omit<FormDraft, "status"> & { status: FormStatus };

export const NAME_MAX = 80;
export const LABEL_MAX = 80;
export const MESSAGE_MAX = 300;
export const URL_MAX = 500;
export const CAP_MIN = 1;
export const CAP_MAX = 10000;
export const DEFAULT_THANKS = "Thank you. We will be in touch.";

export const KIND_LABELS: Record<FormFieldKind, string> = {
  text: "Short text",
  email: "Email",
  phone: "Phone",
  textarea: "Long text",
  select: "Dropdown list",
  checkbox: "Tick box",
  number: "Number",
  date: "Date",
};

export const KINDS = Object.keys(KIND_LABELS) as FormFieldKind[];

/** The CRM entities that a form of each target can write to. */
export function entitiesFor(target: FormTarget): FieldTarget["entity"][] {
  return target.kind === "lead" ? ["lead"] : ["contact", "company", "deal"];
}

export const ENTITY_LABELS: Record<FieldTarget["entity"], string> = {
  lead: "Lead",
  contact: "Contact",
  company: "Company",
  deal: "Deal",
};

export const sameTarget = (a: FieldTarget | null, b: FieldTarget | null): boolean =>
  !!a && !!b && a.entity === b.entity && a.field === b.field;

const keyOf = (t: FieldTarget) => `${t.entity}.${t.field}`;

export function findMappable(lists: Pick<FormsLists, "mappable">, target: FieldTarget | null): MappableField | undefined {
  return target ? lists.mappable.find((m) => sameTarget(m.target, target)) : undefined;
}

/** The CRM fields a form field of this kind may map to, for this target. */
export function mappableFor(
  lists: Pick<FormsLists, "mappable">,
  kind: FormFieldKind,
  target: FormTarget,
): MappableField[] {
  const entities = entitiesFor(target);
  return lists.mappable.filter((m) => m.kinds.includes(kind) && entities.includes(m.target.entity));
}

/** The same list, grouped by entity in the order the target gives. */
export function groupedMappable(
  lists: Pick<FormsLists, "mappable">,
  kind: FormFieldKind,
  target: FormTarget,
): { entity: FieldTarget["entity"]; label: string; fields: MappableField[] }[] {
  const fit = mappableFor(lists, kind, target);
  return entitiesFor(target)
    .map((entity) => ({ entity, label: ENTITY_LABELS[entity], fields: fit.filter((m) => m.target.entity === entity) }))
    .filter((g) => g.fields.length > 0);
}

// ── Building ───────────────────────────────────────────────────────────────

export function nextFieldId(fields: readonly FormField[]): string {
  const top = fields.reduce((n, f) => {
    const m = /^f(\d+)$/.exec(f.id);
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
export function commonField(which: CommonField, target: FormTarget, fields: readonly FormField[]): FormField {
  const lead = target.kind === "lead";
  const id = nextFieldId(fields);
  const t = (entity: FieldTarget["entity"], field: string): FieldTarget => ({ entity, field, custom: false });
  switch (which) {
    case "name":
      return { id, label: "Name", kind: "text", required: true, maps_to: t(lead ? "lead" : "contact", "last_name") };
    case "email":
      return { id, label: "Email", kind: "email", required: true, maps_to: t(lead ? "lead" : "contact", "email") };
    case "phone":
      return { id, label: "Phone", kind: "phone", required: false, maps_to: t(lead ? "lead" : "contact", "phone") };
    case "company":
      return { id, label: "Company", kind: "text", required: false, maps_to: lead ? t("lead", "company") : t("company", "name") };
    case "message":
      return { id, label: "Message", kind: "textarea", required: false, maps_to: lead ? t("lead", "description") : null };
  }
}

export function newField(fields: readonly FormField[]): FormField {
  return { id: nextFieldId(fields), label: "", kind: "text", required: false, maps_to: null };
}

/** A new form: a Lead, Name and Email, and the first owner. */
export function blankModel(lists: Pick<FormsLists, "owners">): FormModel {
  const target: FormTarget = { kind: "lead" };
  const first = commonField("name", target, []);
  const second = commonField("email", target, [first]);
  return {
    name: "",
    status: "draft",
    target,
    owner_rule: { kind: "member", email: lists.owners[0]?.email ?? "" },
    allowed_domains: [],
    thank_you: { kind: "message", text: DEFAULT_THANKS },
    fields: [first, second],
    show_marketing_box: false,
    daily_cap: null,
  };
}

export function modelOf(form: FormDef): FormModel {
  const { name, status, target, owner_rule, allowed_domains, thank_you, fields, show_marketing_box, daily_cap } = form;
  const model: FormModel = { name, status, target, owner_rule, allowed_domains, thank_you, fields, show_marketing_box, daily_cap };
  return JSON.parse(JSON.stringify(model)) as FormModel;
}

// ── Editing ────────────────────────────────────────────────────────────────

export const patchModel = (m: FormModel, patch: Partial<FormModel>): FormModel => ({ ...m, ...patch });

export function addField(m: FormModel, field: FormField): FormModel {
  return { ...m, fields: [...m.fields, field] };
}

export function removeField(m: FormModel, id: string): FormModel {
  return { ...m, fields: m.fields.filter((f) => f.id !== id) };
}

export function patchField(m: FormModel, id: string, patch: Partial<FormField>): FormModel {
  return { ...m, fields: m.fields.map((f) => (f.id === id ? { ...f, ...patch } : f)) };
}

/** Move a field by one place. At an edge it returns the same model. */
export function moveField(m: FormModel, id: string, dir: -1 | 1): FormModel {
  const at = m.fields.findIndex((f) => f.id === id);
  const to = at + dir;
  if (at < 0 || to < 0 || to >= m.fields.length) return m;
  const fields = [...m.fields];
  [fields[at], fields[to]] = [fields[to], fields[at]];
  return { ...m, fields };
}

/**
 * A new kind. A mapping that does not fit the new kind is cleared, and a
 * dropdown list gets a first option so it is never empty by accident.
 */
export function setKind(m: FormModel, id: string, kind: FormFieldKind, lists: Pick<FormsLists, "mappable">): FormModel {
  return {
    ...m,
    fields: m.fields.map((f) => {
      if (f.id !== id) return f;
      const fit = findMappable(lists, f.maps_to)?.kinds.includes(kind) ?? false;
      const next: FormField = { ...f, kind, maps_to: fit ? f.maps_to : null };
      if (kind === "select") next.options = f.options?.length ? f.options : ["Option 1"];
      else delete next.options;
      if (kind === "checkbox") delete next.placeholder;
      return next;
    }),
  };
}

/** Map a field. A second field on the same CRM field is a validation message, not a silent swap. */
export function setMapping(m: FormModel, id: string, target: FieldTarget | null): FormModel {
  return patchField(m, id, { maps_to: target });
}

/** Switch Lead and Deal. A mapping that the new target cannot write is cleared. */
export function setTarget(m: FormModel, target: FormTarget): FormModel {
  const entities = entitiesFor(target);
  return {
    ...m,
    target,
    fields: m.fields.map((f) => (f.maps_to && !entities.includes(f.maps_to.entity) ? { ...f, maps_to: null } : f)),
  };
}

/** A Deal target with a pipeline and its first stage. */
export function dealTarget(lists: Pick<FormsLists, "pipelines">, pipelineId?: string): FormTarget {
  const sorted = [...lists.pipelines].sort((a, b) => a.position - b.position);
  const pipeline = sorted.find((p) => p.id === pipelineId) ?? sorted.find((p) => p.is_default) ?? sorted[0];
  const stage = pipeline ? [...pipeline.stages].sort((a, b) => a.position - b.position)[0] : undefined;
  return { kind: "deal", pipeline_id: pipeline?.id ?? "", stage_id: stage?.id ?? "" };
}

/** One option for each line, trimmed, with no blank line. */
export function optionsOfText(text: string): string[] {
  return text.split(/\r?\n/).map((s) => s.trim()).filter(Boolean);
}

export function addDomain(m: FormModel, raw: string, normalise: (v: string) => string): { model: FormModel; error: string | null } {
  const value = normalise(raw);
  if (!value) return { model: m, error: null };
  if (!isAllowedDomain(value)) {
    return { model: m, error: `"${raw.trim()}" is not a website name. Write it like example.com.` };
  }
  if (m.allowed_domains.includes(value)) return { model: m, error: null };
  return { model: { ...m, allowed_domains: [...m.allowed_domains, value] }, error: null };
}

export function removeDomain(m: FormModel, value: string): FormModel {
  return { ...m, allowed_domains: m.allowed_domains.filter((d) => d !== value) };
}

// ── Saving ─────────────────────────────────────────────────────────────────

/** What the API takes: trimmed, with no empty placeholder and options only on a dropdown list. */
export function toDraft(m: FormModel): FormDraft {
  return {
    name: m.name.trim(),
    status: m.status,
    target: m.target.kind === "lead" ? { kind: "lead" } : { ...m.target },
    owner_rule:
      m.owner_rule.kind === "member"
        ? { kind: "member", email: m.owner_rule.email }
        : { kind: "round_robin", emails: [...m.owner_rule.emails] },
    allowed_domains: [...m.allowed_domains],
    thank_you:
      m.thank_you.kind === "message"
        ? { kind: "message", text: m.thank_you.text.trim() }
        : { kind: "redirect", url: m.thank_you.url.trim() },
    fields: m.fields.map((f) => {
      const out: FormField = { id: f.id, label: f.label.trim(), kind: f.kind, required: f.required, maps_to: f.maps_to };
      const ph = f.placeholder?.trim();
      if (ph && f.kind !== "checkbox") out.placeholder = ph;
      if (f.kind === "select") out.options = (f.options ?? []).map((o) => o.trim()).filter(Boolean);
      return out;
    }),
    show_marketing_box: m.show_marketing_box,
    daily_cap: m.daily_cap,
  };
}

/** Has the member changed anything since the baseline? */
export function isDirty(model: FormModel, baseline: FormModel): boolean {
  return JSON.stringify(toDraft(model)) !== JSON.stringify(toDraft(baseline));
}

// ── Validation ─────────────────────────────────────────────────────────────

export type IssueSection = "name" | "target" | "fields" | "owner" | "domains" | "thanks" | "consent";
export type Issue = { section: IssueSection; message: string; fieldId?: string };

const LEAD_IDENTITY = new Set(["first_name", "last_name", "email", "phone"]);
const CONTACT_IDENTITY = new Set(["first_name", "last_name", "email"]);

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
  const name = m.name.trim();
  if (!name) out.push({ section: "name", message: "Give the form a name." });
  else if (name.length > NAME_MAX) out.push({ section: "name", message: `The name has ${NAME_MAX} letters at most.` });

  // Where it goes.
  if (m.target.kind === "deal") {
    const pipeline = lists.pipelines.find((p) => p.id === (m.target as { pipeline_id: string }).pipeline_id);
    const stage = pipeline?.stages.find((s) => s.id === (m.target as { stage_id: string }).stage_id);
    if (!pipeline) out.push({ section: "target", message: "Pick the pipeline for the new deals." });
    else if (!stage) out.push({ section: "target", message: "Pick the stage where new deals start." });
  }

  // Fields.
  if (m.fields.length === 0) {
    out.push({ section: "fields", message: "Add at least one field." });
  }
  const seen = new Map<string, FormField>();
  for (const f of m.fields) {
    const label = f.label.trim();
    if (!label) out.push({ section: "fields", fieldId: f.id, message: "Every field needs a label." });
    else if (label.length > LABEL_MAX) out.push({ section: "fields", fieldId: f.id, message: `The label "${label.slice(0, 20)}…" is too long. Use ${LABEL_MAX} letters at most.` });
    if (f.kind === "select" && optionsCount(f) === 0) {
      out.push({ section: "fields", fieldId: f.id, message: `"${label || "A dropdown list"}" needs at least one option.` });
    }
    const hit = findMappable(lists, f.maps_to);
    if (f.maps_to && !hit) {
      out.push({ section: "fields", fieldId: f.id, message: `"${label || "A field"}" maps to a CRM field that no longer exists.` });
    } else if (f.maps_to && hit) {
      if (!hit.kinds.includes(f.kind)) {
        out.push({ section: "fields", fieldId: f.id, message: `"${label || "A field"}" is a ${KIND_LABELS[f.kind].toLowerCase()} field. It cannot fill ${ENTITY_LABELS[hit.target.entity]} ${hit.label.toLowerCase()}.` });
      }
      if (!entitiesFor(m.target).includes(f.maps_to.entity)) {
        out.push({ section: "fields", fieldId: f.id, message: `A ${m.target.kind === "lead" ? "Lead" : "Deal"} form cannot fill a ${ENTITY_LABELS[f.maps_to.entity]} field.` });
      }
      const k = keyOf(f.maps_to);
      const first = seen.get(k);
      if (first) {
        out.push({ section: "fields", fieldId: f.id, message: `"${first.label.trim() || "A field"}" and "${label || "another field"}" fill the same CRM field (${ENTITY_LABELS[hit.target.entity]} ${hit.label.toLowerCase()}). Each CRM field takes one answer.` });
      } else seen.set(k, f);
      if (hit.required_by_crm && !f.required) {
        out.push({ section: "fields", fieldId: f.id, message: `The CRM needs ${ENTITY_LABELS[hit.target.entity]} ${hit.label.toLowerCase()}. Make "${label || "this field"}" required.` });
      }
    }
  }
  if (m.target.kind === "lead") {
    const ok = m.fields.some((f) => f.maps_to?.entity === "lead" && LEAD_IDENTITY.has(f.maps_to.field));
    if (!ok) out.push({ section: "fields", message: "A Lead needs a name, an email or a phone. Map one field to the Lead's name, email or phone." });
  } else {
    const ok = m.fields.some((f) => f.maps_to?.entity === "contact" && CONTACT_IDENTITY.has(f.maps_to.field));
    if (!ok) out.push({ section: "fields", message: "A Deal needs the contact's name or email. Map one field to the Contact's name or email." });
  }

  // Owner.
  if (m.owner_rule.kind === "member") {
    if (!m.owner_rule.email) out.push({ section: "owner", message: "Pick the member who owns new submissions." });
  } else if (m.owner_rule.emails.length < 2) {
    out.push({ section: "owner", message: "Taking turns needs at least two members. Pick two or more." });
  }

  // Domains.
  for (const d of m.allowed_domains) {
    if (!isAllowedDomain(d)) out.push({ section: "domains", message: `"${d}" is not a website name.` });
  }

  // After the visitor sends it.
  if (m.thank_you.kind === "message") {
    const t = m.thank_you.text.trim();
    if (!t) out.push({ section: "thanks", message: "Write the message that the visitor sees." });
    else if (t.length > MESSAGE_MAX) out.push({ section: "thanks", message: `The message has ${MESSAGE_MAX} letters at most.` });
  } else if (!isHttpsUrl(m.thank_you.url.trim())) {
    out.push({ section: "thanks", message: "The web page must start with https:// and have no spaces. Use 500 letters at most." });
  }

  // Cap.
  const cap = m.daily_cap;
  if (cap !== null && (!Number.isInteger(cap) || cap < CAP_MIN || cap > CAP_MAX)) {
    out.push({ section: "consent", message: `The daily cap is a whole number from ${CAP_MIN} to ${CAP_MAX}. Leave it empty for the default.` });
  }
  return out;
}

const optionsCount = (f: FormField) => (f.options ?? []).map((o) => o.trim()).filter(Boolean).length;

/** The words under "Where do submissions go?" */
export function targetSentence(m: Pick<FormModel, "target">, lists: Pick<FormsLists, "pipelines">): string {
  if (m.target.kind === "lead") return "Each submission becomes a Lead.";
  const t = m.target;
  const pipeline = lists.pipelines.find((p) => p.id === t.pipeline_id);
  const stage = pipeline?.stages.find((s) => s.id === t.stage_id);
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
