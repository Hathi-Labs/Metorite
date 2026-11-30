/**
 * Projects · file import — the wizard's pure logic (WS-41 I-4).
 *
 * Spec: `project-docs/specs/project_import.md` §7.7 · decision D80.
 *
 * Everything the dialog decides that does not need React lives here, so it is
 * tested in node (`importFlow.test.ts`). The SERVER plans; this module only
 * reads the plan, keeps the admin's edits, and says what to show. It computes
 * no count of its own: a wizard that recounted the file could disagree with
 * the writer.
 */

import type { SelectOption } from "@/components/ui/SelectButton";
import type { Access } from "@/lib/access";
import { hasCapability } from "@/lib/access";
import { personDisplayName } from "@/lib/personName";
import { productName } from "@/lib/brand";

/** The permission every import route checks (gateway `imports.IMPORT_PERMISSION`). */
export const IMPORT_PERMISSION = "admin:access:manage";

/**
 * The flag. ⚠️ Only the LITERAL `process.env.NEXT_PUBLIC_PROJECTS_IMPORT` is
 * inlined into the browser bundle, so the default reads it literally and a
 * test passes an explicit `env` instead. `publicFlags.test.ts` fences it.
 */
export function importEnabled(env?: Record<string, string | undefined>): boolean {
  const raw = env ? env.NEXT_PUBLIC_PROJECTS_IMPORT : process.env.NEXT_PUBLIC_PROJECTS_IMPORT;
  return ["1", "true", "on", "yes"].includes(String(raw ?? "").trim().toLowerCase());
}

/**
 * Show the entry? A courtesy only: the gateway refuses anybody without the
 * permission. Hidden until access has loaded, so it never flashes.
 */
export function canImport(access: Access, loading: boolean): boolean {
  return !loading && hasCapability(access, IMPORT_PERMISSION);
}

/**
 * The Next proxy in front of the gateway buffers a request body up to 10 MB
 * and cuts the rest with only a log warning (`experimental.proxyClientMaxBodySize`).
 * So the client refuses anything larger, with a reason, instead of sending a
 * truncated file. 9.5 MB leaves room for the multipart envelope, and holds
 * about 20,000 ClickUp tasks — the server's own limit for one run.
 */
export const MAX_UPLOAD_BYTES = Math.floor(9.5 * 1024 * 1024);
export const MAX_FILES = 5;

export function uploadProblem(files: readonly { name: string; size: number }[]): string | null {
  if (files.length === 0) return "Choose the ClickUp export file.";
  if (files.length > MAX_FILES) return `Choose at most ${MAX_FILES} files.`;
  const total = files.reduce((sum, f) => sum + f.size, 0);
  if (total > MAX_UPLOAD_BYTES) {
    return (
      `These files come to ${megabytes(total)}. One import takes at most ` +
      `${megabytes(MAX_UPLOAD_BYTES)}. Export one space at a time and import each.`
    );
  }
  const wrong = files.find((f) => !/\.csv$/i.test(f.name));
  if (wrong) return `${wrong.name} is not a CSV file. ClickUp's workspace export is a CSV.`;
  return null;
}

export function megabytes(bytes: number): string {
  return `${(bytes / (1024 * 1024)).toFixed(1)} MB`;
}

// ── the server's shapes (gateway `imports.run_view`, `importer/plan.build_plan`) ──

export type RunState = "uploaded" | "planned" | "applying" | "done" | "failed" | "discarded";
export type Stage = "backlog" | "todo" | "in_progress" | "done" | "cancelled";

export interface PlanPerson {
  ref: string;
  display_name: string;
  email: string | null;
  tasks: number;
  comments: number;
  proposed: string | null;
  match: "email" | "name" | "ambiguous" | null;
  member: string | null;
}

export interface PlanStatus {
  name: string;
  tasks: number;
  lists: number;
  /** The stage the rules propose for this source name. */
  proposed: Stage;
  category: Stage;
  /** The Metorite status it lands in. */
  becomes: string;
  /** I-10: the status the rules propose. Absent on a run planned before I-10. */
  proposed_name?: string;
  /** I-10: `becomes` is a status of the target set, so its stage is fixed. */
  existing?: boolean;
  /**
   * I-10b: no lane, synonym, stage rule or earlier record gave the stage, so
   * the plan only guessed it. Absent before I-10b, which means false.
   */
  guessed?: boolean;
}

/** One status of the set an import writes into (I-10, §6.3). */
export interface TargetStatus {
  name: string;
  category: Stage;
}

export interface PlanWarning {
  code: string;
  message: string;
  count: number;
}

export interface PlanLoss {
  what: string;
  why: string;
}

