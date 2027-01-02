/**
 * WS-27bn R2b — a report section, as the Analytics panel that draws it.
 *
 * Spec: `project-docs/specs/projects_reports.md` §8 R2b.
 *
 * ⚠️ **One chart seam.** A report section and an Analytics panel draw the
 * same data with the SAME component. These adapters map a section of
 * `GET /projects/reports/{id}/render` to the panel's prop type, and nothing
 * else. A second chart component for the same data is a defect
 * (CLAUDE.md §4).
 *
 * ⚠️ **They copy, and compute nothing.** Every figure is the server's. A
 * field the report does not send stays ABSENT, and the panel draws nothing
 * for it. An adapter that filled a gap with a zero would print a figure the
 * server never said. `reportVisuals.test.ts` scans this file for the
 * arithmetic of `capacity.test.ts`.
 *
 * ⚠️ **Each adapter takes its section as an argument.** `RenderedBody` keeps
 * the literal `sections.<name>` access, which the lockstep test reads.
 */
import type {
  AgentRunsReport,
  AllProjectsReport,
  DateMovesReport,
  CapacityReport,
  ClientUpdateReport,
  ConflictsReport,
  FinishedReport,
  HygieneReport,
  LoadReport,
  MilestoneReport,
  OutlookReport,
  PreviewReportBody,
  PulseReport,
  QualityReport,
  RebalanceReport,
  RenderedReportBody,
  StuckReport,
  ThroughputReport,
  WaitingReport,
  WhoDidTheWorkReport,
} from "./api";
import { asList } from "./analyticsRead";

type Sections = RenderedReportBody["sections"];

/** What every adapter reads beside its section: the scope and the period. */
export type ReportFrame = Pick<
  RenderedReportBody | PreviewReportBody,
  "report" | "period_start" | "period_end"
>;

function scopeOf(frame: ReportFrame): {
  project_id: string | null;
  scope: "portfolio" | "node";
} {
  return { project_id: frame.report.project_id, scope: frame.report.scope };
}

/** `finished` as `FinishedPanel` takes it. The window is the server's. */
export function finishedPanelData(
  section: NonNullable<Sections["finished"]>,
  frame: ReportFrame
): FinishedReport {
  return {
    ...scopeOf(frame),
    weeks: frame.report.config.weeks,
    skip_current_week: frame.report.config.skip_current_week,
    period_start: frame.period_start,
    period_end: frame.period_end,
    projects: asList<NonNullable<Sections["finished"]>["projects"][number]>(
      section.projects
    ).map((p) => ({ ...p })),
    total_completed: section.total_completed,
    total_cancelled: section.total_cancelled,
  };
}

/**
 * `throughput` as `ThroughputPanel` takes it.
 *
 * Since WS-27bn R5f each week carries the route's figures, and the summary
 * carries `completed`. A body from a server before R5f lacks them, so they
 * stay absent, and the panel hides their cells.
 *
 * `current_week_partial` is the route's own rule (`analytics.py`,
 * `bool(series)`): `weekly_sql` always ends on the running week.
 */
export function throughputPanelData(
  section: NonNullable<Sections["throughput"]>,
  frame: ReportFrame
): ThroughputReport {
  const series = asList<ThroughputReport["series"][number]>(section.series).map((w) => ({
    ...w,
  }));
  return {
    ...scopeOf(frame),
    weeks: frame.report.config.weeks,
    series,
    current_week_partial: series.length > 0,
    // WS-27bn RA-2. The split of people and agents, copied. Absent before RA-2.
    ...(section.actor_cycle ? { actor_cycle: section.actor_cycle } : {}),
    ...(typeof section.actor_summary === "string" ? { actor_summary: section.actor_summary } : {}),
    summary: {
      ...(typeof section.completed === "number" ? { completed: section.completed } : {}),
      median_hours: section.median_hours,
      measured: section.measured,
      p90_hours: section.p90_hours,
      no_start: section.no_start,
      cancelled: section.cancelled,
    },
  };
}

/**
 * `load` as `LoadPanel` takes it. Since WS-27bn R5f the section carries
 * `people_total` and `effort`, so the panel draws the effort line. An absent
 * key stays absent.
 */
