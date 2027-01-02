/**
 * toolSteps — one readable line for each step an agent takes.
 *
 * The chat's working trail (`ThinkingContainer`) draws one row per tool call.
 * A row used to read "Edited Create Task" or "Used Task Detail": the tool's
 * code name, title-cased, behind a verb guessed from a regex. The owner asked
 * for the trail the way a person would say it (2026-10-05): "Read file
 * outputs/…", "Ran a script in the sandbox", "Asked Email assistant",
 * "Created a task", "Wrote report.md".
 *
 * This module is that vocabulary, and the ONLY place a tool name becomes a
 * sentence. `ThinkingContainer` is its one renderer, and every chat surface
 * draws through it: `/chat`, the Projects rail, the Tasks rail and the email
 * rail. So the words are the same everywhere, with no second copy to drift.
 *
 * It only RE-WORDS what the stream already carries. The arguments it reads
 * (a path, a command, an agent name, a query) are the same ones the trail
 * showed before, from the same `ToolEvent`. There is no new data path.
 *
 * Fence: `toolSteps.test.ts`.
 */

import type { ToolEvent } from "@/components/MarkdownMessage";
import { agentName } from "@/lib/agentName";
import { memberText } from "@/lib/memberWords";
import { milestoneFlagOn } from "@/lib/planFlag";
import { isComputeRunTool, isTerminalCodeTool, parseRunResult, runFailed } from "@/lib/computeRun";
import { askedLabel, askedResult, callFailed, couldNotLabel, describeStudioStep, didNotLabel, notApproved, rulesFirst, type StudioCheckView, type StudioFileChange } from "@/lib/studio/studioSteps";

/** What a step does. Drives the icon on the trail's axis. */
export type StepKind = "read" | "edit" | "search" | "run" | "delegate" | "think" | "other";

/** Where a step is. `error` on the wire is `failed` on screen. */
export type StepStatus = "running" | "done" | "failed";

export interface ToolStep {
  kind: StepKind;
  status: StepStatus;
  /** The sentence: "Ran a script in the sandbox", "Created a task". */
  label: string;
  /**
   * What the step acted on, when it is short enough to read on one line: a
   * file path, a command's first line, a query. Absent when the label
   * already says it ("Asked Email assistant", "Wrote report.md").
   */
  target?: string;
  /**
   * The agent that a hand-off asked, by its name in words ("Email
   * assistant"), never its slug. The row draws it as a chip. The label ends
   * with the same words, so a header that shows only the label still names
   * the agent.
   */
  agent?: string;
  /**
   * What the step asked for, in full: the task that a hand-off gave its
   * agent. The row draws it under the label, wrapped, and clamps a long one
   * behind a "Show more" toggle. It is never cut.
   */
  description?: string;
  /** The argument keys that the label and the description already show. The
   *  detail does not show them again. */
  shownKeys?: string[];
  /**
   * The step opens into a mini terminal (SBX-UX1). `python` shows the script
   * with Python marks, and `shell` shows a command. The row stays closed
   * until the member opens it, also while it runs ({@link startsOpen}).
   */
  terminal?: "python" | "shell";
  /** A Studio code save: the files it wrote, for the code blocks of the detail. */
  files?: StudioFileChange[];
  /** A Studio check of the screens: the lines of its terminal box. */
  check?: StudioCheckView;
  /** The detail holds nothing raw: it draws no argument list, and no tool output. */
  plain?: true;
}

/** The longest target drawn on the one-line row. The detail shows the rest. */
export const TARGET_CAP = 120;

/** The most output a step's detail draws. The stream itself caps a result at
 *  2,000 characters, but streamed partial output accumulates without a cap. */
export const OUTPUT_CAP = 4000;

/** The most of a command a script step's detail draws. A running row opens
 *  by itself, and a model can pass a whole script as the command. */
export const COMMAND_CAP = 2000;

type Verb = readonly [running: string, done: string];

/** One verb, two tenses. The trail shows the first while the step runs. */
const V = {
  read: ["Reading", "Read"],
  wrote: ["Writing", "Wrote"],
  edit: ["Editing", "Edited"],
  ran: ["Running", "Ran"],
  ask: ["Asking", "Asked"],
  search: ["Searching", "Searched"],
  create: ["Creating", "Created"],
  update: ["Updating", "Updated"],
  delete: ["Deleting", "Deleted"],
  archive: ["Archiving", "Archived"],
  restore: ["Restoring", "Restored"],
  move: ["Moving", "Moved"],
  merge: ["Merging", "Merged"],
  link: ["Linking", "Linked"],
  unlink: ["Unlinking", "Unlinked"],
  assign: ["Assigning", "Assigned"],
  complete: ["Completing", "Completed"],
  defer: ["Deferring", "Deferred"],
  watch: ["Watching", "Watched"],
  comment: ["Commenting on", "Commented on"],
  list: ["Listing", "Listed"],
  draw: ["Drawing", "Drew"],
  save: ["Saving", "Saved"],
  set: ["Setting", "Set"],
  add: ["Adding", "Added"],
  startOf: ["Starting", "Started"],
  closeOf: ["Closing", "Closed"],
  check: ["Checking", "Checked"],
  plan: ["Planning", "Planned"],
  capture: ["Capturing", "Captured"],
  triage: ["Triaging", "Triaged"],
  revert: ["Reverting", "Reverted"],
  open: ["Opening", "Opened"],
  find: ["Looking for", "Looked for"],
  rank: ["Ranking", "Ranked"],
  build: ["Building", "Built"],
  mark: ["Marking", "Marked"],
  recall: ["Recalling", "Recalled"],
  remember: ["Remembering", "Remembered"],
  use: ["Using", "Used"],
  remove: ["Removing", "Removed"],
  change: ["Changing", "Changed"],
  undo: ["Undoing", "Undid"],
  review: ["Reviewing", "Reviewed"],
} as const satisfies Record<string, Verb>;

