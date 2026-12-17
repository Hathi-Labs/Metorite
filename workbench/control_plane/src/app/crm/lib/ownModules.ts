// ── The modules that a company makes (CRX-1b, task 2734) ───────────────────
//
// Spec: project-docs/specs/crm_conversational.md, CRM-M10, "Modules, the
// build rows" and "CRX-1a build notes". The server is `routes/crm/own_modules.py`.
//
// A module of the company is a row of `GET /crm/modules` with `own: true`.
// It shares the list, the record page and the edit row of a mirrored module,
// and this file holds only what is different:
//
// - the rules of the "New module" dialog, with the words of the server's limits;
// - the columns and the sorts of its list (the server takes a smaller set,
//   and a mirrored module's "Owner" and "Modified" sorts give 422 on it);
// - the rows and the settings of its board;
// - the words of its empty states.
//
// Pure, so the vitest setup (no DOM) tests each rule.

import type { CrmColumn } from "./columns";
import { checkValue, isEmptyValue } from "./fieldLayout";
import type { FieldDef } from "./fields";
import { LIST_PAGE_SIZE, type ListQuery } from "./filters";
import type { ActionResult, StudioDataDoor } from "@/lib/studio/dataDoor";
import { shortDate } from "./format";
import type { CrmModule, ModuleRecord } from "./modules";

// ── The limits that the server sets (own_modules.py) ───────────────────────

export const NAME_MAX = 40;
export const STAGE_MAX = 40;
export const STAGES_MAX = 20;
/** The six fields that each module has. A field of your own cannot take one of these names. */
export const BASE_LABELS = ["Name", "Stage", "Added", "Owner", "Contact", "Answers"] as const;
/** The server stops a module at 60 fields in all. */
export const FIELDS_MAX = 60 - BASE_LABELS.length;
export const DEFAULT_STAGES = ["New", "In progress", "Done"] as const;

/**
 * The one sentence that says what Create cannot undo. A second builder may
 * lift the stage limit, and then only this constant changes. The dialog and
 * the card of the chat tool say it.
 */
export const NO_TAKING_AWAY =
  "Stages and fields cannot be taken away later.";

/**
 * The same for a module that a form makes (WF-2d, task 5897). No route removes
 * a module. The dialog and the card of `crm_module_from_form` say it.
 */
export const MODULE_STAYS =
  "The module, its stages and its fields cannot be taken away later.";

/** The types that a person may pick, in plain words. Each one round-trips through the editor. */
export const FIELD_TYPE_CHOICES: ReadonlyArray<{ type: string; label: string }> = [
  { type: "text", label: "Text" },
  { type: "longText", label: "Long text" },
  { type: "number", label: "Number" },
  { type: "date", label: "Date" },
  { type: "checkbox", label: "Yes or no" },
  { type: "email", label: "Email" },
  { type: "phone", label: "Phone" },
  { type: "url", label: "Web link" },
];

export const FIELD_TYPE_WORDS: Record<string, string> = Object.fromEntries(
  FIELD_TYPE_CHOICES.map((c) => [c.type, c.label]),
);

// ── The dialog ──────────────────────────────────────────────────────────────

export type DraftField = {
  key: string;
  label: string;
  type: string;
  /** WF-2d: the question of a form that fills this field. Its type then follows the question. */
  question?: string;
  /** A line under the row. */
  note?: string;
};
export type ModuleDraft = {
  name: string;
  stages: string[];
  /** The stage that is being typed. Enter or a comma makes it a chip. */
  stageText: string;
  fields: DraftField[];
};

let counter = 0;
export function blankField(): DraftField {
  counter += 1;
  return { key: `f${counter}`, label: "", type: "text" };
}

export function emptyModuleDraft(): ModuleDraft {
  return { name: "", stages: [...DEFAULT_STAGES], stageText: "", fields: [] };
}

/** One line of text: no space at either end, one space between words. */
export function clean(value: string): string {
  return value.split(/\s+/).filter(Boolean).join(" ");
}

export function fold(value: string): string {
  return clean(value).toLocaleLowerCase();
}

