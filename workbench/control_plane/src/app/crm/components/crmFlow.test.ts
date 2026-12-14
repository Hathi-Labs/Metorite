// The flow chart and the cumulative flow (CRX 5c, task 6113): the specs, the wording and the wiring.
import { readFileSync } from "node:fs";

import { createElement } from "react";
import { renderToStaticMarkup } from "react-dom/server";
import { describe, expect, it } from "vitest";

import { chartOption } from "@/lib/charts/kinds.mjs";
import {
  cellPick,
  chartStages,
  cumulativeLines,
  cumulativeSpec,
  flowError,
  flowLines,
  flowRows,
  flowSpec,
  flowTables,
  pointLabel,
  stageLabel,
  type CumulativeReport,
  type FlowReport,
  type FlowStage,
} from "../lib/flow";
import { CumulativeBody, FlowBody } from "./FlowScreen";

const read = (rel: string) => readFileSync(new URL(rel, import.meta.url), "utf-8");

const PIPE = { id: "p", name: "Website", kind: "lead" as const };
const BASE = {
  pipeline: PIPE, feeds: { id: "q", name: "Machines", kind: "deal" as const }, date_from: null, date_to: null,
  zone: "Asia/Kolkata", source_values: null, recorded_only: false, estimated: 0, estimates_left_out: 0,
} as const;

const FLOW = {
  ...BASE, entered: 6, undated: 0,
  sources: [
    { key: "source:web", label: "web", records: 3 },
    { key: "source:Expo", label: "Expo", records: 2 },
    { key: "none", label: "No source", records: 1 },
  ],
  lead_outcomes: [
    { key: "lead:deal", label: "Became a deal", records: 4 },
    { key: "lead:lost", label: "Lost", records: 2 },
  ],
  deal_outcomes: [
    { key: "deal:won", label: "Won", records: 3 },
    { key: "deal:lost", label: "Lost", records: 1 },
  ],
  bands: [
    { start: "source:web", end: "lead:deal", records: 1 },
    { start: "source:web", end: "lead:lost", records: 2 },
    { start: "source:Expo", end: "lead:deal", records: 2 },
    { start: "none", end: "lead:deal", records: 1 },
    { start: "lead:deal", end: "deal:won", records: 3 },
    { start: "lead:deal", end: "deal:lost", records: 1 },
  ],
} as unknown as FlowReport;

const stage = (label: string, counts: number[], more: Partial<FlowStage> = {}): FlowStage => ({
  key: `deal:${label}`, label, type: "ongoing", half: "deal", counts, no_date: 0, left_out: 0, ...more,
});

const WEEKS = {
  ...BASE, unit: "week", cut: false, no_date: 1,
  points: [{ day: "2026-10-18", now: false }, { day: "2026-10-25", now: false }, { day: "2026-10-30", now: true }],
  stages: [
    stage("Meet", [4, 3, 1]), stage("Quote", [1, 2, 3], { no_date: 1 }),
    stage("Closed Won", [0, 0, 1], { type: "won" }), stage("Closed Lost", [0, 1, 2], { type: "lost" }),
  ],
} as unknown as CumulativeReport;

