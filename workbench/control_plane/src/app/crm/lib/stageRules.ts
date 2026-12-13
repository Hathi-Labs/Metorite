// ── The rules of a stage, on the screen (CRX 9d, task 6150) ───────────────
//
// Spec: project-docs/specs/crm_complete.md §15, slice 9d.
//
// Dark behind `CRM_STAGE_RULES_ORGS` (`stage_rules` of `GET /crm/mode`). Off
// the flag, the board, the move dialog and the stage editor read
// `missingRequiredFields` and `REQUIREABLE_FIELDS` of `board.ts`, as before.
//
// On the flag:
// - `needOptions` is what the Needs picker of a stage offers.
// - `stageNeeds` is what a move into a stage still needs. The board reads it
//   BEFORE the move, so the dialog asks first and the card never jumps back.
// - `needsOfRefusal` reads the same list off a refused move
//   (`stage_needs_fields`), for a record that the board did not know in full.
// - `needsPayload` is the body of the one PATCH: each column at the top, each
//   field that the company made in `custom`.
//
// The gateway is the boundary: `pipeline.entry_rules` and
// `pipeline._require_entry_fields`. This module explains a refusal before it
// happens, and it never decides alone.

import {
  LEAD_REQUIREABLE_FIELD_LABELS,
  LEAD_REQUIREABLE_FIELDS,
  REQUIREABLE_FIELD_LABELS,
  REQUIREABLE_FIELDS,
} from "./board";
import { checkValue, isEmptyValue, toWire } from "./fieldLayout";
import type { FieldDef } from "./fields";
import type { Status, StatusKind } from "./types";

/** The prefix of a field that the company made: `custom.<key>` (`core.REQUIRED_CUSTOM_PREFIX`). */
export const CUSTOM_RULE_PREFIX = "custom.";

/** The code of a move that a stage refused for a missing field (`pipeline.STAGE_NEEDS_FIELDS`). */
export const STAGE_NEEDS_FIELDS = "stage_needs_fields";

/** The input that asks for one fixed column. */
export type FixedInput = "amount" | "date" | "email" | "phone" | "company" | "text";

/** One field that a move still needs. `key` is the name that `required_fields` holds. */
export type StageNeed =
  | { key: string; label: string; input: FixedInput }
  | { key: string; label: string; input: "custom"; def: FieldDef };

/** One choice of the Needs picker. `own` marks a field that the company made. */
export type NeedOption = {
  key: string;
  label: string;
  own: boolean;
  /** The stage holds it, and the field is gone or retired. A tick clears it. */
  gone?: boolean;
};

/** The input of each fixed column of both kinds. */
const FIXED_INPUTS: Record<string, FixedInput> = {
  amount: "amount",
  expected_close_date: "date",
  company_id: "company",
  owner_email: "email",
  email: "email",
  phone: "phone",
  organization_name: "text",
  lead_source: "text",
};

/** The fixed columns that a stage of `kind` may need, in their stored order. */
export function fixedNeeds(kind: StatusKind): readonly string[] {
  return kind === "deal" ? REQUIREABLE_FIELDS : LEAD_REQUIREABLE_FIELDS;
}

function fixedLabel(kind: StatusKind, key: string): string {
  const labels: Record<string, string> =
    kind === "deal" ? REQUIREABLE_FIELD_LABELS : LEAD_REQUIREABLE_FIELD_LABELS;
  return labels[key] ?? key;
}

function customKey(name: string): string | null {
  return name.startsWith(CUSTOM_RULE_PREFIX) ? name.slice(CUSTOM_RULE_PREFIX.length) : null;
}

/** The fields that the company made and that a stage can need: live, and no system row. */
function ownFields(defs: readonly FieldDef[] | null): FieldDef[] {
  return [...(defs ?? [])]
    .filter((def) => !def.retired && !def.is_system)
    .sort((a, b) => a.position - b.position || a.label.localeCompare(b.label));
}

/**
 * What the Needs picker of a stage offers: the fixed columns of the kind, then
 * each field that the company made. A name that the stage holds and that the
 * list does not offer (a field that was retired since) shows last, ticked, so
 * an admin can clear it. With `defs` null (the read has not answered), only
 * the fixed fields: nothing is called retired before the read says so.
 */