/** One source Space, Folder or List, with the admin's choice (I-8). */
export interface PlanTreeNode {
  ref: string;
  kind: "space" | "folder" | "project";
  name: string;
  parent_ref: string | null;
  tasks: number;
  becomes?: string;
  skip?: boolean;
  skipped?: boolean;
}

/** A column the importer does not read, and what the file holds in it (I-8). */
export interface PlanColumn {
  name: string;
  tasks: number;
  samples: string[];
  choice: ColumnChoice;
}

export type ColumnChoice = "skip" | "description";
export interface ContainerChoice {
  name?: string | null;
  skip?: boolean;
}

export interface ImportPlan {
  summary: {
    tasks: number;
    subtasks: number;
    spaces: number;
    folders: number;
    projects: number;
    people: number;
    comments: number;
    rows_read: number;
  };
  warnings: PlanWarning[];
  losses: PlanLoss[];
  people: PlanPerson[];
  /**
   * Every member the people step may choose, in full (`plan._members`).
   * Absent on a run planned before 2026-10-09.
   */
  members?: { email: string; name: string }[];
  statuses: PlanStatus[];
  /**
   * I-10: the set the statuses land in, in its own order — the seed of a new
   * space, or the set of the existing space. Absent before I-10.
   */
  target_statuses?: TargetStatus[];
  /**
   * The names of the target set's intake lanes. No import target takes one:
   * it becomes "<name> (imported)" (§6.3, the I-10 review P1-b).
   */
  reserved_statuses?: string[];
  closed_tasks: number;
  completed_at_estimated: number;
  done_status_added: number;
  skip: { written_by_old_importer: number; total: number };
  to_update: number;
  existing_comments_checked?: number;
  to_write: { tasks: number; comments: number };
  /** I-8. Absent on a run planned before I-8. */
  tree?: PlanTreeNode[];
  columns?: PlanColumn[];
  skipped_by_choice?: { containers: number; tasks: number };
  target: { kind: "new_space" | "existing"; name: string | null; project_id: string | null };
  grant: string;
  errors: string[];
  ready: boolean;
  inherited_from?: string | null;
  /** The earlier run's mapping still holds, so the writer reuses its spaces. */
  continues?: boolean;
}

export interface ImportMapping {
  people: Record<string, string | null>;
  statuses: Record<string, { category: Stage; name?: string | null }>;
  target: { kind: "new_space" | "existing"; name?: string | null; project_id?: string | null };
  grant: string;
  columns?: Record<string, ColumnChoice>;
  containers?: Record<string, ContainerChoice>;
}

export interface ImportReport {
  created?: { spaces?: number; folders?: number; projects?: number; reused?: number };
  tasks_written?: number;
  tasks_updated?: number;
  tasks_unchanged?: number;
  conflicts_kept?: number;
  tasks_skipped?: number;
  tasks_moved?: number;
  comments_written?: number;
  completed_at_estimated?: number;
  done_status_added?: number;
  lanes_added?: number;
  tags_dropped?: number;
  people_unassigned?: number;
  space_ids?: string[];
  error?: string;
}

export interface ImportRun {
  id: string;
  source: string;
  state: RunState;
  created_by: string;
  created_at: string | null;
  files: { name: string; bytes: number }[];
  mapping: ImportMapping;
  plan: ImportPlan;
  progress?: { cursor?: number } | null;
  report?: ImportReport | null;
  /** Until when "Discard this import" is offered (§6.9), or null. */
  discard_until?: string | null;
  /** The server's answer to "offer Discard now?". */
  discardable?: boolean;
}

// ── discard (I-6) ────────────────────────────────────────────────────────────

/** What a discard removed, from `import_discard.discard_written_run`. */
export interface DiscardCounts {
  nodes?: number;
  spaces?: number;
  tasks?: number;
  comments_elsewhere?: number;
  updates_kept?: number;
}

/** One row of `GET /projects/import/runs`. */
export interface ImportRunSummary {
  id: string;
  source: string;
  state: RunState;
  created_by: string;
  created_at: string | null;
  finished_at: string | null;
  summary: ImportPlan["summary"] | null;
  tasks_written: number;
  discarded: DiscardCounts | null;
  discard_until: string | null;
  discardable: boolean;
}

/** A 409 from the discard route: what stops it, by name. */
export interface DiscardRefusal {
  message: string;
  blocking: { id: string; title: string }[];
}

/** Read the route's `{message, blocking}` detail, or null for any other shape. */
export function discardRefusal(detail: unknown): DiscardRefusal | null {
  if (!detail || typeof detail !== "object" || Array.isArray(detail)) return null;
  const { message, blocking } = detail as { message?: unknown; blocking?: unknown };
  if (typeof message !== "string") return null;
  const rows = Array.isArray(blocking) ? blocking : [];
  return {
    message,
    blocking: rows
      .filter((b): b is { id: string; title?: string } => typeof (b as { id?: unknown })?.id === "string")
      .map((b) => ({ id: b.id, title: String(b.title ?? "") })),
  };
}