describe("the flow chart", () => {
  it("draws each band of the route, and a source has a colour", () => {
    const spec = flowSpec(FLOW);
    expect(spec.columns).toEqual(["Source", "Lead outcome", "Deal outcome"]);
    expect(spec.links).toEqual([[0, 3, 1], [0, 4, 2], [1, 3, 2], [2, 3, 1], [3, 5, 3], [3, 6, 1]]);
    expect((spec.nodes as { slot?: number }[]).map((n) => n.slot)).toEqual([0, 1, undefined, undefined, undefined, undefined, undefined]);
    expect(() => chartOption(spec)).not.toThrow();
  });
  it("the chart of deals has two columns", () => {
    const deals = { ...FLOW, feeds: null, lead_outcomes: [], bands: [{ start: "source:web", end: "deal:won", records: 3 }], sources: [FLOW.sources[0]], deal_outcomes: [FLOW.deal_outcomes[0]] };
    expect(flowSpec(deals)).toMatchObject({ columns: ["Source", "Deal outcome"], links: [[0, 1, 3]] });
    expect(flowRows(deals)[0].to).toBe("Won");
  });
  it("the table has the bands of the chart, in its order, so a press of either opens the same", () => {
    const rows = flowRows(FLOW);
    expect(rows.map((r) => r.records)).toEqual((flowSpec(FLOW).links as number[][]).map((l) => l[2]));
    expect(rows[5]).toMatchObject({ from: "Became a deal", to: "Deal: Lost", pick: { ask: { start: "lead:deal", end: "deal:lost" } } });
    const html = renderToStaticMarkup(createElement(FlowBody, { report: FLOW, query: { pipeline: "p" } as never }));
    expect(html.match(/Open the records/g)).toHaveLength(6);
    expect(html.match(/<table/g)).toHaveLength(2);
    expect(html).toContain('aria-label="2. Open the records: web → Lost"');
    expect(html).toMatch(/aria-hidden="true" data-flow-chart/);
  });
  it("the tables hold each band once, and the totals of the route", () => {
    const [sources, deals] = flowTables(FLOW);
    expect(sources.rows.map((r) => [r.node.label, ...r.cells.map((c) => c?.records ?? 0)])).toEqual([["web", 1, 2], ["Expo", 2, 0], ["No source", 1, 0]]);
    expect(deals.rows.map((r) => r.cells.map((c) => c?.records))).toEqual([[3, 1]]);
    const none = { ...FLOW, lead_outcomes: [FLOW.lead_outcomes[1]], deal_outcomes: [], bands: [FLOW.bands[1]] };
    expect(flowTables(none)).toHaveLength(1);
    expect(flowTables({ ...FLOW, lead_outcomes: [] })[0].to).toBe("Deal outcome");
  });
  it("says each estimate", () => {
    expect(flowLines({ ...FLOW, estimated: 1, estimates_left_out: 2, undated: 3, date_from: "2026-10-01" })).toEqual([
      "1 record is an estimate, because no move was recorded.", "2 estimates are left out.",
      "3 records have no entry date, so the dates leave them out.",
    ]);
    expect(flowLines(FLOW)).toEqual([]);
  });
  it("an empty window says so, and draws no chart", () => {
    const html = renderToStaticMarkup(createElement(FlowBody, { report: { ...FLOW, entered: 0, sources: [], bands: [] }, query: {} as never }));
    expect(html).toContain("No record entered");
    expect(html).not.toContain("data-flow-chart");
  });
});

