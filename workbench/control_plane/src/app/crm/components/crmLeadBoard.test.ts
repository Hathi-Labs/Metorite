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