/**
 * Steps whose words cannot be derived from the name: a noun-only name
 * (`task_detail`), a noun-first name (`report_save`), or a name whose object
 * reads badly as written (`people_for`). Keys are the BARE tool name.
 *
 * Unknown names fall through to {@link fromVerbFirstName}, and then to the
 * generic "Used <name>" row, so a new tool still draws — only less well.
 */
const NAMED: Record<string, { kind: StepKind; verb: Verb; object: string }> = {
  // ── Platform tools (every agent) ─────────────────────────────────────────
  manage_todo_list: { kind: "think", verb: V.update, object: "the plan" },
  save_memory: { kind: "edit", verb: V.save, object: "a memory" },
  remember: { kind: "edit", verb: V.remember, object: "a fact" },
  recall_timeline: { kind: "search", verb: V.recall, object: "earlier notes" },
  ask_questions: { kind: "other", verb: V.ask, object: "you a question" },
  ask_user: { kind: "other", verb: V.ask, object: "you a question" },
  request_confirmation: { kind: "other", verb: V.ask, object: "you to confirm" },
  emit_generative_ui: { kind: "other", verb: V.draw, object: "a card" },
  request_network_access: { kind: "other", verb: V.ask, object: "for network access" },
  web_search: { kind: "search", verb: V.search, object: "the web" },
  // Two platform tools whose one argument is a `task`, and which are not an
  // agent of the registry. Named here, so the specialist rung below never
  // reads them as "Asked Code task" (review round 1).
  code_task: { kind: "other", verb: V.ran, object: "a coding task" },
  spawn_copilot_agent: { kind: "delegate", verb: V.ask, object: "a Copilot agent" },
  // ── Assistant profile (WS-63): plain words, never the tool name ──────────
  profile_remember: { kind: "edit", verb: V.save, object: "to your profile" },
  profile_forget: { kind: "edit", verb: V.remove, object: "from your profile" },
  profile_set: { kind: "edit", verb: V.change, object: "how I answer" },
  profile_alias: { kind: "edit", verb: V.change, object: "a name for a person" },
  profile_undo: { kind: "edit", verb: V.undo, object: "your last profile change" },
  profile_interview: { kind: "other", verb: V.update, object: "your get-to-know-me list" },
  // ── Projects (skill-projects): the reads ─────────────────────────────────
  projects_tree: { kind: "read", verb: V.read, object: "the project tree" },
  project_summary: { kind: "read", verb: V.read, object: "a project summary" },
  task_detail: { kind: "read", verb: V.read, object: "a task" },
  my_work: { kind: "read", verb: V.read, object: "your work" },
  my_task: { kind: "read", verb: V.read, object: "your task" },
  my_contexts: { kind: "read", verb: V.read, object: "your contexts" },
  my_led_projects: { kind: "read", verb: V.read, object: "the projects you lead" },
  my_areas: { kind: "read", verb: V.read, object: "your areas" },
  people_for: { kind: "search", verb: V.find, object: "who could take it" },
  vocabulary: { kind: "read", verb: V.read, object: "the project's vocabulary" },
  calendar: { kind: "read", verb: V.read, object: "the calendar" },
  intake_queue: { kind: "read", verb: V.read, object: "the intake queue" },
  notifications: { kind: "read", verb: V.read, object: "notifications" },
  watchers: { kind: "read", verb: V.read, object: "the watchers" },
  project_access: { kind: "read", verb: V.read, object: "who may see a project" },
  project_authorities: { kind: "read", verb: V.read, object: "the authority pages of a project" },
  list_project_updates: { kind: "read", verb: V.read, object: "the updates of a project" },
  project_history: { kind: "read", verb: V.read, object: "the history of a project" },
  find_deleted_work: { kind: "read", verb: V.read, object: "deleted projects and tasks" },
  list_cycles: { kind: "read", verb: V.read, object: "the cycles of a project" },
  cycle_detail: { kind: "read", verb: V.read, object: "a cycle" },
  // WS-39 TPL-1a: the templates of the organization.
  list_templates: { kind: "read", verb: V.read, object: "the project templates" },
  // WS-39 TPL-1a repair (P2-e): the generic label read "Saved an as template".
  save_as_template: { kind: "edit", verb: V.save, object: "a project as a template" },
  create_project_from_template: { kind: "edit", verb: V.create, object: "a project from a template" },
  my_decisions: { kind: "read", verb: V.read, object: "the decisions that wait for you" },
  // SW-43c: the derived words would read "Changed an agent answer".
  change_agent_answer: { kind: "edit", verb: V.change, object: "your answer to an agent" },
  // SW-18c: the derived words would read "Approved an agent work".
  approve_agent_work: { kind: "edit", verb: V.review, object: "the agent's work" },
  project_views: { kind: "read", verb: V.read, object: "the saved views" },
  recurrence: { kind: "read", verb: V.read, object: "a repeat rule" },
  team_capacity: { kind: "read", verb: V.read, object: "the team's capacity" },
  fit_for_task: { kind: "search", verb: V.rank, object: "who fits a task" },
  rebalance: { kind: "search", verb: V.find, object: "a fairer split" },
  task_dataset: { kind: "search", verb: V.build, object: "a table of tasks" },
  status_report: { kind: "edit", verb: V.wrote, object: "a status report" },
  open_in_app: { kind: "other", verb: V.open, object: "it in the app" },
  show_view: { kind: "other", verb: V.open, object: "a view of the board" },
  analytics_stuck: { kind: "search", verb: V.check, object: "what is stuck" },
  analytics_load: { kind: "search", verb: V.check, object: "who holds the work" },
  analytics_throughput: { kind: "search", verb: V.check, object: "the throughput" },
  analytics_finished: { kind: "search", verb: V.check, object: "what finished" },
  analytics_outlook: { kind: "search", verb: V.check, object: "the outlook" },
  report_list: { kind: "read", verb: V.list, object: "the saved reports" },
  report_render: { kind: "read", verb: V.read, object: "a saved report" },
  report_save: { kind: "edit", verb: V.save, object: "a report" },
  report_delete: { kind: "edit", verb: V.delete, object: "a report" },
  propose_plan: { kind: "think", verb: V.plan, object: "a project" },
  // WS-46 P13: several new tasks in one project, as one batch.
  create_tasks: { kind: "edit", verb: V.add, object: "tasks to a project" },
  // H-273: several new tags or types, as one batch.
  create_tags: { kind: "edit", verb: V.add, object: "tags to a project" },
  create_types: { kind: "edit", verb: V.add, object: "task types to a project" },
  // 2026-10-18: several tasks filed into their projects, one card.
  file_tasks: { kind: "edit", verb: V.move, object: "tasks into their projects" },
  // 2026-10-19: several links between tasks, one card.
  link_tasks_batch: { kind: "edit", verb: V.link, object: "tasks" },
  // WS-PJP PJP-4: several edits, a different change for each task, one card.
  update_tasks: { kind: "edit", verb: V.update, object: "tasks" },
  // SP-8a: the contract of an epic, one card.
  set_epic_contract: { kind: "edit", verb: V.save, object: "an epic contract" },
  // WS-SF SF-7a: the GitHub repository of a project, one card.
  set_project_github_repo: { kind: "edit", verb: V.set, object: "the GitHub repository" },
  mark_notifications_read: { kind: "edit", verb: V.mark, object: "notifications read" },
  set_my_overlay: { kind: "edit", verb: V.update, object: "your view of a task" },
  set_status_set: { kind: "edit", verb: V.update, object: "the statuses" },
  bulk_update: { kind: "edit", verb: V.update, object: "tasks in bulk" },
  revert_activity: { kind: "edit", verb: V.revert, object: "a change" },
  unarchive_task: { kind: "edit", verb: V.restore, object: "a task" },
  unarchive_project: { kind: "edit", verb: V.restore, object: "a project" },
  delete_project: { kind: "edit", verb: V.delete, object: "a project" },
  delete_task: { kind: "edit", verb: V.delete, object: "a task" },
  edit_comment: { kind: "edit", verb: V.edit, object: "a comment" },
  comment: { kind: "edit", verb: V.comment, object: "a task" },
  post_project_update: { kind: "edit", verb: V.wrote, object: "a project update" },
  delete_project_update: { kind: "edit", verb: V.delete, object: "a project update" },
  create_cycle: { kind: "edit", verb: V.create, object: "a cycle" },
  plan_cycle: { kind: "edit", verb: V.edit, object: "the tasks of a cycle" },
  start_cycle: { kind: "edit", verb: V.startOf, object: "a cycle" },
  close_cycle: { kind: "edit", verb: V.closeOf, object: "a cycle" },
  assign: { kind: "edit", verb: V.assign, object: "a task" },
  complete: { kind: "edit", verb: V.complete, object: "a task" },
  defer: { kind: "edit", verb: V.defer, object: "a task" },
  watch: { kind: "edit", verb: V.watch, object: "a task" },
  // ── Home and the shell (PAR-8b, task 3903, `acb_skills/home_tools.py`) ─────
  // Noun-first names. The derived words would read "Used home read".
  home_read: { kind: "read", verb: V.read, object: "your Home page" },
  home_card: { kind: "edit", verb: V.update, object: "a Home card" },
  home_prefs: { kind: "edit", verb: V.save, object: "a Home setting" },
  home_layout: { kind: "edit", verb: V.set, object: "the default sidebar" },
  home_test_push: { kind: "run", verb: V.check, object: "your notifications" },
  reach_get_preferences: { kind: "read", verb: V.read, object: "your notification settings" },
  whatsapp_team: { kind: "read", verb: V.read, object: "who linked WhatsApp" },
  invite_to_whatsapp: { kind: "edit", verb: V.save, object: "the WhatsApp invites" },
  reach_set_preferences: { kind: "edit", verb: V.save, object: "your notification settings" },
  pause_nudges: { kind: "edit", verb: V.set, object: "the pause of your nudges" },
  // ── AI Studio (the `studio` pack) ─────────────────────────────────────────
  // STB-6a and STU-E4b: a noun-first name. The derived words would read "Used studio workflow read".
  studio_workflow_read: { kind: "read", verb: V.read, object: "a workflow" },
  // PAR-8a (task 3903): the other acts of the Workflows app, noun-first names too.
  studio_workflow_runs: { kind: "read", verb: V.read, object: "the runs of a workflow" },
  studio_workflow_check: { kind: "read", verb: V.check, object: "a workflow" },
  studio_workflow_catalog: { kind: "read", verb: V.read, object: "the parts of a workflow" },
  studio_workflow_run: { kind: "edit", verb: V.ran, object: "a workflow" },
  studio_workflow_save: { kind: "edit", verb: V.save, object: "a workflow" },
  studio_workflow_build: { kind: "edit", verb: V.build, object: "a workflow" },
  studio_workflow_module: { kind: "edit", verb: V.save, object: "a code module" },
  // ── The rest of the Studio tools: a sentence for each, never "Used studio …" ──
  studio_validate: { kind: "think", verb: V.check, object: "the app" },
  studio_outline: { kind: "read", verb: V.read, object: "the outline of the app" },
  studio_skill_list: { kind: "read", verb: V.list, object: "the skills" },
  studio_skill_save: { kind: "edit", verb: V.save, object: "a skill" },
  studio_skill_state: { kind: "edit", verb: V.change, object: "the state of a skill" },
  studio_skill_repair: { kind: "edit", verb: V.update, object: "a skill" },
  studio_skill_undo: { kind: "edit", verb: V.undo, object: "a skill change" },
  studio_skill_share: { kind: "edit", verb: V.change, object: "who can use a skill" },
  studio_publish: { kind: "edit", verb: V.update, object: "the live version of the app" },
  studio_delete_package: { kind: "edit", verb: V.delete, object: "an app" },
  studio_template_list: { kind: "read", verb: V.list, object: "the app templates" },
  studio_create_from_template: { kind: "edit", verb: V.create, object: "an app from a template" },
  studio_package_get: { kind: "read", verb: V.read, object: "the app" },
  studio_record_list: { kind: "read", verb: V.list, object: "the records of the app" },
  studio_record_create: { kind: "edit", verb: V.add, object: "a record" },
  studio_record_update: { kind: "edit", verb: V.update, object: "a record" },
  studio_record_delete: { kind: "edit", verb: V.delete, object: "a record" },
  studio_app_read: { kind: "read", verb: V.read, object: "the app" },
  studio_request_approval: { kind: "other", verb: V.ask, object: "for approval of the app" },
  studio_list_approvals: { kind: "read", verb: V.list, object: "the approvals" },
  studio_approve: { kind: "other", verb: V.complete, object: "an approval" },
  studio_reject: { kind: "other", verb: V.complete, object: "a rejection" },
  studio_install_package: { kind: "edit", verb: V.add, object: "the app to your workspace" },
  studio_connection_ask: { kind: "other", verb: V.ask, object: "you to connect an account" },
  studio_workflow_publish: { kind: "edit", verb: V.update, object: "the live version of a workflow" },
  studio_workflow_live: { kind: "edit", verb: V.change, object: "if a workflow runs" },
  // CH-TEAM-2d-1 (task 6314): the level of one channel post step.
  studio_workflow_post_level: { kind: "edit", verb: V.change, object: "the level of a post step" },
  studio_view_manage: { kind: "edit", verb: V.change, object: "a view of the app" },
  studio_check_look: { kind: "run", verb: V.check, object: "how the app looks" },
  studio_logo: { kind: "edit", verb: V.create, object: "the app logo" },
  studio_image: { kind: "edit", verb: V.create, object: "a graphic of the app" },
  // PAR-9 (task 3950): the Custom Apps of the App Workshop, noun-first names too.
  custom_app_read: { kind: "read", verb: V.read, object: "a custom app" },
  custom_app_save: { kind: "edit", verb: V.save, object: "a custom app" },
  custom_app_files: { kind: "edit", verb: V.change, object: "the files of a custom app" },
  custom_app_publish: { kind: "edit", verb: V.update, object: "the live version of a custom app" },
  custom_app_share: { kind: "edit", verb: V.change, object: "who can open a custom app" },
  custom_app_data: { kind: "edit", verb: V.change, object: "the stored data of a custom app" },
  // ── The build in the chat turn (SBX-21c, `agent_sandbox.md` §12.11) ──────
  // The member copy names no tool and never says "sandbox" (D233). The derived
  // words would read "Building tool" and "Running tool".
  build_tool: { kind: "other", verb: V.build, object: "the steps for your request" },
  run_tool: { kind: "other", verb: V.ran, object: "the steps for your request" },
};