describe("the cumulative flow", () => {
  it("stacks the board with its first stage on top, and leaves Lost to the table", () => {
    const spec = cumulativeSpec(WEEKS)!;
    expect(spec.labels).toEqual(["18 Oct", "25 Oct", "Now"]);
    expect((spec.series as { name: string }[]).map((s) => s.name)).toEqual(["Closed Won", "Quote", "Meet"]);
    expect(spec.slots).toEqual([2, 1, 0]);
    expect(() => chartOption(spec)).not.toThrow();
    const html = renderToStaticMarkup(createElement(CumulativeBody, { report: WEEKS, query: {} as never }));
    expect(html).toContain("Closed Lost");
    expect(html).toContain("No date");
    expect(html).toContain('tabindex="0" role="region"');
  });
  it("joins the smallest stages past 8", () => {
    const many = { ...WEEKS, stages: Array.from({ length: 10 }, (_x, i) => stage(`S${i}`, [1, 1, i + 1])) };
    const bands = chartStages(many);
    expect(bands.map((b) => b.label)).toEqual(["S3", "S4", "S5", "S6", "S7", "S8", "S9", "Other stages"]);
    expect(bands[7].counts).toEqual([3, 3, 6]);
    expect(chartStages({ ...many, stages: many.stages.slice(0, 8) })).toHaveLength(8);
  });
  it("one point draws no chart", () => {
    expect(cumulativeSpec({ ...WEEKS, points: [WEEKS.points[2]], stages: [stage("Meet", [1])] })).toBeNull();
  });
  it("a cell asks for its stage and its day, and the no-date column for no day", () => {
    expect(cellPick(WEEKS, WEEKS.stages[0], 0)).toEqual({ chart: "cumulative", ask: { stage: "deal:Meet", on: "2026-10-18" }, label: "Meet, at the end of 18 Oct 2026" });
    expect(cellPick(WEEKS, WEEKS.stages[1], null)).toEqual({ chart: "cumulative", ask: { stage: "deal:Quote" }, label: "Quote, with no entry date" });
  });
  it("says what the board shows, each estimate, and what is cut", () => {
    expect(cumulativeLines({ ...WEEKS, estimated: 2, cut: true })).toEqual([
      "1 record has no entry date, so no week shows it.",
      "2 records are estimates. The log does not hold each move of them, so the past weeks of them can be wrong.",
      "Add the No date column to Now, and you get the board.",
      "The chart starts 3 months back.",
      "A Lost stage is in the table, and not in the chart.",
      "A day is a day in Asia/Kolkata.",
    ]);
    expect(cumulativeLines({ ...WEEKS, no_date: 0, points: WEEKS.points.slice(0, 2) }).join()).not.toContain("board");
  });
  it("a point is a day of the CRM, and two stages with one name say their half", () => {
    expect(pointLabel({ day: "2026-10-31", now: false }, "month")).toBe("Oct 26");
    const won = [stage("Won", [1]), stage("Won", [2], { key: "lead:w", half: "lead" })];
    expect(won.map((s) => stageLabel(s, won))).toEqual(["Won (deals)", "Won (leads)"]);
  });
});

describe("the wiring", () => {
  it("is under the funnel, with its question, behind its own flag", () => {
    // CRX 7b: the server decides the mode, so a Mirror CRM that may read its moves gets it too.
    expect(read("../page.tsx")).toContain("const flowFlag = useFlowFlag(true);");
    expect(read("./FunnelScreen.tsx")).toMatch(/flow && choice && query && !leadsLoading[^]*<FlowScreen query=\{query\} queryKey=\{queryKey\}/);
  });
  it("computes nothing and draws no small text", () => {
    const source = read("./FlowScreen.tsx");
    expect(source).not.toMatch(/\.reduce\(|text-\[1[01]px\]/);
    expect(source).not.toContain("<button");
  });
  // Review of PR 4434, P1: a filter change opened the list again, and it took the focus from the member who typed.
  it("only a press moves the focus, and a new question closes the list", () => {
    const source = read("./FlowScreen.tsx");
    expect(source).toContain("<Fragment key={JSON.stringify(read.query)}>{children(read.report, read.query, read.key)}</Fragment>");
    expect(source).toMatch(/if \(!takePress\(\)\) return;\s+head\.current\?\.focus/);
    expect(source.match(/pressed\.current = true/g)).toHaveLength(1);
    // The same band again mounts no list: a press that nothing took would pull the focus at the next Refresh.
    expect(source).toContain("if (!samePick(picked, next)) pressed.current = true;");
    expect(source.match(/\.current\?\.focus\(/g)).toHaveLength(2);
    // The list reads again with its chart, so a Refresh never leaves it old.
    expect(source).toContain("key={`${JSON.stringify(picked)} ${readKey}`}");
  });
  it("a card reads only when it is on screen", () => {
    const source = read("./FlowScreen.tsx");
    expect(source).toContain("if (inView && wanted !== queryKey) setWanted(queryKey);");
    expect(source).toContain("if (wanted !== queryKey) return;");
    expect(source).toContain("}, [queryKey, wanted, attempt, load]);");
  });
  it("an error has words", () => {
    expect(flowError(409, "x")).toContain("Native CRM");
    expect(flowError(404, "Not Found")).toContain("not available");
    expect(flowError(404, "This band is gone")).toBe("This band is gone");
    expect(flowError(undefined, "")).toContain("did not load");
  });
});
