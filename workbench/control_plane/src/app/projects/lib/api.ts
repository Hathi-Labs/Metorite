import {
  type SilentAgent,
  type StartAgainResult,
  type StoppedAgent,
  parseSilent,
  parseStartAgain,
  parseStopped,
} from "./stoppedAgents";
import { describeFailure, detailText, readJsonBody } from "@/lib/apiError";
import type { DeletedItem, DeletedKind, DeletedPage } from "./deletedWork";
import type { ProjectHistory } from "./projectHistory";
import type { MemberRole, MembersRead } from "./projectMembers";
import type { AgentSteerBody } from "./agentReach";
import { cacheKey, invalidate } from "@/lib/dataCache";
import { type FinishedAct, announceFinishedHome } from "@/lib/finishedProject";
import type {
  AllProjectsWords,
  ClientUpdateWords,
  DateMovesWords,
  MilestoneReportWords,
} from "@/lib/reportEmail";
import type { ParentFact, PullRequestFact } from "@/lib/taskCard";

import type { AgentReadyFacts } from "./agentReady";

import {
  type AgentActivity,
  type AgentPromptBody,
  type AgentRun,
  type AgentRunDetail,
  type AgentStartBody,
  type AgentStartResult,
  type AgentState,
  type AgentPlanSummary,
  type AgentWaiting, PausedLimit,
  type AgentStrandFacts,
  type ArchiveApprovalBody,
  type ArchiveApprovalResult,
  type AgentSummary,
  type ReplaceBody,
  type WithdrawBody,
  agentRunRows,
  agentRunRowsOrNull,
  normalizeRunDetail,
  stampStrands,
} from "./agentRuns";
import { type AskBody } from "./askPerson";
import { type TaskDecisions, answerBody, readTaskDecisions } from "./decisions";
import {
  type QuestionScope,
  type QuestionSort,
  type QuestionsPage,
  questionsPage,
  questionsQuery,
} from "./agentQuestions";
import type { TaskHeldBy } from "./agentHolder";
import type { EpicRollup } from "./epicRollup";
import type { ContractBody, ContractRead } from "./milestonePage";
import {
  ATTENTION_LIMIT,
  type AttentionPage,
  type ResumeResult,
  attentionPage,
  resumeBody,
} from "./needsAttention";
import { type AgentRuns, type AgentsOverview, parseAgentRuns, parseOverview } from "./agentsAtWork";
import { type AgentMap, parseAgentMap } from "./agentMap";
import type { Rule as RecurrenceRule } from "./recurrence";
import type { TemplateApplyResult, TemplateRow } from "./templates";
import { taskVersions } from "./taskUndo";

/**
 * Projects · the browser's client for /api/projects/*.
 *
 * Every call goes through the BFF proxy, never at the gateway directly — the
 * proxy is what carries the session identity the whole grant model scopes on.
 */

/** What `POST /nodes/{id}/archive|unarchive` reports back. */
export interface ArchiveResult {
  project_id: string;
  archived: boolean;
  /** Projects actually stamped or cleared — 0 when already in that state. */
  projects: number;
  /** Open tasks in the subtree. Reported, never acted on (D-PM-26). */
  open_tasks: number;
  /** The root row's new `updated_at`, when an archive stamped the root (WT-6a). */
  updated_at?: string | null;
}

/**
 * What `DELETE /nodes/{id}` reports back.
 *
 * ⚠️ **These counts are read by the server BEFORE the delete and are the only
 * honest ones available** — afterwards the rows are gone. They are what the
 * toast reports. They are NOT what the confirmation dialog shows: that has to
 * ask before the write, which is `summary()`'s job.
 *
 * `cascaded.projects` INCLUDES the project named in the call, so it is one
 * larger than the "subprojects" the dialog counted. The wording on each side
 * says which it means.
 */
export interface DeleteProjectResult {
  deleted: string;
  cascaded: { projects: number; tasks: number; grants: number };
}

/** WS-27bl — the body both move endpoints take. */
export interface MoveRequest {
  task_ids: string[];
  destination_project_id: string;
  /** Old status id → new status id. The member's answer beats the automatic one. */
  status_map?: Record<string, string>;
  /** Source `field_key` → destination `field_key`. */
  field_map?: Record<string, string>;
  /** The member saw what would be dropped and agreed (D-PM-29). */
  accept_drops?: boolean;
  /**
   * The field keys the preview SHOWED as dropping.
   *
   * ⚠️ Not redundant with `accept_drops`. That flag is a bare yes to a
   * question asked earlier; if the destination changes in between, the drop
   * set grows and a stale yes would accept the extra loss too. Sending the
   * shown set lets the server answer 409 instead.
   */
  accepted_drops?: string[];
  /**
   * D-PM-38 decision 4 (S5). Take every descendant along. The gateway's
   * default is false; the Move dialog sends true because its box is ticked.
   */
  include_subtasks?: boolean;
}

/**
 * D-PM-38 (S5) — what a door that took `include_subtasks` reports. Present
 * only when the caller sent the flag. `subtask_changes` is each child's
 * status before and after, which is what Undo puts back (D79).
 */
export interface CascadeReport {
  subtasks_completed?: number;
  subtasks_archived?: number;
  subtasks_moved?: number;
  subtask_ids?: string[];
  subtask_changes?: import("@/lib/subtaskCascade").CascadeChange[];
}

export interface MoveMapRow<T> {
  from: T;
  to: T | null;
}

/**
 * What `POST /tasks/move/preview` answers.
 *
 * ⚠️ `drops` is keyed by the SOURCE `field_key` and lists the tasks that would
 * actually lose a value — which is NOT the same as `orphan_fields`. A field
 * with no home costs nothing on a task that never filled it in, and warning
 * about that would be a warning about nothing.
 */
export interface MovePlan {
  source_project_id: string;
  destination_project_id: string;
  /** Null with the flag true: a space that this member cannot see (task 6656). */
  source_root_id: string | null;
  source_root_hidden?: boolean;
  destination_root_id: string | null;
  destination_root_hidden?: boolean;
  crosses_status_set: boolean;
  crosses_root: boolean;
  task_count: number;
  statuses: MoveMapRow<{ id: string; name: string; category: string }>[];
  /**
   * The DESTINATION's own lanes, for the per-row override.
   *
   * ⚠️ Carried on the plan rather than fetched by the card, because the page
   * only ever holds the SELECTED project's statuses — and the destination is
   * never the selected project.
   */
  destination_statuses: { id: string; name: string; category: string }[];
  /** Destination fields the selection does not satisfy (migration 192). */
  required_missing: string[];
  field_map: Record<string, string>;
  orphan_fields: { field_key: string; name: string; field_type: string }[];
  drops: Record<
    string,
    { task_id: string; task_number?: number | null; value: unknown }[]
  >;
  types: MoveMapRow<{ id: string; name?: string | null; label?: string | null }>[];
  tags: { carried: string[]; unregistered: string[] };
  /**
   * D-PM-38 (S5) — the descendants a move WITH its subtasks would take, at
   * every depth, not counting the selection. `hidden` is how many the member
   * cannot see: the move is refused (409) with the box ticked. Absent on an
   * older gateway, which the card reads as none.
   */
  subtasks?: {
    count: number;
    /** Sent only with `include_subtasks` (review of #493). */
    hidden: number;
    /** D62: carried subtasks that cannot move there, each named. */
    refused?: { task_id: string; ref: string; reason: string }[];
  };
}

export interface MoveResult extends CascadeReport {
  moved: number;
  task_ids: string[];
  destination_project_id: string;
  dropped_fields: string[];
  /** A task went to another space. The ids of a hidden root cannot tell (task 6656). */
  crosses_root?: boolean;
}

/** SF-7a: the repository that links to one project (`ProjectRepoOut`). */
export interface ProjectGitHubRepo {
  project_id: string;
  /** The org has a live installation of the GitHub App. */
  connected: boolean;
  repository: { repo_id: number; full_name: string; issues_enabled: boolean } | null;
}

export interface ProjectRow {
  id: string;
  name: string;
  description?: string | null;
  parent_project_id?: string | null;
  /** Task 3852. The parent is hidden from the member. Read a root through `tree.isTrueRoot`. */
  parent_hidden?: boolean | null;
  /**
   * WS-64 OP-8 (D-OP-12). False when the server will refuse this member's
   * delete. `/tree` and `/nodes/{id}` carry it, from `authority.py`, the
   * rule the delete route checks. The menu hides Delete only on `false`, so
   * a row without the flag still offers it, and the server decides.
   */
  can_delete?: boolean;
  /**
   * WS-64 OP-3 (D-OP-2, D-OP-15). True on every node of the caller's own
   * personal tree, which `GET /projects/tree` returns in its separate
   * `personal` key. The sidebar draws those under "Personal" and the row
   * menu offers them no access item. Absent on a team node.
   */
  personal?: boolean;
  /**
   * WS-64 PJM-3 (D-OP-18). My role in the project, by a grant on it or above
   * it, or null. Absent with the flag off. The sidebar draws the ones with a role.
   */
  my_role?: "member" | "admin" | null;
  /** PJM-3 — everyone in the company can open it, so I can join it. */
  open_to_all?: boolean;
  /** OP-3 — always false on a personal node, with the server's reason beside it. */
  can_write_grants?: boolean;
  grant_refusal?: string | null;
  /**
   * WS-64 OP-10 (D-OP-16). True when this member may turn this FOLDER into a
   * project. `/tree` and `/nodes/{id}` carry it, from `authority.py`. A
   * project row reads false. The menu offers "Convert to project" only on
   * an explicit `true`.
   */
  can_convert?: boolean;
  /**
   * The SUBTREE roll-up `GET /projects/tree` stamps on every node: how many
   * tasks live at or under it, how many were delivered, and how many were
   * abandoned.
   *
   * ⚠️ Optional because only `/tree` carries them. `/nodes` returns the same
   * rows FLAT and rolls nothing up, so a consumer of that list reads
   * `undefined` rather than a confident zero. The ring still draws, empty,
   * rather than the row changing shape once a number arrives.
   *
   * ⚠️ **`done` is the DELIVERED count — the `done` category alone.**
   * `cancelled` is reported separately because the completion rule subtracts
   * it from the DENOMINATOR rather than adding it to the numerator. That is
   * the rule `NodeDashboard` beside this tree has always printed. An earlier
   * version folded the two together, and drew a full ring for a project whose
   * work had all been abandoned.
   *
   * They agree with `nodes/{id}/summary` by construction: the same join, the
   * same visibility clause. Measured 2026-09-23 against a real gateway, space
   * and child alike.
   */
  tasks?: number | null;
  done?: number | null;
  cancelled?: number | null;
  /**
   * 'project' | 'folder' (migration 193). Absent/null reads as 'project' —
   * resolve through `nodeKind()` in lib/tree.ts, never directly.
   */
  kind?: string | null;
  status?: string | null;
  lead?: string | null;
  /** Sibling order, a float. `ORDER BY position NULLS LAST, name` on the server. */
  position?: number | null;
  // ⚠️ Provenance of rows imported BEFORE the 2026-08-24 retirement (D52).
  // Nothing writes these any more; the columns survive under R6 (D52.3) and
  // are dropped in a later, owner-gated release. Do not read them in new code.
  clickup_id?: string | null;
  clickup_kind?: string | null;
  /**
   * WS-27z — the lifecycle policy. ROOT-project settings (the subtree
   * inherits); `null` months = that policy is off, which is the default.
   */
  archive_after_months?: number | null;
  close_after_months?: number | null;
  timezone?: string | null;
  /**
   * WS-39 SP-3a (migration 505) — how the team of this node works. One key of
   * `lib/workStyle.ts`. Absent from an older gateway, and read as `flow`.
   */
  work_style?: string | null;
  /**
   * WS-27bg — the ARCHIVE axis, which is not a run state (D-PM-25). Set means
   * filed out of the default surfaces; `archived_root_id` names which project's
   * archive filed it, so a subproject archived on its own survives its parent's
   * restore.
   *
   * Task 6484: when the member cannot see that project, the id is null and
   * `archived_root_hidden` is true. The server then refuses a restore, so no
   * surface offers one (`archiveBar.ts`, `projectMenu.ts`).
   */
  archived_at?: string | null;
  archived_root_id?: string | null;
  archived_root_hidden?: boolean | null;
  children?: ProjectRow[];
}

/**
 * WS-39 SP-1 — one cycle (a sprint) of a node, as `GET /nodes/{id}/cycles`
 * gives it. `tasks` counts the member tasks the reader sees, and `hidden` the
 * rest (§13.7).
 */
export interface CycleRow {
  id: string;
  project_id: string;
  name: string;
  goal: string | null;
  starts_on: string | null;
  ends_on: string | null;
  state: "planned" | "active" | "closed";
  updated_at: string | null;
  tasks?: number;
  hidden?: number;
}

/** One member task of a cycle, as `GET /cycles/{id}` gives it. */
export interface CycleTask {
  id: string;
  task_number: number | null;
  title: string;
  status_id: string | null;
  status_name: string | null;
  status_category: string | null;
  estimate_mins: number | null;
  archived: boolean;
}

export interface CycleDetail {
  cycle: CycleRow;
  tasks: CycleTask[];
  hidden: number;
}

/** One direct child in a node's roll-up. */
export interface SummaryChild {
  id: string;
  name: string;
  kind: string;
  status?: string | null;
  archived: boolean;
  /** A space's chosen marker (migration 194) — portfolio children only. */
  icon?: string | null;
  icon_slot?: number | null;
  /** Tasks in this child's WHOLE subtree, visible to the caller. */
  tasks: number;
  overdue: number;
  /** `overdue` without the work of a finished project (§9.8.5a). The portfolio
   * summary only. Absent on an older gateway. */
  overdue_live?: number;
  by_category: Record<string, number>;
}

/**
 * What `GET /nodes/{id}/summary` returns — the roll-up a space or folder
 * shows instead of a board, and the aggregate a parent project folds into
 * its own views (migration 194 / owner directive 2026-08-31).
 */
export interface NodeSummary {
  id: string;
  name: string;
  /** `mine` is the My tasks roll-up of OP-11 (`GET /projects/my/summary`). */
  level: "portfolio" | "space" | "folder" | "project" | "subproject" | "mine";
  /** Tasks in the whole subtree, the node's own included. */
  tasks: number;
  overdue: number;
  by_category: Record<string, number>;
  /** Descendant PROJECTS. Folders are not counted — they hold no work. */
  projects: number;
  children: SummaryChild[];
  /**
   * The node's OWN tasks — the ones that sit in no subproject.
   *
   * ⚠️ **`tasks` above counts these, and no `children` row does.** The
   * subtree walk starts BELOW the node, so a project carrying subprojects
   * AND its own work showed a total that no row on the page added up to
   * (owner report, 2026-09-17). This block is the row that was missing.
   *
   * The server guarantees `own.tasks + sum(children[].tasks) === tasks`.
   *
   * ⚠️ Typed optional because the server sends it ALWAYS, and a client must
   * still survive the deploy window where it does not. Absent means "the
   * server did not say", which is not zero — `NodeDashboard` draws neither.
   */
  own?: {
    tasks: number;
    overdue: number;
    by_category: Record<string, number>;
  };
  /**
   * WS-39 LP-1a — the newest live update of a project or a subproject, or
   * null when it has none. The key is there only while
   * `PROJECTS_UPDATES_ORGS` holds the org, so the Overview draws the line
   * with the roll-up, in one read, and nothing moves when it arrives.
   */
  latest_update?: ProjectUpdate | null;
  /**
   * WS-64 OP-11 — the My tasks summary only (`GET /projects/my/summary`).
   * `due_soon` is open work due in the next `due_soon_days`. `by_disposition`
   * holds the chip counts, by the rules of `mine.fold_dispositions`. `today`
   * is the member's date, and `time_zone` the zone the server counted Today
   * in (the stored zone, else UTC). Absent on a node summary.
   */
  due_soon?: number;
  due_soon_days?: number;
  by_disposition?: Partial<
    Record<"inbox" | "today" | "next" | "waiting" | "someday" | "done" | "new", number>
  >;
  today?: string;
  time_zone?: string;
  /**
   * WS-MDC CC-2: present only with `TODAY_RULE_ORGS` on. `today_ids` is the
   * set of the one Today predicate, so the Today chip lists what it counts.
   */
  today_rule?: boolean;
  today_ids?: string[];
  /**
   * AH-2 (task 5129): the portfolio summary only (`GET /projects/summary`).
   * One row for each project of the visible forest, rolled up over its
   * subtree, for the Projects Home. Absent on a node summary.
   */
  project_rows?: PortfolioProjectRow[];
  /**
   * AH-3 (task 5130): the portfolio summary only. The Projects Home's
   * figures over ONE set: the tasks of the old totals plus the tasks under a
   * project row whose parent the member cannot see. So no row shows an
   * overdue task that these leave out. Absent on an older gateway.
   */
  home_totals?: { projects_active: number; overdue: number; due_next_7d: number };
}

/**
 * AH-2: one project of the portfolio. `due_next_7d` is open work due from
 * the reader's today to six days later. `latest_update` is absent when the
 * project has no live update, or while project updates are off. `space_id`
 * is null for a project that the member sees under a hidden parent.
 */
export interface PortfolioProjectRow {
  id: string;
  name: string;
  space_id: string | null;
  parent_id: string | null;
  status: string;
  lead: string | null;
  tasks: number;
  overdue: number;
  due_next_7d: number;
  by_category: Record<string, number>;
  latest_update?: { health: "on_track" | "at_risk" | "off_track"; posted_at: string };
}

/** WS-MDC CC-2: one row of the Today set. `why` names the arms that hold. */
export interface MyTodayRow {
  task: TaskRow;
  block: { start: string; end: string | null } | null;
  why: Array<"one_thing" | "focus" | "scheduled" | "due">;
}

/** WS-MDC CC-2: `GET /projects/my/today?with_tasks=true`. */
export interface MyTodaySet {
  today: string;
  timezone: string;
  rows: MyTodayRow[];
  total: number;
  to_fit: string[];
  focus_cap: number;
  focus_count: number;
}

/**
 * WS-27bk §9.12.7 — the four analytics questions, as three endpoints.
 *
 * ⚠️ **Every number here is a SERVER aggregate, and none may be recomputed in
 * the browser.** The task list is paginated, so a count taken over the rows on
 * screen is a count of one page. It looks plausible and it is wrong, and
 * nothing on the way says so. `analytics.py`'s module header is the other half
 * of this rule.
 *
 * All three take an OPTIONAL node. Omit it for the portfolio, which is what
 * the Analytics pane passes — that pane holds no node id at all.
 */
/**
 * WS-27bk wave 7 — will this land, when, and what would have to be true.
 *
 * ⚠️ **Built with NO time tracking.** Owner direction 2026-09-17: derive the
 * temporal shape of a project from what we already store — the activity
 * spine, `estimate_mins`, `due_at`, and `people`. Nothing here is a
 * logged hour, and nothing may be labelled as one.
 */
export interface VelocityForecast {
  /** Whole weeks of history read. The current week is excluded — it is partial. */
  weeks_sampled: number;
  finished_per_week: number;
  /** ⚠️ The half a naive forecast ignores. Work ARRIVING. */
  created_per_week: number;
  /** finished minus created. Zero or less and the backlog never empties. */
  net_per_week: number;
  remaining_tasks: number;
  /** WS-27bn RA-6: the weeks of the 50% figure. */
  weeks_remaining: number | null;
  /**
   * ISO date, or null. Null is a FINDING — read `verdict` for which one.
   * WS-27bn RA-6: the 50% date of the forecast by count.
   */
  finish_date: string | null;
  verdict:
    | "converging"
    /**
     * ⚠️ Scope is growing at least as fast as delivery, or the runs do not
     * finish within the cap. No date exists. `reason` says which.
     */
    | "not_converging"
    /** "Not enough history": too few weeks with a finished task. */
    | "no_history"
    | "nothing_left";
  /*
   * WS-27bn RA-6, the forecast by count (`projects_reports.md` §6.8 B). Each
   * key below is optional: an older server sends none of them, and the panel
   * then draws the old lines. The server computes each one.
   */
  /** The finished tasks of the history weeks. */
  finished_in_window?: number;
  weeks_with_finishes?: number;
  /**
   * The rule of "Not enough history" (RA-6 fix round 1): fewer than
   * `min_finished` finished tasks, or fewer than `min_finish_weeks` weeks
   * with a finish.
   */
  min_finished?: number;
  min_finish_weeks?: number;
  /** How many runs the forecast made. */
  trials?: number;
  /** The most weeks one run simulates. */
  cap_weeks?: number;
  /** Why it does not converge: work arrives as fast, or past the cap. */
  reason?: "arrivals" | "cap" | null;
  /**
   * The finished tasks a week that would converge it. Only for reason
   * `arrivals`. A `cap` verdict names no rate (RA-6 fix round 1).
   */
  converge_per_week?: number | null;
  p50_weeks?: number | null;
  p50_date?: string | null;
  p85_weeks?: number | null;
  p85_date?: string | null;
  /** The one plain sentence (§6.8 E5). The panel prints it first. */
  summary?: string;
}