/** A stage that was typed, added to the chips. A blank or a repeated one adds nothing. */
export function addStage(draft: ModuleDraft, raw: string): ModuleDraft {
  const stage = clean(raw);
  const chips = draft.stages;
  if (!stage || stage.length > STAGE_MAX || chips.length >= STAGES_MAX) return { ...draft, stageText: "" };
  if (chips.some((s) => fold(s) === fold(stage))) return { ...draft, stageText: "" };
  return { ...draft, stages: [...chips, stage], stageText: "" };
}

/** The pending text of the stage box, taken in as chips: a comma splits it. */
export function takeStages(draft: ModuleDraft, text: string): ModuleDraft {
  const parts = text.split(",");
  const done = parts.slice(0, -1);
  let next: ModuleDraft = draft;
  for (const part of done) next = addStage(next, part);
  return { ...next, stageText: parts[parts.length - 1] ?? "" };
}

export function removeStage(draft: ModuleDraft, index: number): ModuleDraft {
  return { ...draft, stages: draft.stages.filter((_, i) => i !== index) };
}

/** A refusal and the part of the dialog it belongs to: `name`, `stages` or a field key. */
export type DraftProblem = { where: "name" | "stages" | "fields" | string; message: string };

/**
 * What stops Create, in the words of the server. The stage that is still in
 * the box counts as one, so a person who types "Won" and presses Create gets it.
 */
export function moduleProblem(draft: ModuleDraft): DraftProblem | null {
  const name = clean(draft.name);
  if (!name) return { where: "name", message: "Give the module a name." };
  if (name.length > NAME_MAX) return { where: "name", message: `A name has at most ${NAME_MAX} characters.` };
  const stages = stagesOf(draft);
  if (stages.length === 0) return { where: "stages", message: "A module needs one stage or more." };
  if (stages.length > STAGES_MAX) return { where: "stages", message: `A module has at most ${STAGES_MAX} stages.` };
  if (stages.some((s) => s.length > STAGE_MAX)) {
    return { where: "stages", message: `The name of a stage has at most ${STAGE_MAX} characters.` };
  }
  const seen = new Set<string>();
  for (const f of draft.fields) {
    const label = clean(f.label);
    if (!label) return { where: f.key, message: "Give each field a name, or remove the row." };
    if (label.length > 80) return { where: f.key, message: "The name of a field is too long." };
    const key = fold(label);
    if (BASE_LABELS.some((b) => fold(b) === key)) {
      return { where: f.key, message: `Every module has a field called ${label} already. Pick another name.` };
    }
    if (seen.has(key)) return { where: f.key, message: "Two fields have the same name." };
    seen.add(key);
  }
  if (draft.fields.length > FIELDS_MAX) {
    return { where: "fields", message: `A module takes at most ${FIELDS_MAX} fields of your own.` };
  }
  return null;
}

/** The stages that Create sends: the chips, and the stage still in the box. */
export function stagesOf(draft: ModuleDraft): string[] {
  return addStage(draft, draft.stageText).stages;
}

/** The body of `POST /crm/modules`. */
export function moduleBody(draft: ModuleDraft): {
  name: string;
  stages: string[];
  fields: { label: string; type: string; question?: string }[];
} {
  return {
    name: clean(draft.name),
    stages: stagesOf(draft),
    fields: draft.fields.map((f) => ({
      label: clean(f.label), type: f.type, ...(f.question ? { question: f.question } : {}),
    })),
  };
}

/**
 * Where a refusal of the server shows. It names `name`, `stages` or the label
 * of a field. The label finds the row of the draft.
 */
export function refusalPlace(draft: ModuleDraft, field: string | null | undefined): string {
  if (field === "name" || field === "stages" || field === "fields") return field;
  const row = field ? draft.fields.find((f) => fold(f.label) === fold(field)) : undefined;
  return row ? row.key : "form";
}

// ── The list ────────────────────────────────────────────────────────────────

/** The sort words that the list of a module of the company takes. */
export const OWN_SORTS = ["name", "stage", "ext_created_at"] as const;