/** What the discard did, in the admin's words. */
export function discardLines(counts: DiscardCounts | null | undefined): string[] {
  const c = counts ?? {};
  const out: string[] = [];
  const removed = [plural(c.spaces, "space"), plural(c.tasks, "task")].filter(Boolean);
  if (removed.length) out.push(`Removed ${removed.join(" and ")}.`);
  const others = (c.nodes ?? 0) - (c.spaces ?? 0);
  if (others > 0) out.push(`Removed ${plural(others, "folder or list", "folders and lists")} it created.`);
  if (c.comments_elsewhere)
    out.push(`Removed ${plural(c.comments_elsewhere, "comment")} it added to tasks an earlier import made.`);
  if (c.updates_kept)
    out.push(`${plural(c.updates_kept, "update")} to tasks an earlier import made stay. The earlier values are not kept.`);
  if (!out.length) out.push("The import had written nothing, so nothing was removed.");
  return out;
}

const STATE_LABEL: Record<RunState, string> = {
  uploaded: "Not started",
  planned: "Not started",
  applying: "Running",
  done: "Done",
  failed: "Stopped",
  discarded: "Discarded",
};

/** A run in the list: when, how much, and where it stands. */
export function runLine(run: ImportRunSummary): { when: string; what: string; state: string } {
  const at = run.finished_at ?? run.created_at;
  const when = at ? new Date(at).toLocaleString(undefined, { dateStyle: "medium", timeStyle: "short" }) : "";
  if (run.state === "discarded") {
    const removed = run.discarded?.tasks;
    return { when, what: removed ? `Removed ${plural(removed, "task")}` : "Nothing was written", state: STATE_LABEL.discarded };
  }
  const tasks = run.state === "done" || run.state === "failed" ? run.tasks_written : run.summary?.tasks ?? 0;
  const what = run.state === "done" || run.state === "failed" ? `${plural(tasks, "new task") || "No new tasks"}` : `${plural(tasks, "task")} in the file`;
  return { when, what, state: STATE_LABEL[run.state] ?? run.state };
}

// ── the wizard ───────────────────────────────────────────────────────────────

export type Step = "upload" | "review" | "tree" | "map" | "run";
export const STEPS: readonly { id: Step; label: string }[] = [
  { id: "upload", label: "Upload" },
  { id: "review", label: "Review" },
  { id: "tree", label: "Spaces" },
  { id: "map", label: "Map" },
  { id: "run", label: "Import" },
];

export function isTerminal(state: RunState | undefined): boolean {
  return state === "done" || state === "failed" || state === "discarded";
}

/** The poll interval. It backs off after a failed poll, and never stops. */
export const POLL_MS = 1500;
export function pollDelay(misses: number): number {
  return Math.min(POLL_MS * 2 ** Math.max(0, misses), 30_000);
}

/**
 * The gateway treats a writer whose heartbeat is older than 120 s as dead,
 * and `POST …/apply` then resumes it (§7.3). The wizard offers "Resume" a
 * little after that. On a live writer the server refuses with 409.
 */
export const STALL_MS = 150_000;
export function isStalled(run: ImportRun | null, lastMoveAt: number, now: number): boolean {
  return run?.state === "applying" && now - lastMoveAt > STALL_MS;
}

/**
 * Keep the run when the dialog opens again? Yes while it writes, and once
 * more after it ends if the admin has not seen its report. Otherwise start
 * a fresh wizard.
 */
export function keepOnReopen(run: ImportRun | null, reportSeen: boolean): boolean {
  if (!run) return false;
  if (run.state === "applying") return true;
  return (run.state === "done" || run.state === "failed") && !reportSeen;
}

/** The I-8 choices the wizard holds beside people and stages. */
export interface WizardChoices {
  grant?: string;
  /** Source status name → the Metorite status it becomes (I-10). */
  statusNames?: Record<string, string>;
  containers?: Record<string, ContainerChoice>;
  columns?: Record<string, ColumnChoice>;
}

