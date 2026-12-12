// The Leads board (CRM-UX-1): a lane request carries the search and the
// Converted filter, the search box shows, and a lane pages past 50 leads.
import { readFileSync } from "node:fs";

import { beforeEach, describe, expect, it, vi } from "vitest";

vi.mock("../lib/api", () => ({
  CrmError: class CrmError extends Error {},
  listStatuses: vi.fn(async () => []),
  listRecords: vi.fn(async () => ({ rows: [], total: 0 })),
  getPipeline: vi.fn(async () => ({ lanes: [] })),
}));

import * as api from "../lib/api";
import { useCrmStore } from "../lib/store";
import { DEFAULT_VIEW, type CrmView } from "../lib/urlState";

const read = (rel: string) => readFileSync(new URL(rel, import.meta.url), "utf-8");
const view = (over: Partial<CrmView> = {}): CrmView => ({
  ...DEFAULT_VIEW,
  tab: "leads",
  layout: "board",
  ...over,
});
const statuses = [
  { id: "s1", name: "New", color: "blue", position: 0, type: "open", is_default: true },
];
const lead = (n: number) => ({ id: `l${n}`, lead_name: `L${n}`, status_id: "s1" });
const run = (from: number, to: number) =>
  Array.from({ length: to - from + 1 }, (_, i) => lead(from + i));

beforeEach(() => {
  vi.clearAllMocks();
  useCrmStore.setState({
    leadLanes: [],
    leadStatuses: statuses as never,
    error: null,
    moreLane: null,
    lastView: null,
  });
});

describe("the Leads board lane request", () => {
  it("carries q and include_converted", async () => {
    await useCrmStore.getState().loadLeadBoard(view({ q: " acme ", includeConverted: true }));
    const q = vi.mocked(api.listRecords).mock.calls[0][1];
    expect(q).toMatchObject({ status_id: "s1", page_size: 50, q: "acme", include_converted: true });
  });

  it("sends neither when the box is empty and the filter is off", async () => {
    await useCrmStore.getState().loadLeadBoard(view());
    const q = vi.mocked(api.listRecords).mock.calls[0][1] as Record<string, unknown>;
    expect(q).not.toHaveProperty("q");
    expect(q).not.toHaveProperty("include_converted");
  });

  it("shows the search box on the Leads board", () => {
    expect(read("../page.tsx")).toContain("search={!boardOn || view.tab === \"deals\" || view.tab === \"leads\"}");
  });
});

describe("a Leads lane past 50 rows", () => {
  it("reads page 2 for that status and appends it with no duplicate", async () => {
    vi.mocked(api.listRecords).mockResolvedValueOnce({ rows: run(1, 50), total: 60 } as never);
    const v = view({ q: "a" });
    await useCrmStore.getState().loadLeadBoard(v);
    vi.mocked(api.listRecords).mockResolvedValueOnce({ rows: run(46, 60), total: 60 } as never);
    await useCrmStore.getState().loadLaneMore("s1");
    const q = vi.mocked(api.listRecords).mock.calls[1][1];
    expect(vi.mocked(api.listRecords).mock.calls[1][0]).toBe("leads");
    expect(q).toMatchObject({ status_id: "s1", page: 2, page_size: 50, q: "a" });
    const rows = useCrmStore.getState().leadLanes[0].rows;
    expect(rows).toHaveLength(60);
    expect(new Set(rows.map((r) => r.id)).size).toBe(60);
  });

  it("passes onMore for the Leads board too", () => {
    expect(read("../page.tsx")).not.toContain('onMore={view.tab === "deals" ?');
  });
});

// ── The conversion strip (CRX 4e, task 6059) ───────────────────────────────
import { DEFAULT_SHAPE, readBoardShape, writeBoardShape } from "../lib/boardShape";
import { stripCacheKey, stripCells, stripDealPipeline, stripEmpty, stripQuery, stripScope } from "../lib/funnelStrip";
import type { FunnelReportV2, FunnelStep } from "../lib/funnel";

