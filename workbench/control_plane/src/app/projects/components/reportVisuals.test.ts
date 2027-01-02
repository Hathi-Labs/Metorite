/**
 * WS-27bn R2b — the visual report body, rendered.
 *
 * Spec: `project-docs/specs/projects_reports.md` §8 R2b, "Done when". This
 * file is the fence the spec names, in three parts:
 *
 *   (a) RENDER. `RenderedBody` draws each of the ten sections as its
 *       Analytics panel, with its table folded under it (WS-27bn R3a adds
 *       `outlook`, and the ageing bands in `stuck`. R3b adds `rebalance`,
 *       and its HR hint. R3c adds `hygiene`. R3d adds `pulse`). A sentinel figure
 *       per section appears in the panel AND in the table ("agree"). A body
 *       in the report's own shape carries no "undefined", no "NaN" and no
 *       "No open work in this scope" unless every band is zero
 *       ("degrade"). A tile hides when its section is not in the report.
 *   (b) SOURCE. `ReportsView.tsx` imports the ten panels from
 *       `./AnalyticsPanels` and renders each one. It holds no inline width
 *       or height style and no function named for a bar or a chart. A
 *       self-test proves a hand-drawn bar fires the fence.
 *   (c) ADAPTERS. `lib/reportPanels.ts` maps each section and computes
 *       nothing, with the arithmetic check of `capacity.test.ts`.
 *
 * Rendered through `react-dom/server` in the node environment, as
 * `TimelineView.test.ts` does. That proves the markup, not the layout: the
 * look at 390 px and in light mode is the visual review's job.
 */
import { readFileSync } from "node:fs";
import { join, resolve } from "node:path";

import { createElement } from "react";
import { renderToStaticMarkup } from "react-dom/server";
import { describe, expect, it } from "vitest";

import type {
  CapacityRow,
  HygieneKind,
  LoadReport,
  PulseRow,
  RenderedReportBody,
} from "../lib/api";
import {
  capacityPanelData,
  conflictsPanelData,
  finishedPanelData,
  hygienePanelData,
  loadPanelData,
  outlookPanelData,
  pulsePanelData,
  rebalancePanelData,
  reportTiles,
  stuckPanelData,
  throughputPanelData,
} from "../lib/reportPanels";
import { rebalancePickups, rebalanceTasks } from "../lib/rebalance";
import {
  CapacityPanel,
  LoadPanel,
  OutlookPanel,
  PulsePanel,
  StuckPanel,
  ThroughputPanel,
} from "./AnalyticsPanels";
import { RenderedBody } from "./ReportsView";
import { REBALANCE_HR_HINT } from "../lib/hrHints";

type Sections = RenderedReportBody["sections"];

const capacityRow = (over: Partial<CapacityRow> = {}): CapacityRow => ({
  assignee: "cy@example.test",
  name: "Cy",
  kind: "person",
  in_directory: true,
  open_tasks: 7501,
  overdue: 1,
  due_next_7d: 2,
  later: 3,
  estimated_hours_left: 12,
  estimated: 4,
  all_work: { open_tasks: 9, overdue: 1, unestimated: 0, in_progress: 2 },
  hours_basis: true,
  working_hours_horizon: 40,
  committed_hours_horizon: 46,
  spare_hours_horizon: 0,
  pill: "overloaded",
  ...over,
});

/** The outlook route's body, converging and 23 days late (WS-27bn R3a). */
const OUTLOOK: NonNullable<Sections["outlook"]> = {
  project_id: null,
  scope: "portfolio",
  weeks: 6,
  velocity: {
    weeks_sampled: 6,
    finished_per_week: 4.2,
    created_per_week: 1.1,
    net_per_week: 3.1,
    remaining_tasks: 7701,
    weeks_remaining: 10,
    finish_date: "2027-03-12",
    verdict: "converging",
    // WS-27bn RA-6. The forecast by count: the 50% and the 85% dates.
    p50_weeks: 10,
    p50_date: "2027-03-12",
    p85_weeks: 13,
    p85_date: "2027-04-02",
  },
  capacity: {
    hours_per_week: 60,
    hours_left: 240,
    estimate_coverage: 1,
    weeks_remaining: 4,
    finish_date: "2026-10-15",
    verdict: "ok",
  },
  plan: {
    planned_finish: "2027-02-17T00:00:00+00:00",
    dated: 31,
    tasks: 31,
    slip_days: 23,
  },
  people: {
    holding_open_work: 5,
    in_directory: 5,
    hours_per_week: 60,
    absences_applied: true,
    leaving_within_90d: 0,
  },
};

/** The same scope with no forecast date: a finding, not a date. */
const NOT_CONVERGING: NonNullable<Sections["outlook"]> = {
  ...OUTLOOK,
  velocity: {
    ...OUTLOOK.velocity,
    net_per_week: -1,
    created_per_week: 5.2,
    weeks_remaining: null,
    finish_date: null,
    verdict: "not_converging",
    p50_weeks: null,
    p50_date: null,
    p85_weeks: null,
    p85_date: null,
  },
  plan: { ...OUTLOOK.plan, planned_finish: null, dated: 0, slip_days: null },
};

/** The rebalance route's body, as a report copies it (WS-27bn R3b). */
const REBALANCE: NonNullable<Sections["rebalance"]> = {
  project_id: null,
  scope: "portfolio",
  include_subtree: true,
  horizon_days: 14,
  hr_visible: true,
  window: { starts_on: "2026-09-24", ends_on: "2026-10-07", days: 14 },
  hours_scope: "all_visible_work",
  partial: false,
  at_risk: [
    {
      task_id: "t9",
      title: "Weld the gantry 7801",
      project_name: "Rig",
      due_on: "2026-09-27",
      shortfall_hours: 12,
      holder: { person_id: "p-hal", name: "Hal", email: "hal@example.test" },
      holders: [{ person_id: "p-hal", name: "Hal", email: "hal@example.test" }],
      candidates: [
        { person_id: "p-ivy", name: "Ivy", email: "ivy@example.test", skill_points: 3,
          matched_skills: ["weld"], spare_hours: 20, away: null, rank: 60 },
        { person_id: "p-bo", name: "Bo", email: "bo@example.test", skill_points: 2,
          matched_skills: ["weld"], spare_hours: 10, away: null, rank: 20 },
      ],
      hours_basis: true,
    },
  ],
  at_risk_total: 11,
  pickups: [
    {
      person_id: "p-ivy",
      name: "Ivy",
      email: "ivy@example.test",
      tasks: [
        { task_id: "t10", title: "Weld a jig", project_name: "Rig",
          kind: "unassigned", skill_points: 3, matched_skills: ["weld"] },
      ],
    },
  ],
  pickups_total: 25,
  idle_total: 26,
  truncated: true,
};

