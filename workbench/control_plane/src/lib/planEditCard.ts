/**
 * The edit card of a plan (WS-39 EM-5, `project_management_app.md` §13.10.7,
 * rules 4 and 5). The server half is
 * `packages/acb_skills/acb_skills/plan_edit_card.py`.
 *
 * With `PROJECTS_PLAN_VIEW_ORGS` on, the `confirmation_requested` event of
 * `propose_plan` carries `edit`: `{kind: "plan", project, milestones, tasks}`.
 * The card draws a form from it. The member changes, removes or adds a row, then
 * presses Create all. The answer is `APPROVE ` and the JSON `{"edit": {...}}`.
 *
 * What stays true (R7, fenced by `planEditCard.test.ts`):
 *
 * - The answer names no person, no project and no id. A row goes back by the key
 *   that the card gave it, and an added row has the key "".
 * - Work that exists (`fixed`) goes back as the card showed it.
 * - No change sends a plain `APPROVE`, as `taskEditCard.ts` does, so a late press
 *   still saves the plan of the card.
 * - The server refuses a value outside its limits AFTER the press, with nothing
 *   saved. So `planProblem` says it before the press.
 *
 * Pure, and in `lib/`, because `vitest.config.ts` runs in the node environment.
 */

import { cardKey } from "@/lib/cardFields";
import { TASK_EDIT_KEY, TASK_EDIT_PREFIX, isIsoDate, type TaskEditApproval } from "@/lib/taskEditCard";

/** The limits of the form. The server owns them, and the test reads `plan_edit_card.py`. */
export const MAX_MILESTONES = 10;
export const MAX_TASKS = 100;
export const MAX_CHECKS = 7;
export const NAME_MAX = 300;
export const TITLE_MAX = 300;
export const OUTCOME_MAX = 500;
export const CHECK_MAX = 300;

export interface PlanTaskEdit {
  /** The key of the card, or "" for a row that the member added. */
  key: string;
  title: string;
}

export interface PlanMilestoneEdit {
  key: string;
  name: string;
  /** `YYYY-MM-DD`, or "" for no date yet. */
  date: string;
  outcome: string;
  checks: string[];
  tasks: PlanTaskEdit[];
}

/** What the member can change. */
export interface PlanEdits {
  milestones: PlanMilestoneEdit[];
  /** The tasks in no milestone. */
  tasks: PlanTaskEdit[];
}

/** What the card event carries (`plan_edit_card.clean_plan_form`). */
export interface PlanEditForm {
  kind: "plan";
  project: string;
  values: PlanEdits;
  /** The keys of the work that exists. It is read-only on the card. */
  fixed: ReadonlySet<string>;
  /** The read-only line of a task, by its key: the owner, the dates, what it waits for. */
  facts: ReadonlyMap<string, string>;
}

const isObject = (x: unknown): x is Record<string, unknown> => !!x && typeof x === "object" && !Array.isArray(x);
const isText = (x: unknown): x is string => typeof x === "string";

function taskOf(raw: unknown): { row: PlanTaskEdit; fixed: boolean; facts: string } | null {
  if (!isObject(raw) || !isText(raw.key) || !raw.key || !isText(raw.title) || !isText(raw.facts) || typeof raw.fixed !== "boolean") return null;
  return { row: { key: raw.key, title: raw.title }, fixed: raw.fixed, facts: raw.facts };
}

/**
 * The form of a card event, or null for the plain card. An unknown shape gives
 * null, so the card shows its lines and Approve sends a plain APPROVE.
 */
export function planEditFromEvent(raw: unknown): PlanEditForm | null {
  if (!isObject(raw) || raw.kind !== "plan" || !isText(raw.project)) return null;
  if (!Array.isArray(raw.milestones) || !Array.isArray(raw.tasks)) return null;
  const fixed = new Set<string>();
  const facts = new Map<string, string>();
  const tasksOf = (rows: unknown[]): PlanTaskEdit[] | null => {
    const out: PlanTaskEdit[] = [];
    for (const r of rows) {
      const t = taskOf(r);
      if (!t) return null;
      if (t.fixed) fixed.add(t.row.key);
      if (t.facts) facts.set(t.row.key, t.facts);
      out.push(t.row);
    }
    return out;
  };
  const milestones: PlanMilestoneEdit[] = [];
  for (const m of raw.milestones) {
    if (!isObject(m) || !isText(m.key) || !m.key || !isText(m.name) || !isIsoDate(m.date) || !isText(m.outcome)) return null;
    if (!Array.isArray(m.checks) || !m.checks.every(isText) || !Array.isArray(m.tasks) || typeof m.fixed !== "boolean") return null;
    const tasks = tasksOf(m.tasks);
    if (!tasks) return null;
    if (m.fixed) fixed.add(m.key);
    milestones.push({ key: m.key, name: m.name, date: m.date, outcome: m.outcome, checks: [...m.checks], tasks });
  }
  const tasks = tasksOf(raw.tasks);
  if (!tasks) return null;
  return { kind: "plan", project: raw.project, values: { milestones, tasks }, fixed, facts };
}

