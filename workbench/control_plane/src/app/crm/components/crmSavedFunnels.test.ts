// The saved funnels (CRX 5e): the choices, the pins, the tiles and the wiring.
import { readFileSync } from "node:fs";

import { createElement } from "react";
import { renderToStaticMarkup } from "react-dom/server";
import { describe, expect, it } from "vitest";

import { AppHomeFrame, type AppHomeFrameProps } from "@/components/appHome/AppHomeFrame";
import { funnelChoices, type FunnelReportV2, type FunnelStep } from "../lib/funnel";
import {
  choicesLine, funnelDirty, MAX_PINS, pickOf, pinnedFunnels, pipelineLine, savedChoice, savedFunnelHref,
  savedQuery, tileRows, withFresh, type FunnelChoices, type SavedFunnel,
} from "../lib/savedFunnels";
import { parseView, selectTab, viewHref } from "../lib/urlState";
import { FunnelTileBody } from "./HomeFunnels";

const read = (rel: string) => readFileSync(new URL(rel, import.meta.url), "utf-8");

const CHOICES: FunnelChoices = {
  pipeline: "l1", chain: true, range: "30", source: "value:Expo", owner: "me", recorded_only: true, basis: "start",
};
const funnel = (over: Partial<SavedFunnel> = {}): SavedFunnel => ({
  id: "f1", name: "Monday", entity: "funnel", shared: false, mine: true, position: 0,
  filters: CHOICES, pinned: true, problems: [], updated_at: "2026-12-01T00:00:00Z", ...over,
});
const deal = (id: string, name: string, extra = {}) => ({ id, name, is_default: false, position: 0, stages: [], ...extra });
const PIPES = funnelChoices([deal("d1", "Sales", { is_default: true })], [deal("l1", "Website", { kind: "lead", feeds_pipeline_id: "d1" })]);
const PIPELINE_GONE = [{ part: "pipeline" as const, message: "The pipeline of this funnel is gone. Pick another one." }];

describe("a saved funnel that opens", () => {
  it("names the choice of the picker", () => {
    expect(pickOf(CHOICES)).toBe("chain:l1");
    expect(savedChoice(PIPES, funnel())).toMatchObject({ value: "chain:l1", label: "Website → Sales", pipeline: "l1", chain: true });
  });
  it("asks its own question while the pipelines load, and never another one", () => {
    expect(savedChoice(funnelChoices(null, null), funnel())).toMatchObject({ pipeline: "l1", chain: true });
  });
  it("shows no funnel when its pipeline is gone", () => {
    expect(savedChoice(PIPES, funnel({ problems: PIPELINE_GONE }))).toBeNull();
  });
  it("sends each choice, with the days of now in the zone", () => {
    expect(savedQuery(CHOICES, "Asia/Kolkata", new Date("2026-12-10T20:00:00Z"))).toEqual({
      pipeline: "l1", chain: true, from: "2026-11-12", to: "2026-12-11", source: "value:Expo", owner: "me", recordedOnly: true,
    });
    expect(savedQuery({ ...CHOICES, range: "all" })).toMatchObject({ from: "", to: "" });
  });
  it("has a link that comes back, on the Reports tab only", () => {
    expect(savedFunnelHref("f1")).toBe("/crm?tab=reports&funnel=f1");
    const view = parseView("tab=reports&funnel=f1");
    expect(view.funnelId).toBe("f1");
    expect(viewHref(view)).toBe("/crm?tab=reports&funnel=f1");
    expect(viewHref({ ...view, funnelId: null })).toBe("/crm?tab=reports");
    expect(viewHref(selectTab(view, "deals"))).not.toContain("funnel");
    expect(parseView("tab=deals&funnel=f1").funnelId).toBeNull();
  });
});

describe("the save controls", () => {
  it("offers Save for the standard funnel, and Update after a change of any choice", () => {
    expect(funnelDirty(null, CHOICES)).toBe("unsaved");
    expect(funnelDirty(null, null)).toBe("blank");
    expect(funnelDirty(funnel(), { ...CHOICES })).toBe("clean");
    for (const change of [{ pipeline: "x" }, { chain: false }, { range: "90" }, { source: "" }, { owner: "" }, { recorded_only: false }, { basis: "previous" }]) {
      expect(funnelDirty(funnel(), { ...CHOICES, ...change } as FunnelChoices), JSON.stringify(change)).toBe("changed");
    }
    // A pipeline that is gone gives nothing to save.
    expect(funnelDirty(funnel(), null)).toBe("clean");
  });
  it("shows a new funnel before the list holds it, and then the list wins", () => {
    const made = funnel({ id: "f2", name: "New" });
    expect(withFresh([funnel()], made).map((f) => f.name)).toEqual(["Monday", "New"]);
    const newer = funnel({ name: "Renamed", pinned: false, updated_at: "2026-12-02T00:00:00Z" });
    expect(withFresh([funnel()], newer)).toEqual([{ ...newer, pinned: true }]);
    expect(withFresh([newer], funnel())[0].name).toBe("Renamed");
  });
});