/** First word of a verb-first name → its verb and its step kind. */
const VERB_FIRST: Record<string, { kind: StepKind; verb: Verb }> = {
  create: { kind: "edit", verb: V.create },
  add: { kind: "edit", verb: V.add },
  update: { kind: "edit", verb: V.update },
  edit: { kind: "edit", verb: V.edit },
  delete: { kind: "edit", verb: V.delete },
  archive: { kind: "edit", verb: V.archive },
  move: { kind: "edit", verb: V.move },
  merge: { kind: "edit", verb: V.merge },
  link: { kind: "edit", verb: V.link },
  unlink: { kind: "edit", verb: V.unlink },
  set: { kind: "edit", verb: V.set },
  save: { kind: "edit", verb: V.save },
  capture: { kind: "edit", verb: V.capture },
  triage: { kind: "edit", verb: V.triage },
  render: { kind: "other", verb: V.draw },
  list: { kind: "read", verb: V.list },
  find: { kind: "search", verb: V.search },
  get: { kind: "read", verb: V.read },
  read: { kind: "read", verb: V.read },
  search: { kind: "search", verb: V.search },
};

/** "a task", "an intake item", "tasks" — the article a plain noun needs. */
function withArticle(noun: string): string {
  if (/s$/.test(noun)) return noun;
  return /^[aeiou]/i.test(noun) ? `an ${noun}` : `a ${noun}`;
}

