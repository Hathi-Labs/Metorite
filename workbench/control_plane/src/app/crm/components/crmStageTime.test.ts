// The time in a stage (CRX 5b, task 6112): the strip, the card and the wiring.
import { readFileSync } from "node:fs";

import { createElement } from "react";
import { renderToStaticMarkup } from "react-dom/server";
import { describe, expect, it, vi } from "vitest";

import * as api from "../lib/api";
import { cellMarks, cellUsual, type JourneyItem } from "../lib/journey";
import {
  medianLabel,
  pastLimit,
  stageLimit,
  stageTimeLine,
  stageTimeOptions,
  stageTimeQuery,
  stageTimeWidths,
  type StageTimeStage,
} from "../lib/stageTime";
import type { DealPipeline } from "../lib/types";
import { JourneyView } from "./JourneyStrip";
import Reports from "./Reports";
import { StageTimeView } from "./StageTime";

const read = (rel: string) => readFileSync(new URL(rel, import.meta.url), "utf-8");
const item = (over: Partial<JourneyItem> = {}): JourneyItem => ({
  kind: "stage", half: "deal", stage: "Meet", gone: false, at: "2026-10-01T06:30:00Z", seconds: 12 * 86_400,
  basis: "recorded", note: null, now: true, outcome: null, lost_reason: null, reopened: false, ...over,
});
const stage = (over: Partial<StageTimeStage> = {}): StageTimeStage => ({
  status_id: "s1", name: "Meet", type: "open", max_dwell_days: null, samples: 12, median_days: 9, ...over,
});
const usual = { median_days: 9, samples: 12 };
const view = (stages: StageTimeStage[]) =>
  renderToStaticMarkup(createElement(StageTimeView, { body: { stages, reason: null } }));

describe("the stage of now on the strip", () => {
  it("says the median with the stays that it is over", () => {
    expect(cellUsual(item({ usual }))).toEqual({ median: "Median 9 days", visits: "12 visits" });
    expect(cellUsual(item({ usual, now: false }))).toBeNull();
    expect(cellUsual(item())).toBeNull();
  });
  it("marks a deal past its limit, and draws both", () => {
    expect(cellMarks(item({ past_limit_days: 10 }))).toEqual([{ text: "Longer than the 10-day limit", tone: "warning" }]);
    const draw = (i: JourneyItem) =>
      renderToStaticMarkup(createElement(JourneyView, { journey: { lead: null, deal: null, items: [i] }, entity: "deals" }));
    const html = draw(item({ usual, past_limit_days: 10 }));
    expect(html).toMatch(/title="From 12 visits that ended">Median 9 days<span class="sr-only @lg:not-sr-only"> · (<!-- -->)?12 visits/);
    expect(html).toContain("Longer than the 10-day limit");
    expect(draw(item())).not.toMatch(/Median|limit/);
  });
});

describe("the words of the card", () => {
  it("shows no number with too few stays", () => {
    expect(stageTimeLine(stage())).toBe("9 days · 12 visits");
    expect(stageTimeLine(stage({ median_days: null, samples: 4 }))).toBe("Not enough recorded visits yet");
    const html = view([stage({ median_days: null, samples: 4 })]);
    expect(html).toContain("No stage has 5 recorded visits yet");
    expect(html).not.toContain("<li");
  });
  it("hides a closing stage with no median", () => {
    const html = view([stage(), stage({ status_id: "w", name: "Closed Won", type: "won", median_days: null })]);
    expect(html).toContain("Meet");
    expect(html).not.toContain("Closed Won");
  });
  it("says the limit, and a median past it", () => {
    expect(stageLimit(stage())).toBe("");
    expect(pastLimit(stage())).toBe(false);
    expect(pastLimit(stage({ max_dwell_days: 8 }))).toBe(true);
    expect(view([stage({ max_dwell_days: 8 })])).toContain("Longer than the 8-day limit");
    expect(view([stage({ max_dwell_days: 10 })])).toContain("Limit 10 days");
  });
  it("says hours and one day", () => {
    expect(medianLabel(0.1)).toBe("2 hr");
    expect(medianLabel(1)).toBe("1 day");
  });
  it("draws the bars from the longest stage", () => {
    expect(stageTimeWidths([stage(), stage({ median_days: 18 }), stage({ median_days: null })])).toEqual([50, 100, 0]);
    expect(stageTimeWidths([stage({ median_days: null })])).toEqual([0]);
  });
  it("says a reason, a failure and a wait", () => {
    const body = { stages: [], reason: "This CRM mirrors Zoho." };
    expect(renderToStaticMarkup(createElement(StageTimeView, { body }))).toContain("mirrors Zoho");
    expect(renderToStaticMarkup(createElement(StageTimeView, { body: null, failed: true }))).toContain("Try again");
    expect(renderToStaticMarkup(createElement(StageTimeView, { body: null }))).toContain("Reading the time in stage");
  });
});

describe("the choices", () => {
  const leads = [{ id: "l1", name: "Website" }] as DealPipeline[];
  it("gives deals, all leads and each lead pipeline", () => {
    expect(stageTimeOptions(null).map((o) => o.label)).toEqual(["Deals", "Leads"]);
    expect(stageTimeOptions(leads).map((o) => o.label)).toEqual([
      "Deals", "All leads", "Leads: Website", "Leads: no pipeline",
    ]);
  });
  it("reads the deal pipeline of the tab, and the lead pipeline of the card", () => {
    expect(stageTimeQuery("deals", "d1")).toEqual({ entity: "deals", pipeline: "d1" });
    expect(stageTimeQuery("leads", "d1")).toEqual({ entity: "leads", pipeline: null });
    expect(stageTimeQuery("lead:l1", "d1")).toEqual({ entity: "leads", pipeline: "l1" });
    expect(stageTimeQuery("lead:none", null)).toEqual({ entity: "leads", pipeline: "none" });
  });
});

describe("the wiring", () => {
  it("calls the one route", async () => {
    const fetch = vi.fn(async () => new Response(JSON.stringify({ stages: [], reason: null })));
    vi.stubGlobal("fetch", fetch);
    await api.getStageTime({ entity: "leads", pipeline: "l1" });
    vi.unstubAllGlobals();
    expect(fetch.mock.calls[0]?.[0 as never]).toBe("/api/crm/aggregate/stage-dwell?entity=leads&pipeline_id=l1");
  });
  it("says in the wide row how many cells are out of view", () => {
    const strip = read("./JourneyStrip.tsx");
    expect(strip).toContain("`${out.before} earlier` : `${out.after} later`");
    expect(strip).toMatch(/<span className="hidden @lg:inline-flex">\s*<Button/);
  });
  it("shows only with the flag of the server", () => {
    expect(read("../page.tsx")).toContain("stageTime={stageTimeFlag ?");
    expect(read("../lib/useCrmMode.ts")).toMatch(/useStageTimeFlag[\s\S]{0,90}stage_time === true/);
    expect(read("./Reports.tsx").match(/\{stageTime\}/g)).toHaveLength(2);
    const plain = { reports: null, loading: false, funnelScreen: createElement("i") };
    expect(renderToStaticMarkup(createElement(Reports, { ...plain, stageTime: null }))).toBe(
      renderToStaticMarkup(createElement(Reports, plain)),
    );
    expect(renderToStaticMarkup(createElement(Reports, { ...plain, stageTime: createElement("b", { id: "st" }) }))).toContain('id="st"');
  });
});