describe("the tiles of the Home", () => {
  it("draws the pinned funnels only, four at most, the private ones first", () => {
    const many = Array.from({ length: 6 }, (_, i) => funnel({ id: `p${i}`, name: `p${i}`, position: i, shared: i === 0 }));
    expect(pinnedFunnels([funnel({ pinned: false }), ...many]).map((f) => f.id)).toEqual(["p1", "p2", "p3", "p4"]);
    expect(MAX_PINS).toBe(4);
    expect(pinnedFunnels(undefined)).toEqual([]);
  });
  it("says its choices in words, with no token", () => {
    expect(choicesLine(CHOICES)).toBe("Last 30 days · Expo · Me · Recorded moves only");
    expect(choicesLine({ ...CHOICES, range: "all", source: "group:0a0a0a0a-0000-4000-8000-000000000001:Fairs", owner: "", recorded_only: false })).toBe("All time · Fairs");
    expect(pipelineLine({ pipeline: { id: null, name: "Default list", kind: "lead" }, feeds: { id: "d1", name: "Sales", kind: "deal" } })).toBe("Leads → Sales");
  });

  const drop = (over = {}) => ({ records: 0, lost: 0, open: 0, idle: 0, estimated: 0, reasons: [], ...over });
  const step = (over: Partial<FunnelStep>): FunnelStep => ({
    key: "k", kind: "stage", label: "Stage", half: "lead", stage_id: "k", reached: 10, estimated: 0,
    percent_of_previous: 100, percent_of_start: 100, median_days: null, median_samples: 0, drop: drop(), ...over,
  });
  const report = (over: Partial<FunnelReportV2> = {}): FunnelReportV2 => ({
    pipeline: { id: "l1", name: "Website", kind: "lead" }, feeds: null, date_from: null, date_to: null, zone: "UTC",
    source_values: null, recorded_only: false, entered: 17, won: 3, estimated: 0, estimates_left_out: 0, undated: 0,
    deals_elsewhere: 0, unmatched: { records: 0, stages: [] }, idle_after_days: 14,
    steps: [
      step({ key: "entry", kind: "entry", label: "Entered", reached: 17, percent_of_previous: null }),
      step({ key: "a", label: "Enquiry", reached: 17, drop: drop({ records: 14, lost: 9, open: 5 }) }),
      step({ key: "won", kind: "won", label: "Won", reached: 3, percent_of_previous: 17.6, percent_of_start: 18.1, drop: null }),
    ], ...over,
  });
  const body = (over: Partial<Parameters<typeof FunnelTileBody>[0]> = {}) =>
    renderToStaticMarkup(createElement(FunnelTileBody, { funnel: funnel(), report: report(), gone: null, ...over }));

  it("shows the numbers of the route, with the percent that was saved", () => {
    const html = body();
    expect(html).toContain("Won 3 · Lost 9 · Still open 5");
    expect(html).toContain("18.1%");
    expect(html).not.toContain("17.6%");
    expect(body({ funnel: funnel({ filters: { ...CHOICES, basis: "previous" } }) })).toContain("17.6%");
    expect(body({ report: report({ estimated: 2 }) })).toContain("2 estimated");
  });
  it("says in words why it has no number", () => {
    expect(body({ report: null })).toContain('aria-label="Reading Monday"');
    expect(body({ report: report({ entered: 0 }) })).toContain("No record entered this funnel in these dates.");
    expect(body({ report: report({ source_values: [] }) })).toContain("No record has this source.");
    const gone = body({ report: null, gone: PIPELINE_GONE[0].message });
    expect(gone).toContain("The pipeline of this funnel is gone.");
    expect(gone).not.toContain("Reading");
    // And where: the tile opens the funnel.
    expect(gone).toContain("Pick another one. Open this funnel to do that.");
    expect(body({ stale: true })).toContain("These are the numbers from before.");
  });
  it("leaves out each step that no record reached, and says how many", () => {
    const at = (key: string, reached: number) => step({ key, label: key, reached });
    const steps = [at("a", 9), at("b", 4), at("c", 0), at("d", 0), at("won", 0)];
    expect(tileRows(steps)).toEqual({ shown: [steps[0], steps[1], steps[4]], hidden: 2 });
    expect(tileRows([])).toEqual({ shown: [], hidden: 0 });
    const html = body({ report: report({ steps }) });
    expect(html.match(/<li /g)).toHaveLength(3);
    expect(html).toContain("Steps with no record, not shown: 2");
    expect(body()).not.toContain("not shown");
  });
  it("keeps the numbers of an owner who left, and says so", () => {
    const html = body({ funnel: funnel({ problems: [{ part: "owner", message: "ana@x.test is not an active member now." }] }) });
    expect(html).toContain("Won 3");
    expect(html).toContain("is not an active member now");
  });
  it("sits in the frame under the places, and the frame is as before without it", () => {
    const empty = { read: { data: [], loading: false, error: null, refresh: () => {} }, empty: { message: "-" } };
    const props = {
      header: { app: "CRM" }, numbers: empty, places: { ...empty, title: "Places", all: { label: "All", href: "/" } },
      needs: { ...empty, all: "/" }, recent: { ...empty, all: "/" },
    } as unknown as AppHomeFrameProps;
    const draw = (own: AppHomeFrameProps["own"]) => renderToStaticMarkup(createElement(AppHomeFrame, { ...props, own }));
    const html = draw({ what: "x", node: createElement("i", { "data-own": "" }) });
    expect(html.indexOf('data-home-region="places"')).toBeLessThan(html.indexOf("data-own"));
    expect(html.indexOf("data-own")).toBeLessThan(html.indexOf('data-home-region="needs"'));
    expect(draw(null)).toBe(renderToStaticMarkup(createElement(AppHomeFrame, props)));
  });
});