/**
 * WS-27bn RA-6 — "Needs an owner" (`projects_reports.md` §6.8 F): the open
 * tasks with no assignee and no open run. The server names 20 at most.
 */
export interface NeedsOwner {
  total: number;
  /** True when it is at least the open count of each holder (§6.8 B). */
  leads: boolean;
  max_rows: number;
  tasks: {
    id: string;
    task_number: number | null;
    title: string;
    project_id: string;
    due_at: string | null;
  }[];
}

export interface CapacityForecast {
  /**
   * Weekly working hours of the people holding open work here, from each
   * person's schedule over `window` (WS-27bm S11). Never the typed figure.
   */
  hours_per_week: number;
  hours_left: number;
  /** 0–1. Share of open tasks carrying an estimate. */
  estimate_coverage: number;
  weeks_remaining: number | null;
  finish_date: string | null;
  verdict: "ok" | "no_estimates" | "no_capacity" | "nothing_left";
  /** The forward window the weekly rate read. Optional: an older server omits it. */
  window?: { starts_on: string; ends_on: string; weeks: number };
}

export interface OutlookReport {
  project_id: string | null;
  scope: "portfolio" | "node";
  weeks: number;
  /** The reader holds `admin:members:read` (WS-27bm S11). */
  hr_visible?: boolean;
  /** What WILL happen, at the rate this team actually goes. */
  velocity: VelocityForecast;
  /** What the plan would NEED, if the estimates are right. */
  capacity: CapacityForecast;
  plan: {
    planned_finish: string | null;
    /** ⚠️ `dated` of `tasks`. A planned finish over 4 of 71 is about 4. */
    dated: number;
    tasks: number;
    /** Projected minus planned, in days. Negative is early. */
    slip_days: number | null;
  };
  people: {
    holding_open_work: number;
    /** How many of the holders have a directory row. Only they add hours. */
    in_directory: number;
    /** Equal to `capacity.hours_per_week`, rounded the same way. */
    hours_per_week: number;
    /** False: leave did not reduce the hours, because the reader is not an admin. */
    absences_applied: boolean;
    /**
     * An engagement ending inside the window — a risk no velocity can see.
     * WS-27bm S12 (H-188): only an admin receives it. For anyone else the key
     * is absent, and absent means "no count", never "nobody leaves".
     */
    leaving_within_90d?: number;
  };
}

/**
 * WS-27bm S7a — who holds the open work, and whether they have the hours.
 *
 * ⚠️ **The HR half is ABSENT for a caller without `admin:members:read`, not
 * null.** Every HR key is optional here for that reason, and `hr_visible`
 * says which answer arrived. A reader must test for the key, never compare a
 * missing figure with zero: zero would read as "free".
 *
 * ⚠️ **Two scopes.** `open_tasks`, `overdue` and the estimate left are THIS
 * scope, and equal Load's figures for it. The hours are measured over all the
 * work the caller can see, and `all_work` carries those counts.
 */
export interface CapacityRow {
  /** `null` is the unassigned row, which the server always sends, last. */
  assignee: string | null;
  name: string | null;
  kind: "person" | "agent" | "unassigned";
  in_directory: boolean;
  open_tasks: number;
  overdue: number;
  due_next_7d: number;
  later: number;
  estimated_hours_left: number;
  estimated: number;
  // ── The HR half. Absent without the grant. ─────────────────────────────
  all_work?: {
    open_tasks: number;
    overdue: number;
    unestimated: number;
    in_progress: number;
  };
  contracted_hours_per_week?: number;
  working_hours_this_week?: number | null;
  working_hours_horizon?: number | null;
  /** The four below are ALSO absent when `hours_basis` is false. */
  committed_hours_this_week?: number;
  committed_hours_horizon?: number;
  spare_hours_this_week?: number | null;
  spare_hours_horizon?: number | null;
  hours_basis?: boolean;
  /** Why the hours are missing, when they are. */
  hours_note?: string | null;
  absences?: { kind: string; starts_on: string; ends_on: string }[];
  end_date?: string | null;
  leaving_in_window?: boolean;
  at_risk?: {
    task_id: string;
    title: string;
    due_on: string;
    needed_hours: number;
    available_hours: number;
    shortfall_hours: number;
  }[];
  pill?: "behind" | "at_risk" | "overloaded" | "idle" | "on_track";
  pill_reason?: string;
  flags?: string[];
  max_concurrent_tasks?: number | null;
  over_concurrency?: boolean;
  skills?: { skill: string; level: string | null }[];
}

export interface CapacityWindow {
  starts_on: string;
  ends_on: string;
}

export interface CapacityReport {
  project_id: string | null;
  scope: "portfolio" | "node";
  /**
   * WS-27bn R5a. The rows the server removed for a reader who is not an
   * admin. Absent for an admin, and the panel then prints no line.
   */
  hidden_people?: number;
  horizon_days: number;
  hr_visible: boolean;
  /** The pill's Monday-to-Sunday week, and the spare-hours horizon. */
  windows: {
    week: CapacityWindow & { used_for: string };
    horizon: CapacityWindow & { days: number; used_for: string };
  };
  /**
   * WS-27bn R2b: these three are absent in a REPORT's capacity section, and
   * `CapacityPanel` reads none of them.
   */
  task_scope?: string;
  hours_scope?: string;
  partial?: boolean;
  /** Counted over TASKS, as Load counts it. The rows sum past it. */
  total_tasks: number;
  people_total: number;
  rows: CapacityRow[];
}

/**
 * WS-27bm S7c — where the plan interferes with itself.
 *
 * ⚠️ **The four HR kinds are ABSENT for a caller without
 * `admin:members:read`**, from `rows`, from `by_kind` and from `kinds`. A
 * reader tests `hr_visible`, never a zero.
 *
 * ⚠️ **The rows are the server's decision.** `lib/conflicts.ts` chooses words
 * and hues, and never decides whether a pair is in conflict.
 */
export type ConflictKind =
  | "dependency_order"
  | "blocker_late"
  | "parallel_person"
  | "overcommitted"
  | "absent_on_due"
  | "over_concurrency"
  | "leaving";

export interface ConflictRow {
  kind: ConflictKind;
  severity: "high" | "medium";
  task_ids: string[];
  people: { email: string; name: string | null }[];
  /** One sentence from the server. It carries task titles. */
  sentence: string;
  /** The day the row is about, and the day the server sorts by. */
  due_on: string | null;
  /** `parallel_person` only: the busiest day, and how many tasks it holds. */
  day?: string;
  tasks_total?: number;
  /** `overcommitted` only. */
  shortfall_hours?: number;
  needed_hours?: number;
  available_hours?: number;
}

export interface ConflictsReport {
  project_id: string | null;
  scope: "portfolio" | "node";
  /**
   * WS-27bn R5a. The rows the server removed for a reader who is not an
   * admin. Absent for an admin, and the panel then prints no line.
   */
  hidden_people?: number;
  /** WS-27bn R2b: optional, with `partial`, `kinds` and `truncated` below.
   *  A REPORT's conflicts section carries none of the four. */
  include_subtree?: boolean;
  horizon_days: number;
  hr_visible: boolean;
  /** Bounds the dated kinds. The kinds in `ignored_by` read no window. */
  window: {
    starts_on: string;
    ends_on: string;
    days: number;
    ignored_by: ConflictKind[];
  };
  partial?: boolean;
  /** The kinds THIS caller may see. */
  kinds?: ConflictKind[];
  /** Every row, before the cap. */
  total: number;
  by_kind: Partial<Record<ConflictKind, number>>;
  truncated?: boolean;
  rows: ConflictRow[];
}

/**
 * WS-27bm S7b — one helper for one at-risk task, as the rebalance route
 * ranks them. HR tier: it names skills. `spare_hours` is absent when the
 * ranks used no hours (`hours_note` on the task says why).
 */
export interface RebalanceCandidate {
  person_id: string | null;
  name: string;
  email: string;
  skill_points: number;
  matched_skills: string[];
  spare_hours?: number;
  away?: { kind: string; until: string } | null;
  rank: number;
}

/** One at-risk task in scope, once, with up to three helpers. */
export interface RebalanceTask {
  task_id: string;
  title: string;
  project_name: string | null;
  due_on: string | null;
  shortfall_hours: number | null;
  holder: { person_id: string | null; name: string; email: string };
  /** Every holder. A task two people hold is one entry (§13.4 rule 4). */
  holders?: { person_id: string | null; name: string; email: string }[];
  candidates: RebalanceCandidate[];
  hours_basis: boolean;
  hours_note?: string;
}

/** One idle person, with the work in scope that fits their skills. */
export interface RebalancePickup {
  person_id: string | null;
  name: string;
  email: string;
  tasks: {
    task_id: string;
    title: string;
    project_name: string | null;
    kind: "unassigned" | "at_risk_help";
    skill_points: number;
    matched_skills: string[];
    holder?: string | null;
  }[];
}

/**
 * WS-27bn R3b — the rebalance route's body, as a report section carries it.
 *
 * ⚠️ **Without `admin:members:read` there is no `at_risk` and no `pickups`
 * key.** Absent is "not for this reader", never "nobody". `hr_visible` says
 * which answer arrived, and the panel says so in one line.
 */
export interface RebalanceReport {
  project_id: string | null;
  scope: "portfolio" | "node";
  include_subtree?: boolean;
  horizon_days: number;
  hr_visible: boolean;
  window: { starts_on: string; ends_on: string; days: number };
  hours_scope?: string;
  partial?: boolean;
  /** The join caps it at eight tasks. `at_risk_total` counts them all. */
  at_risk?: RebalanceTask[];
  at_risk_total?: number;
  /** A report caps it at twenty people. `pickups_total` counts them all. */
  pickups?: RebalancePickup[];
  pickups_total?: number;
  idle_total?: number;
  truncated?: boolean;
}

/** WS-27bn R3c — the four kinds of open task the hygiene section counts. */
export type HygieneKind =
  | "no_assignee"
  | "no_due_date"
  | "no_estimate"
  | "stale_in_progress";

/** One task the hygiene section names. It is in the list once per kind. */
export interface HygieneRow {
  kind: HygieneKind;
  id: string;
  title: string;
  task_number: number | null;
  project_id: string;
  project_name: string;
  due_at: string | null;
  updated_at: string | null;
  parent_task_id?: string | null;
  /**
   * D-PM-38 — the parent of a subtask, under the reader's grants: its
   * `{id, ref, title, archived}`, or `{hidden: true}` when the reader cannot
   * see it, or `null` for a top-level task. `ParentCrumb` draws it.
   */
  parent?: ParentFact | null;
}

/**
 * WS-27bn R3c — the `hygiene` section (`analytics.py` `hygiene_body`).
 *
 * ⚠️ **A task counts in each kind that it breaks**, so the four counts do
 * not add up to `open_total`. `rows` names up to twenty tasks of each kind,
 * and `by_kind` counts them all.
 */
export interface HygieneReport {
  open_total: number;
  /** A task in progress with no change for this many days is stale. */
  stale_days: number;
  by_kind: Partial<Record<HygieneKind, number>>;
  rows: HygieneRow[];
}

/**
 * WS-27bn RA-3 — one row of the `waiting` section: a task that waits on a
 * person, the agent, and the member the agent works for (§6.8 E2).
 */
export interface WaitingRow {
  /** The task. A row opens it. */
  id: string;
  task_number: number | null;
  title: string;
  project_id: string;
  project_name: string;
  parent_task_id?: string | null;
  parent?: ParentFact | null;
  /** When the wait began, and its age, from the database clock. */
  since: string | null;
  age_hours: number | null;
  /** The client name, from the one client map of the server. */
  agent: string;
  client_via: string | null;
  /** The member the agent works for. `null` for an in-app agent. */
  member: string | null;
  member_name: string | null;
  /** A question row only: the run that asks. The client keys the row on it. */
  run_id?: string;
}

/** A task that an agent put up for a review (§5, "Waiting on a person"). */
export interface WaitingReview extends WaitingRow {
  reasons: ("review_lane" | "pull_request")[];
  pr_url: string | null;
}

/** An open `blocks` link between a person's task and an agent's task. */
export interface WaitingHandoff extends WaitingRow {
  blocker_id: string;
  blocker_number: number | null;
  blocker_title: string;
  /** Which task of the link the agent holds. */
  agent_side: "blocker" | "blocked";
  /** The person who holds the other task. */
  person: string | null;
  person_name: string | null;
}

/**
 * WS-27bn RA-3 — the `waiting` section (`analytics_waiting.py`
 * `waiting_body`). The three lists read the state now, and each names up to
 * `max_rows` rows beside a total. The answer time reads the report period.
 */
export interface WaitingReport {
  /** The one plain sentence of the panel (§6.8 E5), from the server. */
  summary: string;
  /** RA-4b. False while agent runs are off. Absent before RA-4b. */
  on?: boolean;
  /** False when no task of the scope has an agent run. */
  agent_runs_seen: boolean;
  questions: WaitingRow[];
  questions_total: number;
  reviews: WaitingReview[];
  reviews_total: number;
  handoffs: WaitingHandoff[];
  handoffs_total: number;
  answer_time: {
    asked: number;
    answered: number;
    unanswered: number;
    median_hours: number | null;
    p90_hours: number | null;
  };
  max_rows: number;
  /**
   * WS-27bn RA-2. The three totals added on the server, for the KPI tile. A
   * task that waits in two ways counts two times. Absent before RA-2.
   */
  waiting_total?: number;
  /** WS-27bn RA-2. The age of the oldest wait in hours, or null for none. */
  oldest_hours?: number | null;
}

/**
 * WS-27bn RA-4. The outcomes of an agent run, in the panel's order.
 * `server_closed` (RA-4b) is a run that Metorite closed. It is no success.
 */
export type RunOutcome =
  | "completed"
  | "failed"
  | "stopped"
  | "abandoned"
  | "released"
  | "server_closed";

/** WS-27bn RA-4. Each outcome with its count of runs. */
export type RunOutcomeCounts = Record<RunOutcome, number>;

/** WS-27bn RA-4. One UTC day of the outcome series. */
export interface RunOutcomeDay extends RunOutcomeCounts {
  /** The day, as `YYYY-MM-DD`, in UTC. */
  day: string;
  total: number;
}

/** WS-27bn RA-4. The four sizes of a completed run, by agent time. */
export type RunSize = "under_15m" | "under_1h" | "under_4h" | "over_4h";

/**
 * WS-27bn RA-4. One run of the `agent_runs` section: the task it works on,
 * the agent, and the member the agent works for (§6.8 E2).
 */
export interface AgentRunRow {
  /** The task. A row opens it. */
  id: string;
  task_number: number | null;
  title: string;
  project_id: string;
  project_name: string;
  parent_task_id?: string | null;
  parent?: ParentFact | null;
  /** The run. The client keys the row on it. */
  run_id: string;
  /** The client name, from the one client map of the server. */
  agent: string;
  client_via: string | null;
  member: string | null;
  member_name: string | null;
}

/** A silent run: since when the agent said nothing, and for how long. */
export interface SilentRunRow extends AgentRunRow {
  since: string | null;
  age_hours: number | null;
}

/** A long run: its agent time, and when it ended. */
export interface LongRunRow extends AgentRunRow {
  hours: number | null;
  ended_at: string | null;
}

/**
 * WS-27bn RA-4 — the `agent_runs` section (`analytics_agent_runs.py`
 * `agent_runs_body`). The outcomes and the sizes read the last `days` UTC
 * days, today included, and never the report period. The silent runs read
 * the state now.
 */
export interface AgentRunsReport {
  /** The one plain sentence of the panel (§6.8 E5), from the server. */
  summary: string;
  /** False while agent runs are off for the organization. */
  on: boolean;
  /** False when no task of the scope has an agent run. */
  agent_runs_seen: boolean;
  days: number;
  /** The first UTC day of the window, as `YYYY-MM-DD`. */
  window_start: string;
  /** The runs that ended in the window, by outcome. */
  outcomes: RunOutcomeCounts;
  ended_total: number;
  /** The runs that ended in the window before, by outcome. */
  outcomes_before: RunOutcomeCounts;
  /** Each UTC day of the window, oldest first. The days add up to `outcomes`. */
  series: RunOutcomeDay[];
  success: {
    /** Completed over completed, failed and abandoned. Null with none. */
    rate: number | null;
    completed: number;
    rated: number;
    rate_before: number | null;
    rated_before: number;
    trend: "up" | "down" | "flat" | null;
  };
  silent: SilentRunRow[];
  silent_total: number;
  silent_after_minutes: number;
  /** The completed runs of the window by size, and those with no agent time. */
  sizes: Record<RunSize | "unmeasured", number>;
  sized_total: number;
  /** The longest runs of 4 hours or more, the longest first. */
  long_runs: LongRunRow[];
  long_total: number;
  long_after_hours: number;
  /** The flag of the long runs, with its count, or null with none. */
  long_line: string | null;
  max_rows: number;
}

/** WS-27bn RA-5. The merged and closed agent pull requests, and the open ones. */
export interface QualityPrs {
  merged: number;
  /** Closed with no merge. */
  closed: number;
  /** Merged over merged and closed. Null with none. RA-2's rule, so it equals the KPI tile's. */
  rate: number | null;
  merged_before: number;
  closed_before: number;
  rate_before: number | null;
  trend: "up" | "down" | "flat" | null;
  /** Open and draft agent pull requests on open tasks, now. */
  open: number;
}

/** WS-27bn RA-5. An open agent pull request whose checks fail now. */
export interface QualityFailingRow {
  /** The task. A row opens it. */
  id: string;
  task_number: number | null;
  title: string;
  project_id: string;
  project_name: string;
  parent_task_id?: string | null;
  parent?: ParentFact | null;
  /** When the task linked the pull request. */
  since: string | null;
  age_hours: number | null;
  /** `owner/repo#12`. */
  ref: string;
  url: string | null;
  pr_title: string | null;
  pr_state: string;
  agent: string;
  client_via: string | null;
  member: string | null;
  member_name: string | null;
}

/** WS-27bn RA-5. The CI figures of the agent pull requests. */
export interface QualityChecks {
  /** Open agent pull requests whose checks fail now, before the cap. */
  failing_total: number;
  /** Up to five, the oldest first. */
  failing: QualityFailingRow[];
  /** Merged in the window with a failing state read BEFORE the merge. */
  merged_red: number;
  merged_red_before: number;
}

/** WS-27bn RA-5. The tasks one group finished, and the ones reopened after. */
export interface QualityReopened {
  /** The finishes of the window, by this group. */
  finished: number;
  /** Of those finishes, the ones that a later reopen undid (the cohort). */
  undone: number;
  /** The DISTINCT tasks with a reopen in the window, by the finish it undid. */
  reopened: number;
  finished_before: number;
  undone_before: number;
  reopened_before: number;
  /** Undone over finished, so never above 1. Null with no finish. */
  rate: number | null;
  rate_before: number | null;
  trend: "up" | "down" | "flat" | null;
}

/** WS-27bn RA-5. Failed runs, and the ones that got a later run on the task. */
export interface QualityRetried {
  failed: number;
  retried: number;
  failed_before: number;
  retried_before: number;
  rate: number | null;
  rate_before: number | null;
  trend: "up" | "down" | "flat" | null;
}

/**
 * WS-27bn RA-5 — the `quality` section (`analytics_quality.py`
 * `quality_body`). It reads the last `days` days counted back from now, as
 * the merge rate of the KPI tile does, and never the report period.
 */
export interface QualityReport {
  /** The one plain sentence of the panel (§6.8 E5), from the server. */
  summary: string;
  /** False while agent runs are off for the organization. */
  on: boolean;
  /** False when the scope has no agent pull request, no reopen and no failed run. */
  quality_seen: boolean;
  days: number;
  prs: QualityPrs;
  checks: QualityChecks;
  rework: {
    /** Agents (agent-finished and agent-assisted) and people. Never one person. */
    reopened: { agents: QualityReopened; people: QualityReopened };
    retried: QualityRetried;
  };
  max_rows: number;
}

/** WS-27bn RA-1. The done tasks of a window, by finish label. */
export interface ActorSplit {
  agent_finished: number;
  agent_assisted: number;
  person: number;
}

/**
 * WS-27bn RA-2. One week of `actor_series`: each label, the two groups and
 * the total, all added on the server. `agents` is `agent_finished` plus
 * `agent_assisted`, and `people` is `person`.
 */
export interface ActorWeek extends ActorSplit {
  week_start: string;
  agents: number;
  people: number;
  completed: number;
}