/** `create_personal_task` → "Created a personal task". */
function fromVerbFirstName(bare: string): { kind: StepKind; verb: Verb; object: string } | null {
  const [first, ...rest] = bare.split("_");
  const known = VERB_FIRST[first];
  if (!known || rest.length === 0) return null;
  const noun = rest.join(" ");
  // `render_*` draws a thing. `find_*`, `list_*` and `search_*` act on a set,
  // so the noun takes no article there.
  const object = first === "find" || first === "list" || first === "search"
    ? noun
    : withArticle(noun);
  return { ...known, object };
}

/**
 * Is this a read that Metorite knows by its name? A tool that the table does not hold, and that does
 * not start with a read verb, is not: `sqlite_write_query` only reads like a search. A name with "and"
 * or "or" can also write (`find_and_replace`).
 */
export function isKnownRead(bare: string): boolean {
  if (/_(and|or)_/.test(bare)) return false;
  if (/^(read_file|view_file|get_file|open_file|list_dir|list_directory|list_files|fetch_page|fetch_url|web_fetch)$/.test(bare)) return true;
  const kind = (NAMED[bare] ?? fromVerbFirstName(bare))?.kind;
  return kind === "read" || kind === "search";
}

/** The header of a group in which every step is a profile write (WS-63 PZ-11). */
export const PROFILE_GROUP_LABEL = "Updated your profile";