/** The same scope for a reader without `admin:members:read`: no lists. */
const REBALANCE_HIDDEN: NonNullable<Sections["rebalance"]> = {
  project_id: null,
  scope: "portfolio",
  include_subtree: true,
  horizon_days: 14,
  hr_visible: false,
  window: { starts_on: "2026-09-24", ends_on: "2026-10-07", days: 14 },
};

/** Titles of one kind: seven, so the panel prints five and "…and M more". */
const hygieneTitles = (kind: HygieneKind, n: number, first: string) =>
  Array.from({ length: n }, (_, i) => ({
    kind,
    id: `${kind}-${i}`,
    title: i === 0 ? first : `${kind} task ${i}`,
    task_number: i,
    project_id: "p1",
    project_name: "Rig",
    due_at: null,
    updated_at: "2026-09-01T08:00:00+00:00",
  }));

/** `hygiene_body`, as a report carries it (WS-27bn R3c). */
const HYGIENE: NonNullable<Sections["hygiene"]> = {
  open_total: 9901,
  stale_days: 14,
  by_kind: {
    no_assignee: 7901,
    no_due_date: 7,
    no_estimate: 0,
    stale_in_progress: 1,
  },
  rows: [
    ...hygieneTitles("no_assignee", 7, "Order steel 7901"),
    ...hygieneTitles("no_due_date", 7, "Paint the frame"),
    ...hygieneTitles("stale_in_progress", 1, "Weld the base"),
  ],
};

/** Seven focus tasks: the card names three, the table names five. */
const focusTasks = (n: number, first: string) =>
  Array.from({ length: n }, (_, i) => ({
    id: `f-${i}`,
    title: i === 0 ? first : `focus task ${i}`,
    task_number: i,
    project_name: "Rig",
    due_at: null,
    in_progress: true,
  }));

/** A pulse card with its HR half: the admin's view of any card. */
const pulseRow = (over: Partial<PulseRow> = {}): PulseRow => ({
  assignee: "dee@example.test",
  name: "Dee",
  open_tasks: 9,
  overdue: 1,
  blocked_count: 1,
  stale_count: 1,
  focus: focusTasks(5, "Mill the base 8101"),
  focus_total: 7,
  help_reasons: ["blocked", "stale"],
  needs_help: true,
  pill: "on_track",
  pill_reason: "12h of 40h this week.",
  hours_basis: true,
  working_hours_this_week: 40,
  committed_hours_this_week: 12,
  status: "on_track",
  has_room: false,
  ...over,
});

/** A card without its HR half: no pill, no status, no hours key. */
const TASK_HALF: PulseRow = {
  assignee: "eli@example.test",
  name: null,
  open_tasks: 4,
  overdue: 1,
  blocked_count: 0,
  stale_count: 0,
  focus: [],
  focus_total: 0,
  help_reasons: [],
  needs_help: false,
};

/** `pulse_body` for an admin: every card, and nobody hidden (WS-27bn R3d). */
const PULSE: NonNullable<Sections["pulse"]> = {
  today: "2026-09-28",
  stale_days: 14,
  hr_visible: true,
  people_total: 3,
  hidden_people: 0,
  help_note:
    'The report does not check "behind two runs in a row" yet. It needs the stored runs of slice R4.',
  rows: [
    pulseRow(),
    // On leave today, and idle: the card must say "On leave", never "Idle".
    pulseRow({
      assignee: "fay@example.test",
      name: "Fay",
      focus: [],
      focus_total: 0,
      help_reasons: [],
      needs_help: false,
      pill: "idle",
      status: "on_leave",
      has_room: false,
    }),
    TASK_HALF,
  ],
};

/** `pulse_body` for a member: their own card only, and two hidden. */
const PULSE_MEMBER: NonNullable<Sections["pulse"]> = {
  ...PULSE,
  hr_visible: false,
  people_total: 3,
  hidden_people: 2,
  rows: [
    pulseRow({
      waiting_count: 1,
      waiting: [{ id: "w1", title: "Steel quote", task_number: 4,
                  project_name: "Rig", expected_by: "2026-09-27T00:00:00+00:00" }],
      help_reasons: ["blocked", "stale", "waiting_overdue"],
    }),
  ],
};

/** `waiting_body` for an admin: one row in each list (WS-27bn RA-3). */
const WAITING_ROW = {
  task_number: 12,
  project_id: "p1",
  project_name: "Rig",
  since: "2026-09-20T06:00:00+00:00",
  age_hours: 3,
  agent: "Claude Code",
  client_via: "mcp:claude.ai:claude-code",
  member: "ana@example.test",
  member_name: "Ana Rao",
};

const WAITING: NonNullable<Sections["waiting"]> = {
  summary:
    "1 agent question waits for an answer. It is 3 hours old. 1 task waits for a review." +
    " 1 handoff between a person and an agent is blocked.",
  agent_runs_seen: true,
  questions: [{ ...WAITING_ROW, id: "tq", title: "Choose the nozzle 8201" }],
  questions_total: 1,
  reviews: [
    {
      ...WAITING_ROW,
      id: "tr",
      title: "Ship the fix",
      reasons: ["pull_request"],
      pr_url: "https://github.com/acme/widgets/pull/9",
    },
  ],
  reviews_total: 1,
  handoffs: [
    {
      ...WAITING_ROW,
      id: "th",
      title: "Wire the board",
      agent: "coder",
      client_via: null,
      member: null,
      member_name: null,
      blocker_id: "tb",
      blocker_number: 3,
      blocker_title: "Order steel",
      agent_side: "blocked",
      person: "dee@example.test",
      person_name: "Dee",
    },
  ],
  handoffs_total: 1,
  answer_time: { asked: 4, answered: 3, unanswered: 1, median_hours: 3, p90_hours: 4.6 },
  max_rows: 20,
};

/** `agent_runs_body` for an admin: one silent run and one long run (WS-27bn RA-4). */
const AGENT_RUN_ROW = {
  project_id: "p1",
  project_name: "Rig",
  agent: "Claude Code",
  client_via: "mcp:claude.ai:claude-code",
  member: "ana@example.test",
  member_name: "Ana Rao",
};