/** WS-27bn RA-2. The cycle time of one group. A median is null, never 0. */
export interface ActorCycleGroup {
  completed: number;
  /** The `agent_assisted` tasks of the group. Always 0 for people. */
  assisted: number;
  measured: number;
  median_hours: number | null;
  p90_hours: number | null;
}

/** WS-27bn RA-2. One agent of a member, with its finishes of the window. */
export interface MemberAgent {
  agent: string;
  client_via: string | null;
  agent_finished: number;
  agent_assisted: number;
  total: number;
}

/**
 * WS-27bn RA-2. The agent finishes of one member (§6.8 E2). `member` is
 * null for the in-app agents, which work for no member. The server sorts
 * the rows by name, never by count (§6.8 E1).
 */
export interface AgentMember {
  member: string | null;
  member_name: string | null;
  total: number;
  agents: MemberAgent[];
}

/** WS-27bn RA-2. "Who did the work", as `WhoDidTheWorkPanel` takes it. */
export interface WhoDidTheWorkReport {
  period_start: string;
  period_end: string;
  actor_summary: string;
  actor_series: ActorWeek[];
  actor_split: ActorSplit;
  agent_members: AgentMember[];
  agent_members_total?: number;
  hidden_people?: number;
  /** The last week of the series is the running week. */
  current_week_partial: boolean;
}

/**
 * WS-27bn RA-2. The figures of the Overview's KPI strip that no section
 * holds (`analytics_agents.kpis_body`). Only a preview with `kpis: true`
 * carries them.
 */
export interface KpisReport {
  runs: {
    /** False while `agent_runs_enabled` is off. Then every count is 0. */
    on: boolean;
    working: number;
    silent: number;
    failed_today: number;
    silent_after_minutes: number;
    members: { member: string; member_name: string | null; working: number; silent: number }[];
    hidden_people?: number;
  };
  merge: {
    days: number;
    merged: number;
    closed: number;
    /** Merged over merged plus closed, 0 to 1, or null when none closed. */
    rate: number | null;
    merged_before: number;
    closed_before: number;
    rate_before: number | null;
    trend: "up" | "down" | "flat" | null;
  };
  time: {
    finished: number;
    run_tasks: number;
    median_hours: number | null;
    total_hours: number | null;
    /** `agent_time_less_waits`: start to the agent's last act, less the waits. */
    basis: string;
  };
  cost: {
    /** Always null until usage capture (SW-20) exists. Never 0. */
    per_task: number | null;
    source: string | null;
    known_tasks: number;
    finished: number;
    share: number | null;
    reason: string;
  };
}

/** WS-27bn R3d — the three reasons a person needs help. */
export type PulseHelpReason = "blocked" | "stale" | "waiting_overdue";

/** One focus task on a pulse card: in progress, or due today or tomorrow. */
export interface PulseFocusTask {
  id: string;
  title: string;
  task_number: number | null;
  /** OP-12b — the task's project, so a name can map through `displayRowProject`. Absent on an older gateway. */
  project_id?: string | null;
  project_name: string | null;
  due_at: string | null;
  in_progress: boolean;
  /** Only on the reader's own card: the reader scheduled it for today. */
  scheduled_today?: boolean;
}

/**
 * One overdue waiting item. Only the reader's own card carries these. The
 * item is judged on `expected_by`, or on `due_at` when nobody stated a
 * promise: the rule of `app/tasks/lib/waiting.ts`.
 */
export interface PulseWaitingItem {
  id: string;
  title: string;
  task_number: number | null;
  project_name: string | null;
  expected_by: string | null;
  due_at?: string | null;
}

/**
 * WS-27bn R3d — one card of the `pulse` section.
 *
 * ⚠️ **The HR half is decided PER ROW, by key presence** (edit E4). A row
 * the reader may not see the HR half of has NO `pill`, `status`,
 * `has_room` or hours key. They are absent, never null. The reader's own
 * row carries them even without the grant (the self door).
 *
 * ⚠️ **`waiting` and `waiting_count` are on the reader's own row only**
 * (owner Q6), and that binds an admin too.
 */
export interface PulseRow {
  assignee: string;
  name: string | null;
  open_tasks: number;
  overdue: number;
  blocked_count: number;
  stale_count: number;
  focus: PulseFocusTask[];
  focus_total: number;
  help_reasons: PulseHelpReason[];
  needs_help: boolean;
  pill?: "behind" | "at_risk" | "overloaded" | "idle" | "on_track";
  pill_reason?: string | null;
  hours_basis?: boolean;
  working_hours_this_week?: number;
  committed_hours_this_week?: number;
  status?: "on_leave" | "behind" | "at_risk" | "overloaded" | "idle" | "on_track";
  has_room?: boolean;
  waiting_count?: number;
  waiting?: PulseWaitingItem[];
}

/**
 * WS-27bn R3d — the `pulse` section (`analytics_pulse.py` `pulse_body`).
 *
 * ⚠️ **The server filters the rows** (edit E5). An admin gets every card,
 * up to twenty. Any other reader gets their own card only, and
 * `hidden_people` counts the cards the server kept back.
 */
export interface PulseReport {
  /** The one UTC day the section read. */
  today: string;
  stale_days: number;
  /** The READER's grant. A panel decides the HR half per row, not by this. */
  hr_visible: boolean;
  people_total: number;
  hidden_people: number;
  /** Says that "behind two runs in a row" is not checked yet (R4). */
  help_note: string;
  rows: PulseRow[];
}

export interface StuckReport {
  project_id: string | null;
  scope: "portfolio" | "node";
  /**
   * Open tasks by how long they have sat untouched. Bands are DISJOINT.
   *
   * ⚠️ **The server sends a LIST of `{band, n}`, and this said
   * `Record<string, number>` until 2026-09-17.** The panel then asked
   * `"under_7d" in data.stale`, which on an array tests indices, so it was
   * always false and the histogram drew an empty bar with no legend.
   * Nothing threw and nothing failed a typecheck — `api.call` casts.
   *
   * Typed loosely on purpose, and read through `analyticsRead.staleBands`,
   * which accepts either shape. The same class of defect has now landed
   * three times in this one panel.
   */
  stale?: { band: string; n: number }[] | Record<string, number>;
  /**
   * WS-27bn R2b. Optional, because a REPORT's `stuck` section carries only
   * the overdue half. `StuckPanel` then draws no band chart and no blocked
   * list, and it never says "No open work" about work it was not sent.
   */
  blocked?: {
    id: string;
    title: string;
    task_number: number | null;
    due_at: string | null;
    parent_task_id?: string | null;
    /** D-PM-38 — see `TaskRow.parent`. */
    parent?: ParentFact | null;
  }[];
  blocked_total?: number;
  /**
   * ⚠️ Overdue BY PROJECT, which is what §9.12.7(a) asks for.
   *
   * The server answered a bare integer here until 2026-09-17 while this type
   * declared a list. Nothing threw: `number.length` is undefined and
   * `undefined > 0` is false, so the Overdue section rendered nothing at all.
   * A total also cannot answer the question the section is for, which is
   * WHERE the late work is.
   */
  overdue: { project_id: string; name: string; overdue: number }[];
  overdue_total: number;
}

export interface LoadRow {
  /** `null` is the UNASSIGNED bar — usually the real finding, never a gap. */
  assignee: string | null;
  /**
   * The person's name, when the payload carries one (`projects_reports.md`
   * §6.5 item 17). `LoadPanel` shows it in place of the address. Optional: no
   * server sends it yet, and the panel then shows the address.
   */
  name?: string | null;
  open_tasks: number;
  overdue: number;
  /**
   * Seven ROLLING days, which is why it is not called `this_week`. A calendar
   * week shrinks as the week runs, and it needs a timezone a subtree may not
   * share. See the route's docstring.
   *
   * WS-27bn R2b: optional, so a report body from a server before R2b still
   * draws. `LoadPanel` drops an absent bucket and says nothing about it.
   */
  due_next_7d?: number;
  later?: number;
  /**
   * ⚠️ **ESTIMATED effort, never logged effort.** Nothing in this product
   * records hours worked — `pm_tasks` has `estimate_mins` and no actual.
   * This is what somebody GUESSED the plate weighs.
   */
  est_mins?: number;
  /**
   * How many of `open_tasks` carry an estimate at all. The coverage, and it
   * is not optional: 40h over 3 of 30 tasks is not 40h of work.
   */
  estimated?: number;
}

/**
 * Estimated effort in scope, in both directions.
 *
 * ⚠️ **`basis` is always `"estimate"` today, and the field exists so a client
 * cannot quietly start calling this logged time.** There is no time tracking
 * in the product. "Spent" is the estimate of work that reached `done`.
 *
 * ⚠️ **Counted over TASKS.** A two-assignee task is on two plates in
 * `people` and is one task here, so these never add up from those rows.
 */
export interface EffortReport {
  left_mins: number;
  /** Open tasks carrying an estimate. */
  left_estimated: number;
  /** All open tasks. `left_estimated / left_tasks` is the coverage. */
  left_tasks: number;
  spent_mins: number;
  spent_estimated: number;
  spent_tasks: number;
  basis: "estimate";
}

export interface LoadReport {
  project_id: string | null;
  scope: "portfolio" | "node";
  /**
   * WS-27bn R5a. The rows the server removed for a reader who is not an
   * admin. Absent for an admin, and the panel then prints no line.
   */
  hidden_people?: number;
  /**
   * ⚠️ Counted over TASKS, so it is SMALLER than the sum of `open_tasks`. A
   * task with two assignees is on both plates and counts for both. Never
   * derive this by adding the rows.
   */
  total_tasks: number;
  /** Absent in a REPORT's section (WS-27bn R2b). The panel then omits it. */
  people_total?: number;
  people: LoadRow[];
  /**
   * ⚠️ Optional because the SERVER sends it always, and a client must still
   * survive the deploy window where it does not. Absent means "not said",
   * which is never the same as zero.
   */
  effort?: EffortReport;
  /** People with a name on open work. Excludes the unassigned bucket. */
  people_named?: number;
  /** WS-27bn RA-6. Optional: an older server sends none. */
  needs_owner?: NeedsOwner;
}

export interface ThroughputWeek {
  /** ISO Monday, in UTC. A date, never an instant. */
  week_start: string;
  /**
   * WS-27bn R2b. Every figure below `week_start` is optional, because a
   * REPORT's throughput section sends the weekly count only, and its summary
   * has no `completed`. Absent is "not sent", never zero. `ThroughputPanel`
   * hides a figure it was not sent.
   */
  completed: number;
  cancelled?: number;
  /** Completions that HAD a recorded start. The median's denominator. */
  measured?: number;
  /** Completions with no `in_progress` ever recorded. Not a zero — absent. */
  no_start?: number;
  /** `null` when nothing measurable finished. ⚠️ Never render null as 0. */
  median_hours?: number | null;
  p90_hours?: number | null;
}

export interface ThroughputReport {
  project_id: string | null;
  scope: "portfolio" | "node";
  weeks: number;
  series: ThroughputWeek[];
  /** The last bucket is the current week, and the week is not over. */
  current_week_partial: boolean;
  summary: Partial<Omit<ThroughputWeek, "week_start">>;
  /** WS-27bn RA-2. A report's section only: the split of people and agents. */
  actor_cycle?: { people: ActorCycleGroup; agents: ActorCycleGroup };
  /** WS-27bn RA-2. The one sentence of the split (§6.8 E5), from the server. */
  actor_summary?: string;
}

export interface FinishedProject {
  project_id: string;
  name: string;
  completed: number;
  cancelled: number;
  /** WS-27bn R2b: a report passes it through, so it may be absent in a deploy window. */
  median_hours?: number | null;
}

export interface FinishedReport {
  project_id: string | null;
  scope: "portfolio" | "node";
  weeks: number;
  /**
   * ⚠️ The REPORT's window, not the dashboard's. `true` drops the running
   * week, because a weekly report describes a week that ended — see the
   * route's `_window`.
   */
  skip_current_week: boolean;
  /**
   * ⚠️ Both dates come from the SERVER and must not be re-derived here. A
   * client that works them out from its own clock disagrees across a timezone
   * or a midnight, and two copies of one report then name different weeks.
   */
  period_start: string;
  /** INCLUSIVE — the last day the window contains. */
  period_end: string;
  projects: FinishedProject[];
  total_completed: number;
  total_cancelled: number;
  /** Absent in a REPORT's section, which the panel does not read anyway. */
  median_hours?: number | null;
}

/**
 * WS-27bk §9.12.8 — a saved report definition.
 *
 * ⚠️ It holds the QUESTION, never the answer. `config` is the period and the
 * sections; the numbers arrive only from `renderReport`, which re-runs
 * §9.12.7's own SQL. A cached total here would be the second set of numbers
 * §9.12.8 exists to prevent.
 */
export interface ReportRow {
  id: string;
  /** `null` is the PORTFOLIO — the scope a weekly report usually wants. */
  project_id: string | null;
  scope: "portfolio" | "node";
  name: string;
  config: ReportConfig;
  created_by: string;
  created_at: string;
  /**
   * WS-27bn R2. True when the caller wrote this report. The SERVER decides,
   * from the authenticated caller. "Your reports" reads it.
   */
  mine?: boolean;
  /**
   * WS-27bn R5d (§9 Q12 and Q13). True when the caller is the author or an
   * admin, so the server lets them change or delete this report. The SERVER
   * decides from one rule. The UI shows Edit only when `can_edit` is true.
   */
  can_edit?: boolean;
  can_delete?: boolean;
}

/**
 * What a report asks: the period, the scope's depth and the sections.
 *
 * ⚠️ The server validates it in `normalise_report_config` and PATCH
 * REPLACES it. So a client always sends the whole object, never a part.
 */
export interface ReportConfig {
  weeks: number;
  /** On for a report: a weekly report describes a week that ENDED. */
  skip_current_week: boolean;
  include_subtree: boolean;
  sections: string[];
  /**
   * WS-27bn R2. The template the report started from, as an origin label.
   * Absent on a report that started from no template. The server refuses an
   * unknown key and a coming-soon key with 422.
   */
  template?: string;
  /**
   * WS-27bn R5a. Who the report is about: one person or one team. Absent
   * means everyone in the scope. `project_id` stays the scope, and the two
   * combine. ⚠️ PATCH replaces the config, so an edit that leaves this out
   * removes the subject.
   */
  subject?: ReportSubject;
  /** EM-13e. What a person wrote for the client. Only `client_update` prints them. */
  client_note?: string;
  client_ask?: string;
}

/** WS-27bn R5a — `config.subject`. The server checks it on each save. */
export type ReportSubject =
  | { kind: "person"; email: string }
  | { kind: "team"; slug: string };

/**
 * WS-27bn R5a — `GET /projects/reports/subjects`: the people and the teams
 * that §7.1 lets the caller report on. The subject chip reads only this.
 */
export interface ReportSubjects {
  /** True for an admin, who may report on everybody. */
  everyone: boolean;
  /** WS-27bn R5b. The caller's own address. The chip names it "Me". */
  me: string;
  people: { email: string; name: string | null }[];
  teams: { slug: string; name: string }[];
}

/**
 * WS-27bn R2 — one entry of `GET /projects/reports/templates`.
 *
 * ⚠️ The client holds NO copy of the catalogue. `reports.py` `TEMPLATES` is
 * the one list, and this type only describes its entries.
 */
export interface ReportTemplate {
  key: string;
  name: string;
  /** The question the template answers, in plain words. */
  question: string;
  scope_kinds: string[];
  available: boolean;
  /** Only on a live template. */
  sections?: string[];
  weeks?: number;
  skip_current_week?: boolean;
  /** Only on a coming-soon template: what it waits for. */
  waits_for?: string;
  /**
   * WS-27bn R5b. `self`: the subject is the reader (T2). `person`: the
   * subject is one person (T6). The server refuses a config with no person
   * subject for either.
   */
  requires_subject?: "self" | "person";
}

/**
 * WS-27bn R1 — the `report` in a preview. No row exists, so it has no id.
 * `RenderedBody` reads only `name` and `scope`.
 */
export interface ReportStub {
  id: null;
  project_id: string | null;
  scope: "portfolio" | "node";
  name: string;
  config: ReportConfig;
}

/** What `POST /projects/reports/preview` answers: a render with a stub. */
export type PreviewReportBody = Omit<RenderedReportBody, "report"> & {
  report: ReportStub;
  /**
   * WS-27bn RA-2. The KPI strip's own figures. Only the Overview asks for
   * them (`kpis: true`), so a saved report and the builder never get them.
   */
  kpis?: KpisReport;
};

/** What `GET /projects/reports/{id}/render` answers. */
/**
 * EM-13a. The report section `milestones` (`analytics_milestones.py`). The
 * server makes every word, so the app, the email and the chat say one thing.
 * `src/lib/reportEmail.ts` owns the part that a message prints.
 */
export interface MilestoneReport extends MilestoneReportWords {
  /** Today in the zone of the project, as `YYYY-MM-DD`. Null with no plan. */
  today: string | null;
  milestones: (MilestoneReportWords["milestones"][number] & {
    id: string;
    due_on: string | null;
    due_words: string;
    /** The first date, when the date moved after it. */
    first_on: string | null;
    first_words: string | null;
    done: number;
    tasks: number;
    progress: string;
  })[];
  holds_up: {
    total: number;
    hidden: number;
    rows: (MilestoneReportWords["holds_up"]["rows"][number] & {
      id: string;
      tone: "late" | "after" | "none";
    })[];
    lines: string[];
  };
}

/**
 * EM-13d. The report section `date_moves` (`analytics_date_moves.py`): the planned
 * date of each milestone over the period, and each move. The server makes every word.
 */
export interface DateMovesReport extends DateMovesWords {
  moved: number;
  hidden: number;
  /** Today in the zone of the project. The period can end before it. */
  today: string | null;
  /** The first and the last day of the picture. Null with no milestone. */
  from_on: string | null;
  to_on: string | null;
  milestones: (DateMovesWords["milestones"][number] & {
    id: string;
    task_number: number | null;
    project_id: string;
    moved: boolean;
    due_on: string | null;
    /** The date before the first move. Null when the two ends are one day. */
    first_on: string | null;
    first_words: string | null;
    change: string;
    /** The planned date on each day that it changed, and on the two ends. */
    points: { on: string; due: string | null }[];
  })[];
  moves: Omit<DateMovesWords["moves"], "rows"> & {
    rows: (DateMovesWords["moves"]["rows"][number] & { milestone_id: string; on: string })[];
  };
}

/**
 * EM-13e. The report section `client_update` (`analytics_client_update.py`): what a
 * client may read, and `for_you`, the lines that only the author may read.
 */
export interface ClientUpdateReport extends ClientUpdateWords {
  for_you: string[];
}

/**
 * EM-13b. The report section `all_projects` (`analytics_all_projects.py`): one
 * lane for each project, the worst first. The server makes every word.
 */
export interface AllProjectsReport extends AllProjectsWords {
  /** Today in the zone of the reader, as `YYYY-MM-DD`. Null with no lane. */
  today: string | null;
  projects: (AllProjectsWords["projects"][number] & {
    id: string;
    met: number;
    total: number;
    /** The milestones with a date that the reader can see. */
    milestones: {
      id: string;
      title: string;
      state: { code: string; word: string } | null;
      due_on: string;
      due_words: string;
    }[];
  })[];
}