/** The mapping the admin's edits make, starting from what the plan shows. */
export function mappingFrom(
  run: ImportRun,
  people: Record<string, string | null>,
  stages: Record<string, Stage>,
  target: ImportMapping["target"],
  choices: WizardChoices = {},
): ImportMapping {
  // I-10: every row sends the status it becomes, by name, so a later import
  // that continues this tree keeps the same names (§6.3).
  const statuses: ImportMapping["statuses"] = {};
  const resolved = resolveStatuses(
    run.plan.statuses,
    run.plan.target_statuses ?? [],
    choices.statusNames ?? {},
    stages,
    run.plan.reserved_statuses ?? [],
  );
  for (const row of resolved) statuses[row.source] = { category: row.stage, name: row.target };
  // A row the admin left on the proposal is NOT saved, so a later import
  // proposes again. Saving "unassigned" for everyone with no member made the
  // next upload keep them unassigned even after they joined People (I-9).
  const chosen: Record<string, string | null> = {};
  for (const person of run.plan.people) {
    const value = person.ref in people ? people[person.ref] : person.member;
    if (person.ref in people || value !== person.proposed) chosen[person.ref] = value;
  }
  // Only refs the file holds: an earlier run's choice for a List that has
  // since gone has no control on screen to clear it (the I-8 review).
  const inFile = new Set((run.plan.tree ?? []).map((n) => n.ref));
  const containers: Record<string, ContainerChoice> = {};
  for (const [ref, choice] of Object.entries(choices.containers ?? run.mapping?.containers ?? {})) {
    const name = cleanName(choice.name ?? "") || null;
    if (inFile.has(ref) && (choice.skip || name)) containers[ref] = { name, skip: Boolean(choice.skip) };
  }
  const columns: Record<string, ColumnChoice> = {};
  for (const [col, how] of Object.entries(choices.columns ?? run.mapping?.columns ?? {})) {
    if (how === "description") columns[col] = how;
  }
  return {
    people: chosen,
    statuses,
    target,
    grant: choices.grant || run.mapping?.grant || "org",
    columns,
    containers,
  };
}

/** Spaces collapsed, as the gateway's validators do. */
export function cleanName(raw: string): string {
  return raw.split(/\s+/).filter(Boolean).join(" ");
}

// ── the tree step (I-8) ──────────────────────────────────────────────────────

export interface TreeRow extends PlanTreeNode {
  depth: number;
  /** Left out by its own skip. */
  skipSelf: boolean;
  /** Left out because a space or folder above it is. */
  skipInherited: boolean;
  /** The name it lands with. */
  shownName: string;
}

/**
 * The source tree in reading order, parents first, with the admin's choices.
 * It mirrors the gateway's `skipped_containers`, which stays the authority:
 * the plan the server answers is what the Import button acts on.
 */
export function importTreeRows(tree: readonly PlanTreeNode[], choices: Record<string, ContainerChoice>): TreeRow[] {
  const children = new Map<string | null, PlanTreeNode[]>();
  const refs = new Set(tree.map((n) => n.ref));
  for (const node of tree) {
    const parent = node.parent_ref && refs.has(node.parent_ref) ? node.parent_ref : null;
    children.set(parent, [...(children.get(parent) ?? []), node]);
  }
  const out: TreeRow[] = [];
  const walk = (parent: string | null, depth: number, inherited: boolean) => {
    for (const node of children.get(parent) ?? []) {
      const choice = choices[node.ref];
      const skipSelf = Boolean(choice?.skip);
      out.push({
        ...node,
        depth,
        skipSelf,
        skipInherited: inherited,
        shownName: cleanName(choice?.name ?? "") || node.name,
      });
      walk(node.ref, depth + 1, inherited || skipSelf);
    }
  };
  walk(null, 0, false);
  return out;
}

/** What the tree step's footer says: the lists and tasks that will land. */
export function treeTotals(rows: readonly TreeRow[]): { lists: number; skippedLists: number; tasks: number } {
  let lists = 0;
  let skippedLists = 0;
  let tasks = 0;
  for (const row of rows) {
    if (row.kind !== "project") continue;
    if (row.skipSelf || row.skipInherited) skippedLists += 1;
    else {
      lists += 1;
      tasks += row.tasks;
    }
  }
  return { lists, skippedLists, tasks };
}

// ── statuses: a target for each, and the summary (I-10, §6.3, §7.7) ─────────

/** Stage order inside one status set, as the gateway's `layout.STAGE_ORDER`. */
export const STAGE_ORDER: readonly Stage[] = ["backlog", "todo", "in_progress", "done", "cancelled"];

/** What one ClickUp status becomes, with the admin's edits applied. */
export interface ResolvedStatus {
  /** The ClickUp status name. */
  source: string;
  /** The Metorite status it lands in. */
  target: string;
  stage: Stage;
  /** The target set holds this status, so its stage is fixed. */
  existing: boolean;
  /**
   * I-10b: the stage is the plan's guess, and the admin has not picked one.
   * The mark clears when the admin picks a stage for the row.
   */
  guessed: boolean;
}