const AGENT_RUNS: NonNullable<Sections["agent_runs"]> = {
  summary:
    "9 agent runs ended in the last 14 days. The success rate is 75%, down from 80% in the 14 days before." +
    " 1 run is silent now. 1 completed run took 4 hours or more of agent time: maybe a poorly specified task.",
  on: true,
  agent_runs_seen: true,
  days: 14,
  window_start: "2026-09-11",
  outcomes: { completed: 6, failed: 1, stopped: 1, abandoned: 1, released: 0, server_closed: 0 },
  ended_total: 9,
  outcomes_before: { completed: 4, failed: 1, stopped: 0, abandoned: 0, released: 0, server_closed: 0 },
  series: [
    { day: "2026-09-23", completed: 2, failed: 1, stopped: 0, abandoned: 0, released: 0, server_closed: 0, total: 3 },
    { day: "2026-09-24", completed: 4, failed: 0, stopped: 1, abandoned: 1, released: 0, server_closed: 0, total: 6 },
  ],
  success: { rate: 0.75, completed: 6, rated: 8, rate_before: 0.8, rated_before: 5, trend: "down" },
  silent: [
    {
      ...AGENT_RUN_ROW,
      id: "ts",
      run_id: "rs",
      task_number: 21,
      title: "Calibrate the bed 8301",
      since: "2026-09-24T05:00:00+00:00",
      age_hours: 2,
    },
  ],
  silent_total: 1,
  silent_after_minutes: 15,
  sizes: { under_15m: 2, under_1h: 2, under_4h: 1, over_4h: 1, unmeasured: 0 },
  sized_total: 6,
  long_runs: [
    {
      ...AGENT_RUN_ROW,
      id: "tl",
      run_id: "rl",
      task_number: 22,
      title: "Port the firmware",
      hours: 6.5,
      ended_at: "2026-09-24T03:00:00+00:00",
    },
  ],
  long_total: 1,
  long_after_hours: 4,
  long_line: "1 completed run took 4 hours or more of agent time: maybe a poorly specified task.",
  max_rows: 20,
};

/** `quality_body` for an admin: one failing pull request (WS-27bn RA-5). */
const QUALITY: NonNullable<Sections["quality"]> = {
  summary:
    "8 agent pull requests merged and 2 closed with no merge in the last 14 days." +
    " The merge rate is 80%, up from 70% in the 14 days before." +
    " 3 agent pull requests are open now, and 1 fails their checks.",
  on: true,
  quality_seen: true,
  days: 14,
  prs: {
    merged: 8,
    closed: 2,
    rate: 0.8,
    merged_before: 7,
    closed_before: 3,
    rate_before: 0.7,
    trend: "up",
    open: 3,
  },
  checks: {
    failing_total: 1,
    failing: [
      {
        id: "tq",
        task_number: 31,
        title: "Fix the checks 8401",
        project_id: "p1",
        project_name: "Rig",
        since: "2026-09-22T05:00:00+00:00",
        age_hours: 50,
        ref: "acme/rig#12",
        url: "https://github.com/acme/rig/pull/12",
        pr_title: "Fix it",
        pr_state: "open",
        agent: "Claude Code",
        client_via: "mcp:claude.ai:claude-code",
        member: "ana@example.test",
        member_name: "Ana Rao",
      },
    ],
    merged_red: 1,
    merged_red_before: 0,
  },
  rework: {
    reopened: {
      agents: {
        finished: 10,
        undone: 2,
        reopened: 3,
        finished_before: 8,
        undone_before: 1,
        reopened_before: 1,
        rate: 0.2,
        rate_before: 0.125,
        trend: "up",
      },
      people: {
        finished: 20,
        undone: 1,
        reopened: 1,
        finished_before: 18,
        undone_before: 2,
        reopened_before: 2,
        rate: 0.05,
        rate_before: 0.1111,
        trend: "down",
      },
    },
    retried: {
      failed: 5,
      retried: 3,
      failed_before: 4,
      retried_before: 1,
      rate: 0.6,
      rate_before: 0.25,
      trend: "up",
    },
  },
  max_rows: 5,
};

/**
 * Every section, in the shape `render_body` sends since R3a. Each carries one
 * SENTINEL figure (71xx to 77xx) that nothing else in the body repeats.
 */
// EM-13a: `milestones` is a reply of the render route. Its parts have their own
// headings, and `milestoneReport.test.ts` reads each part.
// EM-13e: a client update stands alone and has no panel. `clientUpdate.test.ts` reads it.
type Visual = Omit<Sections, "client_update">;
const PLAN = (
  JSON.parse(
    readFileSync(resolve(process.cwd(), "../../tests/fixtures/report_milestones.json"), "utf-8"),
  ) as RenderedReportBody
).sections.milestones!;
// EM-13b: `all_projects` is a reply of the render route too.
const ALL = (
  JSON.parse(
    readFileSync(resolve(process.cwd(), "../../tests/fixtures/report_all_projects.json"), "utf-8"),
  ) as RenderedReportBody
).sections.all_projects!;
// EM-13d: and `date_moves`.
const BACK = (
  JSON.parse(
    readFileSync(resolve(process.cwd(), "../../tests/fixtures/report_date_moves.json"), "utf-8"),
  ) as RenderedReportBody
).sections.date_moves!;
const SECTIONS: Required<Visual> = {
  date_moves: {
    ...BACK,
    milestones: BACK.milestones.map((m, i) =>
      i === 0 ? { ...m, change: "Moved 8501 days later", facts: "Moved 8501 days later." } : m,
    ),
  },
  all_projects: {
    ...ALL,
    projects: ALL.projects.map((p, i) =>
      i === 0 ? { ...p, met: 6901, total: 9001, progress: "6901 of 9001 milestones met" } : p,
    ),
  },
  milestones: {
    ...PLAN,
    milestones: PLAN.milestones.map((m, i) =>
      i === 0
        ? { ...m, done: 7001, tasks: 9001, progress: "7001 of 9001 tasks done", facts: "4 Dec. 7001 of 9001 tasks done." }
        : m,
    ),
  },
  finished: {
    projects: [
      {
        project_id: "p1",
        name: "Mobile App",
        completed: 7101,
        cancelled: 2,
        median_hours: 30,
      },
      { project_id: "p2", name: "Billing", completed: 5, cancelled: 0, median_hours: null },
    ],
    total_completed: 9102,
    total_cancelled: 2,
  },
  throughput: {
    series: [
      { week_start: "2026-09-07", completed: 3 },
      { week_start: "2026-09-14", completed: 7201 },
    ],
    median_hours: 27,
    measured: 15,
    p90_hours: 80,
    no_start: 1,
    cancelled: 2,
  },
  load: {
    people: [
      { assignee: "ana@example.test", open_tasks: 7401, overdue: 2, due_next_7d: 3, later: 7396 },
      { assignee: null, open_tasks: 4, overdue: 0, due_next_7d: 1, later: 3 },
    ],
    total_tasks: 9401,
  },
  capacity: {
    people: [capacityRow(), capacityRow({ assignee: null, name: null, kind: "unassigned", open_tasks: 2, all_work: undefined, hours_basis: undefined })],
    people_total: 1,
    total_tasks: 9501,
    hr_visible: true,
    horizon_days: 14,
    windows: {
      week: { starts_on: "2026-09-21", ends_on: "2026-09-27", used_for: "pill" },
      horizon: { starts_on: "2026-09-24", ends_on: "2026-10-07", days: 14, used_for: "spare" },
    },
  },
  outlook: OUTLOOK,
  stuck: {
    overdue: [
      { project_id: "p1", name: "Mobile App", overdue: 7301 },
      { project_id: "p2", name: "Billing", overdue: 1 },
    ],
    overdue_total: 9302,
    // WS-27bn R3a. The route's bands, so the panel draws its band chart.
    stale: [
      { band: "under_7d", n: 5 },
      { band: "days_7_to_14", n: 3 },
      { band: "days_14_to_30", n: 0 },
      { band: "over_30d", n: 2 },
    ],
  },
  conflicts: {
    rows: [
      {
        kind: "blocker_late",
        severity: "high",
        task_ids: ["t1"],
        people: [],
        sentence: "Order steel 7601 was due and is still open.",
        due_on: "2026-09-20",
      },
    ],
    total: 3,
    by_kind: { blocker_late: 3 },
    hr_visible: true,
    horizon_days: 14,
    window: { starts_on: "2026-09-24", ends_on: "2026-10-07", days: 14, ignored_by: [] },
  },
  rebalance: REBALANCE,
  hygiene: HYGIENE,
  pulse: PULSE,
  waiting: WAITING,
  agent_runs: AGENT_RUNS,
  quality: QUALITY,
};