export interface RenderedReportBody {
  report: ReportRow;
  /** ⚠️ From the SERVER. Never re-derived from the browser's clock. */
  period_start: string;
  /** INCLUSIVE — the last day the window contains. */
  period_end: string;
  sections: {
    /** EM-13b. Opt-in: each project on one picture. */
    all_projects?: AllProjectsReport;
    /** EM-13d. Opt-in: how the milestone dates moved. */
    date_moves?: DateMovesReport;
    /** EM-13e. What a client may read. It stands alone in a report. */
    client_update?: ClientUpdateReport;
    /** EM-13a. Opt-in, for one project: the answer, then the plan. */
    milestones?: MilestoneReport;
    finished?: {
      projects: {
        project_id: string;
        name: string;
        completed: number;
        cancelled: number;
        /**
         * WS-27bn R2b: passed through from `finished_sql`. Optional, so a
         * body from a server before R2b still draws.
         */
        median_hours?: number | null;
      }[];
      total_completed: number;
      total_cancelled: number;
      /** WS-27bn RA-1. Who finished `total_completed`, by label. */
      actor_split?: ActorSplit;
      /** WS-27bn RA-2. "Who did the work": its sentence, weeks and members. */
      actor_summary?: string;
      actor_series?: ActorWeek[];
      agent_members?: AgentMember[];
      agent_members_total?: number;
      /** WS-27bn RA-2. Sent for a reader who is not an admin only. */
      hidden_people?: number;
    };
    throughput?: {
      /**
       * WS-27bn R5f: each week carries the route's figures. Optional, so a
       * body from a server before R5f still draws.
       */
      series: ThroughputWeek[];
      /** WS-27bn R5f: the summary's completed count, as the route sends it. */
      completed?: number;
      median_hours: number | null;
      measured: number;
      /** WS-27bn R2b: passed through from `_CYCLE_MEASURES`. */
      p90_hours?: number | null;
      no_start?: number;
      cancelled?: number;
      /** WS-27bn RA-1. Who finished `completed`, by label. */
      actor_split?: ActorSplit;
      /** WS-27bn RA-2. The median and the p90 of people and of agents. */
      actor_cycle?: { people: ActorCycleGroup; agents: ActorCycleGroup };
      actor_summary?: string;
    };
    /**
     * WS-27bn R3a. Opt-in. The outlook route's own body, for the report's
     * scope, over the route's own weeks of history (not the report period).
     */
    outlook?: OutlookReport;
    load?: {
      people: {
        assignee: string | null;
        open_tasks: number;
        overdue: number;
        /** WS-27bn R2b: passed through from `load_sql`. */
        due_next_7d?: number;
        later?: number;
        /** WS-27bn R5f: the estimate of each plate, as the route sends it. */
        est_mins?: number;
        estimated?: number;
      }[];
      total_tasks: number;
      /** WS-27bn R5f: passed through from `load_body`. */
      people_total?: number;
      effort?: EffortReport;
      /** WS-27bn R5a. Sent for a reader who is not an admin only. */
      hidden_people?: number;
      /** WS-27bn RA-6. The open tasks with no assignee and no open run. */
      needs_owner?: NeedsOwner;
    };
    /** WS-27bm S7a. Opt-in: present only when the report asked for it. */
    capacity?: {
      people: CapacityRow[];
      people_total: number;
      total_tasks: number;
      hr_visible: boolean;
      horizon_days: number;
      windows: CapacityReport["windows"];
      /** WS-27bn R5a. Sent for a reader who is not an admin only. */
      hidden_people?: number;
    };
    /**
     * WS-27bn R3d. Opt-in. One card for each person who holds open work in
     * the scope, read today. The server removes the cards this reader may
     * not see (§7.1, WS-27bn R5a).
     */
    pulse?: PulseReport;
    stuck?: {
      overdue: { project_id: string; name: string; overdue: number }[];
      overdue_total: number;
      /**
       * WS-27bn R3a. The route's ageing bands, as `{band, n}`. Optional, so
       * a body from a server before R3a still draws.
       */
      stale?: { band: string; n: number }[];
      /** WS-27bn R5f: the route's blocked list, from `blocked_body`. */
      blocked?: StuckReport["blocked"];
      blocked_total?: number;
    };
    /**
     * WS-27bn RA-3. What waits on a person: agent questions, agent work for
     * a review and blocked handoffs, with the answer time of the period.
     */
    waiting?: WaitingReport;
    /**
     * WS-27bn RA-4. How agent runs end: 14 days of outcomes, the success
     * rate, the silent runs now and the run sizes.
     */
    agent_runs?: AgentRunsReport;
    /**
     * WS-27bn RA-5. Agent pull request outcomes, rework and CI red, over
     * the last 14 days and the 14 days before.
     */
    quality?: QualityReport;
    /**
     * WS-27bn R3c. Opt-in. Open tasks that lack an assignee, a due date or an
     * estimate, and tasks in progress with no change. It reads the state now.
     */
    hygiene?: HygieneReport;
    /** WS-27bm S7c. Opt-in: present only when the report asked for it. */
    conflicts?: {
      rows: ConflictRow[];
      total: number;
      by_kind: ConflictsReport["by_kind"];
      hr_visible: boolean;
      horizon_days: number;
      window: ConflictsReport["window"];
      /** WS-27bn R5a. Sent for a reader who is not an admin only. */
      hidden_people?: number;
    };
    /**
     * WS-27bn R3b. Opt-in. The rebalance route's own body, with `pickups`
     * capped at twenty and `pickups_total` beside it.
     */
    rebalance?: RebalanceReport;
  };
}

/**
 * WS-27bh — a registered task type. `pm_task_types` since migration 146.
 *
 * `icon` is a Lucide name and `color` goes through `resolveHue`, the same
 * path a tag's colour takes — never a palette of its own.
 */
export interface TaskTypeRow {
  id: string;
  /** `null` means ORG-WIDE — see `TagRow.project_id` (WS-27bj / D-PM-16). */
  project_id?: string | null;
  /** See `TagRow.owner_hidden` (task 6484). */
  owner_hidden?: boolean;
  name: string;
  /** EM-6: the word a person reads. `name` stays the stored one. */
  label?: string | null;
  icon?: string | null;
  color?: string | null;
  is_default?: boolean | null;
  is_system?: boolean | null;
  /** A top-level type (migration 168). Epic carries it and keeps it. */
  is_epic?: boolean | null;
}

// ── WS-39 EM-2 and EM-6: the plan of a project (§13.10.5, §13.10.8) ─────────

/** The state of a milestone, computed by the gateway. Show `word` and `line`. */
export interface MilestoneState {
  code: "met" | "no_tasks" | "ready_to_check" | "late" | "at_risk" | "on_track";
  word: string;
  line: string | null;
}

/** WS-39 EM-7. The nearest milestone above a task, as `milestone_rows.py` gives it. */
export interface MilestoneFact {
  id?: string;
  title?: string;
  /** A milestone that the reader cannot see. It has no id and no title. */
  hidden?: boolean;
  /** An archived milestone. No id and no title: it has no group and no chip. */
  archived?: boolean;
  /** True when the milestone is the parent of the task. */
  direct: boolean;
}

export interface PlanTaskRef {
  id: string;
  task_number: number | null;
  title: string;
  project_id: string;
  project_name: string | null;
  due_at: string | null;
  status: string | null;
  category: string | null;
  updated_at: string;
}

export interface PlanMilestone extends PlanTaskRef {
  outcome: string | null;
  slices: { done: number; total: number };
  estimate_mins: { done: number; total: number };
  /** Tasks below it that the reader cannot see. */
  hidden: number;
  state: MilestoneState | null;
}

export interface PlanRead {
  project_id: string;
  archived: boolean;
  milestones: PlanMilestone[];
  milestones_total: number;
  milestones_hidden: number;
  /** Top-level tasks in no milestone, 50 at a time. */
  tasks: PlanTaskRef[];
  tasks_total: number;
  tasks_hidden: number;
  next_cursor: string | null;
}

export interface PlanApplyBody {
  project_id: string;
  idempotency_key: string;
  confirm_access?: string[];
  milestones: {
    milestone_id?: string;
    name?: string;
    date?: string;
    outcome?: string;
    checks?: string[];
    tasks?: ({ task_id: string } | { key: string; title: string })[];
  }[];
}

export interface PlanApplyResult {
  plan_id: string;
  project_id: string;
  replayed: boolean;
  milestones: { id: string; title: string; task_number: number | null; made: boolean }[];
  tasks: { id: string; title: string }[];
  moved: {
    id: string;
    title: string;
    moved_from: { id: string; title: string } | null;
    /** The `updated_at` that this plan left on the task (EM-7). */
    version?: string | null;
  }[];
  unchanged: { id: string; title: string }[];
  hidden: number;
}

export interface PlanUndoResult {
  plan_id: string;
  left: { id: string; title: string | null; reason: string; message: string }[];
  restored: { id: string; title: string }[];
  archived: { id: string; title: string }[];
  hidden: number;
}

/** One row of `GET /projects/tasks/{id}/subtree` (D-OP-10). */
export interface SubtreeRow {
  id: string;
  parent_task_id: string | null;
  title: string;
  status_name: string | null;
  status_category: string | null;
  archived: boolean;
}

/** WS-MCP SW-23 — the three results of a run of a Check. */
export type CheckResult = "open" | "passed" | "cannot_run";

/**
 * WS-MCP SW-23 — the Check of a task, as `checks.attach_check` sends it. The
 * text and the evidence are words that a person or an agent wrote.
 */
export interface TaskCheck {
  text: string;
  /** The instant of the last reported run, or `null` when none ran yet. */
  last_run_at: string | null;
  last_result: CheckResult | null;
  last_evidence: string | null;
  /** Never run, or not run for seven days. The gateway decides it. */
  due: boolean;
}

export interface TaskRow {
  id: string;
  project_id: string;
  /**
   * The space of the task. Null when this member cannot see that space, and
   * then `root_hidden` is true (task 6656). Read lanes, fields and tags with
   * `useTaskById.rootOf`, which falls back to `project_id`.
   */
  root_project_id: string | null;
  root_hidden?: boolean;
  /**
   * WS-64 OP-8 (D-OP-12). False when the server will refuse this member's
   * delete. The list, the delta feed and the task read carry it, from
   * `authority.py`. Only `false` hides Delete, and the server decides.
   */
  can_delete?: boolean;
  task_number?: number | null;
  parent_task_id?: string | null;
  type_id?: string | null;
  /**
   * WS-27bh — `manual | import | email | agent | automation` (migration 146).
   * `TaskModel` has always sent it; nothing declared it, so nothing read it.
   */
  source?: string | null;
  /**
   * When somebody filed this task, or null.
   *
   * ⚠️ On `TaskModel` since WS-27w and declared by no client until now, so
   * every surface treated an archived task as live. It only ever ARRIVED on
   * a read that asked for archived tasks, which is why nothing noticed.
   */
  archived_at?: string | null;
  /**
   * Migration 210 — the task this one was folded into, or absent.
   *
   * ⚠️ **A task carrying this is ALWAYS archived**, and the database
   * enforces it (`pm_tasks_merged_is_archived`). So a surface may read this
   * as "and it is on the Archived shelf" with no second check — which is
   * what lets the archive list merged tasks without a query of its own.
   *
   * Its content is NOT here any more: comments, history and attachments
   * moved to the task it names.
   */
  merged_into_task_id?: string | null;
  merged_at?: string | null;
  merged_by?: string | null;
  status_id: string;
  title: string;
  description?: string | null;
  /** The matrix's Important is `importance >= 2` (D78, `IMPORTANT_AT`). */
  importance?: number | null;
  /** D78 — the matrix's shared Leveraged input. Migration 218. */
  leveraged?: boolean | null;
  estimate_mins?: number | null;
  /**
   * WS-27q — a floating calendar date (`DATE`, not an instant), which is why
   * it is never routed through `new Date()`: that would read it as midnight
   * UTC and move it a day west of Greenwich. A column that has existed since
   * migration 146 and had no surface until the calendar.
   */
  start_date?: string | null;
  due_at?: string | null;
  completed_at?: string | null;
  tags?: string[];
  created_at?: string | null;
  /**
   * The row version `TaskModel` sends. An If-Match write names it, so a
   * write after somebody else's answers 412 (D-PM-20, D79 Undo).
   */
  updated_at?: string | null;
  assignees?: string[];
  view_position?: number | null;
  view_group_key?: string | null;
  /**
   * WS-27l — values keyed by `field_key`. Always an object, never absent: the
   * column is `NOT NULL DEFAULT '{}'`, so a missing key means the field is
   * unset rather than that the values have not loaded.
   */
  custom_fields?: Record<string, unknown>;
  /**
   * WS-27s — the two counts a card draws, aggregated for the whole page rather
   * than fetched per row. Always present on the list endpoint; optional here
   * because the same type describes a row from `getTask`, where the panel reads
   * the full relations block instead.
   */
  subtasks?: { done: number; total: number };
  blocked_by_count?: number;
  /**
   * D-PM-38 — the parent of a subtask, under the reader's grants: its
   * `{id, ref, title, archived}`, or `{hidden: true}` when the reader cannot
   * see it, or `null` for a top-level task. `ParentCrumb` draws it.
   */
  parent?: ParentFact | null;
  /** WS-39 EM-7. Absent while `PROJECTS_PLAN_VIEW_ORGS` is off for the org. */
  milestone?: MilestoneFact | null;
  /**
   * D77 — minutes every member has timed on this task (their overlay
   * actuals, summed). Only the single read (`GET /tasks/{id}`) carries it;
   * the list endpoint does not, so a board row reads `undefined`.
   */
  time_spent_mins?: number;
  /**
   * SP-9 — the roll-up of an EPIC over every descendant the reader can see.
   * Only the single read carries it, and only for a task whose type is an
   * epic type. `subtasks` above still counts the direct children.
   */
  rollup?: EpicRollup;
  /**
   * WS-55 EA-12c — the derived state of the newest open agent run, or null
   * when the task has none (`external_agent_access.md` §12.1, EA12-10).
   * The run types live in `agentRuns.ts`, with the two optional run facts
   * below, which are an assumption of this slice (see `AgentRowFacts`).
   */
  agent_state?: AgentState | null;
  agent_client_via?: string | null;
  agent_member_email?: string | null;
  /**
   * WS-MCP SW-7b — the name that the agent gave its session, such as
   * "backend-worker-3". Display data only. The card shows it beside the client.
   */
  agent_label?: string | null;
  /**
   * SW-5 — who holds the task now: the member, the client, since when. The
   * gateway sets it for an open run (`filters.held_by_of`). Null for a free task.
   */
  held_by?: TaskHeldBy | null;
  /**
   * FLEET-4 (task 5084) — the Claude limit that holds the open run, and the
   * future reset of a subscription limit. The gateway sends both keys only
   * while `AGENT_LIMIT_ALERTS_ORGS` holds the organization.
   */
  paused_limit?: PausedLimit | null;
  paused_resets_at?: string | null;
  /**
   * WS-55 EA-13d (EA3-41) — the first line of the newest thing the agent said
   * on its open run, at most 140 characters. The pill shows it on hover.
   */
  agent_note?: string | null;
  /**
   * Task 1045a (`agent_coordination.md` §3.2) — the wait of a run that reads
   * `waiting`: what it waits on and when the wait ends. Null in any other state.
   */
  agent_waiting?: Pick<AgentWaiting, "on" | "until"> | null;
  /**
   * FORGE-W8 (task 6065, `metorite_forge.md` §11.6a) — the newest run of the
   * task ended, and the viewer did not open the task since. The list read and
   * the delta feed send it only while `AGENT_READY_ORGS` holds the org. The
   * key is then absent, and `AgentReady` draws nothing.
   */
  agent_ready?: AgentReadyFacts | null;
  /**
   * Task 1045c — the open strand of the run (`stranded` of the runs wire).
   * The gateway fills it from the open run of the task (task 1045d,
   * `filters.stranded_of`). Null when the run has no open strand.
   */
  agent_stranded?: AgentStrandFacts | null;
  /**
   * SW-32 (task 1049) — the plan of the open run, as a count and the step in
   * progress. Null while the run has no plan.
   */
  agent_plan?: AgentPlanSummary | null;
  /**
   * WS-55 EA-13d (EA3-48) — the ONE pull request that the gateway picked for
   * the task, with its CI. `lib/taskCard.pullRequestChip` draws it.
   */
  pr?: PullRequestFact | null;
  /**
   * WS-55 EA-13e (EA3-49) — an agent worked on this task, by the rule of
   * `agent_worked.py`. The "Agent work" filter reads it.
   */
  agent_worked?: boolean | null;
  /**
   * WS-MCP SW-23 — the Check of the task: a read-only command that an agent
   * runs, with its last result. Absent while the gateway's Check flag is off,
   * and `null` for a task with no Check. `TaskCheckBlock` draws it.
   */
  check?: TaskCheck | null;
  /**
   * WS-64 OP-11 — the CALLER's overlay, on a read with `with_overlay=1`
   * (`mine.attach_my_overlay`). `disposition` is the effective one (D77).
   * Absent on every other read.
   */
  disposition?: string | null;
  is_triaged?: boolean;
  /**
   * D170 (INB-1) — "New": assigned to me on a company board and I have not
   * stated a disposition yet (`mine.new_work`). A disposition write clears it.
   */
  is_new?: boolean;
  is_mine?: boolean;
  context?: string | null;
  energy?: string | null;
  defer_until?: string | null;
  /** WS-64 OP-11 — the stage of the row's status, for a board of many projects. */
  status_category?: string | null;
}

export interface StatusRow {
  id: string;
  /** The status-set owner. `null` when the member cannot see it (task 3885). */
  project_id: string | null;
  name: string;
  color: string;
  position: number;
  category: string;
  /**
   * ⚠️ Still on the wire, read by nothing (owner directive 2026-09-06).
   *
   * The first lane by position is where work starts. A flag was a second
   * answer to a question the order already answered, and it was the answer
   * nobody could see — on the dev database it sat on `backlog` for every
   * space, leaving three of four category columns with no answer at all.
   * The column is dropped in a later release (R6).
   */
  is_default: boolean;
}

/**
 * A project below the owner that keeps its own set (PST-1, §9.4).
 *
 * ⚠️ `path` and `used_by` are optional for the release window: an old gateway
 * sends `{id, name}` only. The copy module reads them with a default.
 */
export interface StatusSetOverride {
  id: string;
  name: string;
  /**
   * The names above it, from the first one the caller can see. A hidden
   * run after a visible name is one "…", so no hidden name reaches the browser.
   */
  path?: string[];
  /** Projects that use ITS set, it left out. */
  used_by?: number;
}

/** Where a project's lanes come from — `projectsApi.statusSet`. */
export interface StatusSetInfo {
  project_id: string;
  /** Does this node carry its own set, rather than using an ancestor's? */
  owns: boolean;
  /**
   * Where the lanes come from TODAY. Equals this node when `owns`. Task 3885:
   * `null` when the owner is a space that the member cannot see, and then
   * `owner_name` is "a space you cannot see" and `owner_hidden` is true.
   */
  owner_id: string | null;
  owner_name: string;
  owner_hidden?: boolean;
  /**
   * Where inheriting would take it — the status owner of the PARENT.
   *
   * ⚠️ Not the same as `owner_*`, and the difference is the whole reason this
   * field exists. While a node inherits, the two agree, which is why one field
   * served both for ten days. Once it owns its set, `owner_name` is the node
   * ITSELF — so a control labelling the inherit option with it offered
   * "Inherit from Mobile App" while configuring Mobile App (owner report,
   * 2026-09-16).
   *
   * `null` on a space, which has nothing above it.
   */
  inherit_from_id: string | null;
  inherit_from_name: string | null;
  /** Task 3885: the inherit target is a space that the member cannot see. Its id is then `null`. */
  inherit_from_hidden?: boolean;
  /*
   * ⚠️ The PST-1 fields below are optional for the release window. For a few
   * minutes an old gateway sends none of them, and the screen then draws the
   * sentences with no count (`statusSetCopy.ts`).
   */
  /** The kind of the owner node. A space is a root (PST-1, §9.4). */
  owner_kind?: "space" | "project";
  /**
   * Projects that use the set, the owner left out. It counts every depth
   * below the owner and stops at a node that owns a set. It leaves a folder
   * out, because a folder holds no lanes. It counts projects the caller
   * cannot see, because an edit changes them too. It is the N of "shared
   * with N" (§9.4).
   */
  used_by?: number;
  /**
   * Every board that an edit changes: `used_by`, plus the owner when its own
   * board shows lanes. A team space shows none, and a project does. The N
   * of "A change here changes the lanes of N projects".
   */
  reach?: number;
  /**
   * Projects under the OWNER that keep their own lanes — an edit here does not
   * reach them.
   *
   * ⚠️ Read of the owner, not of this node. An inheriting project is editing
   * its ancestor's set, so the breakaways that matter are that set's.
   *
   * Immediate breakaways only. A project that overrode a project that overrode
   * this one was never getting these lanes, and listing it would grow this
   * list with the tree rather than with the decisions somebody took.
   *
   * Only the ones the caller can see (PST-1). `hidden_overrides` counts the
   * rest, and no name of them reaches the browser.
   */
  overrides: StatusSetOverride[];
  /** Breakaways the caller cannot see. The UI counts them and names none. */
  hidden_overrides?: number;
  /** False on a space: there is nothing above it to inherit from. */
  can_inherit: boolean;
  /** A set it owned before, kept so switching back restores those lanes. */
  has_dormant_set: boolean;
  /** May the caller change these lanes? The server's own rule. */
  may_edit: boolean;
  /**
   * WS-64 PJM-2 — may the caller give THIS project its own set, or take the
   * parent's? A member of a sub-project may, also when the lanes belong to a
   * space above. Absent while projects have no members: then `may_edit` rules.
   */
  may_switch?: boolean;
}

export interface StatusSetChange {
  mode: "inherit" | "own";
  /** `own` only — the node whose lanes to duplicate. */
  copy_from?: string;
  /** `{old status id: target lane NAME}`. See `setStatusSet` for why a name. */
  mapping?: Record<string, string>;
}

/** One lane the scope's tasks sit in now, and where they would land. */
export interface StatusMove {
  status_id: string;
  name: string;
  category: string;
  tasks: number;
  /** The lane survives the switch by name AND category, so nothing moves. */
  unchanged: boolean;
  /** The pre-filled target lane NAME, or null when the rule found none. */
  suggested: string | null;
  /** Does the suggested lane close a task? Null when there is no suggestion. */
  closes: boolean | null;
  closed_now: boolean;
}