const fold = (name: string) => cleanName(name).toLowerCase();
/** What a target takes when an intake lane holds its name (`plan.IMPORTED`). */
export const IMPORTED = " (imported)";

/**
 * Each row's target, as the gateway's `plan._statuses` decides it: the
 * admin's chosen status, else the plan's. A name the target set holds,
 * without case, IS that status, with its spelling and its stage.
 */
export function resolveStatuses(
  statuses: readonly PlanStatus[],
  targetSet: readonly TargetStatus[],
  names: Record<string, string>,
  stages: Record<string, Stage>,
  reserved: readonly string[] = [],
  /**
   * The rows whose stage the admin PICKED in the stage picker (I-10b build
   * rule 1). Only a pick clears the "Guessed" mark. A stage the wizard seeds
   * by itself, for example to keep a merge in one stage, does not.
   */
  picked: Readonly<Record<string, boolean>> = {},
): ResolvedStatus[] {
  const held = new Map(targetSet.map((t) => [fold(t.name), t]));
  const pen = new Set(reserved.map(fold));
  return statuses.map((s) => {
    let target = cleanName(names[s.name] ?? "") || s.becomes || s.name;
    // The gateway's `plan.off_the_pen`: an intake lane's name is taken, and
    // no import task lands in that lane (§6.3, the I-10 review P1-b).
    if (pen.has(fold(target)) && !held.has(fold(target))) target = `${target.slice(0, 64 - IMPORTED.length)}${IMPORTED}`;
    const hit = held.get(fold(target));
    if (hit) return { source: s.name, target: hit.name, stage: hit.category, existing: true, guessed: false };
    return {
      source: s.name,
      target,
      stage: stages[s.name] ?? s.category,
      existing: false,
      guessed: Boolean(s.guessed) && !picked[s.name],
    };
  });
}

/** What one "Becomes" choice changes in the wizard's state. */
export interface TargetChoice {
  /** The status the row becomes. */
  name: string;
  /** The row shows a name box: the admin chose "New status…". */
  creating: boolean;
  /**
   * A stage to seed, or undefined to keep the row's own. Seeded only to join
   * a status another row adds, so the merge holds one stage. It is NOT a
   * pick, so it never clears the "Guessed" mark (the PR #803 review, P2-1).
   */
  stage?: Stage;
}

/** The pure half of the "Becomes" picker's `onChange`. */
export function targetChoice(
  status: PlanStatus,
  value: string,
  resolved: readonly ResolvedStatus[],
): TargetChoice {
  if (value === NEW_STATUS) return { name: newStatusName(status.name), creating: true };
  const name = value.slice(targetValue("").length);
  const other = resolved.find(
    (r) => !r.existing && r.source !== status.name && fold(r.target) === fold(name),
  );
  return { name, creating: false, stage: other?.stage };
}

/** One Map row: the plan's row and what it resolves to, paired by name. */
export interface StatusRowPair {
  status: PlanStatus;
  row: ResolvedStatus;
}

/**
 * The Map rows in the order they show (I-10b build rule 7): a row whose
 * stage needs a check goes first, and the rest keep the plan's order. Each
 * plan row pairs with its resolved row by `source`, NEVER by index, so the
 * sort cannot give a row another row's target.
 */
export function orderedStatusRows(
  statuses: readonly PlanStatus[],
  resolved: readonly ResolvedStatus[],
): StatusRowPair[] {
  const bySource = new Map(resolved.map((r) => [r.source, r]));
  const pairs = statuses.flatMap((status) => {
    const row = bySource.get(status.name);
    return row ? [{ status, row }] : [];
  });
  // ⚠️ On the PLAN's `guessed`, which never changes while the step is open.
  // On the live mark, a row jumped away the moment the admin picked its
  // stage, and the next click landed on another row (PR #803, P2-2).
  return pairs
    .map((pair, i) => ({ pair, i }))
    .sort((a, b) => Number(Boolean(b.pair.status.guessed)) - Number(Boolean(a.pair.status.guessed)) || a.i - b.i)
    .map(({ pair }) => pair);
}

/**
 * Source status name → the OTHER source names that land in the same Metorite
 * status. Names compare without case, as the gateway merges them.
 */
export function statusMerges(resolved: readonly ResolvedStatus[]): Record<string, string[]> {
  const groups = new Map<string, string[]>();
  for (const r of resolved) groups.set(fold(r.target), [...(groups.get(fold(r.target)) ?? []), r.source]);
  const out: Record<string, string[]> = {};
  for (const r of resolved) out[r.source] = (groups.get(fold(r.target)) ?? []).filter((n) => n !== r.source);
  return out;
}