describe("the wiring", () => {
  it("is dark without the flag: no bar, no read and no tile", () => {
    expect(read("../lib/useCrmMode.ts")).toContain("useModeBody(enabled)?.saved_funnels === true");
    expect(read("./FunnelScreen.tsx")).toContain("useSavedFunnels(saved !== null)");
    expect(read("./FunnelScreen.tsx")).toMatch(/\{saved \? \(\s*<SavedFunnelsBar/);
    expect(read("./CrmHome.tsx")).toMatch(/own: savedFunnels && body && memberScope\s*\?/);
  });
  it("waits for the saved funnel before the first read, and says a lost one", () => {
    const src = read("./FunnelScreen.tsx");
    expect(src).toContain("if (opening) return;");
    expect(src).toContain("That saved funnel is gone, or it is private to another member.");
  });
  it("reads a tile only near the view, and only with no gone part", () => {
    expect(read("./HomeFunnels.tsx")).toContain("near && !gone ?");
    expect(read("./HomeFunnels.tsx")).toContain("IntersectionObserver");
  });
  it("reads one tile after the other, and the pinned funnels only", () => {
    const src = read("./HomeFunnels.tsx");
    // One queue for the region, so each tile waits for the one before. `serialQueue` has its own tests.
    expect(src).toContain("const [inTurn] = useState(serialQueue);");
    expect(src).toContain("inTurn(() => getFunnelV2(query))");
    expect(src.match(/getFunnelV2\(/g)).toHaveLength(1);
    expect(src).toContain("useSavedFunnels(true, true)");
  });
  it("gives the pinned list its own cache key, under the prefix that a write drops", () => {
    expect(read("../lib/useSavedViews.ts")).toContain('`${KEY}funnel${pinned ? ":pinned" : ""}`');
  });
  it("says that a pin worked", () => {
    const src = read("./SavedFunnelsBar.tsx");
    expect(src).toContain("is on your CRM Home.");
    expect(src).toContain("is off your CRM Home.");
    expect(src.replace(/\s+/g, " ")).toContain('invalidateViews(); if (done) toast.show({ key: "crm-funnel", variant: "success"');
  });
  it("computes no figure of its own", () => {
    for (const file of ["./HomeFunnels.tsx", "../lib/savedFunnels.ts"]) {
      expect(read(file)).not.toMatch(/reached\s*[/*+-]|\.reduce\(/);
    }
  });
});