export function needOptions(
  kind: StatusKind,
  defs: readonly FieldDef[] | null,
  held: readonly string[] = []
): NeedOption[] {
  const fixed = fixedNeeds(kind).map((key) => ({ key, label: fixedLabel(kind, key), own: false }));
  // No answer from the read of the company fields yet (in flight, or failed):
  // offer the fixed fields only. A held name is neither shown nor called
  // retired, and `orderedNeeds` keeps it as it is.
  if (defs === null) return fixed;
  const own = ownFields(defs).map((def) => ({
    key: `${CUSTOM_RULE_PREFIX}${def.key}`,
    label: def.label,
    own: true,
  }));
  const offered = new Set([...fixed, ...own].map((option) => option.key));
  const gone = held
    .filter((name) => !offered.has(name))
    .map((name) => {
      const key = customKey(name);
      const def = key === null ? undefined : (defs ?? []).find((d) => d.key === key);
      return { key: name, label: def?.label ?? key ?? name, own: key !== null, gone: true };
    });
  return [...fixed, ...own, ...gone];
}

/**
 * The chosen names in the order of the picker, so the stored order is the order
 * on screen. A chosen name that the picker does not show keeps its place at the
 * end: a field whose definition did not load yet is never dropped by a tick of
 * another box.
 */
export function orderedNeeds(options: readonly NeedOption[], chosen: readonly string[]): string[] {
  const shown = options.filter((option) => chosen.includes(option.key)).map((option) => option.key);
  const kept = chosen.filter((name) => !options.some((option) => option.key === name));
  return [...shown, ...kept];
}

/** `pipeline._is_blank`: `0` is a value, a blank text box is not. */
function isBlank(value: unknown): boolean {
  if (value === null || value === undefined) return true;
  return typeof value === "string" && !value.trim();
}

/**
 * What `target` still needs before `record` may enter it, in the order of the
 * stage. A field that the company made reads `record.custom`. One that is gone
 * or retired is no need, as on the gateway (`pipeline.entry_rules`): no write
 * can fill it. A field whose definition did not load yet is left to the
 * gateway, whose refusal opens the same dialog (`needsOfRefusal`).
 */
export function stageNeeds(
  record: Record<string, unknown>,
  target: Pick<Status, "required_fields">,
  kind: StatusKind,
  defs: readonly FieldDef[] | null
): StageNeed[] {
  const fixed = fixedNeeds(kind);
  const custom = (record.custom ?? {}) as Record<string, unknown>;
  const needs: StageNeed[] = [];
  for (const name of target.required_fields ?? []) {
    const key = customKey(name);
    if (key !== null) {
      const def = (defs ?? []).find((d) => d.key === key && !d.is_system);
      if (!def || def.retired) continue;
      if (isEmptyValue(custom[key])) needs.push({ key: name, label: def.label, input: "custom", def });
      continue;
    }
    if (!fixed.includes(name)) continue;
    if (isBlank(record[name])) {
      needs.push({ key: name, label: fixedLabel(kind, name), input: FIXED_INPUTS[name] ?? "text" });
    }
  }
  return needs;
}

/** The fallback definition of a field whose definition did not load: a text box. */
function fallbackDef(key: string, label: string, type: unknown): FieldDef {
  return {
    key,
    label,
    type: typeof type === "string" && type ? type : "text",
    options: null,
    position: 0,
    visible: true,
    source: "native",
    api_name: null,
  };
}

/**
 * The needs of a refused move (`detail` of a 422 `stage_needs_fields`), or
 * null for any other refusal. Each row holds `name` (the words), `key` and
 * `type`, as `pipeline._require_entry_fields` writes them.
 */
export function needsOfRefusal(
  detail: Record<string, unknown> | undefined,
  kind: StatusKind,
  defs: readonly FieldDef[] | null
): StageNeed[] | null {
  if (!detail || detail.code !== STAGE_NEEDS_FIELDS || !Array.isArray(detail.fields)) return null;
  const needs: StageNeed[] = [];
  for (const row of detail.fields) {
    if (!row || typeof row !== "object") continue;
    const { key: name, name: label, type } = row as Record<string, unknown>;
    if (typeof name !== "string" || !name) continue;
    const words = typeof label === "string" && label ? label : name;
    const key = customKey(name);
    if (key !== null) {
      const def = (defs ?? []).find((d) => d.key === key) ?? fallbackDef(key, words, type);
      needs.push({ key: name, label: def.label, input: "custom", def });
    } else {
      needs.push({ key: name, label: fixedLabel(kind, name) || words, input: FIXED_INPUTS[name] ?? "text" });
    }
  }
  return needs.length > 0 ? needs : null;
}

