// ── The flow chart and the cumulative flow: types, specs and wording (CRX 5c, task 6113) ──
//
// The routes are `GET /crm/reports/flow` and `/crm/reports/cumulative`
// (`routes/crm/flow.py`). Its module docstring owns the rules of each number.
//
// ⚠️ The screen works out no figure. The one sum is `chartStages`: a chart of
// more than 8 stages joins the smallest into "Other stages". The table beside
// it holds each stage as the route sent it.
//
// Pure, so the rules have tests without a browser.

import type { FunnelPipeline } from "./funnel";

export type FlowNode = { key: string; label: string; records: number };
export type FlowBand = { start: string; end: string; records: number };

export type FlowReport = {
  pipeline: FunnelPipeline;
  feeds: FunnelPipeline | null;
  date_from: string | null;
  date_to: string | null;
  zone: string;
  source_values: string[] | null;
  recorded_only: boolean;
  entered: number;
  estimated: number;
  estimates_left_out: number;
  undated: number;
  sources: FlowNode[];
  lead_outcomes: FlowNode[];
  deal_outcomes: FlowNode[];
  bands: FlowBand[];
};

export type FlowStage = {
  key: string;
  label: string;
  type: string;
  half: "lead" | "deal";
  counts: number[];
  no_date: number;
  left_out: number;
};

export type CumulativeReport = {
  pipeline: FunnelPipeline;
  feeds: FunnelPipeline | null;
  date_from: string | null;
  date_to: string | null;
  zone: string;
  source_values: string[] | null;
  recorded_only: boolean;
  unit: "week" | "month";
  cut: boolean;
  points: { day: string; now: boolean }[];
  stages: FlowStage[];
  estimated: number;
  no_date: number;
  estimates_left_out: number;
};

export type FlowRecord = {
  id: string;
  kind: "lead" | "deal";
  name: string;
  owner_email: string | null;
  stage: string;
  deal_name: string | null;
};

export type FlowRecords = { total: number; page: number; page_size: number; rows: FlowRecord[] };

/** What the member opened: one band, or one cell, with its words. */
export type FlowPick = {
  chart: "flow" | "cumulative";
  ask: Record<string, string>;
  /** "web → Became a deal". */
  label: string;
};

export const samePick = (a: FlowPick | null, b: FlowPick): boolean =>
  a !== null && a.chart === b.chart && JSON.stringify(a.ask) === JSON.stringify(b.ask);

/** 12 px at each width (UX_RUBRIC.md U15): 0.5 of the 24 units of an axis label. */
export const CHART_SCALE = 0.5;

const plural = (n: number, one: string, many: string) => `${n} ${n === 1 ? one : many}`;

// ── The flow ───────────────────────────────────────────────────────────────

/** Each node of the chart, with its column and its place in the palette. */
export function flowNodes(report: FlowReport): (FlowNode & { column: number; slot?: number })[] {
  const columns = [report.sources, report.lead_outcomes, report.deal_outcomes].filter((c) => c.length > 0);
  return columns.flatMap((nodes, column) =>
    nodes.map((n, i) => ({
      ...n,
      column,
      // A source has a colour. "Other", "No source" and each outcome are grey.
      ...(column === 0 && n.key.startsWith("source:") ? { slot: i } : {}),
    })),
  );
}

export function flowSpec(report: FlowReport): Record<string, unknown> {
  const nodes = flowNodes(report);
  const at = new Map(nodes.map((n, i) => [n.key, i]));
  return {
    type: "sankey",
    columns: [
      "Source",
      ...(report.lead_outcomes.length > 0 ? ["Lead outcome"] : []),
      ...(report.deal_outcomes.length > 0 ? ["Deal outcome"] : []),
    ],
    nodes: nodes.map((n) => ({ label: n.label, value: n.records, column: n.column, slot: n.slot })),
    links: report.bands.map((b) => [at.get(b.start), at.get(b.end), b.records]),
  };
}