export interface StatusSetPreview {
  lanes: StatusRow[];
  moves: StatusMove[];
  moving: number;
  completing: number;
  reopening: number;
}

export interface StatusSetResult {
  project_id: string;
  owns: boolean;
  /** `null` when the new owner is a space that the member cannot see (task 6484). */
  owner_id: string | null;
  owner_hidden?: boolean;
  moved: number;
  completed: number;
  reopened: number;
}

export interface ActivityRow {
  id: string;
  task_id?: string | null;
  /**
   * Migration 208 — the comment this comment answers, or absent/null for a
   * top-level entry.
   *
   * ONE level: the gateway refuses a reply to a reply, so a client never has
   * to render a third rung. Carried on every activity shape rather than on a
   * comment-only type, because the timeline is one stream and a second row
   * shape is the split that makes a caller guess which one it holds.
   */
  parent_id?: string | null;
  type: string;
  body?: string | null;
  meta?: Record<string, unknown> | null;
  created_by?: string | null;
  created_at?: string | null;
  /**
   * WS-27j — people this comment named who could not be notified, because they
   * cannot see the task. Present on the POST response only; the timeline does
   * not carry it, since who was reachable is a fact about the moment of
   * posting rather than about the comment.
   */
  not_notified?: string[];
}

export interface ViewRow {
  id: string;
  project_id: string;
  name: string;
  view_type: string;
  /**
   * Filters and grouping, in the gateway's key names. Read it through
   * `grouping.fromConfig` rather than indexing into it — the server drops keys
   * it does not know, so a view written by a newer client comes back thinner
   * than it went in, and every field here is optional in practice.
   */
  config: Record<string, unknown>;
  position?: number | null;
  /**
   * WS-27ae — the CALLER's own overlay on this view (`pm_view_user_state`),
   * attached by `GET /nodes/{id}/views`. Presentation keys only
   * (`grouping.VIEW_USER_STATE_KEYS`). S3 reads and writes its `subtasks`.
   * Absent on a view the caller has never arranged, and on a create's reply.
   */
  user_state?: Record<string, unknown>;
}

/** WS-27m — a registered tag. `task_count` is present on the list endpoint. */
export interface TagRow {
  id: string;
  /**
   * `null` means ORG-WIDE (WS-27bj / D-PM-16): the tag belongs to the whole
   * organization rather than this project, and the list is `org-wide ∪
   * root-local` with root-local shadowing.
   *
   * ⚠️ **This is the ONLY declaration of `TagRow`, and it must stay that way.**
   * `lib/tags.ts` carried a second copy until H-6 collapsed it, and the two
   * were assignable only for as long as they happened to agree. Widening this
   * field and not its twin is what surfaced the duplication. `lib/tags.ts` now
   * re-exports this type, so both import paths still resolve here.
   */
  project_id: string | null;
  /**
   * Task 6484. True for a row of a root that the member cannot see. Then
   * `project_id` is null too, and the row is NOT org-wide. Read both through
   * `lib/vocabOwner.ts`, never `project_id === null` alone.
   */
  owner_hidden?: boolean;
  name: string;
  color: string;
  description?: string | null;
  task_count?: number;
  /** How many tasks a rename rewrote. Present on the PATCH response only. */
  retagged?: number;
}

/** WS-27l — a custom field definition. Shape mirrors the gateway's row. */
export interface FieldRow {
  id: string;
  /** `null` means ORG-WIDE — see `TagRow.project_id` (WS-27bj / D-PM-16). */
  project_id: string | null;
  /** See `TagRow.owner_hidden` (task 6484). */
  owner_hidden?: boolean;
  field_key: string;
  name: string;
  description?: string | null;
  field_type:
    | "text"
    | "number"
    | "date"
    | "select"
    | "multi_select"
    | "boolean"
    | "url";
  options: string[];
  position: number;
  /** Migration 192. The move dialog asks for these before a task may enter. */
  required?: boolean;
  created_by?: string | null;
  /** Open tasks holding a value. Only `vocabulary()` sends it, and only to an admin. */
  task_count?: number;
}

/**
 * WS-42 PS-3 — the organization's OWN tags, fields and types (`GET /vocabulary`).
 *
 * Only org-wide rows. `task_count` spans every space, so the gateway sends it
 * only to somebody who may rename (`can_edit`). `can_create` is information:
 * no screen creates an org-wide row yet (HANDOFF H-5).
 */
export interface OrgVocabulary {
  tags: TagRow[];
  fields: FieldRow[];
  types: (TaskTypeRow & { task_count?: number })[];
  can_edit: boolean;
  can_create: boolean;
}

export interface GrantRow {
  id: string;
  project_id: string;
  subject: string;
}

export class ProjectsApiError extends Error {
  constructor(
    message: string,
    readonly status: number,
    /**
     * The gateway's `detail`, as it came. S6c: a 422 from
     * `assert_required_fields_present` carries `{error, message, fields}`,
     * and the move dialog draws `fields` as inputs so the member answers
     * the exact field the refusal named rather than reading its name.
     */
    readonly detail?: unknown
  ) {
    super(message);
    this.name = "ProjectsApiError";
  }
}

/** The field definitions a structured 422 named, or none. */
export function refusedFields(err: unknown): FieldRow[] {
  const detail = err instanceof ProjectsApiError ? err.detail : undefined;
  const fields = (detail as { fields?: unknown } | undefined)?.fields;
  return Array.isArray(fields) ? (fields as FieldRow[]) : [];
}

/**
 * WS-39 LP-1a — one update of a project (`GET /projects/nodes/{id}/updates`).
 * The author picks the health by hand. `body` is the text a person wrote.
 */
export type ProjectHealthValue = "on_track" | "at_risk" | "off_track";

export type ProjectUpdate = {
  id: string;
  project_id: string;
  author: string;
  health: ProjectHealthValue;
  body: string;
  posted_at: string | null;
  drafted_by_ai: boolean;
  via: string | null;
  /** This reader's right to delete it (`authority.may_delete_update`). */
  can_delete?: boolean;
  delete_refusal?: string | null;
};

export type ProjectUpdatesPage = {
  rows: ProjectUpdate[];
  next_before: string | null;
};

/**
 * The one request seam for `/api/projects/*`.
 *
 * Exported as `projectsCall` (WS-39 S3a-client) because the Tasks lens speaks
 * to the same proxy and must not grow a second wrapper: a parallel fetch
 * helper is a parallel error type, a parallel place to forget the
 * Content-Type, and a second answer to "what does a 404 from this API mean".
 * Tasks reading the Projects client is not a layering breach — under D53 the
 * Tasks app IS a lens over Projects.
 */
/**
 * The cache namespace every Projects read is keyed under.
 *
 * One prefix, so a write can invalidate the whole family in one call — see
 * the note on `call` below.
 */
export const PROJECTS_CACHE = "projects/";

/** The key for a read. `useCachedResource` takes this, `call` does the fetch. */
export function projectsKey(
  path: string,
  params?: Record<string, unknown>
): string {
  return cacheKey(`${PROJECTS_CACHE}${path}`, params);
}

/**
 * The analytics scope, as a query string.
 *
 * ⚠️ An ABSENT `project_id` is the portfolio. Sending `project_id=` empty
 * is not the same thing — FastAPI would read it as a string and answer 404 for
 * a node that cannot exist. So the key is omitted rather than blanked.
 */
function scopeQuery(nodeId?: string, weeks?: number, subject?: AnalyticsSubject): string {
  const parts: string[] = [];
  if (nodeId) parts.push(`project_id=${encodeURIComponent(nodeId)}`);
  if (weeks) parts.push(`weeks=${weeks}`);
  if (subject) parts.push(`subject=${subject}`);
  return parts.length ? `?${parts.join("&")}` : "";
}

/**
 * WS-64 OP-11 — the one subject an Analytics read takes: `me`, the caller.
 * A word and never an address (`report_scope.subject_me`). Stuck, Load,
 * Throughput and Finished take it. ⚠️ The Outlook refuses it with a 422
 * (`projects_reports.md`), so `outlook` has no subject argument.
 */
export type AnalyticsSubject = "me";

// WS-39 SP-8b — a write that can move the state of a milestone: a status, a
// date, a parent, a new subtask, an archive, a delete, a move or a merge. The
// page tells the open card to read again (`useTaskWrites`).
// The signal goes out after the server answered, so the read is not early.
const taskWrites = new Set<() => void>();

export function onTaskWrite(listen: () => void): () => void {
  taskWrites.add(listen);
  return () => void taskWrites.delete(listen);
}

function wrote<T>(answer: T, moves: boolean): T {
  if (moves) taskWrites.forEach((listen) => listen());
  return answer;
}

/** The fields of a patch that can move the state of a milestone. */
const movesByPatch = (patch: Record<string, unknown>) =>
  ["status", "status_id", "due_at", "parent_task_id"].some((field) => field in patch);

async function call<T>(path: string, init?: RequestInit): Promise<T> {
  const res = await fetch(`/api/projects/${path}`, {
    ...init,
    headers: {
      ...(init?.body ? { "Content-Type": "application/json" } : {}),
      ...(init?.headers ?? {}),
    },
  });
  const text = await res.text();

  /**
   * ⚠️ **PARSE DEFENSIVELY, AND PARSE AFTER THE STATUS — not before it.**
   *
   * This read used to be `text ? JSON.parse(text) : null`, one line above the
   * `!res.ok` branch. So any error response that was not JSON threw a raw
   * `SyntaxError` HERE, and the careful message below was unreachable for
   * exactly the failures a person most needs explained.
   *
   * It is not a hypothetical shape. Starlette's unhandled-exception response
   * is the nine bytes `Internal Server Error` as `text/plain`, and the proxy
   * relays the upstream content type faithfully. A member saw:
   *
   *     Unexpected token 'I', "Internal S"... is not valid JSON
   *
   * which names the parser rather than the fault, points at no server, and
   * suggests nothing to do. A 502 from a restarting gateway reads the same
   * way. Measured on production 2026-09-20, where a stuck deploy loop was
   * restarting the gateway every five minutes.
   */
  const parsed = readJsonBody(text);
  const body = parsed.value;

  if (!res.ok) {
    throw new ProjectsApiError(
      detailText(body?.detail) || describeFailure(res.status, text),
      res.status,
      body?.detail
    );
  }

  // A 2xx whose body is not JSON is still broken, and silently returning the
  // raw text as `T` would hand a string to code expecting rows — a crash one
  // frame later, blaming the wrong place.
  if (!parsed.ok) {
    throw new ProjectsApiError(
      `The server answered ${res.status} with a reply this app could not read.`,
      res.status
    );
  }

  // Task 1045c: fix the time of each strand now, before a cache keeps it.
  stampStrands(body, Date.now());

  /**
   * ⚠️ A WRITE DROPS EVERY CACHED PROJECTS READ.
   *
   * Bluntly, on purpose. One task edit legitimately changes the board, the
   * table, the timeline, the calendar window, the triage counts and the
   * subtree roll-up — they are lenses on ONE store (D52/D53/D54), so a write
   * that refreshed only the lens you were looking at would leave the other
   * five to disagree with it until something else happened to reload them.
   * That disagreement is the exact bug a single task store exists to prevent,
   * and a per-endpoint invalidation map is how it creeps back in: the map goes
   * stale, and then it lies.
   *
   * The re-read is cheap BECAUSE the cache is stale-while-revalidate — every
   * dropped view keeps painting its last known rows while the new ones land.
   * Nothing blanks. Only a mount with nothing cached ever shows a skeleton.
   */
  const method = (init?.method ?? "GET").toUpperCase();
  if (method !== "GET" && !isReadOnlyPost(method, path)) {
    invalidate(PROJECTS_CACHE);
  }

  return body as T;
}

/**
 * A POST that writes nothing: a preview. It drops no cached read.
 *
 * WS-27bn R1. The report builder previews on each change. While a preview
 * counted as a write, each one dropped every cached Projects read, and every
 * mounted lens read the server again for no change. The chat manifest's
 * `READ_ONLY_POSTS` holds the same rule: each entry ends in `/preview`.
 */
export function isReadOnlyPost(method: string, path: string): boolean {
  if (method.toUpperCase() !== "POST") return false;
  return path.split("?")[0].endsWith("/preview");
}

export { call as projectsCall };