/** The columns of its list. The server reads no owner sort and no modified sort. */
export const OWN_COLUMNS: CrmColumn[] = [
  { key: "name", label: "Name", sort: "name", className: "font-medium text-foreground" },
  { key: "stage_name", label: "Stage", sort: "stage" },
  { key: "owner_email", label: "Owner" },
  { key: "added", label: "Added", sort: "ext_created_at" },
];

/** The request of one page. The server sorts by `added_at`, newest first, when no sort is sent. */
export function ownListQuery(
  view: {
    q: string;
    sort: string | null;
    dir: "asc" | "desc";
    owner?: string | null;
    custom?: Record<string, string[]>;
  },
  page = 1,
  pageSize = LIST_PAGE_SIZE,
): ListQuery {
  const query: ListQuery = { page, page_size: pageSize };
  if (view.q.trim()) query.q = view.q.trim();
  if (view.owner) query.owner = view.owner;
  // Only the stage is offered as a filter, and the server takes it as text.
  for (const [key, items] of Object.entries(view.custom ?? {})) {
    if (items.length > 0) query[`custom.${key}.in`] = items.join(",");
  }
  if (view.sort && (OWN_SORTS as readonly string[]).includes(view.sort)) {
    query.sort = view.sort;
    query.dir = view.dir;
  }
  return query;
}

export function isOwn(modules: readonly CrmModule[] | null | undefined, name: string | null | undefined): boolean {
  return Boolean(name && modules?.some((m) => m.api_name === name && m.own === true));
}

/** The words of an empty list. A search that found nothing says so, and an empty module offers the next step. */
export function emptyWords(label: string, searching: boolean): { title: string; hint: string } {
  if (searching) return { title: `No ${label.toLowerCase()} match.`, hint: "Try other words, or clear the search." };
  return {
    title: "No records yet.",
    hint: "Add one, or let a web form fill this in.",
  };
}

// ── The board ───────────────────────────────────────────────────────────────

/** The action name of the move. The door adapter answers it, and no server action has this name. */
export const MOVE_ACTION = "own-module.move";

/** The select field of the module that makes the lanes. */
export function stageDef(defs: readonly FieldDef[] | null | undefined): FieldDef | null {
  return defs?.find((d) => d.key === "stage" && Array.isArray(d.options) && d.options.length > 0) ?? null;
}

export function stageOptions(def: FieldDef | null): string[] {
  return (def?.options ?? []).filter((o): o is string => typeof o === "string");
}

/** The `data` of the board node (`parseBoard`). */
export function boardData(options: readonly string[], openBase = "", phone = true): Record<string, unknown> {
  return {
    fields: [
      { key: "name", type: "text", label: "Name" },
      { key: "stage", type: "select", label: "Stage", options: [...options] },
      { key: "owner_email", type: "person", label: "Owner" },
    ],
    groupBy: "stage",
    titleField: "name",
    cardFields: ["owner_email"],
    update: MOVE_ACTION,
    maxCards: 50,
    openBase,
    ...(phone ? { phone: "switch" } : {}),
  };
}

/** A record as a board row: the stage and the owner at the top level. */
export function boardRow(record: ModuleRecord): Record<string, unknown> {
  const stage = record.fields?.stage;
  return {
    id: record.id,
    name: record.name || "Untitled",
    stage: typeof stage === "string" ? stage : null,
    owner_email: record.owner_email,
  };
}

/** The body that a drop sends: only the stage. */
export function moveBody(stage: string | null): Record<string, unknown> {
  return { fields: { stage } };
}

/**
 * A record as a list row. The stage and the added date are plain keys of the
 * row, so the shared list draws them as text. The fields go under `custom`,
 * as `listRow` of a mirrored module puts them.
 */
export function ownListRow(record: ModuleRecord): Record<string, unknown> {
  const stage = record.fields?.stage;
  return {
    ...record,
    name: record.name || "Untitled",
    stage_name: typeof stage === "string" ? stage : "",
    added: shortDate(record.ext_created_at),
    custom: record.fields,
  };
}

// ── The "New" record dialog ─────────────────────────────────────────────────

export type RecordDraft = {
  name: string;
  owner: string | null;
  /** The value of each field by key. The stage starts at the first stage. */
  values: Record<string, unknown>;
};