export type FlowRow = { key: string; from: string; to: string; records: number; pick: FlowPick };

/** The bands in words, in the order of the chart. */
export function flowRows(report: FlowReport): FlowRow[] {
  const label = new Map(flowNodes(report).map((n) => [n.key, n.label]));
  return report.bands.map((b) => {
    const from = label.get(b.start) ?? b.start;
    const to = label.get(b.end) ?? b.end;
    const half = b.end.startsWith("lead:") ? "" : "Deal: ";
    const said = report.lead_outcomes.length > 0 ? `${half}${to}` : to;
    return {
      key: `${b.start} ${b.end}`, from, to: said, records: b.records,
      pick: { chart: "flow", ask: { start: b.start, end: b.end }, label: `${from} → ${said}` },
    };
  });
}

export type FlowTable = {
  /** The head of the first column, and of the other columns. */
  from: string;
  to: string;
  columns: FlowNode[];
  rows: { node: FlowNode; cells: (FlowRow | null)[] }[];
};

/** The numbers of the chart as tables: a row is where a band starts, and a column is where it ends. */
export function flowTables(report: FlowReport): FlowTable[] {
  const bands = new Map(flowRows(report).map((r) => [r.key, r]));
  const table = (from: string, to: string, rows: FlowNode[], columns: FlowNode[]): FlowTable => ({
    from, to, columns,
    rows: rows.map((node) => ({ node, cells: columns.map((c) => bands.get(`${node.key} ${c.key}`) ?? null) })),
  });
  if (report.lead_outcomes.length === 0) return [table("Source", "Deal outcome", report.sources, report.deal_outcomes)];
  const became = report.lead_outcomes.filter((n) => n.key === "lead:deal");
  return [
    table("Source", "Lead outcome", report.sources, report.lead_outcomes),
    ...(became.length > 0 ? [table("Lead outcome", "Deal outcome", became, report.deal_outcomes)] : []),
  ];
}

export function flowLines(report: FlowReport): string[] {
  const out: string[] = [];
  if (report.estimated > 0) {
    out.push(`${plural(report.estimated, "record is an estimate", "records are estimates")}, because no move was recorded.`);
  }
  out.push(...sharedLines(report.estimates_left_out));
  if (report.undated > 0) {
    out.push(`${plural(report.undated, "record has", "records have")} no entry date${report.date_from || report.date_to ? `, so the dates leave ${report.undated === 1 ? "it" : "them"} out` : ""}.`);
  }
  return out;
}

function sharedLines(leftOut: number): string[] {
  return leftOut > 0 ? [`${plural(leftOut, "estimate is", "estimates are")} left out.`] : [];
}

// ── The cumulative flow ────────────────────────────────────────────────────

/** The most bands of the chart: the colours of its palette. */
export const MOST_BANDS = 8;
const REST = "rest";

/** "18 Oct", or "Oct 2026" for a month. A day of the CRM zone, so it reads no clock. */
export function pointLabel(p: { day: string; now: boolean }, unit: "week" | "month"): string {
  if (p.now) return "Now";
  const [y, m, d] = p.day.split("-").map(Number);
  const at = new Date(Date.UTC(y, m - 1, d));
  return at.toLocaleDateString("en-GB", { timeZone: "UTC", ...(unit === "week" ? { day: "numeric", month: "short" } : { month: "short", year: "2-digit" }) });
}

/** "at the end of 18 Oct", for a sentence. */
export function pointWords(p: { day: string; now: boolean }): string {
  if (p.now) return "now";
  const [y, m, d] = p.day.split("-").map(Number);
  return `at the end of ${new Date(Date.UTC(y, m - 1, d)).toLocaleDateString("en-GB", { timeZone: "UTC", day: "numeric", month: "short", year: "numeric" })}`;
}

/** The label of a stage. Two stages with one name in a chain say which half they are in. */
export function stageLabel(stage: FlowStage, stages: readonly FlowStage[]): string {
  const twice = stages.some((s) => s.key !== stage.key && s.label === stage.label);
  return twice ? `${stage.label} (${stage.half}s)` : stage.label;
}