/** True when a group holds two steps or more and each one is a `profile_*` tool. */
export function isProfileGroup(events: ReadonlyArray<{ name: string }>): boolean {
  return events.length > 1 && events.every((e) => bareToolName(e.name).startsWith("profile_"));
}

/** The bare tool name. A runtime may prefix it (`skill_projects.create_task`,
 *  `projects__create_task`); the trail keys on what the tool IS. */
export function bareToolName(name: string): string {
  const lower = name.trim().toLowerCase();
  const dotted = lower.split(/[.:/]/).pop() ?? lower;
  return dotted.replace(/^.*__/, "");
}

/** `outputs/reports/q3/report.md` → `…/q3/report.md`. */
export function shortPath(path: string): string {
  const parts = path.split(/[\\/]/).filter(Boolean);
  const short = parts.slice(-2).join("/");
  return short.length < path.length ? `…/${short}` : short;
}

function baseName(path: string): string {
  return path.split(/[\\/]/).filter(Boolean).pop() ?? path;
}

function str(v: unknown): string | null {
  return typeof v === "string" && v.trim() ? v.trim() : null;
}

/** The script or command in the arguments, or null. Never a guess. */
export function scriptOf(args: Record<string, unknown> | undefined): string | null {
  const a = args ?? {};
  return str(a.code) ?? str(a.script) ?? str(a.command) ?? str(a.cmd);
}

/**
 * The terminal view of a build, run or code tool (SBX-UX1): `python` when the
 * call holds `code`, `shell` for another script, and `shell` for a result with
 * no script. Null when the call holds neither, so it draws as before.
 */
function terminalOf(
  args: Record<string, unknown> | undefined,
  result: string | undefined,
): "python" | "shell" | null {
  if (str((args ?? {}).code)) return "python";
  if (scriptOf(args)) return "shell";
  return result && result.trim() ? "shell" : null;
}

/**
 * Does the step's row open by itself? A terminal step never does, also while
 * it runs: the member opens it with a click (owner, SBX-UX1). Any other step
 * opens while it runs, and closes when it is done.
 */
export function startsOpen(event: Pick<ToolEvent, "name" | "args" | "status" | "subAgentName" | "result" | "mcp">): boolean {
  if (event.status !== "running") return false;
  return !describeToolStep(event).terminal;
}

/**
 * Did the call fail, for the header of the trail? An error on the wire does.
 * So does a code run that the step row reads as failed: a refusal, a
 * non-zero exit, a time-out or a memory stop. The header and the row agree.
 */
export function eventFailed(event: Pick<ToolEvent, "name" | "args" | "status" | "subAgentName" | "result" | "mcp">): boolean {
  if (event.status === "error") return true;
  const bare = bareToolName(event.name);
  return event.status === "done" && (isComputeRunTool(bare) || bare.startsWith("studio_"))
    && describeToolStep(event).status === "failed";
}

/** The command a shell step ran, as one string. */
export function commandOf(args: Record<string, unknown> | undefined, name: string): string {
  const a = args ?? {};
  const direct = str(a.command) ?? str(a.cmd) ?? str(a.fullCommandText)
    ?? str(a.full_command_text) ?? str(a.script) ?? str(a.code);
  if (direct) return direct;
  const argv = a.argv ?? a.args ?? a.arguments;
  if (Array.isArray(argv) && argv.length > 0) return argv.join(" ");
  const first = Object.values(a).find((v) => typeof v === "string" && v.length > 0);
  if (typeof first === "string") return first.slice(0, TARGET_CAP);
  return name.replace(/_/g, " ");
}

function pathOf(args: Record<string, unknown> | undefined): string | null {
  const a = args ?? {};
  return str(a.path) ?? str(a.filePath) ?? str(a.file) ?? str(a.file_path)
    ?? str(a.filename) ?? str(a.target) ?? str(a.destination);
}

function oneLine(text: string): string {
  const first = text.split(/\r?\n/).find((l) => l.trim()) ?? text;
  const line = first.trim();
  return line.length > TARGET_CAP ? `${line.slice(0, TARGET_CAP - 1)}…` : line;
}

