// ── "Depends on an answer" and the move of a live form (tasks 5894, 5895) ──
//
// One dropdown question of a form can pick the pipeline, the stage and the
// owner of each answer. The rules sit in `routing`. "Anything else" is the
// form's own place: `lead_pipeline_id`, or `deal_pipeline_id` and
// `deal_stage_id`, with `owner_rule`. The server picks (`form_routing.py`), and
// this file only builds and explains the rules.

import type { DealPipeline } from "../types";
import { isDirty, newField, openStages, type FormModel, type Issue } from "./editorState";
import type { Form, FormField, FormsLists, Routing, RoutingRule } from "./types";

/** `form_routing.RULES_MAX`. */
export const RULES_MAX = 20;
export const ANYTHING_ELSE = "Anything else";
/** The question that "Add a dropdown question" makes. */
export const SWITCH_LABEL = "What do you need?";

type Pipelines = Pick<FormsLists, "pipelines" | "leadPipelines">;

const tidy = (options: readonly string[] | null | undefined): string[] => [
  ...new Set((options ?? []).map((o) => o.trim()).filter(Boolean)),
];

/** The questions that can pick a pipeline. */
export const switchQuestions = (fields: readonly FormField[]): FormField[] => fields.filter((f) => f.type === "select");

/** The question of the rules, when the form still has it as a dropdown. */
export function switchQuestion(m: Pick<FormModel, "fields" | "routing">): FormField | undefined {
  return switchQuestions(m.fields).find((f) => f.key === m.routing?.field_key);
}

const questionName = (f: FormField | undefined): string => f?.label.trim() || "the question";

/** The pipelines that a form of this target can use, in order. */
export function pipelinesFor(target: string, lists: Pipelines): DealPipeline[] {
  return [...(target === "deal" ? lists.pipelines : (lists.leadPipelines ?? []))].sort((a, b) => a.position - b.position);
}

const ownPipeline = (m: FormModel): string | null => (m.target === "deal" ? m.deal_pipeline_id : m.lead_pipeline_id);

type Spot = Pick<RoutingRule, "pipeline_id" | "stage_id">;

/** A place in one pipeline: its first open stage for a Deal, and no stage for a Lead. */
export function spotIn(pipelineId: string, target: string, lists: Pipelines): Spot {
  if (target !== "deal") return { pipeline_id: pipelineId, stage_id: null };
  return { pipeline_id: pipelineId, stage_id: openStages(lists.pipelines.find((p) => p.id === pipelineId))[0]?.id ?? null };
}

/** Where a new rule starts: the place of the form, or the first pipeline. */
function firstSpot(m: FormModel, lists: Pipelines): Spot | null {
  const all = pipelinesFor(m.target, lists);
  const own = all.find((p) => p.id === ownPipeline(m));
  if (own) return m.target === "deal" && m.deal_stage_id ? { pipeline_id: own.id, stage_id: m.deal_stage_id } : spotIn(own.id, m.target, lists);
  const first = all.find((p) => p.is_default) ?? all[0];
  return first ? spotIn(first.id, m.target, lists) : null;
}

// ── Editing ────────────────────────────────────────────────────────────────

/** Rules on one question: each choice starts in the place of the form. Null when there is nothing to pick from. */
export function rulesOn(m: FormModel, key: string, lists: Pipelines): Routing | null {
  const field = switchQuestions(m.fields).find((f) => f.key === key);
  const spot = firstSpot(m, lists);
  if (!field || !spot) return null;
  const rules = tidy(field.options).slice(0, RULES_MAX).map((choice) => ({ choice, ...spot, owner_rule: null }));
  return rules.length ? { field_key: key, rules } : null;
}

/** Turn "Depends on an answer" on, with the first dropdown question. */
export function startRules(m: FormModel, lists: Pipelines): FormModel {
  const first = switchQuestions(m.fields)[0];
  return first ? { ...m, routing: rulesOn(m, first.key, lists) } : m;
}