describe("the conversion strip", () => {
  const st = (over: Partial<FunnelStep>): FunnelStep => ({
    key: "k", kind: "stage", label: "S", half: "lead", stage_id: "k", reached: 10, estimated: 0,
    percent_of_previous: 100, percent_of_start: 100, median_days: null, median_samples: 0, drop: null, ...over,
  });
  const rep = (steps: FunnelStep[], entered = 10): FunnelReportV2 => ({
    pipeline: { id: null, name: "Leads", kind: "lead" }, feeds: null, date_from: null, date_to: null,
    zone: "UTC", source_values: null, recorded_only: false, entered, won: 0, estimated: 0,
    estimates_left_out: 0, undated: 0, deals_elsewhere: 0, unmatched: { records: 0, stages: [] },
    idle_after_days: 14, steps,
  });
  const days = { from: "2026-09-12", to: "2026-12-10" };

  it("is off by default, and a stored choice reads back", () => {
    expect(DEFAULT_SHAPE.conversionStrip).toBe(false);
    const mem = new Map<string, string>();
    const store = { getItem: (k: string) => mem.get(k) ?? null, setItem: (k: string, v: string) => void mem.set(k, v) };
    expect(readBoardShape("a@x.test|org", "leads", store).conversionStrip).toBe(false);
    writeBoardShape("a@x.test|org", "leads", { ...DEFAULT_SHAPE, conversionStrip: true }, store);
    expect(readBoardShape("a@x.test|org", "leads", store).conversionStrip).toBe(true);
  });

  it("reads the default list as a chain for Leads, and the pipeline on show for Deals", () => {
    expect(stripQuery("leads", "d1", days)).toMatchObject({ pipeline: "leads", chain: true, from: days.from });
    expect(stripQuery("deals", "d1", days)).toMatchObject({ pipeline: "d1", chain: false });
    expect(stripQuery("deals", null, days)).toBeNull();
    const q = stripQuery("deals", "d1", days)!;
    expect(stripCacheKey(q).startsWith("crm:")).toBe(true);
  });

  it("reads the lead pipeline on show, and the default list for that choice and for all", () => {
    expect(stripQuery("leads", "d1", days, "", "p1")).toMatchObject({ pipeline: "p1", chain: true });
    for (const pick of [null, "none", ""]) {
      expect(stripQuery("leads", "d1", days, "", pick)).toMatchObject({ pipeline: "leads", chain: true });
      expect(stripScope("leads", "", "UTC", pick)).toContain("Leads of the default list");
    }
    expect(stripScope("leads", "", "UTC", "p1")).toContain("Leads of this pipeline");
    // The lead pipeline never changes what the Deals strip reads.
    expect(stripQuery("deals", "d1", days, "", "p1")).toMatchObject({ pipeline: "d1", chain: false });
  });

  it("draws the lead steps, then Converted, with the share that moved on", () => {
    const cells = stripCells(
      rep([
        st({ key: "entry", kind: "entry", label: "Entered", reached: 54, percent_of_previous: null }),
        st({ key: "a", label: "New", reached: 54 }),
        st({ key: "b", label: "Contacted", reached: 42, percent_of_previous: 77.8, median_days: 5 }),
        st({ key: "deal_created", kind: "deal_created", label: "Deal created", half: "deal", reached: 19, percent_of_previous: 45.2 }),
        st({ key: "m", label: "Meet", half: "deal", reached: 9 }),
      ]),
      "leads",
    );
    expect(cells.map((c) => c.label)).toEqual(["New", "Contacted", "Converted"]);
    expect(cells[0].gap).toBeNull();
    expect(cells[1]).toMatchObject({ gap: { percent: "77.8%", words: "moved on" }, median: "median 5 d to get here" });
    expect(cells[2].gap).toEqual({ percent: "45.2%", words: "became deals" });
  });

  it("reads the default pipeline for an org with one pipeline, and takes the owner of the board", () => {
    expect(stripDealPipeline(null, [{ id: "d1", is_default: true }])).toBe("d1");
    expect(stripDealPipeline(null, [{ id: "d1" }, { id: "d2", is_default: true }])).toBe("d2");
    expect(stripDealPipeline("d3", [{ id: "d1" }])).toBe("d3");
    expect(stripDealPipeline(null, null)).toBeNull();
    expect(stripQuery("deals", "d1", days, "me")).toMatchObject({ owner: "me" });
    expect(stripScope("leads", "", "UTC")).toBe("Leads of the default list, all owners, last 90 days, a day in UTC.");
    expect(stripScope("deals", "me", "UTC")).toContain("owner: me");
  });

  it("says empty when no record entered, and the page shows it only when on", () => {
    expect(stripEmpty(rep([], 0))).toBe(true);
    const page = readFileSync(new URL("../page.tsx", import.meta.url), "utf-8");
    expect(page).toContain("stripFlag && boardShape.shape.conversionStrip && !leadsWait && (");
    const strip = page.slice(page.indexOf("<ConversionStrip"));
    expect(strip.slice(0, strip.indexOf("/>"))).toContain("leadPipelineId={leadPipelineId}");
    expect(page).toContain("strip={boardOn && stripFlag}");
  });

  it("stays hidden for a Mirror CRM, whose records are all undated (CRX 7b)", () => {
    const page = readFileSync(new URL("../page.tsx", import.meta.url), "utf-8");
    expect(page).toContain('const stripFlag = funnelFlag && ctx.mode === "native";');
    expect(page).not.toMatch(/strip=\{boardOn && funnelFlag\}|\{funnelFlag && boardShape/);
  });

  it("keeps the lead reports Native, because a Mirror record is in no month (CRX 7b)", () => {
    const page = readFileSync(new URL("../page.tsx", import.meta.url), "utf-8");
    expect(page).toContain('const leadReportsFlag = useLeadReportsFlag(ctx.mode === "native");');
    expect(page).not.toContain("useLeadReportsFlag(true)");
  });
});