/** Is this step a shell or script run? The detail then draws a terminal. */
export function isRunStep(name: string): boolean {
  const bare = bareToolName(name);
  return /^(run_command|run_script|run_skill_script|bash|shell|exec|execute|terminal|run_in_terminal|powershell)/.test(bare)
    || /(^|_)(bash|shell|terminal|command)(_|$)/.test(bare);
}

/** Is this step a hand-off to another agent? */
export function isDelegateStep(name: string): boolean {
  const bare = bareToolName(name);
  return /^call_agent(_background)?$/.test(bare) || /delegate|spawn_agent|ask_agent/.test(bare);
}

/** The keys a hand-off names its agent with, in the order they are read. */
const AGENT_KEYS = ["agent_name", "agent", "name"] as const;

/** The keys a hand-off gives its task in. `call_agent` sends `message`, and
 *  an orchestrator specialist tool sends `task` (`orchestrator/agents.py`). */
const TASK_KEYS = ["message", "task", "prompt", "instructions"] as const;

/**
 * Is this step the orchestrator asking a specialist agent through the
 * agent's own tool? The orchestrator gives each agent a tool named for it
 * (`email_assistant`), whose one argument is the `task`
 * (`_load_specialist_agents_as_tools`). So a tool that no other rung knows,
 * with a sentence as its only argument `task`, is a hand-off. A sub-agent
 * name on the event says so directly.
 */
function isSpecialistCall(event: Pick<ToolEvent, "args" | "subAgentName">): boolean {
  if (str(event.subAgentName)) return true;
  const keys = Object.keys(event.args ?? {});
  const task = event.args?.task;
  return keys.length === 1 && keys[0] === "task" && typeof task === "string" && /\s/.test(task.trim());
}

/** A hand-off as a step: "Asked Email assistant", and the task it gave. */
function delegateStep(
  status: StepStatus,
  slug: string | null,
  args: Record<string, unknown>,
  agentKey: string | undefined,
): ToolStep {
  const agent = slug ? agentName(slug) : undefined;
  const taskKey = TASK_KEYS.find((k) => str(args[k]));
  const description = taskKey ? String(args[taskKey]).trim() : undefined;
  const shownKeys = [agentKey, taskKey].filter((k): k is string => !!k);
  return {
    kind: "delegate",
    status,
    label: phrase(V.ask, status, agent ?? "another agent"),
    ...(agent ? { agent } : {}),
    ...(description ? { description } : {}),
    ...(shownKeys.length > 0 ? { shownKeys } : {}),
  };
}

/**
 * The row's words around the agent chip: "Asked" and "Email assistant".
 * Null when the step names no agent, and the row draws the label whole.
 */
export function splitAgentLabel(step: ToolStep): { lead: string; agent: string } | null {
  if (!step.agent || !step.label.endsWith(step.agent)) return null;
  return { lead: step.label.slice(0, -step.agent.length).trimEnd(), agent: step.agent };
}

/** True when a tool result is a server refusal: its text starts with
 *  "Refused:" (`acb_common.tool_refusals.REFUSED`). The trail and the skill
 *  offer (`lib/studio/skillOffer.ts`) read this one rule. */
export function refusedText(result: string | undefined): boolean {
  return /^\s*Refused:/.test(result ?? "");
}

function statusOf(event: Pick<ToolEvent, "status" | "result">): StepStatus {
  if (event.status === "error") return "failed";
  // A server refusal ("Refused: ...", `acb_common.tool_refusals`) is no done
  // act, even if it reached us as "done": a refused CRM write, which has no
  // card of its own, must not read "Created lead" (review of #1126).
  if (event.status === "done" && refusedText(event.result)) return "failed";
  return event.status === "running" ? "running" : "done";
}

/** The label of an offer to remember that did not show (PZ-32). */
export const NO_OFFER_LABEL = "Nothing to save";
/** The label of any other refused profile tool. It holds for each of them. */
export const PROFILE_REFUSED_LABEL = "Profile not changed";

/** The first line of a result: the ONE machine line of a profile tool. */
function firstLine(result: string | undefined): string {
  return (result ?? "").split(/\r?\n/, 1)[0].trim();
}

/**
 * The `profile: {json}` line of a result, or null. A result of
 * `acb_skills/profile_tools.py` starts with ONE machine line, so this reads
 * only the first line, as `ProfileToolCards.parseStatus` does. It parses
 * here, because this pure module imports no component.
 */
function profileLine(result: string | undefined): { status?: unknown; reason?: unknown } | null {
  const first = firstLine(result);
  if (!first.startsWith("profile: ")) return null;
  try {
    const raw: unknown = JSON.parse(first.slice("profile: ".length));
    return typeof raw === "object" && raw !== null ? raw : null;
  } catch {
    return null;
  }
}

/**
 * True when a profile result holds a line for the member after its machine
 * line: a line before the first "For the assistant:" line (task 6026). The
 * rule of `ProfileToolCards.readProfileResult`.
 */
function profileMemberLine(result: string | undefined): boolean {
  const body = (result ?? "").split(/\r?\n/).slice(1);
  const forModel = body.findIndex((l) => l.trim().startsWith("For the assistant:"));
  return (forModel < 0 ? body : body.slice(0, forModel)).some((l) => l.trim() !== "");
}

/** The reason of a refused profile tool, or null. */
function profileRefusal(bare: string, event: Pick<ToolEvent, "status" | "result">): string | null {
  if (event.status !== "done" || !bare.startsWith("profile_")) return null;
  const line = profileLine(event.result);
  return line?.status === "refused" ? String(line.reason ?? "") : null;
}