/**
 * The statuses whose merge partners land with another stage. Only a NEW
 * status can clash, because an existing one gives every row its own stage.
 * The gateway refuses such a plan, so the row says how to fix it.
 */
export function stageClashes(resolved: readonly ResolvedStatus[], merges: Record<string, string[]>): Set<string> {
  const stageOf = new Map(resolved.map((r) => [r.source, r.stage]));
  const out = new Set<string>();
  for (const r of resolved) {
    if ((merges[r.source] ?? []).some((other) => stageOf.get(other) !== r.stage)) out.add(r.source);
  }
  return out;
}

/**
 * The I-8 merge mark: the statuses that share a target with a status the
 * rules put in ANOTHER stage. Nothing is wrong, but some tasks change stage,
 * so the row says so.
 */
export function stageShifts(statuses: readonly PlanStatus[], merges: Record<string, string[]>): Set<string> {
  const proposed = new Map(statuses.map((s) => [s.name, s.proposed]));
  const out = new Set<string>();
  for (const s of statuses) {
    if ((merges[s.name] ?? []).some((other) => proposed.get(other) !== s.proposed)) out.add(s.name);
  }
  return out;
}

/** One chip of the summary: a status the import lands tasks in. */
export interface SummaryChip {
  name: string;
  stage: Stage;
  /** The import adds this status. */
  isNew: boolean;
  /**
   * A lane of the target set that no ClickUp status lands in. It is still in
   * the set after the import, so the board shows it, plainly (PR #803, P2-3).
   */
  unused?: boolean;
}

export interface StatusSummary {
  /** "Your 10 ClickUp statuses become 6 statuses in Fracktal." */
  line: string;
  /** In stage order: the target set's order first, then first sight. */
  chips: SummaryChip[];
  /** One line per merge: "Closed, done and completed become Done." */
  merges: string[];
  /**
   * I-10b: the summary is a small board. All five stages, in the order of
   * the Settings screen, each with the statuses the set will hold: the
   * targets, and the lanes of the target set that no row hits (`unused`).
   * So the board equals what Settings shows later. A stage with nothing in
   * it is a stage the set truly lacks.
   */
  stages: { stage: Stage; chips: SummaryChip[] }[];
  /** I-10b: how many rows hold a guessed stage, and the line that says so. */
  guesses: number;
  check: string | null;
}

/**
 * The summary the Statuses section opens on (§7.7): show the result, and
 * hide the work. `where` names the space, or is null when there are several.
 */
export function statusSummary(
  resolved: readonly ResolvedStatus[],
  targetSet: readonly TargetStatus[],
  where: string | null,
): StatusSummary {
  const setIndex = new Map(targetSet.map((t, i) => [fold(t.name), i]));
  const byTarget = new Map<string, { chip: SummaryChip; sources: string[]; seen: number }>();
  resolved.forEach((r, i) => {
    const key = fold(r.target);
    const found = byTarget.get(key);
    if (found) found.sources.push(r.source);
    else byTarget.set(key, { chip: { name: r.target, stage: r.stage, isNew: !r.existing }, sources: [r.source], seen: i });
  });
  const rank = (key: string, seen: number) => setIndex.get(key) ?? targetSet.length + seen;
  const ordered = [...byTarget.entries()].sort(
    ([ka, a], [kb, b]) =>
      STAGE_ORDER.indexOf(a.chip.stage) - STAGE_ORDER.indexOf(b.chip.stage) || rank(ka, a.seen) - rank(kb, b.seen),
  );
  const from = resolved.length;
  const to = ordered.length;
  const line =
    `Your ${from} ClickUp ${from === 1 ? "status becomes" : "statuses become"} ` +
    `${to} ${to === 1 ? "status" : "statuses"}${where ? ` in ${where}` : ""}.`;
  const merges = ordered
    .filter(([, g]) => g.sources.length > 1)
    .map(([, g]) => {
      const text = `${joinWords(g.sources)} become ${g.chip.name}.`;
      return text.charAt(0).toUpperCase() + text.slice(1);
    });
  const chips = ordered.map(([, g]) => g.chip);
  // The board holds the whole resulting set: the targets, and every lane of
  // the target set that no row hits, in the set's own order (PR #803, P2-3).
  const board = [
    ...ordered.map(([key, g]) => ({ chip: g.chip, rank: rank(key, g.seen) })),
    ...targetSet
      .filter((t) => !byTarget.has(fold(t.name)))
      .map((t) => ({
        chip: { name: t.name, stage: t.category, isNew: false, unused: true },
        rank: setIndex.get(fold(t.name)) ?? 0,
      })),
  ].sort((a, b) => a.rank - b.rank);
  const guesses = resolved.filter((r) => r.guessed).length;
  const check = guesses
    ? `${guesses} ${guesses === 1 ? "status needs" : "statuses need"} a check: the stage is a guess. ` +
      "Open Review mapping to choose it."
    : null;
  return {
    line,
    chips,
    merges,
    stages: STAGE_ORDER.map((stage) => ({
      stage,
      chips: board.filter(({ chip }) => chip.stage === stage).map(({ chip }) => chip),
    })),
    guesses,
    check,
  };
}