export const projectsApi = {
  // ── SF-7a (task 4380): the GitHub repository of a project ────────────────
  // Dark behind GITHUB_APP_ENABLED and GITHUB_APP_ORGS: the read answers 404.
  githubRepo: (projectId: string) =>
    call<ProjectGitHubRepo>(`nodes/${projectId}/github-repo`),
  linkGithubRepo: (projectId: string, repoId: number) =>
    call<ProjectGitHubRepo>(`nodes/${projectId}/github-repo`, {
      method: "PUT",
      body: JSON.stringify({ repo_id: repoId }),
    }),
  unlinkGithubRepo: (projectId: string) =>
    call<ProjectGitHubRepo>(`nodes/${projectId}/github-repo`, { method: "DELETE" }),

  tree: () =>
    call<{
      rows: ProjectRow[];
      total: number;
      /** OP-3 — the caller's own personal tree, nested at every depth. Absent from an older gateway. */
      personal?: ProjectRow[];
      /** WS-64 PJM-2 — projects have members here (`PROJECT_MEMBERS_ORGS`). */
      members_on?: boolean;
      /** WS-64 PJM-3 — "My projects" or "All projects". Only a person who sees each project gets it. */
      scope?: "mine" | "all";
      /** LOG-1 — the history of a project is on here (`PROJECTS_HISTORY_ORGS`). */
      history?: boolean;
      /** LOG-7 — the lookup of deleted work is on here (`PROJECTS_DELETED_LOOKUP_ORGS`). */
      deleted_lookup?: boolean;
    }>("tree"),

  /** LOG-1 — who made a project, who leads it, and its changes, newest first. */
  history: (projectId: string, before?: string) =>
    call<ProjectHistory>(
      `nodes/${projectId}/history${before ? `?before=${encodeURIComponent(before)}` : ""}`,
    ),

  /** LOG-7 — the deleted projects and tasks, newest first. `query` is of `deletedQuery`. */
  deleted: (query: string) => call<DeletedPage>(`deleted${query}`),

  /** LOG-7 — one deleted item as it was, and a page of its changes. */
  deletedItem: (kind: DeletedKind, id: string, before?: string) =>
    call<DeletedItem>(
      `deleted/${kind}/${encodeURIComponent(id)}${before ? `?before=${encodeURIComponent(before)}` : ""}`,
    ),

  /** WS-64 PJM-3 — keep "My projects" or "All projects" for me, on each device. */
  setScope: (scope: "mine" | "all") =>
    call<{ scope: "mine" | "all" }>("my/scope", {
      method: "PUT",
      body: JSON.stringify({ scope }),
    }),

  /** The subtree roll-up behind every dashboard and every aggregate view. */
  summary: (nodeId: string) =>
    call<NodeSummary>(`nodes/${nodeId}/summary`),

  /** One node the caller can see, or a 404. SF-4 reads a suggested project's name. */
  node: (nodeId: string) => call<ProjectRow>(`nodes/${nodeId}`),

  /** The same shape one level up — every space the caller can see. */
  portfolio: () => call<NodeSummary>("summary"),


  /**
   * §9.12.7 analytics. `nodeId` omitted means the PORTFOLIO.
   *
   * ⚠️ These return finished numbers. Do not post-process them into other
   * numbers in the browser — see the note on `StuckReport`.
   */
  stuck: (nodeId?: string, subject?: AnalyticsSubject) =>
    call<StuckReport>(`analytics/stuck${scopeQuery(nodeId, undefined, subject)}`),
  load: (nodeId?: string, subject?: AnalyticsSubject) =>
    call<LoadReport>(`analytics/load${scopeQuery(nodeId, undefined, subject)}`),
  throughput: (nodeId?: string, weeks?: number, subject?: AnalyticsSubject) =>
    call<ThroughputReport>(
      `analytics/throughput${scopeQuery(nodeId, weeks, subject)}`
    ),
  finished: (nodeId?: string, weeks?: number, subject?: AnalyticsSubject) =>
    call<FinishedReport>(`analytics/finished${scopeQuery(nodeId, weeks, subject)}`),
  /**
   * WS-64 OP-11 — the Overview of My tasks: the `NodeSummary` shape over
   * mine, with `due_soon` and the chip counts in `by_disposition`. It takes
   * no parameter: the member is the session's.
   */
  mySummary: () => call<NodeSummary>("my/summary"),
  /**
   * WS-MDC CC-2: the Today set of the one predicate,
   * `GET /projects/my/today?with_tasks=true`. Each task has the shape of a
   * row of the mine list. With `TODAY_RULE_ORGS` on, the Today chip of My
   * work reads it for each task of the set that the mine list does not hold.
   */
  myTodaySet: () => call<MyTodaySet>("my/today?with_tasks=true"),
  outlook: (nodeId?: string) =>
    call<OutlookReport>(`analytics/outlook${scopeQuery(nodeId)}`),
  /** WS-27bm S7a. The server's default horizon (14 days) unless one is named. */
  capacity: (nodeId?: string, horizonDays?: number) => {
    const scope = scopeQuery(nodeId);
    const horizon = horizonDays ? `horizon_days=${horizonDays}` : "";
    const query = horizon ? (scope ? `${scope}&${horizon}` : `?${horizon}`) : scope;
    return call<CapacityReport>(`analytics/capacity${query}`);
  },
  /** WS-27bm S7c. The server's default horizon (14 days) unless one is named. */
  conflicts: (nodeId?: string, horizonDays?: number) => {
    const scope = scopeQuery(nodeId);
    const horizon = horizonDays ? `horizon_days=${horizonDays}` : "";
    const query = horizon ? (scope ? `${scope}&${horizon}` : `?${horizon}`) : scope;
    return call<ConflictsReport>(`analytics/conflicts${query}`);
  },

  /** §9.12.8 — saved report definitions, and the render of one. */
  reports: () => call<{ reports: ReportRow[] }>("reports"),
  /** WS-27bn R2. The template catalogue, in the server's order. */
  reportTemplates: () =>
    call<{ templates: ReportTemplate[] }>("reports/templates"),
  /** WS-27bn R5b. Who the caller may report on (§7.1). The subject chip. */
  reportSubjects: () => call<ReportSubjects>("reports/subjects"),
  createReport: (body: {
    name: string;
    project_id?: string | null;
    config?: ReportConfig;
  }) =>
    call<ReportRow>("reports", {
      method: "POST",
      body: JSON.stringify(body),
    }),
  /**
   * WS-27bn R1. ⚠️ `config` is REPLACED on the server, never merged. Send
   * the whole config, or the fields left out go back to the defaults.
   */
  patchReport: (id: string, body: { name?: string; config?: ReportConfig }) =>
    call<ReportRow>(`reports/${id}`, {
      method: "PATCH",
      body: JSON.stringify(body),
    }),
  renderReport: (id: string) =>
    call<RenderedReportBody>(`reports/${id}/render`),
  /**
   * WS-27bn R1. Render a config that is not saved. The server writes no row
   * and computes every figure. The browser computes none.
   */
  previewReport: (body: {
    project_id: string | null;
    name: string;
    config: ReportConfig;
    /** EM-13a. The saved report of an edit, which may keep a hidden section. */
    report_id?: string;
    /** WS-27bn RA-2. The Overview asks for its KPI strip. */
    kpis?: boolean;
  }) =>
    call<PreviewReportBody>("reports/preview", {
      method: "POST",
      body: JSON.stringify(body),
    }),
  deleteReport: (id: string) =>
    call<void>(`reports/${id}`, { method: "DELETE" }),

  /**
   * WS-27bk §9.12.4 — re-parent or reorder a node.
   *
   * `parent_project_id: null` makes it a space. `position` is a fractional
   * index between two siblings, omitted when only the parent changes.
   *
   * ⚠️ The server re-stamps `root_project_id` across the whole subtree, so a
   * move changes which status set every task below it reads. That is why the
   * caller must refetch rather than patch the tree in place.
   */
  moveNode: (
    projectId: string,
    parentProjectId: string | null,
    position?: number,
  ) =>
    call<ProjectRow>(`nodes/${projectId}/move`, {
      method: "POST",
      body: JSON.stringify(
        position === undefined
          ? { parent_project_id: parentProjectId }
          : { parent_project_id: parentProjectId, position },
      ),
    }),

  grants: (projectId: string) =>
    call<{ rows: GrantRow[]; total: number }>(`nodes/${projectId}/grants`),

  /** WS-64 PJM-2 (D-OP-18) — who is a member, and who may change that. */
  members: (projectId: string) => call<MembersRead>(`nodes/${projectId}/members`),

  /**
   * WS-64 PJM-2 — add a person, a `group:` or `org`, or change a role. No role
   * keeps the stored one. The server decides who may (`authority.py`).
   */
  grantAccess: (projectId: string, subject: string, role?: MemberRole) =>
    call<GrantRow>(`nodes/${projectId}/grants`, {
      method: "POST",
      body: JSON.stringify(role ? { subject, role } : { subject }),
    }),

  /** WS-64 PJM-2 — remove one grant. */
  revokeAccess: (projectId: string, grantId: string, opts?: { onlyIfUnused?: boolean }) =>
    // `only_if_unused` is for the Undo of an assign (PJM-4): 409 when the
    // person got another task or the admin role since.
    call<{ deleted: string; subject: string }>(`nodes/${projectId}/grants/${grantId}` +
      (opts?.onlyIfUnused ? "?only_if_unused=true" : ""), {
      method: "DELETE",
    }),

  /**
   * WS-39 SP-3a — the cycles of one node, newest first (`cycles.py`, SP-1).
   * Each carries `tasks` (the ones the reader sees) and `hidden`. A 404 means
   * `PROJECTS_SPRINTS_ORGS` does not hold the org: the page hides the Backlog
   * tab (`lib/backlogCanvas.ts::sprintsProbe`).
   */
  cycles: (projectId: string) =>
    call<{ project_id: string; cycles: CycleRow[] }>(`nodes/${projectId}/cycles`),

  /** One cycle with the member tasks the reader sees. */
  cycle: (cycleId: string) =>
    call<CycleDetail>(`cycles/${cycleId}`),

  /** Plan a cycle: a name and two dates. It starts `planned`. */
  createCycle: (
    projectId: string,
    body: { name: string; starts_on: string; ends_on: string },
  ) =>
    call<{ cycle: CycleRow }>(`nodes/${projectId}/cycles`, {
      method: "POST",
      body: JSON.stringify(body),
    }),

  /** Add one task to a planned or an active cycle. A task in another open cycle is 409. */
  addCycleTask: (cycleId: string, taskId: string) =>
    call<{ cycle_id: string; task_id: string; added: boolean }>(`cycles/${cycleId}/tasks`, {
      method: "POST",
      body: JSON.stringify({ task_id: taskId }),
    }),

  /** Take one task out of a planned or an active cycle. It goes back to the backlog. */
  removeCycleTask: (cycleId: string, taskId: string) =>
    call<{ cycle_id: string; task_id: string; removed: boolean }>(
      `cycles/${cycleId}/tasks/${taskId}`,
      { method: "DELETE" },
    ),

  /**
   * The lanes this node USES, plus how many tasks sit in each.
   *
   * `counts` is keyed by status id and scoped to the projects this set
   * governs. It arrives with the lanes rather than from a second call because
   * every consumer needs both at once — the editor prints the number on the
   * row, and no delete can be offered safely without it.
   */
  statuses: (projectId: string) =>
    call<{
      rows: StatusRow[];
      total: number;
      counts: Record<string, number>;
      /** `null` when the owner is a space that the member cannot see (task 3885). */
      owner_id: string | null;
      owner_hidden?: boolean;
    }>(`nodes/${projectId}/statuses`),

  /**
   * ── Which set a project uses (migration 196) ───────────────────────────────
   *
   * A project uses the set of the NEAREST node at or above it that owns one.
   * A space always owns one, so the walk always ends. That is the whole model:
   * inherit means "own nothing", override means "own a set", switch back means
   * "stop owning", and copy means "own a set that started as a duplicate".
   */
  statusSet: (projectId: string) =>
    call<StatusSetInfo>(`nodes/${projectId}/status-set`),

  /**
   * What a switch WOULD move, without moving it.
   *
   * Read-only on purpose — the card is opened far more often than it is
   * confirmed, and a preview that wrote anything would make opening it a
   * decision.
   */
  previewStatusSet: (projectId: string, payload: StatusSetChange) =>
    call<StatusSetPreview>(`nodes/${projectId}/status-set/preview`, {
      method: "POST",
      body: JSON.stringify(payload),
    }),

  /**
   * Switch, and move the tasks, in ONE transaction.
   *
   * ⚠️ `mapping` travels as `{old status id: target lane NAME}`, not an id.
   * When the switch is a copy the destination lanes do not exist yet — the
   * human chooses before the rows are written — so an id is unavailable at
   * exactly the moment of the decision. Names are unique per set, so one wire
   * shape serves inherit, copy and a dormant set alike.
   */
  setStatusSet: (projectId: string, payload: StatusSetChange) =>
    call<StatusSetResult>(`nodes/${projectId}/status-set`, {
      method: "POST",
      body: JSON.stringify(payload),
    }),

  /**
   * ── The status vocabulary is WRITEABLE, and until now only from SQL ────────
   *
   * `admin.py` has shipped the full CRUD since migration 146, and this client
   * carried only the read above. So a member could not add, rename, recolour,
   * reorder or retire a lane without a database write, and
   * `project_management_app.md` §9.12.3 was describing a "status manager" that
   * had a server and no surface.
   *
   * ⚠️ Statuses used to be ROOT-scoped, and are not any more (migration 196,
   * owner directive 2026-09-06). Pass any node and the server resolves the
   * nearest node that OWNS a set — the root until something overrides.
   *
   * The old reason for refusing an override survives and is why the override
   * is safe: the category is the only vocabulary two spaces share, and every
   * cross-project number rests on it. Every lane in every set still carries
   * one, so only the NAMES became local.
   */
  createStatus: (projectId: string, payload: Record<string, unknown>) =>
    call<StatusRow>(`nodes/${projectId}/statuses`, {
      method: "POST",
      body: JSON.stringify(payload),
    }),

  /** Rename, recolour, re-categorise, reposition, or make default. */
  patchStatus: (statusId: string, payload: Record<string, unknown>) =>
    call<StatusRow>(`statuses/${statusId}`, {
      method: "PATCH",
      body: JSON.stringify(payload),
    }),

  /**
   * Retire a lane. **409 while any task still sits in it**, and the message
   * names the count — `pm_tasks.status_id` is `ON DELETE RESTRICT`, so the
   * alternative was an opaque 500. The editor shows that sentence verbatim
   * rather than "could not delete": the number is what tells the owner whether
   * to move three tasks or reconsider.
   */
  /**
   * `moveTo` is the answer the 409 above only asked for. Without it the
   * refusal stands, so a caller that has not adopted it behaves as before.
   */
  deleteStatus: (statusId: string, moveTo?: string) =>
    call<{ deleted: string; tasks_affected: number }>(
      `statuses/${statusId}${moveTo ? `?move_to=${moveTo}` : ""}`,
      { method: "DELETE" }
    ),

  tasks: (params: Record<string, string | number | boolean | undefined>) => {
    const qs = new URLSearchParams();
    for (const [key, value] of Object.entries(params)) {
      if (value !== undefined && value !== "") qs.set(key, String(value));
    }
    // #918: `status_counts` and `status_categories` come back when the
    // caller sends `with_status_counts`. Null otherwise.
    return call<{
      rows: TaskRow[];
      total: number;
      status_counts?: Record<string, number> | null;
      status_categories?: Record<string, string | null> | null;
      milestone_status_counts?: Record<string, number> | null;
    }>(`tasks?${qs.toString()}`);
  },

  /**
   * WS-27q — every task whose schedule overlaps a window.
   *
   * Deliberately NOT `tasks` with a date filter: that endpoint is paginated,
   * and a month read at `page_size=50` draws forty of its ninety tasks and
   * leaves the rest of the days looking empty. `truncated` is the endpoint
   * telling us when the cap was reached, so the view can say so rather than
   * present a plausible-looking short month.
   */
  calendar: (params: Record<string, string | number | boolean | undefined>) => {
    const qs = new URLSearchParams();
    for (const [key, value] of Object.entries(params)) {
      if (value !== undefined && value !== "") qs.set(key, String(value));
    }
    return call<{
      from: string;
      to: string;
      rows: TaskRow[];
      /**
       * WS-27t — the `blocks` edges with BOTH ends in the window, so an arrow
       * always has two bars to join. Empty unless `include_links`, and always
       * present: a missing key and an empty list read the same to a careless
       * client.
       */
      links: { id: string; blocker_id: string; blocked_id: string }[];
      truncated: boolean;
      cap: number;
      /** How many tasks in scope carry no dates at all. Always the TRUE total. */
      undated: number;
      /**
       * P-22 — the undated tasks themselves, for the TIMELINE only.
       *
       * Empty unless `include_undated`, and always present, on the same ruling
       * as `links`. The calendar never asks: a cell is a day, and a task with
       * no day has nowhere to be drawn there.
       *
       * ⚠️ Capped separately from `rows`, so `undated` can exceed this list's
       * length. The count is the truth; this is as much of it as one screen
       * can hold.
       */
      unscheduled: TaskRow[];
    }>(`calendar?${qs.toString()}`);
  },

  /**
   * WS-27r — ranked hits across every project the caller can see.
   *
   * Not `tasks?q=`: that endpoint is paginated and its ordering is a column
   * allowlist, neither of which a search box wants. `query` is echoed back so
   * a slow response to an earlier keystroke can be recognised and dropped.
   */
  search: (q: string) =>
    call<{
      rows: import("./search").Hit[];
      total: number;
      truncated: boolean;
      query: string;
    }>(`search?q=${encodeURIComponent(q)}`),

  task: (taskId: string) => call<TaskRow>(`tasks/${taskId}`),

  /**
   * The largest page the gateway will serve, and therefore the largest this
   * client may ask for.
   *
   * 🔴 **This is mirrored from Python, and asking for more is a 422 that
   * empties the surface.** `core.py::MAX_PAGE_SIZE` is 100, and `Page` binds
   * `page_size` as `Query(50, ge=1, le=MAX_PAGE_SIZE)`. FastAPI refuses the
   * request before the handler runs, so the panel does not get a short list
   * — it gets nothing, and draws "No comments yet" over a task full of them.
   *
   * That shipped in the first draft of this feature and no test saw it: the
   * live harness builds `Page` by hand and calls the handler directly, and
   * the visual rig stubs the API and answers 200 whatever the query says.
   * `tests/unit/test_projects_timeline_page_size.py` reads THIS line and
   * compares it to the Python constant, which is the only fence that spans
   * the two.
   *
   * ⚠️ A thread longer than this loses its older roots off the page, and
   * `threadComments` promotes the orphaned replies to top level. That is the
   * honest degradation and it is deliberate; paging a thread as a unit would
   * mean ordering by root, which breaks a timeline's one promise.
   */
  MAX_TIMELINE_PAGE: 100,

  /**
   * One task's activity stream, newest first.
   *
   * `kind` narrows it to what people WROTE or to what HAPPENED — the panel
   * reads the two separately (owner request, 2026-09-21), and each list has
   * to paginate on its own. Filtering one `all` page in the browser would
   * make "show N older" promise rows of the wrong kind. Omitted, it is the
   * whole stream, which is what every caller before today asked for.
   *
   * `pageSize` exists so the comments list can ask for more than the default
   * 50 without a second endpoint. ⚠️ It cannot exceed
   * {@link MAX_TIMELINE_PAGE} — see that constant.
   */
  timeline: (
    taskId: string,
    opts: { kind?: "all" | "comments" | "events"; pageSize?: number } = {},
  ) => {
    const query = new URLSearchParams();
    if (opts.kind && opts.kind !== "all") query.set("kind", opts.kind);
    if (opts.pageSize) query.set("page_size", String(opts.pageSize));
    const suffix = query.toString() ? `?${query}` : "";
    return call<{ rows: ActivityRow[]; total: number }>(
      `tasks/${taskId}/timeline${suffix}`,
    );
  },

  createProject: (payload: Record<string, unknown>) =>
    call<ProjectRow>("nodes", { method: "POST", body: JSON.stringify(payload) }),

  /** WS-27z — root-project settings (lifecycle policy) ride the plain PATCH. */
  patchProject: (projectId: string, payload: Record<string, unknown>) =>
    call<ProjectRow & { finished?: FinishedAct }>(`nodes/${projectId}`, {
      method: "PATCH",
      body: JSON.stringify(payload),
    }),

  /**
   * WS-27bg — the archive axis. Both are idempotent and BOTH report what they
   * touched (`projects`, `open_tasks`), because a route that changes what a
   * caller can see owes them the number.
   */
  archiveProject: (projectId: string) =>
    call<ArchiveResult>(`nodes/${projectId}/archive`, { method: "POST" }),

  unarchiveProject: (projectId: string) =>
    call<ArchiveResult>(`nodes/${projectId}/unarchive`, { method: "POST" }),

  /**
   * WS-27bl §9.13 — what a move WOULD do. Writes nothing.
   *
   * ⚠️ Always call this before `moveTasks`. The server resolves both
   * vocabularies and only it can see them at once; the card renders what it
   * says rather than guessing, so "what you were shown" and "what happened"
   * are one computation.
   */
  previewMove: (payload: MoveRequest) =>
    call<MovePlan>("tasks/move/preview", {
      method: "POST",
      body: JSON.stringify(payload),
    }),

  moveTasks: (payload: MoveRequest) =>
    call<MoveResult>("tasks/move", {
      method: "POST",
      body: JSON.stringify(payload),
    }).then(announceFinishedHome).then((answer) => wrote(answer, true)),

  /**
   * H-8 — the unrecoverable cascade, given a control at last.
   *
   * ⚠️ Every caller must go through `DeleteProjectDialog`. There is no
   * confirmation on this side and none on the server's: the route deletes what
   * it is given. The dialog is the whole guard.
   */
  deleteProject: (projectId: string) =>
    call<DeleteProjectResult>(`nodes/${projectId}`, { method: "DELETE" }),

  /**
   * WS-64 OP-10 (D-OP-16). A folder becomes a project, and the projects in it
   * become its subprojects. Callers go through `ConvertFolderDialog`, which
   * says so before the click. The server refuses a folder whose projects have
   * subprojects of their own, and names them.
   */
  convertFolder: (projectId: string) =>
    call<ProjectRow>(`nodes/${projectId}/convert`, {
      method: "POST",
      body: JSON.stringify({ to: "project" }),
    }),

  /**
   * WS-64 PF-3: which project a typed line belongs to (`one_projects_app.md`
   * §9f.5). It writes nothing. With `PLAIN_FLOW_ORGS` off for the organization
   * it answers 404, and the capture boxes keep their controls of today.
   */
  guessProject: (text: string, signal?: AbortSignal) =>
    call<import("@/app/tasks/lib/captureLine").GuessAnswer>("my/guess", {
      method: "POST",
      body: JSON.stringify({ text }),
      signal,
    }),

  /**
   * The directory-backed assignee picker (WS-28e, people_center_app.md §6.1).
   * People and agents in one response; the HR half (load, skills, contracted)
   * follows the CALLER's grants and `hr_visible` says which emptiness an empty
   * field is. Warnings are shown, never enforced — the picker warns and still
   * lets you assign.
   */
  suggestAssignees: (q: string, due?: string | null, projectId?: string | null) =>
    call<import("./assignees").PickerResponse>(
      `assignees?q=${encodeURIComponent(q)}${due ? `&due=${due}` : ""}${
        projectId ? `&project_id=${encodeURIComponent(projectId)}` : ""}`
    ),

  /**
   * "Suggested" in the task panel's picker (WS-27bm S7b, projects_ai_chat.md
   * §13.4). At most three people ranked FOR THIS TASK by the server. Without
   * `admin:members:read` the answer says `hr_visible: false` and carries no
   * `candidates` key, and the picker then shows no heading.
   */
  taskCandidates: (taskId: string) =>
    call<import("./candidates").CandidatesResponse>(`tasks/${taskId}/candidates`),

  /**
   * WS-64 MW-2 — the add row of My tasks: a private task in the list on the
   * screen, never in To sort. The route makes the personal root on first use.
   */
  addMyTask: (payload: {
    title: string;
    disposition: string;
    start_date?: string;
    due_at?: string;
  }) => call<TaskRow>("my/tasks", { method: "POST", body: JSON.stringify(payload) }),

  // ── WS-39 EM-2: the plan door. 404 while PROJECTS_PLAN_VIEW_ORGS is off. ──
  projectPlan: (projectId: string, cursor?: string | null) =>
    call<PlanRead>(`nodes/${projectId}/plan${cursor ? `?cursor=${encodeURIComponent(cursor)}` : ""}`),
  applyPlan: (body: PlanApplyBody) =>
    call<PlanApplyResult>("plan/apply", { method: "POST", body: JSON.stringify(body) }),
  undoPlan: (planId: string) =>
    call<PlanUndoResult>("plan/undo", { method: "POST", body: JSON.stringify({ plan_id: planId }) }),

  /**
   * WS-39 EM-7: a task goes under *parentId*, or to the top level with null. A
   * drag to "No milestone" uses it, and so does the Undo of a milestone drag.
   */
  moveUnder: (taskId: string, parentId: string | null, ifMatch?: string | null) =>
    call<TaskRow>(`tasks/${taskId}/move`, {
      method: "POST",
      body: JSON.stringify({ parent_task_id: parentId }),
      ...(ifMatch ? { headers: { "If-Match": ifMatch } } : {}),
    }),

  /** The one add seam. A finished project is said in one message (§9.8.5). */
  createTask: (payload: Record<string, unknown>) =>
    call<TaskRow>("tasks", { method: "POST", body: JSON.stringify(payload) })
      .then(announceFinishedHome)
      .then((row) => wrote(row, Boolean(payload.parent_task_id))),

  /**
   * Assignee addresses → the names people read. Unknown ones are absent.
   *
   * `pm_tasks` stores an assignee as an ADDRESS, so a task read carries no
   * name and every surface fell back to the local part. Owner reported it
   * on 2026-09-21: `priya` reads as a name, `p.sharma` does not.
   */
  personNames: (emails: readonly string[]) =>
    call<{ names: Record<string, string> }>(
      `people/names?emails=${encodeURIComponent(emails.join(","))}`,
    ),

  /**
   * `opts.includeSubtasks` (D-PM-38 S5): a move INTO a done lane completes
   * the open subtasks too. `opts.ifMatch` is the row's `updated_at` as last
   * read, so a write that lands after somebody else's answers 412 (D79,
   * Undo). Both are optional and absent means the old request exactly.
   *
   * UNDO-1 — each answer's `updated_at` goes into `taskVersions`, so an undo
   * sends the version of this session's last write as its If-Match.
   */
  patchTask: (
    taskId: string,
    payload: Record<string, unknown>,
    /** `ledger: false`: the caller decides what enters `taskVersions`. */
    opts?: { includeSubtasks?: boolean; ifMatch?: string | null; ledger?: boolean },
  ) =>
    call<TaskRow & CascadeReport>(
      `tasks/${taskId}${opts?.includeSubtasks ? "?include_subtasks=true" : ""}`,
      {
        method: "PATCH",
        body: JSON.stringify(payload),
        ...(opts?.ifMatch ? { headers: { "If-Match": opts.ifMatch } } : {}),
      },
    ).then((row) => {
      if (opts?.ledger !== false) taskVersions.note(taskId, row?.updated_at);
      return wrote(row, movesByPatch(payload));
    }),

  /**
   * File a task out of every default list, board, calendar and search.
   *
   * **Any status.** Archive is a shelf — hidden now, reversible, may come
   * back — so it does not require an outcome first. The category guard that
   * refused open tasks was removed on 2026-09-21 (owner ruling); the gateway's
   * `archive_note` carries the reasoning.
   *
   * ⚠️ An archived task leaves the CURRENT-state analytics (open counts,
   * overdue, the forecast) while staying in the historical ones. That is
   * correct for a shelf and is why the archive has a view of its own.
   */
  archiveTask: (taskId: string, opts?: { includeSubtasks?: boolean }) =>
    call<TaskRow & CascadeReport>(
      `tasks/${taskId}/archive${opts?.includeSubtasks ? "?include_subtasks=true" : ""}`,
      { method: "POST" },
    ).then((row) => wrote(row, true)),

  /** Bring one back. No guard in this direction. */
  unarchiveTask: (taskId: string) =>
    call<TaskRow>(`tasks/${taskId}/unarchive`, { method: "POST" }).then((row) => wrote(row, true)),

  /**
   * Delete a task for good, and say what went with it.
   *
   * ⚠️ Subtasks are PROMOTED unless the member marks them (D-OP-10). With no
   * `deleteSubtaskIds`, D-PM-38 holds: each subtask moves up ONE level, to
   * this task's own parent, so `subtasks_promoted` is not a cascade count but
   * its opposite. Each id of `deleteSubtaskIds` goes with the task. The route
   * takes it as a repeated query value, because a DELETE here has no body.
   * `subtasks_kept_hidden` counts the subtasks the caller cannot see. A
   * delete never removes them.
   */
  deleteTask: (
    taskId: string,
    opts?: { deleteSubtaskIds?: string[]; deleteAllSubtasks?: boolean },
  ) => {
    // `deleteAllSubtasks` sends one flag and no list: a long list of ids
    // overruns the header limit (about 300 ids).
    const ids = opts?.deleteSubtaskIds ?? [];
    const query = opts?.deleteAllSubtasks
      ? "?delete_all_subtasks=true"
      : ids.length
        ? `?${ids.map((id) => `delete_subtask_ids=${encodeURIComponent(id)}`).join("&")}`
        : "";
    return call<{
      deleted: string;
      cascaded: {
        activities: number;
        assignees: number;
        links: number;
        subtasks_promoted: number;
        subtasks_deleted?: number;
        subtasks_kept_hidden?: number;
      };
    }>(`tasks/${taskId}${query}`, { method: "DELETE" }).then((answer) => wrote(answer, true));
  },

  /** D-OP-10 — the subtasks a delete offers: every one the caller can see. */
  taskSubtree: (taskId: string) =>
    call<{ task_id: string; subtasks: SubtreeRow[]; hidden: number }>(
      `tasks/${taskId}/subtree`,
    ),

  /**
   * `opts.ifMatch` is the row's `updated_at` as last read, under the PATCH's
   * rule (`tasks._check_version`): a field change since answers 412. Absent
   * means the old request exactly. UNDO-1 sends it on an undo.
   */
  setAssignees: (taskId: string, assignees: string[], opts?: { ifMatch?: string | null }) =>
    call<{
      task_id: string;
      assignees: string[];
      /** PJM-4: the people whom this assign made members, for Undo. */
      members_added?: import("./assignees").MemberAdded[];
    }>(`tasks/${taskId}/assignees`, {
      method: "PUT",
      body: JSON.stringify({ assignees }),
      ...(opts?.ifMatch ? { headers: { "If-Match": opts.ifMatch } } : {}),
    }),

  /**
   * Post a comment, or — with `parentId` — a reply to one.
   *
   * The gateway refuses a reply to a reply (422), a reply to a system event,
   * and a reply across tasks. The panel only ever offers Reply on a root, so
   * those refusals are a contract rather than a flow anybody meets.
   */
  comment: (taskId: string, body: string, parentId?: string) =>
    call<ActivityRow>(`tasks/${taskId}/comments`, {
      method: "POST",
      body: JSON.stringify(
        parentId ? { body, parent_id: parentId } : { body },
      ),
    }),

  /**
   * SP-8b — the outcome and the checks of a milestone. 404 while
   * EPIC_CONTRACT_ORGS does not hold the org. The write replaces the whole
   * contract, so `lib/milestonePage.ts` builds its body.
   */
  milestoneContract: (taskId: string) => call<ContractRead>(`tasks/${taskId}/epic-contract`),
  saveMilestoneContract: (taskId: string, body: ContractBody, version: string) =>
    call<ContractRead>(`tasks/${taskId}/epic-contract`, {
      method: "PUT",
      body: JSON.stringify(body),
      headers: { "If-Match": version },
    }),

  /**
   * Fold `sources` into `targetId`. The target is the task that SURVIVES.
   *
   * ⚠️ One way, and re-running it does not undo it. Every source's comments,
   * history, attachments, assignees, tags, watchers and subtasks move to the
   * target, and each source becomes an archived stub pointing at it — which
   * is why every caller opens a card first and never merges on a click.
   *
   * The gateway refuses a cross-project merge, a merge into a stub, and a
   * task already merged. Same-project only is the owner's ruling of
   * 2026-09-21: a cross-project merge is a Move plus a merge, and `/move`
   * already owns the status remapping.
   */
  mergeTasks: (targetId: string, sources: readonly string[]) =>
    call<TaskRow & { merged: string[] }>(`tasks/${targetId}/merge`, {
      method: "POST",
      body: JSON.stringify({ sources }),
    }).then((answer) => wrote(answer, true)),

  /**
   * WS-27p — subtasks and links in both directions, plus derived blocked-ness.
   *
   * ONE call rather than three: the panel needs all of it at once, and three
   * round trips to fill one block is three chances to paint a half-drawn
   * dependency section.
   */
  relations: (taskId: string) =>
    call<import("./relations").Relations>(`tasks/${taskId}/relations`),

  createLink: (taskId: string, targetTaskId: string, linkType: string) =>
    call<{ id: string }>(`tasks/${taskId}/links`, {
      method: "POST",
      body: JSON.stringify({ target_task_id: targetTaskId, link_type: linkType }),
    }),

  deleteLink: (taskId: string, linkId: string) =>
    call<{ deleted: string }>(`tasks/${taskId}/links/${linkId}`, {
      method: "DELETE",
    }),

  /** WS-27o — this task's repeat rule, or `{rule: null}`. */
  recurrence: (taskId: string) =>
    call<{ rule: RecurrenceRule | null }>(`tasks/${taskId}/recurrence`),

  /** Set or replace it. A task has at most one rule, so this is a PUT. */
  setRecurrence: (taskId: string, payload: Record<string, unknown>) =>
    call<{ rule: RecurrenceRule }>(`tasks/${taskId}/recurrence`, {
      method: "PUT",
      body: JSON.stringify(payload),
    }),

  /** Stop the series. Everything it already created stays. */
  clearRecurrence: (taskId: string) =>
    call<{ cleared: boolean; cascaded?: { tasks_detached: number } }>(
      `tasks/${taskId}/recurrence`,
      { method: "DELETE" }
    ),

  /**
   * WS-27n — one edit applied to many tasks.
   *
   * Answers per-task outcomes rather than a single success: a selection can
   * span projects, so a status name valid in one and absent from another is a
   * fact about that task, not a reason to fail the batch.
   */
  bulkEdit: (payload: Record<string, unknown>) =>
    call<
      {
        requested: number;
        applied: number;
        results: Array<{
          task_id: string;
          changed: string[];
          status?: string | null;
          members_added?: import("./assignees").MemberAdded[];
        }>;
        skipped: Array<{ task_id: string; reason: string }>;
        failed: Array<{ task_id: string; reason: string }>;
      } & CascadeReport
    >("tasks/bulk", { method: "POST", body: JSON.stringify(payload) }).then((answer) => {
      const patch = (payload.patch ?? {}) as Record<string, unknown>;
      const action = ["archive", "unarchive", "delete"].includes(String(payload.action));
      return wrote(answer, action || movesByPatch(patch));
    }),

  tags: (projectId: string) =>
    call<{ rows: TagRow[]; total: number }>(`nodes/${projectId}/tags`),

  /**
   * WS-27bh — the EFFECTIVE task types for a node: org-wide ∪ root-local,
   * with a root-local name shadowing an org-wide one (WS-27bj).
   *
   * The endpoint has existed since WS-27bj and nothing called it. A card can
   * draw `type_id` only by resolving it, and this is the registry that does.
   */
  types: (projectId: string) =>
    call<{ rows: TaskTypeRow[]; total: number }>(`nodes/${projectId}/types`),

  /** WS-42 PS-2 — a new type in the node's space. */
  createType: (projectId: string, payload: Record<string, unknown>) =>
    call<TaskTypeRow>(`nodes/${projectId}/types`, {
      method: "POST",
      body: JSON.stringify(payload),
    }),

  /** Rename, recolour, re-icon, or make it the default. Epic cannot be renamed. */
  patchType: (typeId: string, payload: Record<string, unknown>) =>
    call<TaskTypeRow>(`types/${typeId}`, {
      method: "PATCH",
      body: JSON.stringify(payload),
    }),

  /** Tasks carrying it stay, untyped; the count says how many. */
  deleteType: (typeId: string) =>
    call<{ deleted: string; tasks_untyped: number }>(`types/${typeId}`, { method: "DELETE" }),

  createTag: (projectId: string, payload: Record<string, unknown>) =>
    call<TagRow>(`nodes/${projectId}/tags`, {
      method: "POST",
      body: JSON.stringify(payload),
    }),

  /** Rename or recolour. A rename rewrites every task wearing the tag. */
  /**
   * How much a rename would rewrite, BEFORE it is asked for (D-PM-33).
   *
   * Shaped like `moveTasksPreview` rather than reading the count out of the
   * write's response, where it would arrive after the decision it informs.
   */
  tagImpact: (tagId: string) =>
    call<{
      tag: string;
      scope: "organization" | "project";
      tasks: number;
      projects: number;
    }>(`tags/${tagId}/impact`),

  patchTag: (tagId: string, payload: Record<string, unknown>) =>
    call<TagRow>(`tags/${tagId}`, {
      method: "PATCH",
      body: JSON.stringify(payload),
    }),

  /** Fold one tag into another. The source is deleted; the target absorbs it. */
  mergeTag: (tagId: string, intoTagId: string) =>
    call<{ merged: string; into: string; retagged: number }>(
      `tags/${tagId}/merge`,
      { method: "POST", body: JSON.stringify({ into_tag_id: intoTagId }) }
    ),

  /** Deletes the tag AND takes it off every task — the count comes back. */
  deleteTag: (tagId: string) =>
    call<{
      deleted: string;
      name: string;
      cascaded: { tasks_untagged: number };
    }>(`tags/${tagId}`, { method: "DELETE" }),

  fields: (projectId: string) =>
    call<{ rows: FieldRow[]; total: number }>(`nodes/${projectId}/fields`),

  /** WS-42 PS-3 — the organization's shared vocabulary, for Projects settings. */
  vocabulary: () => call<OrgVocabulary>("vocabulary"),

  /** H-205 — what deleting or merging one SHARED entry would change, first. */
  vocabularyImpact: (kind: "tags" | "fields" | "types", id: string) =>
    call<{ name: string; tasks: number; projects: number }>(
      `vocabulary/${kind}/${encodeURIComponent(id)}/impact`,
    ),

  createField: (projectId: string, payload: Record<string, unknown>) =>
    call<FieldRow>(`nodes/${projectId}/fields`, {
      method: "POST",
      body: JSON.stringify(payload),
    }),

  patchField: (fieldId: string, payload: Record<string, unknown>) =>
    call<FieldRow>(`fields/${fieldId}`, {
      method: "PATCH",
      body: JSON.stringify(payload),
    }),

  /** Deletes the definition AND every value filed under it — the count comes back. */
  deleteField: (fieldId: string) =>
    call<{
      deleted: string;
      field_key: string;
      cascaded: { values_cleared: number };
    }>(`fields/${fieldId}`, { method: "DELETE" }),

  views: (projectId: string) =>
    call<{ rows: ViewRow[]; total: number }>(`nodes/${projectId}/views`),

  createView: (projectId: string, payload: Record<string, unknown>) =>
    call<ViewRow>(`nodes/${projectId}/views`, {
      method: "POST",
      body: JSON.stringify(payload),
    }),

  patchView: (viewId: string, payload: Record<string, unknown>) =>
    call<ViewRow>(`views/${viewId}`, {
      method: "PATCH",
      body: JSON.stringify(payload),
    }),

  /**
   * WS-27ae — replace the CALLER's overlay on a view. A PUT of the whole
   * overlay, so send every key you hold, not only the one that changed. The
   * server takes the member from the session, never from the body.
   */
  setViewState: (viewId: string, config: Record<string, unknown>) =>
    call<{ view_id: string; member: string; config: Record<string, unknown> }>(
      `views/${viewId}/state`,
      { method: "PUT", body: JSON.stringify({ config }) }
    ),

  deleteView: (viewId: string) =>
    call<{ deleted: string; cascaded: { positions: number } }>(`views/${viewId}`, {
      method: "DELETE",
    }),

  setPositions: (
    viewId: string,
    positions: Array<{ task_id: string; position: number; group_key?: string | null }>
  ) =>
    call<{ view_id: string; written: number }>(`views/${viewId}/positions`, {
      method: "PUT",
      body: JSON.stringify({ positions }),
    }),
};