const SENTINEL: Record<keyof Visual, string> = {
  date_moves: "8501",
  all_projects: "6901",
  milestones: "7001",
  finished: "7101",
  throughput: "7201",
  outlook: "7701",
  stuck: "7301",
  load: "7401",
  capacity: "7501",
  conflicts: "7601",
  rebalance: "7801",
  hygiene: "7901",
  pulse: "8101",
  waiting: "8201",
  agent_runs: "8301",
  quality: "8401",
};

function body(sections: Sections): RenderedReportBody {
  return {
    report: {
      id: "r1",
      project_id: null,
      scope: "portfolio",
      name: "Sentinel report",
      config: {
        weeks: 2,
        skip_current_week: true,
        include_subtree: true,
        sections: Object.keys(sections),
      },
      created_by: "ana@example.test",
      created_at: "2026-09-24T00:00:00Z",
    },
    period_start: "2026-09-07",
    period_end: "2026-09-20",
    sections,
  };
}

function draw(sections: Sections): string {
  return renderToStaticMarkup(createElement(RenderedBody, { body: body(sections) }));
}

/**
 * The markup before the section's table, and the table itself. Since R5f
 * round 1 (§6.6 D item 5) the table sits inside the card, under the panel,
 * and its label is an `aria-label`.
 */
function panelAndTable(markup: string): { panel: string; table: string } {
  const at = markup.indexOf(', as a table');
  expect(at, "the section draws no table").toBeGreaterThan(-1);
  return { panel: markup.slice(0, at), table: markup.slice(at) };
}

const PANEL_TITLE: Record<keyof Visual, string> = {
  date_moves: "Each milestone",
  all_projects: "Each project",
  milestones: "The plan",
  finished: "What we finished",
  throughput: "How long it took",
  outlook: "Forecast",
  stuck: "Stuck work",
  load: "Open work",
  capacity: "Who has the hours",
  conflicts: "Where the plan conflicts",
  rebalance: "Who could help",
  hygiene: "Data hygiene",
  pulse: "Team pulse",
  waiting: "Waiting on people",
  agent_runs: "Agent runs",
  quality: "Quality",
};

// ── (a) The render ───────────────────────────────────────────────────────────