/** The fields that the dialog draws under the name: the stage first, then the rest in order. */
export function recordDefs(defs: readonly FieldDef[] | null | undefined): FieldDef[] {
  const all = (defs ?? []).filter((d) => d.visible !== false);
  return [...all.filter((d) => d.key === "stage"), ...all.filter((d) => d.key !== "stage")];
}

export function emptyRecordDraft(
  defs: readonly FieldDef[] | null | undefined,
  owner: string | null = null,
): RecordDraft {
  const stage = stageDef(defs ?? null);
  const first = stageOptions(stage)[0];
  return { name: "", owner, values: first ? { stage: first } : {} };
}

/** What stops a save, in plain words, and the key of the field it belongs to (`name` for the name). */
export function recordProblem(
  defs: readonly FieldDef[] | null | undefined,
  draft: RecordDraft,
): { where: string; message: string } | null {
  if (!clean(draft.name)) return { where: "name", message: "Give the record a name." };
  for (const def of recordDefs(defs)) {
    const value = draft.values[def.key];
    const wire = def.type === "boolean" && value === undefined ? null : value;
    const message = checkValue(def, wire);
    if (message) return { where: def.key, message };
  }
  return null;
}

/** The body of `POST /crm/modules/{m}/records`. A blank value is left out. */
export function recordBody(
  defs: readonly FieldDef[] | null | undefined,
  draft: RecordDraft,
): Record<string, unknown> {
  const fields: Record<string, unknown> = {};
  for (const def of recordDefs(defs)) {
    const value = draft.values[def.key];
    if (!isEmptyValue(value)) fields[def.key] = value;
  }
  const body: Record<string, unknown> = { name: clean(draft.name), fields };
  if (draft.owner) body.owner_email = draft.owner;
  return body;
}

// ── The record menu ─────────────────────────────────────────────────────────

/** A line of the record menu. The second builder (task 5896) adds Delete here. */
export type RecordMenuItem = { id: "delete"; label: string; danger: boolean; run: () => void };

/**
 * The lines of the menu of a record of a module of the company. Today the menu
 * has no line, so the page draws no button. The slice that adds the DELETE of a
 * record passes `onDelete`, and the line appears with no other edit.
 */
export function recordMenuItems(handlers: { onDelete?: () => void }): RecordMenuItem[] {
  return handlers.onDelete
    ? [{ id: "delete", label: "Delete record", danger: true, run: handlers.onDelete }]
    : [];
}

/** What the sheet says for a record that is gone: it was never synced from anywhere. */
export const RECORD_GONE = "This record is not here any more. Go back to the list.";

// ── Who sees "New module", and the move of a card ───────────────────────────

/**
 * "New module" shows to a CRM admin of a Native CRM whose org is on
 * `CRM_MODULES_ORGS` (`modules` of `GET /crm/mode`). Anyone else sees nothing.
 */
export function makeModuleOffered(o: { mode: string | null | undefined; flag: boolean; isAdmin: boolean }): boolean {
  return o.mode === "native" && o.flag === true && o.isAdmin === true;
}

/**
 * The door of the Board (`StudioBoard`). A drop runs `MOVE_ACTION`, and the
 * door sends one PATCH of the stage. A refusal gives `ok: false` with the
 * words of the server, so the Board puts the card back and shows them.
 */
export function moveDoor(o: {
  module: string;
  patch: (module: string, id: string, body: Record<string, unknown>) => Promise<unknown>;
  onMoved: () => void;
  words: (err: unknown) => string;
}): StudioDataDoor {
  return {
    scope: `crm-module:${o.module}`,
    read: async () => [],
    run: async (action, args): Promise<ActionResult> => {
      if (action !== MOVE_ACTION) return { ok: false, message: "That move is not possible here." };
      const id = String(args?.id ?? "");
      const stage = (args?.data as { stage?: string | null } | undefined)?.stage ?? null;
      try {
        await o.patch(o.module, id, moveBody(stage));
        o.onMoved();
        return { ok: true };
      } catch (err) {
        return { ok: false, message: o.words(err) };
      }
    },
  };
}