/** Add a dropdown question, and let it pick the pipeline. */
export function addSwitchQuestion(m: FormModel, lists: Pipelines): FormModel {
  const field: FormField = { ...newField(m.fields), label: SWITCH_LABEL, type: "select", required: true, options: ["Option 1", "Option 2"] };
  const next = { ...m, fields: [...m.fields, field] };
  return { ...next, routing: rulesOn(next, field.key, lists) };
}

/** Change the rule of one choice. A null pipeline takes the rule away, so the choice goes to "Anything else". */
export function setRule(routing: Routing, choice: string, patch: Partial<RoutingRule> | null): Routing {
  if (patch === null) return { ...routing, rules: routing.rules.filter((r) => r.choice !== choice) };
  if (routing.rules.some((r) => r.choice === choice)) {
    return { ...routing, rules: routing.rules.map((r) => (r.choice === choice ? { ...r, ...patch } : r)) };
  }
  return { ...routing, rules: [...routing.rules, { choice, pipeline_id: "", stage_id: null, owner_rule: null, ...patch }] };
}

/** After a change of Lead or Deal: each rule keeps its choice and its owner, and starts in a pipeline of the new kind. */
export function retarget(m: FormModel, lists: Pipelines): FormModel {
  if (!m.routing) return m;
  const spot = firstSpot(m, lists);
  return { ...m, routing: spot ? { ...m.routing, rules: m.routing.rules.map((r) => ({ ...r, ...spot })) } : null };
}

/**
 * A change of one word of a choice takes its rule with it. `before` and `after`
 * are the form on each side of one edit, so a typed letter renames one choice.
 * Any other change of the choices leaves the rules, and `routingIssues` says
 * which rule has no choice.
 */
export function followChoices(before: FormModel, after: FormModel): FormModel {
  const routing = after.routing;
  if (!routing) return after;
  const was = tidy(switchQuestion({ ...before, routing })?.options);
  const now = tidy(switchQuestion(after)?.options);
  if (was.length !== now.length) return after;
  const at = was.flatMap((w, i) => (w === now[i] ? [] : [i]));
  if (at.length !== 1 || was.includes(now[at[0]])) return after;
  return { ...after, routing: { ...routing, rules: routing.rules.map((r) => (r.choice === was[at[0]] ? { ...r, choice: now[at[0]] } : r)) } };
}

// ── Reading ────────────────────────────────────────────────────────────────

export type RuleRow = { choice: string; rule: RoutingRule | null; gone: boolean };

/** One row for each choice of the question, then each rule whose choice is gone. */
export function ruleRows(m: Pick<FormModel, "fields" | "routing">): RuleRow[] {
  const routing = m.routing;
  if (!routing) return [];
  const choices = tidy(switchQuestion(m)?.options);
  const rule = (choice: string) => routing.rules.find((r) => r.choice === choice) ?? null;
  return [
    ...choices.map((choice) => ({ choice, rule: rule(choice), gone: false })),
    ...routing.rules.filter((r) => !choices.includes(r.choice)).map((r) => ({ choice: r.choice, rule: r, gone: true })),
  ];
}

export type RoutingIssue = Issue & { choice?: string };

/** What is wrong with the rules, in plain words. A save waits for each one. */
export function routingIssues(m: FormModel, lists: FormsLists): RoutingIssue[] {
  const routing = m.routing;
  if (!routing) return [];
  const out: RoutingIssue[] = [];
  const bad = (message: string, choice?: string) => out.push({ section: "routing", message, ...(choice === undefined ? {} : { choice }) });
  if (!switchQuestion(m)) {
    const field = m.fields.find((f) => f.key === routing.field_key);
    bad(
      field
        ? `"${questionName(field)}" is not a dropdown list any more. Pick another question, or choose One place.`
        : "The question that picks the pipeline is gone. Pick another question, or choose One place.",
    );
    return out;
  }
  if (routing.rules.length === 0) bad("Pick a pipeline for one choice or more, or choose One place.");
  if (routing.rules.length > RULES_MAX) bad(`A form has ${RULES_MAX} rules at most.`);
  const pipelines = pipelinesFor(m.target, lists);
  for (const { choice, rule, gone } of ruleRows(m)) {
    if (!rule) continue;
    if (gone) {
      bad(`The question has no choice "${choice}" any more. Remove this rule, or put the choice back.`, choice);
      continue;
    }
    const pipeline = pipelines.find((p) => p.id === rule.pipeline_id);
    if (!pipeline) bad(`The pipeline for "${choice}" is gone. Pick another one.`, choice);
    else if (m.target === "deal" && !openStages(pipeline).some((s) => s.id === rule.stage_id)) bad(`Pick the stage for "${choice}".`, choice);
    const owner = rule.owner_rule?.email;
    if (owner && !lists.owners.some((o) => o.email.toLowerCase() === owner.toLowerCase())) {
      bad(`The owner for "${choice}" is not a member any more. Pick another owner.`, choice);
    }
  }
  return out;
}