/** "a", "a and b", "a, b and c". */
function joinWords(words: readonly string[]): string {
  if (words.length < 2) return words.join("");
  return `${words.slice(0, -1).join(", ")} and ${words[words.length - 1]}`;
}

/** The "Becomes" picker's value for a target, and for "New status…". */
export const NEW_STATUS = "__new_status__";
export const targetValue = (name: string) => `t:${name}`;
export const GROUP_IN_SPACE = "In this space";
export const GROUP_ADDED = "Added by this import";

/**
 * The options of one row's "Becomes" picker (§7.7), in three groups: the
 * statuses of the target set, the new statuses the rows make, and "New
 * status…", which opens a name box and a stage picker in the row.
 */
export function becomesOptions(
  resolved: readonly ResolvedStatus[],
  targetSet: readonly TargetStatus[],
  stageLabel: (stage: Stage) => string,
): SelectOption[] {
  const out: SelectOption[] = targetSet.map((t) => ({
    value: targetValue(t.name),
    label: t.name,
    hint: stageLabel(t.category),
    group: GROUP_IN_SPACE,
  }));
  const seen = new Set<string>();
  for (const r of resolved) {
    if (r.existing || seen.has(fold(r.target))) continue;
    seen.add(fold(r.target));
    out.push({ value: targetValue(r.target), label: r.target, hint: stageLabel(r.stage), group: GROUP_ADDED });
  }
  out.push({ value: NEW_STATUS, label: "New status…" });
  return out;
}

/** The name a new status starts with: the ClickUp name, with a capital. */
export function newStatusName(source: string): string {
  const name = cleanName(source).slice(0, 64);
  return name.charAt(0).toUpperCase() + name.slice(1);
}

// ── who can see a new space (§5.3) ───────────────────────────────────────────

export const GRANT_ORG = "org";
export function grantOptions(groups: readonly { slug: string; display_name?: string | null }[]): SelectOption[] {
  return [
    { value: GRANT_ORG, label: "Everyone in the organization" },
    ...groups.map((g) => ({ value: `group:${g.slug}`, label: g.display_name || g.slug, hint: "Only this group" })),
  ];
}

/**
 * Tasks written so far, out of the tasks to go through. The cursor counts
 * every task the writer has looked at: written, updated or skipped.
 */
export function progressOf(run: ImportRun | null): { done: number; total: number; percent: number } {
  const total = run?.plan?.summary?.tasks ?? 0;
  const done = Math.min(run?.progress?.cursor ?? 0, total);
  if (run?.state === "done") return { done: total, total, percent: 100 };
  return { done, total, percent: total ? Math.floor((done / total) * 100) : 0 };
}

/**
 * What the review step says about an earlier import of the same workspace,
 * or null when there is none. The server decides (`imports._continues`, the writer's own rule).
 */
export function continuationNote(plan: ImportPlan): string | null {
  // The writer can continue a run by the same file alone, with no task it
  // wrote and so no inherited mapping. `continues` is the truth either way.
  if (plan.continues) {
    const start = plan.inherited_from ? " It starts from that import's choices." : "";
    return (
      `This export continues an earlier import.${start} It goes into the same spaces. ` +
      "A space or list renamed in ClickUp since then is created again."
    );
  }
  if (!plan.inherited_from) return null;
  return (
    "This export continues an earlier import, but it cannot go into the earlier spaces. " +
    "The destination or the access changed, or those spaces were moved or archived. It starts a new tree."
  );
}

/**
 * Stop once before the apply? Yes when the saved mapping breaks a continuation
 * the admin was told about: the re-plan says a new tree, and the admin has not
 * seen that yet. The second "Import" goes ahead.
 */
export function mustConfirmNewTree(plan: ImportPlan, confirmed: boolean): boolean {
  return Boolean(plan.inherited_from) && !plan.continues && !confirmed;
}

/**
 * What the People step says when people in the file have no member. The
 * gap closes later: add them to People, upload the same export again, and
 * the tasks nobody has touched get their people (`layout._fills_a_gap`).
 */