export function loadPanelData(
  section: NonNullable<Sections["load"]>,
  frame: ReportFrame
): LoadReport {
  return {
    ...scopeOf(frame),
    total_tasks: section.total_tasks,
    people: asList<NonNullable<Sections["load"]>["people"][number]>(
      section.people
    ).map((p) => ({ ...p })),
    ...(typeof section.people_total === "number" ? { people_total: section.people_total } : {}),
    ...(section.effort ? { effort: { ...section.effort } } : {}),
    // WS-27bn R5a. Copied, never counted. Absent for an admin.
    ...(typeof section.hidden_people === "number"
      ? { hidden_people: section.hidden_people }
      : {}),
    // WS-27bn RA-6. Copied. Absent from an older server.
    ...(section.needs_owner ? { needs_owner: { ...section.needs_owner } } : {}),
  };
}

/** EM-13b. `all_projects` as `AllProjectsPanel` takes it, with each list there. */
export function allProjectsPanelData(
  section: NonNullable<Sections["all_projects"]>
): AllProjectsReport {
  return {
    ...section,
    lines: asList<string>(section.lines),
    projects: asList<AllProjectsReport["projects"][number]>(section.projects).map((p) => ({
      ...p,
      milestones: asList<AllProjectsReport["projects"][number]["milestones"][number]>(p.milestones),
    })),
  };
}

/** EM-13d. `date_moves` as `DateMovesPanel` takes it, with each list there. */
export function dateMovesPanelData(
  section: NonNullable<Sections["date_moves"]>
): DateMovesReport {
  return {
    ...section,
    lines: asList<string>(section.lines),
    milestones: asList<DateMovesReport["milestones"][number]>(section.milestones).map((m) => ({
      ...m,
      points: asList<DateMovesReport["milestones"][number]["points"][number]>(m.points),
    })),
    moves: {
      ...section.moves,
      rows: asList<DateMovesReport["moves"]["rows"][number]>(section.moves?.rows),
      lines: asList<string>(section.moves?.lines),
    },
  };
}

/** EM-13e. `client_update` as `ClientUpdatePanel` takes it, with each list there. */
export function clientUpdatePanelData(
  section: NonNullable<Sections["client_update"]>
): ClientUpdateReport {
  const list = (part: ClientUpdateReport["done"] | undefined): ClientUpdateReport["done"] => ({
    rows: asList<ClientUpdateReport["done"]["rows"][number]>(part?.rows),
    lines: asList<string>(part?.lines),
  });
  return {
    ...section,
    done: list(section.done),
    next: list(section.next),
    for_you: asList<string>(section.for_you),
  };
}

/** EM-13a. `milestones` as `MilestoneReportPanel` takes it, with each list there. */
export function milestonePanelData(
  section: NonNullable<Sections["milestones"]>
): MilestoneReport {
  return {
    ...section,
    lines: asList<string>(section.lines),
    milestones: asList<MilestoneReport["milestones"][number]>(section.milestones),
    holds_up: {
      ...section.holds_up,
      rows: asList<MilestoneReport["holds_up"]["rows"][number]>(section.holds_up?.rows),
      lines: asList<string>(section.holds_up?.lines),
    },
    changed: {
      ...section.changed,
      rows: asList<MilestoneReport["changed"]["rows"][number]>(section.changed?.rows),
      lines: asList<string>(section.changed?.lines),
    },
    effort: {
      ...section.effort,
      rows: asList<MilestoneReport["effort"]["rows"][number]>(section.effort?.rows),
      lines: asList<string>(section.effort?.lines),
    },
  };
}

/** `capacity` as `CapacityPanel` takes it: the report's `people` are `rows`. */
export function capacityPanelData(
  section: NonNullable<Sections["capacity"]>,
  frame: ReportFrame
): CapacityReport {
  return {
    ...scopeOf(frame),
    horizon_days: section.horizon_days,
    hr_visible: section.hr_visible,
    windows: section.windows,
    total_tasks: section.total_tasks,
    people_total: section.people_total,
    rows: asList<CapacityReport["rows"][number]>(section.people),
    // WS-27bn R5a. Copied, never counted. Absent for an admin.
    ...(typeof section.hidden_people === "number"
      ? { hidden_people: section.hidden_people }
      : {}),
  };
}

/**
 * `stuck` as `StuckPanel` takes it: the overdue half, and the ageing bands.
 *
 * WS-27bn R3a. The report carries the route's `stale` bands, so the panel
 * draws its band chart. A body from a server before R3a has no `stale`, and
 * the key stays ABSENT, so the panel draws no band chart and never says
 * "No open work in this scope" about work it was not sent.
 */
