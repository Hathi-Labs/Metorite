// ── A new module from a web form (CRM-M10 WF-2d, task 5897) ────────────────
//
// Spec: `project-docs/specs/crm_conversational.md`, "WF-2d build notes". The
// route is `routes/crm/form_new_module.py`, and the rules of the proposal are
// `acb_common/form_module_plan.py`. `tests/fixtures/form_module_plan.json`
// holds the cases that this file and the Python file answer alike.
//
// Each question becomes one field of the module. The dialog proposes the
// fields, and the person takes one out or gives it another name. The server
// gives each field its type and maps the form.
//
// Pure, so the vitest setup (no DOM) tests each rule.

import { BASE_LABELS, blankField, clean, emptyModuleDraft, type moduleBody, type ModuleDraft } from "../ownModules";
import { isModuleTarget, toInput, validate, type FormModel, type Issue } from "./editorState";
import { moveWords } from "./routing";
import type { Form, FormField, FormIn, FormModuleMade, FormsApi, FormsLists, FormTargetDef } from "./types";

/** The target id of a module that is not made yet. No server id has this shape. */
const NOT_MADE = "m_new";

export const MODULE_NAME_MAX = 40;
export const FIELD_LABEL_MAX = 80;

/** The labels of a question that asks for the whole name of a person (`NAME_LABELS` of the server). */
export const NAME_LABELS = new Set(["name", "full name", "your name", "your full name"]);

/** The type of a question, and the type of its field in the module. A module takes no dropdown list. */
const FIELD_TYPE: Record<string, string> = {
  text: "text", email: "email", phone: "phone", textarea: "longText", longText: "longText",
  select: "text", checkbox: "checkbox", number: "number", date: "date",
};

export const DROPDOWN_NOTE = "A dropdown list. The module keeps the answer as text.";
export const FROM_FORM_HINT = "One field for each question. Take one out, or give it another name.";
export const PERSON_NOTE = "Email and phone answers also link each record to the person in your contacts.";
export const BOX_NOTE = "The marketing box makes no field.";
export const EDITS_NOTE = "Your changes to this form are saved too.";
export const FIX_FIRST = "Fix the parts of this form that are marked, then make the module.";

export type Question = Pick<FormField, "key" | "label"> & { type: string };
export type ProposedField = { question: string; label: string; type: string };

/** One line of text with no hidden character (`form_module_plan.clean`). The two joiners stay. */
export function plain(value: string): string {
  return clean(value.replace(/\p{Cf}/gu, (c) => (c === "‌" || c === "‍" ? c : "")).replace(/\p{Cc}/gu, " "));
}

const fold = (value: string) => plain(value).toLowerCase();

/** The key of the question that gives each record its name, or null. */
export function nameQuestion(questions: readonly Question[]): string | null {
  return questions.find((q) => q.type === "text" && NAME_LABELS.has(fold(q.label)))?.key ?? null;
}

/** One field for each question, in order. The name question is not in it, because each module has a name. */
export function proposedFields(questions: readonly Question[]): ProposedField[] {
  const skip = nameQuestion(questions);
  const used = new Set<string>(BASE_LABELS.map((b) => b.toLowerCase()));
  const out: ProposedField[] = [];
  questions.forEach((q, index) => {
    if (q.key === skip) return;
    const said = plain(q.label);
    const base = (/[\p{L}\p{N}]/u.test(said) ? said : `Question ${index + 1}`).slice(0, FIELD_LABEL_MAX).trim();
    let label = base;
    for (let n = 2; used.has(label.toLowerCase()); n += 1) {
      label = `${base.slice(0, FIELD_LABEL_MAX - ` ${n}`.length).trim()} ${n}`;
    }
    used.add(label.toLowerCase());
    out.push({ question: q.key, label, type: FIELD_TYPE[q.type] ?? "text" });
  });
  return out;
}

/** A name for the module, from the name of the form. It ends at a word. */
export function proposedName(formName: string): string {
  const name = plain(formName);
  if (name.length <= MODULE_NAME_MAX) return name;
  const head = name.slice(0, MODULE_NAME_MAX + 1);
  const at = head.lastIndexOf(" ");
  return name.slice(0, at > 0 ? at : MODULE_NAME_MAX).trim();
}

/** What the dialog opens with. */
export function moduleDraftOf(model: Pick<FormModel, "name" | "fields">): ModuleDraft {
  const dropdowns = new Set(model.fields.filter((f) => f.type === "select").map((f) => f.key));
  return {
    ...emptyModuleDraft(),
    name: proposedName(model.name),
    fields: proposedFields(model.fields).map((f) => ({
      ...blankField(),
      ...f,
      note: dropdowns.has(f.question) ? DROPDOWN_NOTE : undefined,
    })),
  };
}