export function unmatchedPeopleNote(people: readonly PlanPerson[], chosen: Record<string, string | null>): string | null {
  const open = people.filter((p) => !(p.ref in chosen ? chosen[p.ref] : p.member));
  if (!open.length) return null;
  const tasks = open.reduce((sum, p) => sum + p.tasks, 0);
  return (
    `${open.length} of ${people.length} people have no member here, so ${tasks.toLocaleString()} ` +
    `${tasks === 1 ? "assignment waits" : "assignments wait"}. Add them in People, then upload the same export ` +
    "again: their tasks are assigned, unless a member has changed them."
  );
}

/**
 * The choices for one person on the people step: "Leave unassigned", then
 * every member. The list comes from the plan, which holds the same set the
 * server accepts. `fallback` serves a run planned before the plan carried it.
 * A member chosen earlier who has left the list stays visible, so the
 * control never shows a value it cannot name.
 */
export function memberOptions(
  plan: Pick<ImportPlan, "members"> | null | undefined,
  fallback: readonly SelectOption[],
  person: Pick<PlanPerson, "member">,
  unassigned: string,
): SelectOption[] {
  const listed: SelectOption[] = plan?.members
    ? plan.members.map((m) => ({ value: m.email, label: personDisplayName(m.name, m.email), hint: m.email }))
    : [...fallback];
  const options: SelectOption[] = [{ value: unassigned, label: "Leave unassigned" }, ...listed];
  if (person.member && !options.some((o) => o.value === person.member)) {
    options.push({ value: person.member, label: person.member });
  }
  return options;
}

/** How the people step says where a proposal came from. */
export function matchLabel(person: PlanPerson): string {
  if (person.match === "email") return "Matched by email";
  if (person.match === "name") return "Matched by name";
  if (person.match === "ambiguous") return "Two members share this name";
  return person.email ? "No member with this email" : "No member with this name";
}

/** One line per report number worth saying, in the admin's words. */
export function reportLines(
  report: ImportReport | null | undefined,
  skipped?: ImportPlan["skipped_by_choice"],
): string[] {
  if (!report) return [];
  const out: string[] = [];
  const created = report.created ?? {};
  const made = [
    plural(created.spaces, "space"),
    plural(created.folders, "folder"),
    plural(created.projects, "project"),
  ].filter(Boolean);
  if (made.length) out.push(`Created ${made.join(", ")}.`);
  if (created.reused) out.push(`Continued in ${created.reused.toLocaleString()} spaces, folders and lists from the earlier import.`);
  if (report.tasks_written) out.push(`Wrote ${plural(report.tasks_written, "new task")}.`);
  if (report.tasks_updated) out.push(`Updated ${plural(report.tasks_updated, "task")} that changed in ClickUp.`);
  if (report.tasks_unchanged) out.push(`${plural(report.tasks_unchanged, "task")} had not changed.`);
  if (report.conflicts_kept)
    out.push(`Kept ${plural(report.conflicts_kept, "edit")} made in ${productName()} over ClickUp's change.`);
  if (report.comments_written) out.push(`Added ${plural(report.comments_written, "comment")}.`);
  if (report.completed_at_estimated)
    out.push(`Estimated the completion date of ${plural(report.completed_at_estimated, "closed task")}.`);
  // I-10: D79 counts the status SETS that gained a Done, one per space, or
  // per list that an earlier import gave a set of its own.
  if (report.done_status_added)
    out.push(
      `Added a Done status to ${plural(report.done_status_added, "space or list", "spaces and lists")}.`,
    );
  if (report.lanes_added)
    out.push(
      `Added ${plural(report.lanes_added, "status")} to spaces and lists that were already in ${productName()}.`,
    );
  if (report.tasks_skipped)
    out.push(`Skipped ${plural(report.tasks_skipped, "task")} the earlier ClickUp connector wrote.`);
  if (report.tasks_moved) out.push(`${plural(report.tasks_moved, "task")} had moved, and kept status and people.`);
  if (report.tags_dropped) out.push(`Dropped ${plural(report.tags_dropped, "tag")} over the tag limits.`);
  if (report.people_unassigned)
    out.push(
      `${plural(report.people_unassigned, "person")} had no member, so their tasks are unassigned. ` +
        "Add them in People and upload the same export again to assign them.",
    );
  // I-8: what the admin unticked is not a loss, but it is not in Metorite either.
  if (skipped?.tasks) out.push(`Left out ${plural(skipped.tasks, "task")} in the spaces and lists you unticked.`);
  return out;
}

function plural(n: number | undefined, noun: string, many?: string): string {
  if (!n) return "";
  const word =
    n === 1
      ? noun
      : many
        ? many
      : noun === "person"
        ? "people"
        : noun.endsWith("y")
          ? `${noun.slice(0, -1)}ies`
          : noun.endsWith("s")
            ? `${noun}es`
            : `${noun}s`;
  return `${n.toLocaleString()} ${word}`;
}