export function stuckPanelData(
  section: NonNullable<Sections["stuck"]>,
  frame: ReportFrame
): StuckReport {
  return {
    ...scopeOf(frame),
    overdue: asList<StuckReport["overdue"][number]>(section.overdue),
    overdue_total: section.overdue_total,
    ...(section.stale === undefined || section.stale === null
      ? {}
      : { stale: asList<{ band: string; n: number }>(section.stale) }),
    // WS-27bn R5f. The route's blocked list, copied. Absent before R5f.
    ...(section.blocked === undefined || section.blocked === null
      ? {}
      : { blocked: asList<NonNullable<StuckReport["blocked"]>[number]>(section.blocked) }),
    ...(typeof section.blocked_total === "number"
      ? { blocked_total: section.blocked_total }
      : {}),
  };
}

/**
 * `outlook` as `OutlookPanel` takes it (WS-27bn R3a).
 *
 * The section IS the outlook route's body, so this copies it. It takes no
 * frame: the scope is the section's own, because the server resolved it.
 */
export function outlookPanelData(
  section: NonNullable<Sections["outlook"]>
): OutlookReport {
  return { ...section };
}

/** `conflicts` as `ConflictsPanel` takes it. The rows are the server's. */
export function conflictsPanelData(
  section: NonNullable<Sections["conflicts"]>,
  frame: ReportFrame
): ConflictsReport {
  return {
    ...scopeOf(frame),
    include_subtree: frame.report.config.include_subtree,
    horizon_days: section.horizon_days,
    hr_visible: section.hr_visible,
    window: section.window,
    total: section.total,
    by_kind: section.by_kind ?? {},
    rows: asList<ConflictsReport["rows"][number]>(section.rows),
    // WS-27bn R5a. Copied, never counted. Absent for an admin.
    ...(typeof section.hidden_people === "number"
      ? { hidden_people: section.hidden_people }
      : {}),
  };
}

/**
 * `rebalance` as `RebalancePanel` takes it (WS-27bn R3b).
 *
 * The section IS the rebalance route's body, with `pickups` capped, so this
 * copies it. It takes no frame: the scope is the section's own. Without the
 * HR grant the two lists are absent, and they stay absent here.
 */
export function rebalancePanelData(
  section: NonNullable<Sections["rebalance"]>
): RebalanceReport {
  return { ...section };
}

/**
 * `hygiene` as `HygienePanel` takes it (WS-27bn R3c).
 *
 * The section IS `hygiene_body`, so this copies it. It takes no frame: the
 * section reads the state now, and no report period reaches it.
 */
export function hygienePanelData(
  section: NonNullable<Sections["hygiene"]>
): HygieneReport {
  return {
    ...section,
    by_kind: { ...(section.by_kind ?? {}) },
    rows: asList<HygieneReport["rows"][number]>(section.rows),
  };
}

/**
 * `waiting` as `WaitingPanel` takes it (WS-27bn RA-3).
 *
 * The section IS `waiting_body`, so this copies it. A list the body lacks
 * reads as no rows, never as a figure. The period line is the frame's, for
 * the answer time, which reads the report period.
 */
export function waitingPanelData(
  section: NonNullable<Sections["waiting"]>,
  frame: ReportFrame
): WaitingReport & { period_start: string; period_end: string } {
  return {
    ...section,
    questions: asList<WaitingReport["questions"][number]>(section.questions),
    reviews: asList<WaitingReport["reviews"][number]>(section.reviews),
    handoffs: asList<WaitingReport["handoffs"][number]>(section.handoffs),
    period_start: frame.period_start,
    period_end: frame.period_end,
  };
}

/**
 * `finished` as `WhoDidTheWorkPanel` takes it (WS-27bn RA-2).
 *
 * The weeks, the split, the sentence and the member rows are the server's.
 * The last week runs on only when the period keeps the running week, as
 * `weekly_sql` and `actor_weekly_sql` end their spines. A key the section
 * lacks stays absent, and the split falls back to the labels with no row.
 */
