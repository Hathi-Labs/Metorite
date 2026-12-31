/**
 * The edit card of a plan (WS-39 EM-5, `project_management_app.md` §13.10.7,
 * rules 4 and 5). The server half is
 * `packages/acb_skills/acb_skills/plan_edit_card.py`.
 *
 * With `PROJECTS_PLAN_VIEW_ORGS` on, the `confirmation_requested` event of
 * `propose_plan` carries `edit`: `{kind: "plan", project, contract, milestones, tasks}`.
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
 * - The card shows each value that the press saves, and it cuts none.
 * - What the card says about a row goes when the member removes the row.
 * - The server refuses a value outside its limits AFTER the press, with nothing
 *   saved. So `planProblem` says it before the press.
 *
 * Pure, and in `lib/`, because `vitest.config.ts` runs in the node environment.
 */

import { STRANGER_KEY, addressesOf } from "@/lib/assigneeWarning";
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
/** The years that the plan door takes. */
export const DATE_MIN = "1900-01-01";
export const DATE_MAX = "2999-12-31";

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
  /** The project that the press writes to. The card always shows it. */
  project: string;
  /** False when the organization has no outcome and no checks. The card then shows no field for them. */
  contract: boolean;
  values: PlanEdits;
  /** The keys of the work that exists. It is read-only on the card. */
  fixed: ReadonlySet<string>;
  /** The read-only values of a task, by its key. */
  shown: ReadonlyMap<string, PlanTaskShown>;
}

export interface PlanTaskShown {
  /** One line: the owner, the dates, the hours. */
  facts: string;
  /** The whole text that the press saves, with its line breaks. */
  description: string;
  /** The address of the person, or "". */
  owner: string;
  /** The keys of the tasks that this one waits for. */
  after: string[];
}

const isObject = (x: unknown): x is Record<string, unknown> => !!x && typeof x === "object" && !Array.isArray(x);
const isText = (x: unknown): x is string => typeof x === "string";

function taskOf(raw: unknown): { row: PlanTaskEdit; fixed: boolean; shown: PlanTaskShown } | null {
  if (!isObject(raw) || !isText(raw.key) || !raw.key || !isText(raw.title) || typeof raw.fixed !== "boolean") return null;
  const { facts, description, owner, after } = raw;
  if (!isText(facts) || !isText(description) || !isText(owner) || !Array.isArray(after) || !after.every(isText)) return null;
  return { row: { key: raw.key, title: raw.title }, fixed: raw.fixed, shown: { facts, description, owner, after } };
}

/** A date that the plan door takes, or "" for none. */
const isPlanDate = (x: unknown): x is string => isIsoDate(x) && (x === "" || (x >= DATE_MIN && x <= DATE_MAX));

/**
 * The form of a card event, or null for the plain card. An unknown shape gives
 * null, so the card shows its lines and Approve sends a plain APPROVE.
 */