/**
 * True when a profile tool really changed something: a change starts with
 * `undo: `, and a mark or an undo says `saved` or `undone`. A refusal, a read
 * of the interview areas and a failed call changed nothing.
 */
function profileChanged(event: Pick<ToolEvent, "status" | "result">): boolean {
  if (event.status !== "done") return false;
  if (firstLine(event.result).startsWith("undo: ")) return true;
  const status = profileLine(event.result)?.status;
  return status === "saved" || status === "undone";
}

/**
 * The header of a group of profile tools ({@link isProfileGroup}). It says
 * {@link PROFILE_GROUP_LABEL} only when a step really changed the profile.
 * While a step runs and none has changed anything, it names that step. When
 * all are over and nothing changed, it says {@link PROFILE_REFUSED_LABEL}.
 */
export function profileGroupLabel(
  events: ReadonlyArray<Pick<ToolEvent, "name" | "args" | "status" | "subAgentName" | "result">>,
): string {
  if (events.some(profileChanged)) return PROFILE_GROUP_LABEL;
  const running = events.find((e) => e.status === "running");
  return running ? describeToolStep(running).label : PROFILE_REFUSED_LABEL;
}

function phrase(verb: Verb, status: StepStatus, object: string): string {
  const v = status === "running" ? verb[0] : verb[1];
  return object ? `${v} ${object}` : v;
}

/** The longest server label in a step (CSY-10). The server caps it the same. */
export const SERVER_LABEL_CAP = 24;

/** A label as one short line: no control character, no angle bracket. */
function cleanLabel(raw: string): string {
  const flat = raw
    .replace(/<[^>]*>/g, " ")
    // eslint-disable-next-line no-control-regex
    .replace(/[\u0000-\u001f\u007f<>]/g, " ")
    // Bidi marks and zero-width characters must not hide or reorder a label.
    .replace(/[​-‏‪-‮⁠-⁤﻿]/g, "")
    .replace(/\s+/g, " ")
    .trim();
  return flat.length > SERVER_LABEL_CAP ? `${flat.slice(0, SERVER_LABEL_CAP - 1).trimEnd()}…` : flat;
}

/**
 * The step of an MCP tool: "<server label>: <tool in words>" (CSY-10,
 * `chat_connected_systems.md` §3.8). The label is the registry row's label and
 * the words come from the tool NAME. The arguments and the result are never
 * read. Null when the tool names no server, or the name does not start with it.
 */
export function mcpStepLabel(
  event: Pick<ToolEvent, "name" | "mcp">,
): string | null {
  const mcp = event.mcp;
  if (!mcp || typeof mcp.label !== "string" || typeof mcp.server !== "string") return null;
  const label = cleanLabel(mcp.label);
  if (!label) return null;
  // The wire name is exactly `<server>_<tool>`: no change of case, dash or
  // lead. The browser trusts the server's stamp and never guesses a server.
  const key = mcp.server;
  if (!key || !event.name.startsWith(`${key}_`)) return null;
  const words = event.name.slice(key.length + 1).split(/[_.:\s-]+/).filter(Boolean).join(" ");
  return words ? `${label}: ${words}` : null;
}

/**
 * One step, in words. Pure: the same event always gives the same line.
 *
 * The order is a ladder from most specific to least: the shell, a hand-off,
 * file reads and writes, then a name this module knows, then a verb-first
 * name, then a regex guess at the kind, and last "Used <name>".
 */