export function whoDidTheWorkPanelData(
  section: NonNullable<Sections["finished"]>,
  frame: ReportFrame
): WhoDidTheWorkReport {
  const series = asList<WhoDidTheWorkReport["actor_series"][number]>(section.actor_series).map(
    (w) => ({ ...w })
  );
  return {
    period_start: frame.period_start,
    period_end: frame.period_end,
    actor_summary: section.actor_summary ?? "",
    actor_series: series,
    actor_split: { agent_finished: 0, agent_assisted: 0, person: 0, ...(section.actor_split ?? {}) },
    agent_members: asList<WhoDidTheWorkReport["agent_members"][number]>(section.agent_members),
    ...(typeof section.agent_members_total === "number"
      ? { agent_members_total: section.agent_members_total }
      : {}),
    ...(typeof section.hidden_people === "number" ? { hidden_people: section.hidden_people } : {}),
    current_week_partial: series.length > 0 && !frame.report.config.skip_current_week,
  };
}

/**
 * `agent_runs` as `AgentRunsPanel` takes it (WS-27bn RA-4).
 *
 * The section IS `agent_runs_body`, so this copies it. A list the body lacks
 * reads as no rows, never as a figure. It takes no period: the section
 * reads its own 14 days, and the panel names them.
 */
export function agentRunsPanelData(section: NonNullable<Sections["agent_runs"]>): AgentRunsReport {
  return {
    ...section,
    series: asList<AgentRunsReport["series"][number]>(section.series),
    silent: asList<AgentRunsReport["silent"][number]>(section.silent),
    long_runs: asList<AgentRunsReport["long_runs"][number]>(section.long_runs),
  };
}

/**
 * `quality` as `QualityPanel` takes it (WS-27bn RA-5).
 *
 * The section IS `quality_body`, so this copies it. A list the body lacks
 * reads as no rows, never as a figure. It takes no period: the section
 * reads its own 14 days, and the panel names them.
 */
export function qualityPanelData(section: NonNullable<Sections["quality"]>): QualityReport {
  return {
    ...section,
    checks: {
      ...section.checks,
      failing: asList<QualityReport["checks"]["failing"][number]>(section.checks?.failing),
    },
  };
}

/**
 * `pulse` as `PulsePanel` takes it (WS-27bn R3d).
 *
 * The section IS `pulse_body`, so this copies it. It takes no frame: the
 * section reads one UTC day, today, and no report period reaches it.
 *
 * ⚠️ **Each row is copied as the server sent it.** An HR key that a row
 * lacks stays absent, because the panel decides the HR half per row by
 * key presence. A filled-in key would draw hours the server withheld.
 */
export function pulsePanelData(
  section: NonNullable<Sections["pulse"]>
): PulseReport {
  return {
    ...section,
    rows: asList<PulseReport["rows"][number]>(section.rows).map((r) => ({ ...r })),
  };
}

/** One summary tile: one figure from one section. */
export interface ReportTile {
  key: "finished" | "open" | "overdue" | "median";
  label: string;
  /** A count. Absent on the median tile. */
  value?: number;
  /** The median tile only: hours, or `null` for "not measured". */
  hours?: number | null;
  /** The state the figure means, for `statusAccent`. */
  tone?: "done" | "late";
  title: string;
}

/**
 * The four tiles above the sections, in order. A tile whose section is not
 * in the report is left out, so a tile never shows a figure nobody asked for.
 *
 * ⚠️ **Overdue is `stuck.overdue_total`, never a sum of the rows per
 * person.** A task with two assignees sits in two rows, so a sum counts it
 * twice.
 */
export function reportTiles(sections: Sections): ReportTile[] {
  const tiles: ReportTile[] = [];
  if (sections.finished) {
    tiles.push({
      key: "finished",
      label: "Finished",
      value: sections.finished.total_completed,
      tone: "done",
      title: "Tasks that reached a done status in this period.",
    });
  }
  const open = sections.load ?? sections.capacity;
  if (open) {
    tiles.push({
      key: "open",
      label: "Open",
      value: open.total_tasks,
      title:
        "Open tasks in this scope, counted over tasks. A task with two assignees counts once.",
    });
  }
  if (sections.stuck) {
    tiles.push({
      key: "overdue",
      label: "Overdue",
      value: sections.stuck.overdue_total,
      tone: "late",
      title: "Open tasks past their due date, counted over tasks.",
    });
  }
  if (sections.throughput) {
    tiles.push({
      key: "median",
      label: "Median cycle time",
      hours: sections.throughput.median_hours,
      title:
        sections.throughput.median_hours === null
          ? "No task in this period recorded both a start and a finish."
          : `Half of the ${sections.throughput.measured} measured tasks took less than this, from first In progress until done.`,
    });
  }
  return tiles;
}