export type ChartStage = { key: string; label: string; counts: number[]; slot: number };

/**
 * The bands of the chart, in the order of the board. A Lost stage is no band: it
 * only grows, and it would cover the queues. More than 8 bands keep the largest
 * of now, and "Other stages" holds the rest.
 */
export function chartStages(report: CumulativeReport): ChartStage[] {
  const drawn = report.stages.filter((s) => s.type !== "lost" && s.counts.some((n) => n > 0));
  const size = (s: FlowStage) => s.counts[s.counts.length - 1] ?? 0;
  const large = drawn.length <= MOST_BANDS ? drawn : [...drawn].sort((a, b) => size(b) - size(a)).slice(0, MOST_BANDS - 1);
  const kept = drawn.filter((s) => large.includes(s));
  const out = kept.map((s) => ({ key: s.key, label: stageLabel(s, report.stages), counts: s.counts }));
  const rest = drawn.filter((s) => !large.includes(s));
  if (rest.length > 0) {
    out.push({ key: REST, label: "Other stages", counts: report.points.map((_p, i) => rest.reduce((n, s) => n + s.counts[i], 0)) });
  }
  return out.map((s, slot) => ({ ...s, slot }));
}

/** The chart, or null with fewer than two points: one point draws no band. */
export function cumulativeSpec(report: CumulativeReport): Record<string, unknown> | null {
  const bands = chartStages(report);
  if (report.points.length < 2 || bands.length === 0) return null;
  // The first stage of the board is on top, so the stack starts at the last one.
  const up = [...bands].reverse();
  return {
    type: "area",
    labels: report.points.map((p) => pointLabel(p, report.unit)),
    slots: up.map((b) => b.slot),
    series: up.map((b) => ({ name: b.label, values: b.counts })),
  };
}

/** The records of one cell. `at` is a point, or null for the records with no date. */
export function cellPick(report: CumulativeReport, stage: FlowStage, at: number | null): FlowPick {
  const point = at === null ? null : report.points[at];
  return {
    chart: "cumulative",
    ask: { stage: stage.key, ...(point ? { on: point.day } : {}) },
    label: `${stageLabel(stage, report.stages)}, ${point ? pointWords(point) : "with no entry date"}`,
  };
}


export function cumulativeLines(report: CumulativeReport): string[] {
  const out: string[] = [];
  const now = report.points[report.points.length - 1]?.now;
  if (report.no_date > 0) {
    out.push(`${plural(report.no_date, "record has", "records have")} no entry date, so no ${report.unit} shows ${report.no_date === 1 ? "it" : "them"}.`);
  }
  if (report.estimated > 0) {
    const one = report.estimated === 1;
    out.push(`${plural(report.estimated, "record is an estimate", "records are estimates")}. The log does not hold each move of ${one ? "it" : "them"}, so the past weeks of ${one ? "it" : "them"} can be wrong.`);
  }
  out.push(...sharedLines(report.estimates_left_out));
  if (now) {
    const parts = [...(report.no_date > 0 ? ["the No date column"] : []), ...(report.estimates_left_out > 0 ? ["the estimates left out"] : [])];
    out.push(parts.length > 0 ? `Add ${parts.join(" and ")} to Now, and you get the board.` : "Now is what the board shows.");
  }
  if (report.cut) out.push(`The chart starts ${report.points.length} months back.`);
  out.push("A Lost stage is in the table, and not in the chart.");
  out.push(`A day is a day in ${report.zone}.`);
  return out;
}

/** The words of an error of either read. */
export function flowError(status: number | undefined, message: string): string {
  if (status === 409) return "This chart needs a Native CRM. A Mirror CRM keeps no history of moves here.";
  if (status === 404) return message && message !== "Not Found" ? message : "This chart is not available. Read the page again.";
  return message || "The chart did not load. Try again.";
}