/** True for the kept edits of a plan card, and false for a mail or a task card. */
export function isPlanEdits(x: unknown): x is PlanEdits {
  return isObject(x) && Array.isArray(x.milestones) && Array.isArray(x.tasks);
}

/** One text as the server takes it: one line, with no control character and no space at an end. */
const line = (text: string): string => text.replace(/[\s\p{Cc}]+/gu, " ").trim();

/** The plan that goes back: each text as one line, and no empty row that the member added. */
export function cleanPlan(edits: PlanEdits): PlanEdits {
  const tasks = (rows: PlanTaskEdit[]) =>
    rows.map((t) => ({ key: t.key, title: line(t.title) })).filter((t) => t.key || t.title);
  return {
    milestones: edits.milestones.map((m) => ({
      key: m.key, name: line(m.name), date: m.date, outcome: line(m.outcome),
      checks: m.checks.map(line).filter(Boolean), tasks: tasks(m.tasks),
    })),
    tasks: tasks(edits.tasks),
  };
}

/** True when the two plans say the same. An added row with no text is no change. */
export function samePlan(a: PlanEdits, b: PlanEdits): boolean {
  return JSON.stringify(cleanPlan(a)) === JSON.stringify(cleanPlan(b));
}

const chars = (text: string): number => Array.from(text).length;
const rowsOf = (p: PlanEdits): PlanTaskEdit[] => [...p.milestones.flatMap((m) => m.tasks), ...p.tasks];

/** Why the plan cannot be saved now, in the words of the member, or "". */
export function planProblem(form: PlanEditForm, edits: PlanEdits): string {
  const plan = cleanPlan(edits);
  for (const m of plan.milestones) {
    if (!m.name) return "Give the milestone a name.";
    if (chars(m.name) > NAME_MAX) return `A name has at most ${NAME_MAX} characters.`;
    if (!isIsoDate(m.date)) return "Give a full date, or clear it.";
    if (chars(m.outcome) > OUTCOME_MAX) return `An outcome has at most ${OUTCOME_MAX} characters.`;
    if (m.checks.length > MAX_CHECKS) return `A milestone holds at most ${MAX_CHECKS} checks.`;
    if (m.checks.some((c) => chars(c) > CHECK_MAX)) return `A check has at most ${CHECK_MAX} characters.`;
  }
  const rows = rowsOf(plan);
  if (rows.some((t) => !t.title)) return "Give each task a title, or remove the row.";
  if (rows.some((t) => chars(t.title) > TITLE_MAX)) return `A title has at most ${TITLE_MAX} characters.`;
  if (rows.length > MAX_TASKS) return `One plan holds at most ${MAX_TASKS} tasks.`;
  if (!rows.length && plan.milestones.every((m) => form.fixed.has(m.key))) return "The plan is empty. Add a task, or press Not now.";
  return "";
}

/** What Create all sends: a plain APPROVE when nothing changed, else the plan. */
export function planApproval(form: PlanEditForm, edits: PlanEdits): "APPROVE" | TaskEditApproval {
  if (samePlan(form.values, edits)) return "APPROVE";
  const plan = cleanPlan(edits);
  const edit = { kind: "plan", milestones: plan.milestones, tasks: plan.tasks };
  return `${TASK_EDIT_PREFIX}${JSON.stringify({ [TASK_EDIT_KEY]: edit })}` as TaskEditApproval;
}

/** The rows of the card that the form does not draw: who joins, the warnings, the capacity. */
export function withoutPlanRows<F extends { key: string }>(fields: readonly F[]): F[] {
  return fields.filter((f) => {
    const key = cardKey(f.key);
    return key !== "project" && key !== "task N" && !key.startsWith("milestone N");
  });
}

/** The one title of the card (the mock of EM-5). */
export const PLAN_CARD_TITLE = "Here is the plan. Change anything.";
export const PLAN_CARD_HINT = "Nothing is saved until you press Create all.";

/** The words of the receipt line. The member can change each name on the card, so it says the project only. */
export function planReceiptLabel(form: PlanEditForm): string {
  return `Plan for ${form.project}`;
}