// `myWorkApi` (WS-27e, the personal lens) was REMOVED with the My work
// surface (owner directive 2026-08-31). /tasks is the personal lens, and
// the gateway's `my/*` routes still serve it there.

export interface AttachmentRow {
  attachment_id: string;
  kind: "image" | "file";
  name: string;
  mime: string;
  size: number;
  added_by?: string | null;
  created_at?: string | null;
  url: string;
}

/**
 * Attachments (WS-27i).
 *
 * The upload is a raw multipart POST rather than a `call()` — that helper
 * forces JSON. It still goes through the BFF proxy, so identity travels the
 * same way everything else does.
 */
export const attachmentsApi = {
  list: (taskId: string) =>
    call<{ rows: AttachmentRow[]; total: number }>(`tasks/${taskId}/attachments`),

  upload: async (taskId: string, file: File): Promise<AttachmentRow> => {
    const body = new FormData();
    body.append("file", file);
    const res = await fetch(`/api/projects/tasks/${taskId}/attachments`, {
      method: "POST",
      body,
    });
    const text = await res.text();
    // WS-57 TR-4: a refusal from a hop in front of the gateway (a proxy's
    // size limit) is not JSON. Its status still reaches the member, never a
    // parse error.
    let parsed: { detail?: unknown } | null = null;
    try {
      parsed = text ? JSON.parse(text) : null;
    } catch {
      parsed = null;
    }
    if (!res.ok) {
      const detail = parsed?.detail;
      throw new ProjectsApiError(
        typeof detail === "string" && detail ? detail : `Upload failed (${res.status})`,
        res.status
      );
    }
    return parsed as unknown as AttachmentRow;
  },

  detach: (taskId: string, attachmentId: string) =>
    call<{ removed: number }>(`tasks/${taskId}/attachments/${attachmentId}`, {
      method: "DELETE",
    }),
};

/** What a task reference points at (WS-57, `pm_task_refs`, migration 255). */
export type TaskRefKind =
  | "pull_request"
  | "issue"
  | "commit"
  | "branch"
  | "comment"
  | "doc"
  | "url"
  /** A record of the CRM (CRX 8a, task 6141). */
  | "crm_record";

/**
 * One link on a task: a pull request, an issue, a commit, a doc or a plain
 * URL. The gateway classifies the URL (`routes/projects/refs_classify.py`)
 * and, for a GitHub pull request or issue, reads its title and state through
 * the organization's GitHub connection.
 */
export interface TaskRefRow {
  id: string;
  task_id: string;
  kind: TaskRefKind;
  provider: "github" | "gitlab" | "bitbucket" | "google" | "figma" | "notion" | "other";
  ref: string;
  url: string;
  /** The short name, derived from the URL: `metorite#927`, `docs.google.com`. */
  label: string;
  title: string | null;
  /** `open`, `draft`, `merged` or `closed` for a pull request or issue. */
  state: string | null;
  fetched_at: string | null;
  via: string;
  created_by: string;
  created_at: string;
  updated_at: string;
}

/** Task references (WS-57 TR-1). A second add of one URL returns its row. */
export const refsApi = {
  /** `crm` is true when this member may link a CRM record (CRX 8a). */
  list: (taskId: string) => call<{ rows: TaskRefRow[]; crm?: boolean }>(`tasks/${taskId}/refs`),

  add: (taskId: string, url: string, title?: string) =>
    call<TaskRefRow>(`tasks/${taskId}/refs`, {
      method: "POST",
      body: JSON.stringify(title ? { url, title } : { url }),
    }),

  remove: (taskId: string, refId: string) =>
    call<{ deleted: string }>(`tasks/${taskId}/refs/${refId}`, { method: "DELETE" }),
};

/**
 * WS-39 TPL-1b: project templates (`routes/projects/templates.py`).
 * `list` gives `null` while `PROJECTS_TEMPLATES_ORGS` does not hold the org.
 * Every route then answers 404, and the page draws neither the menu item nor
 * the picker.
 */
export const templatesApi = {
  list: async (): Promise<TemplateRow[] | null> => {
    try {
      const res = await call<{ rows: TemplateRow[] }>("templates");
      return (res.rows ?? []).filter((t) => t.kind === "project");
    } catch (err) {
      if (err instanceof ProjectsApiError && err.status === 404) return null;
      throw err;
    }
  },

  save: (body: { project_id: string; name: string; description?: string | null }) =>
    call<TemplateRow>("templates", { method: "POST", body: JSON.stringify(body) }),

  apply: (
    templateId: string,
    body: {
      idempotency_key: string;
      parent_project_id: string;
      name?: string | null;
      description?: string | null;
      start_date: string;
    },
  ) =>
    call<TemplateApplyResult>(`templates/${encodeURIComponent(templateId)}/apply`, {
      method: "POST",
      body: JSON.stringify(body),
    }),
};

/**
 * WS-ALN ALN-2b — the decisions of a task (`project_alignment.md` §3.2). The
 * pure rules are in `decisions.ts`. `forTask` gives `null` while the routes
 * are OFF (`DECISIONS_ORGS`): every route answers 404, and the block draws
 * nothing. `answer` is the ONE answer route, the one the chat tool calls.
 */
export const decisionsApi = {
  forTask: async (taskId: string): Promise<TaskDecisions | null> => {
    try {
      const raw = await call<unknown>(`decisions?task_id=${encodeURIComponent(taskId)}`);
      return readTaskDecisions(raw);
    } catch (err) {
      if (err instanceof ProjectsApiError && err.status === 404) return null;
      throw err;
    }
  },

  answer: (decisionId: string, key: string, reason: string) =>
    call<{ decision: unknown }>(`decisions/${encodeURIComponent(decisionId)}/answer`, {
      method: "POST",
      body: JSON.stringify(answerBody(key, reason)),
    }),

  /** WS-AP AP-9a — "Wait on someone". The asker is the session. */
  askPerson: (taskId: string, body: AskBody) =>
    call<{ decision: unknown }>(`tasks/${encodeURIComponent(taskId)}/asks`, {
      method: "POST",
      body: JSON.stringify(body),
    }),

  /** WS-AP AP-9a — the asker withdraws an open ask. */
  withdrawAsk: (askId: string) =>
    call<{ decision: unknown }>(`asks/${encodeURIComponent(askId)}/withdraw`, {
      method: "POST",
    }),
};

/**
 * WS-55 EA-12c — agent runs on a task (`external_agent_access.md` §12.1).
 * The wire types and the pure rules are in `agentRuns.ts`.
 */
/** SW-62 item 4: what the release of a session did. */
export interface SessionReleaseResult {
  released: number;
  skipped: number;
  waiting: number;
}