/**
 * The needs of the dialog after a refusal: each need that it holds, in its
 * place, then each need of the refusal that it did not hold, matched by key.
 * The gateway names only the fields that are still empty after the request.
 * So the needs of a refusal never replace the held ones: a held answer stays
 * on screen, and the next save sends it again.
 */
export function joinNeeds(
  held: readonly StageNeed[] | undefined,
  asked: readonly StageNeed[] | null,
): StageNeed[] {
  const out = [...(held ?? [])];
  for (const need of asked ?? []) {
    if (!out.some((have) => have.key === need.key)) out.push(need);
  }
  return out;
}

/** A refused save of the dialog: the words of the gateway and its object `detail`. */
export type NeedsRefusal = { message: string | null; detail?: Record<string, unknown> };

/** What the dialog shows after one save. */
export type NeedsSaveResult =
  | { moved: true }
  | { moved: false; needs: StageNeed[]; error: string | null };

/**
 * One save of the move dialog (CRX 9d): ONE request with the stage and every
 * answer that the dialog holds. `save` is that request, and it gives null when
 * the record moved. On a refusal, the dialog keeps its needs and adds each need
 * of the refusal (`joinNeeds`), so a refusal never loops.
 */
export async function saveNeeds(
  held: readonly StageNeed[],
  payload: Record<string, unknown>,
  kind: StatusKind,
  defs: readonly FieldDef[] | null,
  save: (payload: Record<string, unknown>) => Promise<NeedsRefusal | null>,
): Promise<NeedsSaveResult> {
  const refused = await save(payload);
  if (!refused) return { moved: true };
  return {
    moved: false,
    needs: joinNeeds(held, needsOfRefusal(refused.detail, kind, defs)),
    error: refused.message,
  };
}

/**
 * The amount of a deal, read by the number rule of a field that the company
 * made (`toWire` and `checkValue`): a grouping such as `1,50,000` is 150000,
 * `1,5` asks for a dot, and `0x10` is no number. Budget and Amount in one
 * dialog read a number the same way.
 */
const AMOUNT_DEF: FieldDef = {
  key: "amount",
  label: "Amount",
  type: "decimal",
  options: null,
  position: 0,
  visible: true,
  source: "native",
  api_name: null,
};

/** The answer to one need, as the dialog keeps it: text for a column, the JSON value for a company field. */
export type NeedAnswers = Record<string, unknown>;

/**
 * Why the gateway would refuse this answer, or null. An empty answer is refused
 * because the stage needs it. A field that the company made runs the one value
 * check of the client (`checkValue`), as a required field.
 */
export function needError(need: StageNeed, value: unknown): string | null {
  if (need.input === "custom") return checkValue({ ...need.def, required: true }, value);
  const text = typeof value === "string" ? value.trim() : "";
  if (!text) return "Give a value. This stage needs it.";
  if (need.input === "amount") return checkValue({ ...AMOUNT_DEF, required: true }, toWire(AMOUNT_DEF, text));
  return null;
}

/**
 * The words under one answer in the dialog, or null. An empty answer says
 * nothing: the Move button waits for it. A value that the gateway would refuse
 * says why, and what to do next (`UX_RUBRIC.md` U6).
 */
export function needMessage(need: StageNeed, value: unknown): string | null {
  const empty =
    need.input === "custom" ? isEmptyValue(value) : !(typeof value === "string" && value.trim());
  if (empty) return null;
  const said = needError(need, value);
  return said ? `${said} Fix it to go on.` : null;
}

/** True when each need has an answer that the gateway takes. */
export function needsAnswered(needs: readonly StageNeed[], answers: NeedAnswers): boolean {
  return needs.every((need) => needError(need, answers[need.key]) === null);
}

/**
 * The body that the answers add to the one PATCH of the move. A column goes at
 * the top, and `amount` goes as a number. A field that the company made goes in
 * `custom`, which the gateway merges key by key (`core.CustomMerge`).
 */
export function needsPayload(needs: readonly StageNeed[], answers: NeedAnswers): Record<string, unknown> {
  const body: Record<string, unknown> = {};
  const custom: Record<string, unknown> = {};
  for (const need of needs) {
    const value = answers[need.key];
    if (need.input === "custom") {
      custom[need.def.key] = value;
    } else {
      const text = typeof value === "string" ? value.trim() : "";
      body[need.key] = need.input === "amount" ? toWire(AMOUNT_DEF, text) : text;
    }
  }
  if (Object.keys(custom).length > 0) body.custom = custom;
  return body;
}