export function planEditFromEvent(raw: unknown): PlanEditForm | null {
  if (!isObject(raw) || raw.kind !== "plan" || !isText(raw.project) || !raw.project || typeof raw.contract !== "boolean") return null;
  if (!Array.isArray(raw.milestones) || !Array.isArray(raw.tasks)) return null;
  const fixed = new Set<string>();
  const shown = new Map<string, PlanTaskShown>();
  const tasksOf = (rows: unknown[]): PlanTaskEdit[] | null => {
    const out: PlanTaskEdit[] = [];
    for (const r of rows) {
      const t = taskOf(r);
      if (!t) return null;
      if (t.fixed) fixed.add(t.row.key);
      shown.set(t.row.key, t.shown);
      out.push(t.row);
    }
    return out;
  };
  const milestones: PlanMilestoneEdit[] = [];
  for (const m of raw.milestones) {
    if (!isObject(m) || !isText(m.key) || !m.key || !isText(m.name) || !isPlanDate(m.date) || !isText(m.outcome)) return null;
    if (!Array.isArray(m.checks) || !m.checks.every(isText) || !Array.isArray(m.tasks) || typeof m.fixed !== "boolean") return null;
    const tasks = tasksOf(m.tasks);
    if (!tasks) return null;
    if (m.fixed) fixed.add(m.key);
    milestones.push({ key: m.key, name: m.name, date: m.date, outcome: m.outcome, checks: [...m.checks], tasks });
  }
  const tasks = tasksOf(raw.tasks);
  if (!tasks) return null;
  return { kind: "plan", project: raw.project, contract: raw.contract, values: { milestones, tasks }, fixed, shown };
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

/**
 * One text for a compare with no case. The server uses `casefold`, which reads
 * "ß" as "ss", and `toLowerCase` alone does not. Each two texts that `casefold`
 * reads as one are one here too, so the card refuses first.
 */
const folded = (text: string): string => text.toLowerCase().toUpperCase();
const chars = (text: string): number => Array.from(text).length;
const rowsOf = (p: PlanEdits): PlanTaskEdit[] => [...p.milestones.flatMap((m) => m.tasks), ...p.tasks];

/** Why the plan cannot be saved now, in the words of the member, or "". */
export function planProblem(form: PlanEditForm, edits: PlanEdits): string {
  const plan = cleanPlan(edits);
  for (const m of plan.milestones) {
    if (!m.name) return "Give the milestone a name.";
    if (chars(m.name) > NAME_MAX) return `A name has at most ${NAME_MAX} characters.`;
    if (!isIsoDate(m.date)) return "Give a full date, or clear it.";
    if (!isPlanDate(m.date)) return `Give a date in the years ${DATE_MIN.slice(0, 4)} to ${DATE_MAX.slice(0, 4)}, or clear it.`;
    if (chars(m.outcome) > OUTCOME_MAX) return `An outcome has at most ${OUTCOME_MAX} characters.`;
    if (m.checks.length > MAX_CHECKS) return `A milestone holds at most ${MAX_CHECKS} checks.`;
    if (new Set(m.checks.map(folded)).size < m.checks.length) return "Two checks say the same. Change one, or remove it.";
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

/** The read-only line of a task now: its facts, and the names of the tasks that it still waits for. */
export function planFacts(form: PlanEditForm, edits: PlanEdits, key: string): string {
  const own = form.shown.get(key);
  if (!own) return "";
  const titles = new Map(rowsOf(edits).filter((t) => t.key).map((t) => [t.key, line(t.title)]));
  const waits = own.after.map((k) => titles.get(k)).filter(Boolean);
  return [own.facts, waits.length ? `waits for ${waits.join(", ")}` : ""].filter(Boolean).join(" · ");
}

/** The rows that name people. Each one follows the owners of the tasks that stay. */
const PEOPLE_ROWS = new Set(["joins the project", STRANGER_KEY, "cannot open the task"]);
/** What the server measured on the WHOLE plan. It is not true of a part of it. */
const PLAN_CHECK_ROWS = new Set(["check N", "dependency warnings", "capacity", "note"]);

function lostRow(form: PlanEditForm, edits: PlanEdits): boolean {
  const left = new Set(rowsOf(edits).map((t) => t.key));
  return rowsOf(form.values).some((t) => !left.has(t.key));
}

/**
 * The rows of the card that the form does not draw. The form draws the project
 * and the plan, so those go. A row of people names only the people who still
 * have a task. The checks of the hours and the order go with the first task
 * that the member removes.
 */
export function planCardRows<F extends { key: string; value: string; values?: string[] }>(
  fields: readonly F[], form: PlanEditForm, edits: PlanEdits,
): F[] {
  const lost = lostRow(form, edits);
  const people = new Set(rowsOf(edits).map((t) => form.shown.get(t.key)?.owner.trim().toLowerCase()).filter(Boolean));
  return fields.flatMap((f) => {
    const key = cardKey(f.key);
    if (key === "project" || key === "task N" || key.startsWith("milestone N")) return [];
    if (!lost) return [f];
    if (PLAN_CHECK_ROWS.has(key)) return [];
    if (!PEOPLE_ROWS.has(key)) return [f];
    const named = (f.values ?? [f.value]).flatMap(addressesOf);
    const kept = named.filter((a) => people.has(a.toLowerCase()));
    if (!kept.length) return [];
    return kept.length === named.length ? [f] : [{ ...f, value: `«${kept.join(", ")}»`, values: undefined }];
  });
}

/** True when the card had checks of the hours or the order, and a removed task took them off. */
export function planChecksGone(fields: readonly { key: string }[], form: PlanEditForm, edits: PlanEdits): boolean {
  return lostRow(form, edits) && fields.some((f) => PLAN_CHECK_ROWS.has(cardKey(f.key)));
}

/** The words for it. */
export const PLAN_CHECKS_GONE = "You removed a task, so the checks of the hours and the order do not show.";

/** The one title of the card (the mock of EM-5). */
export const PLAN_CARD_TITLE = "Here is the plan. Change anything.";
export const PLAN_CARD_HINT = "Nothing is saved until you press Create all.";

/** The words of the receipt line. The member can change each name on the card, so it says the project only. */
export function planReceiptLabel(form: PlanEditForm): string {
  return `Plan for ${form.project}`;
}