/** The words under "Fields": what each kind of question does, with no word about one that the form does not have. */
export function fieldNotes(model: Pick<FormModel, "fields" | "show_marketing_box">): string[] {
  const name = nameQuestion(model.fields);
  const label = model.fields.find((f) => f.key === name)?.label.trim();
  const kinds = new Set(model.fields.map((f) => f.type));
  return [
    ...(label ? [`"${label}" gives each record its name.`] : []),
    ...(kinds.has("email") || kinds.has("phone") ? [PERSON_NOTE] : []),
    ...(model.show_marketing_box && kinds.has("email") ? [BOX_NOTE] : []),
  ];
}

/** The form as it will be, with the new module as its place. */
function moved(model: FormModel, lists: FormsLists, label: string): [FormModel, FormsLists] {
  const target: FormTargetDef = { target_id: NOT_MADE, label, fields: [] };
  return [
    { ...model, target: NOT_MADE, routing: null, fields: model.fields.map((f) => ({ ...f, maps_to: null })) },
    { ...lists, targets: [...lists.targets, target] },
  ];
}

/**
 * What the form must fix before it can feed a new module. A rule of the old place, such as "A Lead needs a
 * name", is not one. A form that nobody saved yet takes the name of the module, so it may have none.
 */
export function moduleIssues(model: FormModel, lists: FormsLists, isNew: boolean): Issue[] {
  const [after, places] = moved(model, lists, "");
  return validate(after, places).filter((i) => !(isNew && i.section === "name" && !model.name.trim()));
}

/** Is the form in use? Then the dialog says where new answers go (WF-2a). */
export function formInUse(saved: Pick<Form, "status" | "submissions_total"> | null): boolean {
  if (!saved) return false;
  return saved.status === "live" || saved.status === "paused" || (saved.status === "draft" && saved.submissions_total > 0);
}

/** The words of the move, as the editor asks them before each other move. */
export function moduleMoveWords(model: FormModel, lists: FormsLists, name: string, answers: number): string {
  const [after, places] = moved(model, lists, name || "the new module");
  return moveWords(after, places, answers);
}

/** The body of `POST /crm/forms/{id}/module`. */
export type FormModuleIn = {
  version: number;
  name: string;
  stages: string[];
  fields: { question: string; label: string }[];
  /** The edits of the form that are not saved. They go in with the module, or not at all. */
  changes?: Partial<FormIn>;
};

export function formModuleIn(body: ReturnType<typeof moduleBody>, version: number, changes: Partial<FormIn> | null): FormModuleIn {
  return {
    version,
    name: body.name,
    stages: body.stages,
    fields: body.fields.flatMap((f) => (f.question ? [{ question: f.question, label: f.label }] : [])),
    ...(changes ? { changes } : {}),
  };
}

/** The form that the person makes a module from, as the editor holds it. */
export type NewModuleAsk = {
  /** Null: nobody saved the form yet. */
  form: Form | null;
  model: FormModel;
  /** The editor holds edits that are not saved. */
  dirty: boolean;
};

/**
 * Make the module of the dialog. A form that nobody saved yet is saved as a draft first, in the same click, and
 * `onSaved` gets it: a second try after a refusal then starts from that draft. The edits of a saved form go in
 * with the module, in the one call that makes both.
 */
export async function makeModuleOf(
  api: Pick<FormsApi, "create" | "makeModule">,
  ask: NewModuleAsk,
  body: ReturnType<typeof moduleBody>,
  onSaved: (form: Form) => void,
): Promise<FormModuleMade> {
  let form = ask.form;
  if (!form) {
    const input = toInput(ask.model);
    // The form moves to the new module, which has no mapping and no routing yet. So the draft takes
    // none, and a mapping that the person leaves (two questions on one lead field, a routing rule
    // of the old place) cannot fail it. `moduleIssues` checks the form with the words of the new place.
    form = await api.create({
      ...input,
      name: input.name || body.name,
      fields: input.fields.map((f) => ({ ...f, maps_to: null })),
      routing: null,
    });
    onSaved(form);
  }
  let changes: Partial<FormIn> | null = null;
  if (ask.form && ask.dirty) changes = toInput(ask.model);
  // A form with no name took the name of the module on the first try. It follows the name of this try.
  else if (ask.form && !ask.model.name.trim()) changes = { name: body.name };
  return api.makeModule(form.id, formModuleIn(body, form.version, changes));
}

/** The lists with the new module in the picker. */
export function withTarget(lists: FormsLists, target: FormTargetDef): FormsLists {
  if (!isModuleTarget(target.target_id)) return lists;
  return { ...lists, targets: [...lists.targets.filter((t) => t.target_id !== target.target_id), target] };
}