// ── The words ──────────────────────────────────────────────────────────────

function spotWords(target: string, pipelineId: string | null, stageId: string | null, lists: Pipelines): string {
  const pipeline = pipelinesFor(target, lists).find((p) => p.id === pipelineId);
  if (target !== "deal") return pipeline?.name ?? "your leads, with no pipeline";
  const stage = pipeline?.stages.find((s) => s.id === stageId);
  return `${pipeline?.name ?? "the pipeline"}, at ${stage?.name ?? "the first stage"}`;
}

const ownWords = (m: FormModel, lists: Pipelines): string =>
  spotWords(m.target, ownPipeline(m), m.target === "deal" ? m.deal_stage_id : null, lists);

/** Where new answers go: "Sales, at New enquiry". With rules, each choice with its place. */
export function placeWords(m: FormModel, lists: Pipelines): string {
  const rules = m.routing?.rules ?? [];
  if (!rules.length) return ownWords(m, lists);
  const each = rules.map((r) => `${spotWords(m.target, r.pipeline_id, r.stage_id, lists)} for "${r.choice}"`);
  return [...each, `${ownWords(m, lists)} for anything else`].join("; ");
}

/** The sentence under the rules. */
export function rulesSentence(m: FormModel, lists: Pipelines): string {
  const becomes = m.target === "deal" ? "Each submission finds or makes the contact and the company, then opens a Deal." : "Each submission becomes a Lead.";
  const each = (m.routing?.rules ?? []).map((r) => `"${r.choice}" goes to ${spotWords(m.target, r.pipeline_id, r.stage_id, lists)}.`);
  return [becomes, `The answer to "${questionName(switchQuestion(m))}" picks the place.`, ...each, `${ANYTHING_ELSE} goes to ${ownWords(m, lists)}.`].join(" ");
}

// ── The move of a form that is in use (WF-2a) ──────────────────────────────

const PLACE_KEYS = ["target", "lead_pipeline_id", "deal_pipeline_id", "deal_stage_id"] as const;

/** Does a save send new answers to another place? */
export function movesAnswers(model: FormModel, baseline: FormModel): boolean {
  return (
    PLACE_KEYS.some((k) => (model[k] ?? null) !== (baseline[k] ?? null)) ||
    JSON.stringify(model.routing ?? null) !== JSON.stringify(baseline.routing ?? null)
  );
}

/** Ask before a save that moves a form that is live, paused or has answers. */
export function asksBeforeMove(saved: Pick<Form, "status" | "submissions_total"> | null, model: FormModel, baseline: FormModel): boolean {
  const inUse = !!saved && (saved.status === "live" || saved.status === "paused" || (saved.status === "draft" && saved.submissions_total > 0));
  return inUse && isDirty(model, baseline) && movesAnswers(model, baseline);
}

/** The words of the confirm. The chat card says the same (`agents.py`, `_form_move_words`). */
export function moveWords(m: FormModel, lists: Pipelines, answers: number): string {
  const stay =
    answers === 0 ? "This form has no answers yet." : answers === 1 ? "The 1 answer you have stays where it is." : `The ${answers} answers you have stay where they are.`;
  return `New answers go to ${placeWords(m, lists)}. ${stay}`;
}