describe("RenderedBody draws each section as its panel, then its table", () => {
  it("draws all sixteen panels and sixteen tables in one report", () => {
    const html = draw(SECTIONS);
    for (const title of Object.values(PANEL_TITLE)) {
      expect(html, title).toContain(title);
    }
    expect(html.split(', as a table').length).toBe(17);
    // §6.6 D item 5. Each card has one table button in its header.
    expect(html.match(/aria-label="Show as a table"/g)?.length).toBe(16);
    // The panel names its region, so a screen reader announces the title.
    // `all_projects` opens with its answer, so it has an `aria-label`.
    // `milestones` has four named parts, `date_moves` has two, and each other section is one region.
    expect(html.match(/<section[^>]*aria-labelledby=/g)?.length).toBe(19);
  });

  it("pulse draws one card a person: the load bar, the status and three focus tasks", () => {
    const { panel, table } = panelAndTable(draw({ pulse: PULSE }));
    // Committed of working hours, from the row that carries them.
    expect(panel).toContain("12 of 40h");
    expect(panel).toContain('aria-label="Committed hours: 12 of 40"');
    // The row with no HR half falls back to overdue of open tasks.
    expect(panel).toContain("1 of 4 overdue");
    expect(panel).toContain('aria-label="Overdue: 1 of 4"');
    // The status is words beside its dot, never the dot alone.
    expect(panel).toContain("On track");
    // Three focus tasks, then the server's count less the three.
    expect(panel).toContain("Mill the base 8101");
    expect(panel).toContain("focus task 2");
    expect(panel).not.toContain("focus task 3");
    expect(panel).toContain("…and 4 more");
    expect(panel).toContain("Needs help: Blocked, Stale");
    expect(panel).toContain("two runs in a row");
    // An admin hides nobody, so no hidden line.
    expect(panel + table).not.toContain("This report hides");
    // The table names each card and every focus task the server sent.
    expect(table).toContain("focus task 4");
    // A name, never the address (owner, 2026-10-10). Eli has no name on file.
    expect(table).toContain(">eli<");
  });

  it("pulse draws 'On leave' for a person away today, never 'Idle'", () => {
    const html = draw({ pulse: { ...PULSE, rows: [PULSE.rows[1]] } });
    expect(html).toContain("On leave");
    expect(html).not.toContain(">Idle<");
    expect(html).not.toMatch(/Idle/);
  });

  it("pulse draws no status for a card without its HR half", () => {
    const html = draw({ pulse: { ...PULSE, rows: [TASK_HALF] } });
    const { panel } = panelAndTable(html);
    for (const word of ["On track", "On leave", "Idle", "Behind", "At risk", "Overloaded"]) {
      expect(panel, word).not.toContain(word);
    }
    expect(panel).toContain(">eli<");
  });

  it("pulse, for a member: one card, the waiting count and the hidden line", () => {
    const { panel, table } = panelAndTable(draw({ pulse: PULSE_MEMBER }));
    expect(panel.match(/<li[^>]*rounded-md/g)?.length).toBe(1);
    expect(panel).toContain("1 waiting past the date");
    expect(panel).toContain("Needs help: Blocked, Stale, Waiting past its date");
    expect(panel).toContain("This view hides 2 other people");
    // The hidden line shows once, under the panel. The table does not
    // count the same people again under a second noun (§6.5 item 16).
    expect(table).not.toMatch(/hides \d+ other/);
  });

  it("hygiene draws one bar a kind, five titles, then the rest as a count", () => {
    const { panel, table } = panelAndTable(draw({ hygiene: HYGIENE }));
    for (const line of ["7901 of 9901", "7 of 9901", "0 of 9901", "1 of 9901"]) {
      expect(panel, line).toContain(line);
    }
    // One bar for each kind, with its figures as its accessible name.
    expect(panel.match(/role="img"/g)?.length).toBe(4);
    expect(panel).toContain('aria-label="No assignee: 7901 of 9901"');
    expect(panel).toContain('aria-label="None of 9901"');
    // Five titles, then the server's count less the five.
    expect(panel).toContain("Order steel 7901");
    expect(panel).toContain("no_assignee task 4");
    expect(panel).not.toContain("no_assignee task 5");
    expect(panel).toContain("…and 7896 more");
    expect(panel).toContain("…and 2 more");
    expect(panel).toContain(
      "A task can miss more than one thing, so the counts do not add up to the open total."
    );
    // The table names every row the server sent.
    expect(table).toContain("no_assignee task 6");
    expect(table).toContain("last change 1 Sep 2026");
  });

  it("hygiene with no open work is all clear, with no bar and no table", () => {
    const html = draw({
      hygiene: { open_total: 0, stale_days: 14, by_kind: {}, rows: [] },
    });
    // R5f round 1 (§6.6 D item 3). One calm card, not an empty panel.
    expect(html).toContain("All clear");
    expect(html).toContain("The data looks tidy.");
    expect(html).not.toContain('role="img"');
    expect(html).not.toContain(', as a table');
  });

  it("rebalance draws each task with its holder and helpers, then pickups, then the caps", () => {
    const { panel, table } = panelAndTable(draw({ rebalance: REBALANCE }));
    expect(panel).toContain("Held by Hal · due 27 Sep 2026");
    expect(panel).toContain("Could help: Ivy, Bo");
    expect(panel).toContain("Could take: Weld a jig");
    expect(panel).toContain("11 at risk · 26 idle");
    expect(panel).toContain("Showing 1 of 11 tasks at risk.");
    expect(panel).toContain("Showing 1 of 25 people who could take work.");
    // The task comes before the pickup, in the panel and in the table.
    expect(panel.indexOf("Weld the gantry")).toBeLessThan(panel.indexOf("Could take:"));
    expect(table).toContain("helpers Ivy, Bo");
    expect(table).toContain("could take: Weld a jig");
    // Read only: no Assign, no Dismiss, no link.
    for (const word of ["Assign", "Dismiss", "<a "]) expect(panel + table).not.toContain(word);
  });

  it("rebalance counts the tasks and the pickups in its table title (H-186 item 2)", () => {
    // One task and three people, so a count of tasks alone reads 1, not 4.
    const pickup = REBALANCE.pickups![0];
    const data = {
      ...REBALANCE,
      pickups: [
        pickup,
        { ...pickup, person_id: "p-bo", name: "Bo", email: "bo@example.test" },
        { ...pickup, person_id: "p-cy", name: "Cy", email: "cy@example.test" },
      ],
    };
    const tasks = rebalanceTasks(data).length;
    const pickups = rebalancePickups(data).length;
    expect([tasks, pickups]).toEqual([1, 3]);
    const html = draw({ rebalance: data });
    const count = html.match(
      /aria-label="Who could help, as a table, (\d+) rows?"/
    );
    expect(count, "the table title carries no count").not.toBeNull();
    expect(Number(count![1])).toBe(tasks + pickups);
  });

  it("rebalance without the HR grant shows the hint and no zero rows", () => {
    const html = draw({ rebalance: REBALANCE_HIDDEN });
    const { panel, table } = panelAndTable(html);
    // React escapes the apostrophe in the markup.
    const hint = REBALANCE_HR_HINT.replace("'", "&#x27;");
    expect(panel).toContain(hint);
    expect(table).toContain(hint);
    for (const word of ["0 at risk", "Could help", "Could take", "Nobody", "undefined"]) {
      expect(html, word).not.toContain(word);
    }
  });

  it("stuck draws its band chart in a report, from the server's bands", () => {
    const html = draw({ stuck: SECTIONS.stuck });
    expect(html).toContain("&lt; 7d");
    expect(html).toContain("Over 30 days: 2 of 10");
    expect(html).not.toContain("No open work in this scope");
  });

  it("outlook draws the forecast band, with both dates, the plan and the slip in text", () => {
    // WS-27bn RA-6. The band holds the 50% and 85% dates and the plan.
    const html = draw({ outlook: OUTLOOK });
    expect(html).toContain("50% by 12 Mar 2027, 85% by 2 Apr 2027. Plan 17 Feb 2027: 23 days late.");
    expect(html).toContain("Plan 17 Feb 2027");
    expect(html).toContain("50% by 12 Mar 2027");
    expect(html).toContain("85% by 2 Apr 2027");
    expect(html).toContain("23 days late");
  });

  for (const name of Object.keys(SENTINEL) as (keyof Visual)[]) {
    it(`agree: ${name}'s sentinel is in the panel AND in the table`, () => {
      const { panel, table } = panelAndTable(
        draw({ [name]: SECTIONS[name] } as Sections)
      );
      expect(panel, "panel").toContain(PANEL_TITLE[name]);
      expect(panel, "panel").toContain(SENTINEL[name]);
      expect(table, "table").toContain(SENTINEL[name]);
    });
  }

  it("folds the table closed by default, and keeps it in the page", () => {
    const html = draw({ load: SECTIONS.load });
    const { table } = panelAndTable(html);
    // R5f round 1 (§6.6 D item 5). The table button sits in the card header,
    // closed. The table is hidden, not removed, so find-in-page reaches it.
    expect(html).toMatch(/<button[^>]*aria-expanded="false"[^>]*aria-label="Show as a table"/);
    // React 19 writes a boolean `hidden`. The panel's effect turns it into
    // `until-found` in the browser (reportsRedesign.test.ts, item 13).
    // The hidden div is BARE. `until-found` does not set display: none, so a
    // border or padding on it would paint an empty band under a closed card.
    expect(html).toMatch(/<div hidden=""><div class="mt-3 border-t border-border pt-3"><div role="group" aria-label="Open work, as a table/);
    expect(table).toContain(">ana<");
  });

  it("drops the report's own section heading where a panel draws", () => {
    // These two have parts of their own, so each part has a heading.
    const { milestones: _m, date_moves: _d, ...rest } = SECTIONS;
    expect(draw(rest)).not.toMatch(/<h4/);
  });

  it("draws the committed-hours bar with both figures in text", () => {
    const html = draw({ capacity: SECTIONS.capacity });
    expect(html).toContain("46 of 40 h");
    expect(html).toContain('role="img"');
  });
});

describe("degrade: a report-shaped body prints no broken words", () => {
  const BROKEN = ["undefined", "NaN", "No open work in this scope"];

  /** The body a server before R2b sent: no pass-through figures at all. */
  const OLD: Sections = {
    finished: {
      ...SECTIONS.finished,
      projects: SECTIONS.finished.projects.map(
        ({ median_hours: _m, ...p }) => p
      ),
    },
    throughput: {
      series: SECTIONS.throughput.series,
      median_hours: 27,
      measured: 15,
    },
    load: {
      people: SECTIONS.load.people.map(
        ({ due_next_7d: _d, later: _l, ...p }) => p
      ),
      total_tasks: 9401,
    },
    capacity: SECTIONS.capacity,
    // Before R3a: no ageing bands.
    stuck: { overdue: SECTIONS.stuck.overdue, overdue_total: 9302 },
    conflicts: SECTIONS.conflicts,
  };

  for (const [label, sections] of [
    ["since R3a", SECTIONS],
    ["before R2b", OLD],
    ["with nothing overdue", { stuck: { overdue: [], overdue_total: 0 } }],
    ["with no median", { throughput: { series: [], median_hours: null, measured: 0 } }],
    ["with no forecast date", { outlook: NOT_CONVERGING }],
    ["without the HR grant", { rebalance: REBALANCE_HIDDEN }],
    ["with no open work to check", {
      hygiene: { open_total: 0, stale_days: 14, by_kind: {}, rows: [] },
    }],
    ["with no card for this reader", {
      pulse: { ...PULSE_MEMBER, rows: [], hidden_people: 3 },
    }],
    ["with no HR half on any card", { pulse: { ...PULSE, rows: [TASK_HALF] } }],
  ] as [string, Sections][]) {
    it(`prints none of them ${label}`, () => {
      const html = draw(sections);
      for (const word of BROKEN) expect(html, word).not.toContain(word);
    });
  }

  it("says 'Nothing is stuck' only when every band is zero", () => {
    const zero = draw({
      stuck: {
        overdue: [],
        overdue_total: 0,
        stale: SECTIONS.stuck.stale!.map((b) => ({ band: b.band, n: 0 })),
      },
    });
    // R5f round 1 (§6.6 D item 3). A clear section is one calm line.
    expect(zero).toContain("Nothing is stuck.");
    expect(draw({ stuck: SECTIONS.stuck })).not.toContain("Nothing is stuck.");
  });

  it("pulse with no card says so, and still counts the hidden people", () => {
    const html = draw({ pulse: { ...PULSE_MEMBER, rows: [], hidden_people: 3 } });
    // The work exists, and this reader may not see it: never "all clear".
    expect(html).not.toContain("All clear");
    expect(html).toContain("You can see no rows here.");
    expect(html).toContain("This view hides 3 other people");
    const { panel } = panelAndTable(html);
    expect(panel).not.toContain('role="img"');
  });

  it("draws no forecast band and shows the verdict when the forecast has no date", () => {
    const html = draw({ outlook: NOT_CONVERGING });
    expect(html).toContain("Not converging");
    expect(html).not.toContain("days late");
    expect(html).not.toMatch(/aria-label="50% by /);
    // The folded table says each absent date as a dash.
    expect(html).toMatch(/>Forecast finish<\/dt><dd[^>]*>—</);
  });

  it("says nothing overdue in words, and draws no band chart", () => {
    const html = draw({ stuck: { overdue: [], overdue_total: 0 } });
    expect(html).toContain("Nothing is past its due date in this scope.");
    expect(html).not.toContain("&lt; 7d");
    expect(html).not.toContain("Blocked:");
  });

  it("says a null median in words, never as a zero", () => {
    const html = draw({ throughput: { series: [], median_hours: null, measured: 0 } });
    expect(html).toContain("not measured");
  });
});

describe("the summary tiles", () => {
  it("draws four tiles for a report with every section", () => {
    const labels = reportTiles(SECTIONS).map((t) => t.label);
    expect(labels).toEqual(["Finished", "Open", "Overdue", "Median cycle time"]);
    const html = draw(SECTIONS);
    for (const figure of ["9102", "9401", "9302", "27h"]) {
      expect(html, figure).toContain(figure);
    }
  });

  it("hides a tile whose section is not in the report", () => {
    const html = draw({ finished: SECTIONS.finished });
    expect(html).toContain(">Finished<");
    expect(html).not.toContain("Median cycle time");
    expect(html).not.toContain(">Open<");
    expect(html).not.toContain(">Overdue<");
    expect(reportTiles({ finished: SECTIONS.finished }).map((t) => t.key)).toEqual([
      "finished",
    ]);
  });

  it("takes Open from capacity when load is absent", () => {
    const tiles = reportTiles({ capacity: SECTIONS.capacity });
    expect(tiles).toEqual([
      expect.objectContaining({ key: "open", value: 9501 }),
    ]);
  });

  it("takes Overdue from stuck's total, never from the rows per person", () => {
    // The rows per person say 2 overdue. The total counts tasks, once each.
    const tiles = reportTiles({ load: SECTIONS.load, stuck: SECTIONS.stuck });
    expect(tiles.find((t) => t.key === "overdue")?.value).toBe(9302);
  });

  it("shows a null median as 'not measured'", () => {
    const html = draw({ throughput: { series: [], median_hours: null, measured: 0 } });
    const tile = html.slice(html.indexOf("Median cycle time"));
    expect(tile.slice(0, 300)).toContain("not measured");
  });
});

// WS-27bn R5a, done-when (k). The server removes the rows of the people a
// reader may not report on, and counts them in `hidden_people`. The Load,
// Capacity and Conflicts panels print the count, in a report and in the
// Analytics app, and print nothing for an admin, who gets no key.
describe("the hidden line on Load, Capacity and Conflicts", () => {
  const cases: [keyof Sections, Sections][] = [
    ["load", { load: { ...SECTIONS.load, hidden_people: 2 } }],
    ["capacity", { capacity: { ...SECTIONS.capacity, hidden_people: 2 } }],
    ["conflicts", { conflicts: { ...SECTIONS.conflicts, hidden_people: 2 } }],
  ];
  it.each(cases)("%s prints the line in a report", (_name, sections) => {
    const { panel } = panelAndTable(draw(sections));
    expect(panel).toContain("This view hides 2 other people");
  });

  it.each(["load", "capacity", "conflicts"] as const)(
    "%s prints no line for an admin",
    (name) => {
      const html = draw({ [name]: SECTIONS[name] } as Sections);
      expect(html).not.toMatch(/This (report|view) hides/);
    },
  );

  it("the Analytics app's Load panel prints the route's count", () => {
    const html = renderToStaticMarkup(
      createElement(LoadPanel, {
        data: {
          project_id: null,
          scope: "portfolio",
          total_tasks: 9,
          people_total: 3,
          people: [{ assignee: null, open_tasks: 4, overdue: 0 }],
          hidden_people: 1,
        } as LoadReport,
      }),
    );
    expect(html).toContain("This view hides 1 other person");
  });

  it("the adapters copy the count and never invent one", () => {
    expect(loadPanelData({ ...SECTIONS.load, hidden_people: 3 }, body({})).hidden_people).toBe(3);
    expect("hidden_people" in loadPanelData(SECTIONS.load, body({}))).toBe(false);
    expect(capacityPanelData({ ...SECTIONS.capacity, hidden_people: 3 }, body({})).hidden_people).toBe(3);
    expect(conflictsPanelData({ ...SECTIONS.conflicts, hidden_people: 3 }, body({})).hidden_people).toBe(3);
  });
});

// WS-27bn R5a, repair round 1. A member with no work of their own, and
// every task assigned to others: the server removed every person row. The
// scope is NOT empty, so no panel may say "No open work in this scope".
describe("an empty panel for a member whose rows are all hidden", () => {
  const MEMBER: Sections = {
    load: { people: [], total_tasks: 5, hidden_people: 2 },
    capacity: {
      ...SECTIONS.capacity,
      people: [], people_total: 2, total_tasks: 5, hr_visible: false,
      hidden_people: 2,
    },
    conflicts: {
      ...SECTIONS.conflicts,
      rows: [], total: 2, by_kind: { parallel_person: 2 }, hr_visible: false,
      hidden_people: 1,
    },
  };

  it.each(["load", "capacity", "conflicts"] as const)(
    "%s says the reader sees no rows, never that the scope is empty",
    (name) => {
      const html = draw({ [name]: MEMBER[name] } as Sections);
      expect(html).not.toContain("No open work in this scope");
      expect(html).not.toContain("No conflicts in this scope");
      expect(html).toContain("You can see no rows here.");
      expect(html).toMatch(/This view hides [12] other (person|people)/);
    },
  );

  it("an admin's empty scope still says it is empty", () => {
    const html = draw({
      load: { people: [], total_tasks: 0 },
      conflicts: { ...SECTIONS.conflicts, rows: [], total: 0, by_kind: {} },
    });
    // R5f round 1 (§6.6 D item 3). Both sections are clear: one calm card.
    expect(html).toContain("All clear");
    expect(html).toContain("Nobody holds open work here right now.");
    expect(html).toContain("No conflicts. The plan lines up.");
    expect(html).not.toContain("You can see no rows here.");
  });
});

describe("the Analytics panels render as before", () => {
  it("still draws the band chart and its empty state from the route's shape", () => {
    const html = renderToStaticMarkup(
      createElement(StuckPanel, {
        data: {
          project_id: null,
          scope: "portfolio",
          stale: [],
          blocked: [],
          blocked_total: 0,
          overdue: [],
          overdue_total: 0,
        },
      })
    );
    expect(html).toContain("No open work in this scope.");
  });

  it("still draws every throughput cell from the route's shape", () => {
    const html = renderToStaticMarkup(
      createElement(ThroughputPanel, {
        data: {
          project_id: null,
          scope: "portfolio",
          weeks: 2,
          current_week_partial: true,
          series: [
            { week_start: "2026-09-14", completed: 2, cancelled: 0, measured: 2, no_start: 0, median_hours: null, p90_hours: null },
          ],
          summary: { completed: 2, cancelled: 0, measured: 2, no_start: 0, median_hours: null, p90_hours: null },
        },
      })
    );
    for (const cell of [">Finished<", ">Median<", ">Slowest 10%<"]) {
      expect(html, cell).toContain(cell);
    }
    expect(html).toContain("no measurable cycle time");
  });

  it("says zero working hours in words, not 'Nothing in this scope'", () => {
    const html = renderToStaticMarkup(
      createElement(CapacityPanel, {
        data: capacityPanelData(
          {
            ...SECTIONS.capacity,
            people: [capacityRow({ working_hours_horizon: 0, committed_hours_horizon: 6 })],
          },
          body({})
        ),
      })
    );
    expect(html).toContain("No working time in the next 14 days");
    expect(html).not.toContain("Nothing in this scope yet");
  });

  it("the Outlook panel draws the forecast band from the route's own body", () => {
    // WS-27bn R3a, and RA-6: the band holds the 50% and 85% dates and the
    // plan. The Analytics app and the node dashboard share this panel.
    const html = renderToStaticMarkup(createElement(OutlookPanel, { data: OUTLOOK }));
    expect(html).toContain("23 days late");
    expect(html).toContain(
      'aria-label="50% by 12 Mar 2027, 85% by 2 Apr 2027. Plan 17 Feb 2027: 23 days late."'
    );
    const none = renderToStaticMarkup(
      createElement(OutlookPanel, { data: NOT_CONVERGING })
    );
    expect(none).toContain("Not converging");
    expect(none).not.toMatch(/aria-label="50% by /);
    for (const word of ["undefined", "NaN"]) expect(none).not.toContain(word);
  });

  it("draws no committed bar without hours_basis", () => {
    const html = renderToStaticMarkup(
      createElement(CapacityPanel, {
        data: capacityPanelData(
          { ...SECTIONS.capacity, people: [capacityRow({ hours_basis: false })] },
          body({})
        ),
      })
    );
    expect(html).not.toContain(" of 40 h");
  });
});

// ── (b) The source ───────────────────────────────────────────────────────────

const PANELS = [
  "FinishedPanel",
  "ThroughputPanel",
  "OutlookPanel",
  "LoadPanel",
  "CapacityPanel",
  "StuckPanel",
  "ConflictsPanel",
  "RebalancePanel",
  "HygienePanel",
  "PulsePanel",
  "WaitingPanel",
  "AgentRunsPanel",
  "QualityPanel",
];

/** Everything that would make `RenderedBody` a second chart component. */
function handDrawnChart(source: string): string[] {
  const found: string[] = [];
  if (/style=\{\{[^}]*\b(width|height)\b/.test(source)) {
    found.push("an inline width or height style");
  }
  const named = source.match(
    /\b(?:function|const|let)\s+([A-Za-z_]*(?:Bar|Chart|bar|chart)[A-Za-z_]*)\b/g
  );
  if (named) found.push(...named);
  return found;
}

describe("ReportsView draws with the Analytics panels, and draws nothing itself", () => {
  const source = readFileSync(join(__dirname, "ReportsView.tsx"), "utf-8");

  it("imports the thirteen panels from ./AnalyticsPanels", () => {
    const block = source.match(/import\s*\{([^}]*)\}\s*from\s*"\.\/AnalyticsPanels"/);
    expect(block, "no import from ./AnalyticsPanels").not.toBeNull();
    for (const panel of PANELS) expect(block![1]).toMatch(new RegExp(`\\b${panel}\\b`));
  });

  it("renders each of the thirteen", () => {
    for (const panel of PANELS) expect(source).toContain(`<${panel}`);
  });

  it("holds no inline width or height and no bar or chart function", () => {
    expect(handDrawnChart(source)).toEqual([]);
  });

  it("would catch a hand-drawn bar if one arrived", () => {
    const bar = `function MiniBar({ n }) {\n  return <div style={{ width: \`\${n}%\` }} />;\n}`;
    expect(handDrawnChart(bar).length).toBeGreaterThan(0);
    expect(handDrawnChart("const weekChart = () => null;")).toEqual([
      "const weekChart",
    ]);
    expect(handDrawnChart('<div style={{ height: "4px" }} />')).toEqual([
      "an inline width or height style",
    ]);
  });
});

// ── (c) The adapters ─────────────────────────────────────────────────────────

describe("lib/reportPanels maps each section and computes nothing", () => {
  const frame = body(SECTIONS);

  it("finished: the window and the scope are the server's", () => {
    const got = finishedPanelData(SECTIONS.finished, frame);
    expect(got.period_start).toBe("2026-09-07");
    expect(got.period_end).toBe("2026-09-20");
    expect(got.weeks).toBe(2);
    expect(got.skip_current_week).toBe(true);
    expect(got.scope).toBe("portfolio");
    expect(got.total_completed).toBe(9102);
    expect(got.projects[0].median_hours).toBe(30);
  });

  it("throughput: absent figures stay absent, and the week is partial", () => {
    const got = throughputPanelData(SECTIONS.throughput, frame);
    expect(got.summary.p90_hours).toBe(80);
    expect(got.summary.no_start).toBe(1);
    expect(got.summary.cancelled).toBe(2);
    expect("completed" in got.summary).toBe(false);
    expect(got.series[1]).toEqual({ week_start: "2026-09-14", completed: 7201 });
    expect(got.current_week_partial).toBe(true);
    expect(
      throughputPanelData({ series: [], median_hours: null, measured: 0 }, frame)
        .current_week_partial
    ).toBe(false);
  });

  it("load: the buckets pass through, and no people_total is invented", () => {
    const got = loadPanelData(SECTIONS.load, frame);
    expect(got.people[0]).toMatchObject({ due_next_7d: 3, later: 7396 });
    expect(got.people_total).toBeUndefined();
    expect(got.total_tasks).toBe(9401);
  });

  it("capacity: the report's people become the panel's rows", () => {
    const got = capacityPanelData(SECTIONS.capacity, frame);
    expect(got.rows).toHaveLength(2);
    expect(got.rows[0].open_tasks).toBe(7501);
    expect(got.hr_visible).toBe(true);
  });

  it("stuck: the bands pass through, and absent bands stay absent", () => {
    const got = stuckPanelData(SECTIONS.stuck, frame);
    expect(got.stale).toEqual(SECTIONS.stuck.stale);
    expect(got.overdue_total).toBe(9302);
    const old = stuckPanelData(
      { overdue: SECTIONS.stuck.overdue, overdue_total: 9302 },
      frame
    );
    expect("stale" in old).toBe(false);
  });

  it("outlook: the section is the route's body, copied", () => {
    const got = outlookPanelData(OUTLOOK);
    expect(got).toEqual(OUTLOOK);
    expect(got).not.toBe(OUTLOOK);
  });

  it("conflicts: the rows and the counts are the server's", () => {
    const got = conflictsPanelData(SECTIONS.conflicts, frame);
    expect(got.total).toBe(3);
    expect(got.by_kind).toEqual({ blocker_late: 3 });
    expect(got.rows[0].sentence).toContain("7601");
    expect(got.truncated).toBeUndefined();
  });

  it("rebalance: the section is the route's body, copied, lists absent stay absent", () => {
    const got = rebalancePanelData(REBALANCE);
    expect(got).toEqual(REBALANCE);
    expect(got).not.toBe(REBALANCE);
    const hidden = rebalancePanelData(REBALANCE_HIDDEN);
    expect("at_risk" in hidden).toBe(false);
    expect("pickups" in hidden).toBe(false);
  });

  it("hygiene: the section is the body, copied, and nothing is added", () => {
    const got = hygienePanelData(HYGIENE);
    expect(got).toEqual(HYGIENE);
    expect(got).not.toBe(HYGIENE);
    expect(got.by_kind).not.toBe(HYGIENE.by_kind);
    expect(Object.keys(got).sort()).toEqual(
      ["by_kind", "open_total", "rows", "stale_days"]
    );
  });

  it("pulse: the section is the body, copied, and absent HR keys stay absent", () => {
    const got = pulsePanelData(PULSE);
    expect(got).toEqual(PULSE);
    expect(got).not.toBe(PULSE);
    expect(got.rows[2]).not.toBe(PULSE.rows[2]);
    for (const key of ["pill", "status", "has_room", "hours_basis", "waiting"]) {
      expect(key in got.rows[2], key).toBe(false);
    }
  });

  it("the pulse panel renders on its own, as a report mounts it", () => {
    const html = renderToStaticMarkup(
      createElement(PulsePanel, { data: pulsePanelData(PULSE) })
    );
    expect(html).toContain("Team pulse");
  });

  describe("the browser counts nothing", () => {
    // The check of `capacity.test.ts`, applied to this module.
    const ARITHMETIC = /\.reduce\(|Math\.|\s[-*/]\s|\+=|-=|[\w)\]]\s\+\s[\w(]/;

    function code(text: string): string {
      return text.replace(/\/\*[\s\S]*?\*\//g, "").replace(/\/\/[^\n]*/g, "");
    }

    it("holds no arithmetic in the adapters' module", () => {
      const source = readFileSync(
        join(__dirname, "..", "lib", "reportPanels.ts"),
        "utf-8"
      );
      expect(code(source)).not.toMatch(ARITHMETIC);
    });

    it("would catch a sum if one arrived", () => {
      expect("rows.reduce((n, r) => n + r.overdue, 0)").toMatch(ARITHMETIC);
      expect("const left = total - done;").toMatch(ARITHMETIC);
      expect("const all = open + overdue;").toMatch(ARITHMETIC);
      expect("const label = 'Week ' + week;").not.toMatch(ARITHMETIC);
    });
  });
});
