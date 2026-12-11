import { afterEach, describe, expect, it, vi } from "vitest";

import {
  ALL_PIPELINES,
  ALL_PIPELINES_LABEL,
  OWNERS_NOTE,
  WEIGHTED_NOTE,
  leadPipelineLine,
  leadPipelineRows,
  reportPipelineId,
  reportPipelineOptions,
} from "./reportPipeline";
import type { DealPipeline } from "./types";
import { DEFAULT_VIEW, parseView, selectPipeline, selectTab, viewHref } from "./urlState";

// ── One pipeline on the Reports tab (CRM-M3f, task 2046) ────────────────────

const pipeline = (id: string, name: string, position: number): DealPipeline => ({
  id,
  name,
  is_default: position === 0,
  position,
  stages: [],
});

const TWO = [pipeline("p-web", "Website enquiries", 1), pipeline("p-sales", "Sales", 0)];

describe("the pipeline choice of the Reports tab", () => {
  it("is null with one pipeline, with none, and with an unknown id", () => {
    expect(reportPipelineId([TWO[0]], "p-web")).toBeNull();
    expect(reportPipelineId(null, "p-web")).toBeNull();
    expect(reportPipelineId(TWO, "gone")).toBeNull();
    expect(reportPipelineId(TWO, null)).toBeNull();
  });

  it("is the id of a known pipeline when the org has two or more", () => {
    expect(reportPipelineId(TWO, "p-web")).toBe("p-web");
  });

  it("lists All pipelines first, then each pipeline in order", () => {
    const options = reportPipelineOptions(TWO);
    expect(options[0]).toEqual({ value: ALL_PIPELINES, label: ALL_PIPELINES_LABEL });
    expect(ALL_PIPELINES_LABEL).toBe("All pipelines");
    expect(options.slice(1).map((o) => o.label)).toEqual(["Sales", "Website enquiries"]);
  });

  it("says in plain words what a chosen pipeline does not narrow and why weighted differs", () => {
    expect(OWNERS_NOTE).toBe("Every pipeline.");
    expect(WEIGHTED_NOTE).toMatch(/win chance/);
  });
});

describe("the lead pipeline list", () => {
  const web = { id: "l1", name: "Web", leads: 3, converted: 1, percent: 33.3 };
  const base = { id: null, name: "Default list", leads: 2, converted: 0, percent: 0 };

  it("shows only when the org has a real lead pipeline", () => {
    expect(leadPipelineRows(null)).toEqual([]);
    expect(leadPipelineRows({ pipelines: [base] })).toEqual([]);
    expect(leadPipelineRows({ pipelines: [web, base] })).toHaveLength(2);
  });

  it("writes each row in plain words", () => {
    expect(leadPipelineLine(web)).toBe("3 leads · 1 converted (33.3%)");
    expect(leadPipelineLine({ ...web, leads: 1, converted: 1, percent: 100 })).toBe(
      "1 lead · 1 converted (100%)",
    );
  });
});

describe("the link of the Reports tab", () => {
  afterEach(() => vi.restoreAllMocks());

  it("keeps the pipeline in the link and reads it back", () => {
    const view = selectPipeline({ ...DEFAULT_VIEW, tab: "reports" }, "p-web");
    const href = viewHref(view);
    expect(href).toContain("pipeline=p-web");
    const back = parseView(new URLSearchParams(href.split("?")[1]));
    expect(back.tab).toBe("reports");
    expect(back.pipelineId).toBe("p-web");
  });

  it("starts on All pipelines, and leaves no choice behind", () => {
    const deals = selectPipeline(DEFAULT_VIEW, "p-web");
    expect(selectTab(deals, "reports").pipelineId).toBeNull();
    const reports = selectPipeline({ ...DEFAULT_VIEW, tab: "reports" }, "p-web");
    expect(selectTab(reports, "deals").pipelineId).toBeNull();
  });
});