export function describeToolStep(
  event: Pick<ToolEvent, "name" | "args" | "status" | "subAgentName" | "result" | "mcp">,
): ToolStep {
  const status = statusOf(event);
  const bare = bareToolName(event.name);
  const args = event.args ?? {};

  // ── A tool of a connected MCP server (CSY-10) ─────────────────────────────
  const mcpLabel = mcpStepLabel(event);
  if (mcpLabel !== null) return { kind: "other", status, label: mcpLabel };

  // ── A profile tool that changed nothing (WS-63 PZ-32) ─────────────────────
  // The result is "done" on the wire, so the name alone would read "Saved to
  // your profile". An offer that did not show is no failure: the member saw
  // no question. A member's No and a fact that is already saved are no failure
  // either, as on the receipt card. Any other refusal reads failed. Task
  // 6026: an offer with a line for the member reads "Profile not changed",
  // as its "Not saved" receipt does. An old one with no line keeps its label.
  const refusal = profileRefusal(bare, event);
  if (refusal !== null) {
    if (refusal === "no_offer") {
      const label = profileMemberLine(event.result) ? PROFILE_REFUSED_LABEL : NO_OFFER_LABEL;
      return { kind: "other", status: "done", label };
    }
    const neutral = refusal === "declined" || refusal === "duplicate";
    return { kind: "other", status: neutral ? "done" : "failed", label: PROFILE_REFUSED_LABEL };
  }

  // ── A Python script of the chat (`compute_run`, SBX-UX1) ──────────────────
  if (isComputeRunTool(bare)) {
    const view = parseRunResult(event.result);
    const failed = status === "failed" || (status === "done" && runFailed(view));
    const code = scriptOf(args);
    return {
      kind: "run",
      status: failed ? "failed" : status,
      label: phrase(V.ran, status, "a Python script"),
      ...(code ? { target: oneLine(code) } : {}),
      terminal: "python",
      shownKeys: ["code", "script"],
    };
  }

  // ── A script or a command in the sandbox ──────────────────────────────────
  if (isRunStep(event.name)) {
    const skill = /skill_script/.test(bare);
    const object = skill ? "a skill script" : "a script in the sandbox";
    return {
      kind: "run",
      status,
      label: phrase(V.ran, status, object),
      target: oneLine(commandOf(args, event.name)),
    };
  }

  // ── A hand-off to another agent ───────────────────────────────────────────
  if (isDelegateStep(event.name)) {
    const agentKey = AGENT_KEYS.find((k) => str(args[k]));
    const slug = str(event.subAgentName) ?? (agentKey ? str(args[agentKey]) : null);
    return delegateStep(status, slug, args, agentKey);
  }

  // ── An AI Studio tool: the file, the lines, the check (`studioSteps.ts`) ───
  const studio = describeStudioStep(bare, args, event.result, status);
  if (studio) {
    return {
      kind: studio.kind,
      status: studio.status ?? status,
      label: studio.label,
      ...(studio.target ? { target: studio.target } : {}),
      ...(studio.files ? { files: studio.files } : {}),
      ...(studio.check ? { check: studio.check } : {}),
      // Plain words only when the step has its own detail. Any other step draws
      // the arguments and the result, so the reason of a refusal shows.
      ...(studio.files || studio.check ? { plain: true as const } : {}),
    };
  }

  // ── Files ─────────────────────────────────────────────────────────────────
  const path = pathOf(args);
  if (/^(write_artifact|write_file|create_file|save_file)$/.test(bare)) {
    return {
      kind: "edit",
      status,
      label: phrase(V.wrote, status, path ? baseName(path) : "a file"),
      ...(path && path.includes("/") ? { target: shortPath(path) } : {}),
    };
  }
  if (/^(edit_file|replace_string_in_file|replace_in_file|apply_patch|patch_file|str_replace|insert_edit_into_file)$/.test(bare)) {
    return {
      kind: "edit",
      status,
      label: phrase(V.edit, status, path ? baseName(path) : "a file"),
      ...(path && path.includes("/") ? { target: shortPath(path) } : {}),
    };
  }
  if (/^(read_file|read_attachment|view_file|get_file|open_file|cat)$/.test(bare)) {
    const noun = bare === "read_attachment" ? "attachment" : "file";
    return {
      kind: "read",
      status,
      label: phrase(V.read, status, path ? `${noun} ${shortPath(path)}` : withArticle(noun)),
    };
  }
  if (/^(list_dir|list_directory|list_files|ls)$/.test(bare)) {
    return { kind: "read", status, label: phrase(V.list, status, path ? `files in ${shortPath(path)}` : "files") };
  }
  if (/^(fetch_page|fetch_url|fetch|web_fetch)$/.test(bare)) {
    const url = str(args.url);
    let host = "";
    try { host = url ? new URL(url).host : ""; } catch { host = ""; }
    return { kind: "read", status, label: phrase(V.read, status, host ? `a page on ${host}` : "a web page") };
  }

  // ── A name this module knows, then a verb-first name ──────────────────────
  const named = NAMED[bare] ?? fromVerbFirstName(bare);
  if (named) {
    const q = str(args.query) ?? str(args.q) ?? str(args.search);
    const terminal = isTerminalCodeTool(bare) ? terminalOf(args, event.result) : null;
    // A Studio write that the server refused, or that the member stopped, is no done act.
    if (bare.startsWith("studio_") && status !== "running") {
      const doneLabel = phrase(named.verb, "done", named.object);
      if (notApproved(event.result)) {
        return { kind: "other", status: "done", label: didNotLabel(doneLabel, bare) };
      }
      // BRAIN-F1: a 202 opened a card, so the write asked and did not fail.
      const asked = status === "done" ? askedResult(event.result) : null;
      if (asked) return { kind: "other", status: "done", label: askedLabel(doneLabel, bare, asked.state) };
      // Task 6984: the first read of an object that the skill leaves out gives the rules of
      // the app and no record. The chat then asks again, so nothing failed.
      if (status === "done" && rulesFirst(event.result)) {
        return { kind: "read", status: "done", label: phrase(V.read, "done", "the rules of the app") };
      }
      if (callFailed(event.result, status)) {
        return { kind: named.kind === "read" ? "read" : "other", status: "failed", label: couldNotLabel(doneLabel, bare) };
      }
    }
    return {
      kind: named.kind,
      status,
      label: phrase(named.verb, status, memberText(named.object, milestoneFlagOn())),
      ...(q ? { target: oneLine(q) } : {}),
      ...(terminal ? { terminal } : {}),
    };
  }

  // ── An agent asked through its own tool (`email_assistant`) ──────────────
  if (isSpecialistCall(event)) {
    return delegateStep(status, str(event.subAgentName) ?? bare, args, undefined);
  }

  // ── A search with a query ─────────────────────────────────────────────────
  const q = str(args.query) ?? str(args.q) ?? str(args.pattern) ?? str(args.search);
  if (/search|grep|find|query|lookup|retrieve/.test(bare)) {
    return { kind: "search", status, label: phrase(V.search, status, q ? `for ${oneLine(q)}` : "") };
  }

  // ── Last: the name, readable ──────────────────────────────────────────────
  const readable = bare.replace(/_/g, " ");
  return {
    kind: "other",
    status,
    label: phrase(V.use, status, readable),
    ...(path ? { target: shortPath(path) } : {}),
  };
}

/** Output for a step's detail, cut to {@link OUTPUT_CAP}. `cut` is how many
 *  characters were left out, so the detail can say so. */
export function capOutput(text: string, cap = OUTPUT_CAP): { text: string; cut: number } {
  if (text.length <= cap) return { text, cut: 0 };
  return { text: text.slice(0, cap), cut: text.length - cap };
}