export const agentRunsApi = {
  /**
   * The runs of a task, newest first. `null` means the routes are OFF: the
   * flag `agent_runs_enabled` makes every route answer 404, and then the
   * task detail draws nothing at all. With `proof` (FORGE-9a), an answer that
   * holds no list is `null` too. Without it, that answer reads as no runs.
   */
  list: async (taskId: string, proof = false): Promise<AgentRun[] | null> => {
    try {
      const raw = await call<unknown>(`tasks/${encodeURIComponent(taskId)}/agent-runs`);
      return proof ? agentRunRowsOrNull<AgentRun>(raw) : agentRunRows<AgentRun>(raw);
    } catch (err) {
      if (err instanceof ProjectsApiError && err.status === 404) return null;
      throw err;
    }
  },

  /** One run, with the activities after the cursor `after` (a `seq`). */
  get: async (runId: string, after?: number, order?: "newest"): Promise<AgentRunDetail> => {
    const parts = [
      after !== undefined ? `after=${after}` : "",
      // A closed session is read once: the newest page holds its summary.
      order ? `order=${order}` : "",
    ].filter(Boolean);
    const query = parts.length ? `?${parts.join("&")}` : "";
    const raw = await call<unknown>(`agent-runs/${encodeURIComponent(runId)}${query}`);
    return normalizeRunDetail(raw);
  },

  /** FORGE-STEER: a member steers the running agent (SW-64b). */
  steer: (runId: string, body: AgentSteerBody) =>
    call<unknown>(`agent-runs/${encodeURIComponent(runId)}/notices`, {
      method: "POST",
      body: JSON.stringify(body),
    }),

  /** A member writes one `prompt`: an answer, a reply or a Stop. */
  post: (runId: string, body: AgentPromptBody) =>
    call<unknown>(`agent-runs/${encodeURIComponent(runId)}/activities`, {
      method: "POST",
      body: JSON.stringify(body),
    }),

  /**
   * A member starts a run for one of their own live agent connections
   * (EA-12d). The run starts as `created`, and `body` is its first `prompt`.
   * A 409 means that agent has an open run here that it has not picked up.
   */
  start: (taskId: string, body: AgentStartBody) =>
    call<AgentStartResult>(`tasks/${encodeURIComponent(taskId)}/agent-runs`, {
      method: "POST",
      body: JSON.stringify(body),
    }),

  /**
   * FORGE-10b. The agents of ONE own machine that stopped before they
   * finished. `null` means that the notice draws nothing: 404 while
   * `FORGE_ORGS` is off, and 403 for a machine that takes no start.
   */
  stoppedAgents: async (connectionId: string): Promise<StoppedAgent[] | null> => {
    try {
      return parseStopped(await call<unknown>(`agent-seats/${encodeURIComponent(connectionId)}/lost-jobs`));
    } catch (err) {
      if (err instanceof ProjectsApiError && (err.status === 404 || err.status === 403)) return null;
      throw err;
    }
  },

  /** FORGE-10b. Start the agents that the member saw again, and no other one. */
  startAgain: async (connectionId: string, runIds: string[]): Promise<StartAgainResult> =>
    parseStartAgain(
      await call<unknown>(`agent-seats/${encodeURIComponent(connectionId)}/lost-jobs`, {
        method: "POST",
        body: JSON.stringify({ run_ids: runIds }),
      }),
    ),

  /**
   * FORGE-4c. The own agents that a silent machine holds while a saved answer
   * waits, over all machines. `null` means that the notice draws nothing: 404
   * while `FORGE_ORGS` is off, and 403 for a caller that is no person.
   */
  silentAgents: async (): Promise<SilentAgent[] | null> => {
    try {
      return parseSilent(await call<unknown>("agent-seats/silent-jobs"));
    } catch (err) {
      if (err instanceof ProjectsApiError && (err.status === 404 || err.status === 403)) return null;
      throw err;
    }
  },

  /**
   * FORGE-4c. One press: the agent of `runId` is given up, and a new one goes
   * on with the saved answer at the machine `connectionId`. The id of the new
   * session comes back.
   */
  restartSilent: async (runId: string, connectionId: string): Promise<string | null> => {
    const order = await call<{ run_id?: string } | null>(`agent-runs/${encodeURIComponent(runId)}/restart-silent`, {
      method: "POST",
      body: JSON.stringify({ connection_id: connectionId }),
    });
    return order?.run_id ?? null;
  },

  /**
   * EA-14a. Give a task up: the run becomes `released`. The task keeps its
   * status and its assignees. 403 for a caller who is not the run's member,
   * an assignee or an admin.
   */
  release: (runId: string, only: { expected_status?: "created" } = {}) =>
    call<{ run: AgentRun; released: boolean }>(
      `agent-runs/${encodeURIComponent(runId)}/release`,
      { method: "POST", body: JSON.stringify(only) },
    ),

  /**
   * SW-62 item 4 (task 4137). Release each open run of one session node of the
   * Agents map. A run that the caller may not end, and a working run, are
   * skipped. Without `confirm`, a run that waits on a person or on a wait
   * makes it answer 409 with `detail.waiting`, and it releases nothing. 404
   * while `AGENT_BULK_RELEASE_ORGS` is off. `projectId` keeps the scope of the map.
   */
  releaseSession: (nodeId: string, opts: { confirm?: boolean; projectId?: string } = {}) =>
    call<SessionReleaseResult>(
      `agents/sessions/${encodeURIComponent(nodeId)}/release`,
      {
        method: "POST",
        body: JSON.stringify({
          confirm: opts.confirm === true,
          ...(opts.projectId ? { project_id: opts.projectId } : {}),
        }),
      },
    ),

  /**
   * WS-55 SW-11a. Hand a stalled run back to an agent: one member prompt with
   * the server's text, so the run reads `needs_agent` `answered`. The rule
   * of Release decides who may. 409 when no open recovery record fits the
   * run, or when its task is closed. A retry with the same key writes once.
   */
  resume: (runId: string, idempotencyKey?: string) =>
    call<ResumeResult & { run: AgentRun }>(
      `agent-runs/${encodeURIComponent(runId)}/resume`,
      { method: "POST", body: JSON.stringify(resumeBody(idempotencyKey)) },
    ),

  /**
   * Task 5284 ("Send to me"). The session member takes an open question that
   * names nobody. The request has no body: the server reads the person from
   * the session. 201 on the first send, 200 on a repeat. 409 when the
   * question is not open or names a person now, 403 for a person outside the
   * circle with no role owner, admin or manager, and 404 while the flag is off.
   */
  takeQuestion: (runId: string, questionId: string) =>
    call<{ run: AgentRun; activity: AgentActivity; created: boolean }>(
      `agent-runs/${encodeURIComponent(runId)}/questions/${encodeURIComponent(questionId)}/take`,
      { method: "POST" },
    ),

  /**
   * FORGE-W8 (task 6065). The signed member opened the task of an ended run,
   * so the card stops saying Ready for that member. The request has no body:
   * the server reads the member from the session. 200 `{run_id, seen}`, 404
   * while `AGENT_READY_ORGS` is off or for a hidden run, 403 for an agent.
   */
  markSeen: (runId: string) =>
    call<{ run_id: string; seen: boolean }>(
      `agent-runs/${encodeURIComponent(runId)}/seen`,
      { method: "POST" },
    ),

  /**
   * SW-43. The run's member takes back an answer that no agent has read.
   * 404 while the gateway flag is off, 403 for any other caller, 409 when the
   * agent already has the answer. A retry with the same key writes once.
   */
  withdrawAnswer: (runId: string, body: WithdrawBody) =>
    call<{ run: AgentRun; activity: AgentActivity; withdrawn: boolean }>(
      `agent-runs/${encodeURIComponent(runId)}/answer/withdraw`,
      { method: "POST", body: JSON.stringify(body) },
    ),

  /**
   * SW-43b. The run's member swaps an answer that no agent has read for a new
   * one, in one write. The same 404, 403 and 409 as the withdraw, and 422 for
   * an id that is not an option. A retry with the same key writes once.
   */
  replaceAnswer: (runId: string, body: ReplaceBody) =>
    call<{ run: AgentRun; activity: AgentActivity; replaced: boolean }>(
      `agent-runs/${encodeURIComponent(runId)}/answer/replace`,
      { method: "POST", body: JSON.stringify(body) },
    ),

  /**
   * EA-6g (EA3-40). The run's member approves or declines an agent's
   * archive request. An approve archives the task, never its subtasks. Any
   * other member gets 403, and a request past its expiry gets 409.
   */
  archiveApproval: (runId: string, body: ArchiveApprovalBody) =>
    call<ArchiveApprovalResult>(`agent-runs/${encodeURIComponent(runId)}/archive-approval`, {
      method: "POST",
      body: JSON.stringify(body),
    }),

  /**
   * Are the routes on? One read of the caller's own runs. A 404 means the
   * flag is off. The "Waiting on me" filter shows only while this is true.
   */
  enabled: async (): Promise<boolean> => {
    try {
      await call<unknown>("agent-runs?status=awaiting");
      return true;
    } catch {
      return false;
    }
  },

  /**
   * CIV-14k. Every open question of the caller, oldest first, with the task
   * number, title and project name on each row. `null` means the routes are
   * OFF (404), and then the Approvals page draws no list.
   */
  waiting: async (): Promise<AgentRun[] | null> => {
    try {
      const raw = await call<unknown>("agent-runs?status=awaiting&order=oldest&with_task=true&limit=100");
      return agentRunRows<AgentRun>(raw);
    } catch (err) {
      if (err instanceof ProjectsApiError && err.status === 404) return null;
      throw err;
    }
  },

  /**
   * EA-13e (EA3-43). The five counts of the strip above the board, over the
   * tasks of the project and its subprojects that the caller may see.
   */
  summary: (projectId: string) =>
    call<AgentSummary>(`${encodeURIComponent(projectId)}/agent-summary`),
};

/**
 * WS-AGA AGA-8 — Agents at work. One read of every agent the member may see
 * (`GET /projects/agents/overview`, AGA-7). `null` means the feature is dark
 * for this member (404, 401 or 403), and the section then draws nothing.
 */
export const agentsOverviewApi = {
  read: async (): Promise<AgentsOverview | null> => {
    try {
      const overview = parseOverview(await call<unknown>("agents/overview"));
      if (!overview) {
        throw new ProjectsApiError("The agents answer could not be read.", 200);
      }
      return overview;
    } catch (err) {
      if (err instanceof ProjectsApiError && [401, 403, 404].includes(err.status)) return null;
      throw err;
    }
  },
};

/** The options of one map read. */
export interface AgentMapQuery {
  showQuiet?: boolean;
  projectId?: string;
  /** AMR-4: one lead run for each session and a count of its sub-agents. */
  summary?: boolean;
  /** AMR-4: the runs and the sub-agents of one session node. */
  session?: string;
  /** AMR-7: the summary and the sub-agent rows of each session (`detail=tree`). */
  tree?: boolean;
}

/** The query string of one map read. `project_id` is present only for a project. */
export function agentMapQuery(opts: AgentMapQuery = {}): string {
  let query = "shape=map";
  if (opts.projectId) query += `&project_id=${encodeURIComponent(opts.projectId)}`;
  if (opts.session) return `${query}&session=${encodeURIComponent(opts.session)}`;
  if (opts.tree) return `${query}&detail=tree`;
  if (opts.summary) return `${query}&detail=summary`;
  if (opts.showQuiet) query += "&show_quiet=true";
  return query;
}

/** Which map read one refresh makes: the plain map, the summary (Active) or the tree (All). */
export type MapDetail = "plain" | "summary" | "tree";

/**
 * AMR-7 and AMR-23. The one read of a refresh of the Agents canvas. With the
 * lenses on, Active and All both read the tree, because both draw the whole
 * map. The tree holds the whole summary, so no refresh reads the summary too.
 */
export function mapDetail(lenses: boolean): MapDetail {
  return lenses ? "tree" : "plain";
}

/** The query of one read of `detail`. Exactly one query, so one call for each refresh. */
export function mapReadQuery(detail: MapDetail, opts: { showQuiet?: boolean; projectId?: string } = {}): AgentMapQuery {
  if (detail === "tree") return { projectId: opts.projectId, tree: true };
  if (detail === "summary") return { projectId: opts.projectId, summary: true };
  return { projectId: opts.projectId, showQuiet: opts.showQuiet };
}

/**
 * WS-MCP SW-103: the orchestration map (`GET /projects/agents/overview?shape=map`).
 * `null` means the map is dark for this member (404, 401 or 403).
 */
export const agentMapApi = {
  read: async (opts: AgentMapQuery = {}): Promise<AgentMap | null> => {
    try {
      // SW-112: a project id scopes the map to that project's subtree. Without it the map is the fleet.
      const query = agentMapQuery(opts);
      const map = parseAgentMap(await call<unknown>(`agents/overview?${query}`));
      if (!map) throw new ProjectsApiError("The map answer could not be read.", 200);
      return map;
    } catch (err) {
      if (err instanceof ProjectsApiError && [401, 403, 404].includes(err.status)) return null;
      throw err;
    }
  },
};

/**
 * WS-AGA AGA-9: the last runs of one agent (`GET /projects/agents/{key}/runs`).
 * `null` means the member may not see this agent (404, 401 or 403).
 */
export const agentRecentRunsApi = {
  read: async (agentKey: string): Promise<AgentRuns | null> => {
    try {
      const runs = parseAgentRuns(await call<unknown>(`agents/${encodeURIComponent(agentKey)}/runs`));
      if (!runs) throw new ProjectsApiError("The runs answer could not be read.", 200);
      return runs;
    } catch (err) {
      if (err instanceof ProjectsApiError && [401, 403, 404].includes(err.status)) return null;
      throw err;
    }
  },
};

/**
 * WS-55 SW-11a — Needs attention (`external_agent_access.md` §12.7). The
 * stalled runs, the open runs of closed tasks and the tasks blocked by parked
 * work of one project and its subprojects, over the tasks the caller can see.
 * The rules and the words are in `needsAttention.ts`.
 */
export const attentionApi = {
  /** The whole list of one project, the oldest first inside each kind. */
  list: async (projectId: string): Promise<AttentionPage> =>
    attentionPage(
      await call<unknown>(
        `needs-attention?project_id=${encodeURIComponent(projectId)}&limit=${ATTENTION_LIMIT}`,
      ),
    ),
  /**
   * WS-64 OP-11 — the list over every project, kept to the rows that are the
   * caller's (`mine=true`). The Needs attention lens of My tasks reads it.
   */
  mine: async (): Promise<AttentionPage> =>
    attentionPage(await call<unknown>(`needs-attention?mine=true&limit=${ATTENTION_LIMIT}`)),
};

/**
 * WS-55 EA-18b — Questions for me (`external_agent_access.md` §12.8). The open
 * agent questions that wait on a person. One route feeds the Projects pane,
 * and later the My Day card and the Approvals tab. The words are in
 * `agentQuestions.ts`.
 */
/**
 * The routes of "Who answers for me" (SW-121). `lib/answerStandIns.ts` reads
 * the replies. The calls sit here, so the UI action fence holds them.
 */
export const answerStandInsApi = {
  list: () => call<unknown>("answer-stand-ins"),
  candidates: () =>
    call<{ rows?: { email?: unknown; display_name?: unknown }[] }>("answer-stand-ins/candidates"),
  add: (body: Record<string, unknown>) =>
    call<unknown>("answer-stand-ins", { method: "POST", body: JSON.stringify(body) }),
  remove: (id: string) =>
    call<unknown>(`answer-stand-ins/${encodeURIComponent(id)}`, { method: "DELETE" }),
};

export const questionsApi = {
  /**
   * One page. `null` means the route is OFF: `AGENT_QUESTIONS_ORGS` does not
   * hold the org, the route answers 404, and the sidebar draws no entry.
   */
  list: async (opts: {
    scope?: QuestionScope;
    project?: string | null;
    sort?: QuestionSort;
    limit?: number;
  }): Promise<QuestionsPage | null> => {
    try {
      return questionsPage(await call<unknown>(`agent-questions?${questionsQuery(opts)}`));
    } catch (err) {
      if (err instanceof ProjectsApiError && err.status === 404) return null;
      // A member without the Projects feature gets 403 on "For me": the door is
      // off for them, not broken. "Everyone" keeps its 403 (the reader is not a
      // reviewer), which the list handles itself.
      if (err instanceof ProjectsApiError && err.status === 403 && (opts.scope ?? "mine") === "mine") {
        return null;
      }
      throw err;
    }
  },
};

export interface NotificationRow {
  id: string;
  /** `agent_question`: an outside agent asks on a task (WS-55 EA-12c).
   *  `decision`: one person decides (WS-ALN ALN-2a). */
  kind:
    | "assigned"
    | "mention"
    | "comment"
    | "nudge"
    | "agent_question"
    | "decision"
    // SW-18c: an agent's done waits for this member to review it.
    | "agent_review";
  task_id: string;
  actor: string;
  excerpt?: string | null;
  created_at?: string | null;
  read_at?: string | null;
  task_title?: string | null;
  task_number?: number | null;
  project_id?: string | null;
}

/**
 * Notifications (WS-27j).
 *
 * No `recipient` parameter anywhere, and that is the contract rather than an
 * omission: the gateway takes the recipient from the session, so there is no
 * request shape that reads somebody else's bell.
 */
export const notificationsApi = {
  // `unread` split since WS-27v: mentions are the subset whose reason is a
  // mention, drawn distinctly on the bell.
  list: (unreadOnly = false) =>
    call<{
      rows: NotificationRow[];
      total: number;
      unread: { total: number; mentions: number };
    }>(`notifications${unreadOnly ? "?unread_only=true" : ""}`),

  markRead: (ids: string[]) =>
    call<{ marked: number }>("notifications/read", {
      method: "POST",
      body: JSON.stringify({ ids }),
    }),

  markAllRead: () =>
    call<{ marked: number }>("notifications/read", {
      method: "POST",
      body: JSON.stringify({ all: true }),
    }),
};

/**
 * Watchers (WS-27v).
 *
 * The watcher is always the session's identity — no parameter, same contract
 * as the bell above: there is no request shape that subscribes somebody else.
 * Both writes are idempotent, so the toggle can be optimistic.
 */
export const watchersApi = {
  get: (taskId: string) =>
    call<{ watchers: string[]; watching: boolean }>(
      `tasks/${taskId}/watchers`
    ),

  watch: (taskId: string) =>
    call<{ task_id: string; watching: boolean }>(`tasks/${taskId}/watch`, {
      method: "PUT",
    }),

  unwatch: (taskId: string) =>
    call<{ task_id: string; watching: boolean }>(`tasks/${taskId}/watch`, {
      method: "DELETE",
    }),
};

/**
 * Watching a PROJECT (WS-27bk §9.12.2(b)).
 *
 * The same three verbs against a node, because a member who has learned the
 * task toggle has learned this one.
 *
 * ⚠️ `inherited` is what stops the toggle from lying. Watching a parent
 * already covers this project, so a control that read "not watching" would
 * invite a second subscription that changes nothing. The server resolves the
 * ancestor chain; the surface never walks it.
 */
export type ProjectWatchState = {
  project_id: string;
  watchers: string[];
  watching: boolean;
  inherited: boolean;
};

export const projectWatchersApi = {
  get: (projectId: string) =>
    call<ProjectWatchState>(`nodes/${projectId}/watchers`),

  watch: (projectId: string) =>
    call<{ project_id: string; watching: boolean }>(
      `nodes/${projectId}/watch`,
      { method: "PUT" }
    ),

  unwatch: (projectId: string) =>
    call<{ project_id: string; watching: boolean }>(
      `nodes/${projectId}/watch`,
      { method: "DELETE" }
    ),
};

/**
 * ⚠️ `importApi` was REMOVED 2026-08-24 (D52, board WS-39 S1) along with both
 * gateway endpoints. Metorite is the project-management system of record, so
 * there is nothing to import from. Do not re-add a client here — the
 * old task store's move into `pm_*` (D53) was a backfill migration, not an API.
 */
/**
 * Intake — the front door (WS-27u).
 *
 * The queue is scoped server-side by the same grants as the tasks it wraps,
 * and a snoozed item reappears by being read (`snoozed_until <= now()`), so
 * nothing here polls or wakes anything. Every ruling answers `{task, intake}`
 * — the task flipped/archived IN PLACE plus the wrapper, which is permanent
 * provenance and is never deleted.
 */
export const intakeApi = {
  queue: (params: Record<string, string | number | boolean | undefined> = {}) => {
    const qs = new URLSearchParams();
    for (const [key, value] of Object.entries(params)) {
      if (value !== undefined && value !== "") qs.set(key, String(value));
    }
    const query = qs.toString();
    return call<{ rows: import("./intake").IntakeItem[]; total: number }>(
      `intake${query ? `?${query}` : ""}`
    );
  },

  capture: (payload: Record<string, unknown>) =>
    call<{ task: TaskRow; intake: import("./intake").IntakeInfo }>("intake", {
      method: "POST",
      body: JSON.stringify(payload),
    }),

  /** Accept: the task's status flips in place; omit `statusId` for the default. */
  accept: (taskId: string, statusId?: string | null) =>
    call<{ task: TaskRow; intake: import("./intake").IntakeInfo }>(
      `intake/${taskId}/accept`,
      {
        method: "POST",
        body: JSON.stringify(statusId ? { status_id: statusId } : {}),
      }
    ),

  /** Decline: archives the task; the wrapper stays as the reason it exists. */
  decline: (taskId: string) =>
    call<{ task: TaskRow; intake: import("./intake").IntakeInfo }>(
      `intake/${taskId}/decline`,
      { method: "POST", body: "{}" }
    ),

  /**
   * Duplicate: records WHICH task this repeats, then archives the capture.
   * SF-4: `attach` also writes the `duplicates` link to the known bug and
   * answers its report count. Without it the body is the old one.
   */
  duplicate: (taskId: string, duplicateOfTaskId: string, attach = false) =>
    call<{
      task: TaskRow;
      intake: import("./intake").IntakeInfo;
      report_count?: number;
      link_id?: string;
    }>(`intake/${taskId}/duplicate`, {
      method: "POST",
      body: JSON.stringify(
        attach
          ? { duplicate_of_task_id: duplicateOfTaskId, attach: true }
          : { duplicate_of_task_id: duplicateOfTaskId }
      ),
    }),

  /** SF-4: undo a duplicate ruling. The link goes, and the item is back in the queue. */
  undoDuplicate: (taskId: string) =>
    call<{ task: TaskRow; intake: import("./intake").IntakeInfo; link_removed: boolean }>(
      `intake/${taskId}/undo-duplicate`,
      { method: "POST", body: "{}" }
    ),

  /**
   * SF-4d (task 4649): the stored triage verdicts of the queue of one
   * project. With `TRIAGE_VERDICT_ORGS` off, the gateway answers no rows.
   */
  verdicts: (projectId: string) =>
    call<{ rows: import("./triageVerdict").TriageVerdictRow[] }>(
      `intake/verdicts?${new URLSearchParams({ project_id: projectId }).toString()}`
    ),

  /** Snooze: hidden from the queue until `until`, then reappears on its own. */
  snooze: (taskId: string, until: string) =>
    call<{ task: TaskRow; intake: import("./intake").IntakeInfo }>(
      `intake/${taskId}/snooze`,
      { method: "POST", body: JSON.stringify({ until }) }
    ),
};

