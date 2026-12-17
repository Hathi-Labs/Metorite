// The Funnel screen (CRX 4d, task 6059): the choices, the fold, the wording and the wiring.
import { readFileSync } from "node:fs";

import { createElement, type ReactElement, type ReactNode } from "react";
import { renderToStaticMarkup } from "react-dom/server";
import { describe, expect, it } from "vitest";

import {
  barPercent,
  dateLine,
  dropLine,
  firstChoice,
  footnoteLines,
  funnelChoices,
  funnelError,
  funnelParams,
  funnelRows,
  funnelTotals,
  firstRange,
  medianLine,
  movesFromLine,
  noSourceNotice,
  rangeDays,
  recordHref,
  shownChoice,
  type FunnelPick,
  type FunnelReportV2,
  type FunnelStep,
} from "../lib/funnel";
import { boundaryKey } from "../lib/boundary";
import type { CrmReports } from "../lib/types";
import { sourceChoices } from "../lib/valueGroups";
import Reports from "./Reports";

const REPORTS: CrmReports = {
  pipeline: { stages: [], count: 0, amount: 0, weighted: 0, currency: "INR", others: [] },
  funnel: { stages: [], deals: 0, transitions: 0, unmatched: [] },
  winLoss: { won: 0, lost: 0, won_amount: 0, lost_amount: 0, win_rate: null, average_cycle_days: null, lost_reasons: [], window_days: 90, since: "2026-10-01T00:00:00Z", undated: 0, others: [] },
  owners: { owners: [], omitted: 0, window_days: 90 },
  leadPipelines: null,
} as unknown as CrmReports;

const read = (rel: string) => readFileSync(new URL(rel, import.meta.url), "utf-8");

const drop = (over: Partial<NonNullable<FunnelStep["drop"]>> = {}) => ({
  records: 0, lost: 0, open: 0, idle: 0, estimated: 0, reasons: [], ...over,
});
const step = (over: Partial<FunnelStep>): FunnelStep => ({
  key: "k", kind: "stage", label: "Stage", half: "lead", stage_id: "k", reached: 10, estimated: 0,
  percent_of_previous: 100, percent_of_start: 100, median_days: null, median_samples: 0,
  drop: drop(), ...over,
});
const report = (over: Partial<FunnelReportV2> = {}): FunnelReportV2 => ({
  pipeline: { id: null, name: "Default list", kind: "lead" }, feeds: null, date_from: null, date_to: null,
  zone: "Asia/Kolkata", source_values: null, recorded_only: false, entered: 10, won: 2, estimated: 0,
  estimates_left_out: 0, undated: 0, deals_elsewhere: 0, unmatched: { records: 0, stages: [] },
  idle_after_days: 14, steps: [], ...over,
});
const deal = (id: string, name: string, extra = {}) => ({ id, name, is_default: false, position: 0, stages: [], ...extra });

describe("the pipeline picker", () => {
  it("offers a chain, a lead list and a deal pipeline, the chain first", () => {
    const c = funnelChoices([deal("d1", "Machines", { is_default: true })], [deal("l1", "Website", { kind: "lead", feeds_pipeline_id: "d1" })]);
    expect(c.map((x) => x.label)).toEqual(["Leads → Machines", "Website → Machines", "Leads", "Website", "Machines"]);
    expect(c[1]).toMatchObject({ pipeline: "l1", chain: true });
    expect(c[2]).toMatchObject({ pipeline: "leads", chain: false });
    expect(firstChoice(c)?.label).toBe("Leads → Machines");
  });
  it("sends a lead pipeline with no feed to the default deal pipeline", () => {
    const c = funnelChoices([deal("d1", "A"), deal("d2", "B", { is_default: true })], [deal("l1", "W", { kind: "lead" })]);
    expect(c.find((x) => x.value === "chain:l1")?.label).toBe("W → B");
  });
  it("offers no chain when there is no deal pipeline", () => {
    expect(funnelChoices([], null).map((x) => x.label)).toEqual(["Leads"]);
  });
});

describe("the read", () => {
  it("sends only the inputs that are set", () => {
    const q = { pipeline: "l1", chain: true, from: "", to: "", source: " web ", owner: "me", recordedOnly: false };
    expect(funnelParams(q)).toBe("pipeline=l1&chain=true&source=web&owner=me");
    expect(funnelParams({ ...q, recordedOnly: true, from: "2026-01-01" }, { step: "s", page: 2 })).toContain("recorded_only=true");
  });
  it("gives the two inclusive days of a range", () => {
    expect(rangeDays("all")).toEqual({ from: "", to: "" });
    expect(rangeDays("30", new Date(2026, 11, 10))).toEqual({ from: "2026-11-11", to: "2026-12-10" });
  });
});

describe("the rows", () => {
  const entry = step({ key: "entry", kind: "entry", label: "Entered", reached: 8, percent_of_previous: null });
  it("folds Entered into the first stage when the counts match", () => {
    const rows = funnelRows([entry, step({ key: "a", label: "Enquiry", reached: 8, drop: drop({ records: 2 }) }), step({ key: "won", kind: "won", reached: 1, drop: null })]);
    expect(rows.map((r) => r.label)).toEqual(["Enquiry", "Stage"]);
    expect(rows[0]).toMatchObject({ key: "a", reached: 8, percent_of_previous: null });
  });
  it("keeps both rows when the first stage differs, or when a record stopped at Entered", () => {
    const first = step({ key: "a", reached: 6 });
    expect(funnelRows([entry, first])).toHaveLength(2);
    expect(funnelRows([{ ...entry, drop: drop({ records: 1 }) }, step({ key: "a", reached: 8 })])).toHaveLength(2);
  });
  it("sizes a bar against the first row", () => {
    const rows = [step({ reached: 200 }), step({ reached: 50 }), step({ reached: 0 })];
    expect(barPercent(rows[1], rows)).toBe(25);
    expect(barPercent(rows[2], rows)).toBe(0);
  });
  it("adds Won, Lost and Still open", () => {
    const r = report({ won: 3, steps: [step({ drop: drop({ lost: 2, open: 1, records: 3 }) }), step({ drop: drop({ lost: 4, open: 5, records: 9 }) })] });
    expect(funnelTotals(r)).toEqual({ won: 3, lost: 6, open: 6 });
  });
});

describe("the words", () => {
  it("writes the drop line with the top lost reason and the idle days", () => {
    const s = step({ drop: drop({ records: 54, lost: 38, open: 16, idle: 16, reasons: [{ label: "No budget", records: 21, attributed: true }] }) });
    expect(dropLine(s, 14)).toBe("54 dropped · 38 lost (no budget 21) · 16 still open (16 idle over 14 d)");
    expect(dropLine(step({ drop: drop() }), 14)).toBeNull();
    expect(dropLine(step({ drop: null }), 14)).toBeNull();
  });
  it("says nothing about a median the route left out", () => {
    expect(medianLine(step({ median_days: null }))).toBeNull();
    expect(medianLine(step({ median_days: 1.5 }))).toBe("median 1.5 d before this step");
  });
  it("says that no lead has the source, and never that nothing dropped", () => {
    expect(noSourceNotice(report({ source_values: [] }))).toBe("No record has this source.");
    expect(noSourceNotice(report({ source_values: ["Web"] }))).toBeNull();
    expect(noSourceNotice(report())).toBeNull();
  });
  it("lists the estimate, the undated count and the zone in the footnote", () => {
    const lines = footnoteLines(report({ estimated: 3, undated: 1, date_from: "2026-01-01", estimates_left_out: 2, deals_elsewhere: 1 }));
    expect(lines.join(" ")).toMatch(/3 records are estimated/);
    expect(lines.join(" ")).toMatch(/1 record has no entry date/);
    expect(lines.join(" ")).toMatch(/2 estimated records are left out/);
    expect(lines.at(-1)).toBe("A day is a day in Asia/Kolkata.");
    expect(footnoteLines(report())).toEqual(["A day is a day in Asia/Kolkata."]);
  });
  it("says from which day the moves of a Mirror CRM count, and nothing for a Native one (CRX 7b)", () => {
    expect(movesFromLine(report())).toBeNull();
    expect(movesFromLine(report({ moves_from: "2026-12-03" }))).toBe(
      "Zoho stage moves count from 3 Dec 2026. Before that day, a step is an estimate.",
    );
    expect(read("./FunnelScreen.tsx")).toMatch(/movesFrom \? \(\s*<p className="text-xs text-muted-foreground" data-funnel-moves-from="">/);
  });
  it("opens a Mirror CRM at All time, and a Native one at the last 90 days (CRX 7b)", () => {
    expect(firstRange(true)).toBe("all");
    expect(firstRange(false)).toBe("90");
    expect(read("./FunnelScreen.tsx")).toContain("useState<RangeKey>(() => firstRange(mirror))");
    // The picker stays, so a member can still pick a window.
    expect(read("./FunnelScreen.tsx")).toContain("options={RANGE_OPTIONS}");
    // A window over a Mirror CRM: each record is undated, and the footnote says why.
    const windowed = report({ entered: 0, undated: 7, date_from: "2026-10-01", date_to: "2026-10-30", moves_from: "2026-10-02" });
    expect(footnoteLines(windowed)).toContain("7 records have no entry date, so the dates leave them out.");
  });
  it("words a Mirror 409 and links a record", () => {
    expect(funnelError(409, "mirror_mode_funnel", "x")).toMatch(/Native CRM/);
    expect(funnelError(500, undefined, "")).toMatch(/did not load/);
    expect(recordHref({ id: "a b", kind: "lead" } as never)).toBe("/crm?lead=a%20b");
  });
});

describe("the review fixes", () => {
  it("clears the median of a folded first row, because the step before is hidden", () => {
    const entry = step({ key: "entry", kind: "entry", reached: 8, percent_of_previous: null });
    const rows = funnelRows([entry, step({ key: "a", reached: 8, median_days: 1, median_samples: 8 })]);
    expect(rows[0].median_days).toBeNull();
  });
  it("counts the days on the clock of the zone, and says them with the zone", () => {
    const at = new Date("2026-12-10T22:00:00Z"); // 11 Dec in Kolkata, 10 Dec in Los Angeles
    expect(rangeDays("30", at, "Asia/Kolkata").to).toBe("2026-12-11");
    expect(rangeDays("30", at, "America/Los_Angeles").to).toBe("2026-12-10");
    expect(dateLine({ date_from: "2026-09-12", date_to: "2026-12-10", zone: "Asia/Kolkata" })).toMatch(/^12 Sep\w* 2026 to 10 Dec 2026 · Asia\/Kolkata$/);
    expect(dateLine({ date_from: null, date_to: null, zone: "UTC" })).toBe("All dates · UTC");
  });
  it("keeps the old answer faded with its own query, and waits for the lead pipelines", () => {
    const src = read("./FunnelScreen.tsx");
    expect(src).toContain("busy={read.key !== queryKey}");
    expect(src).toContain("if (!query || leadsLoading) return;");
    expect(src).toContain("Try again");
  });
});

describe("the pipeline at the top of the tab", () => {
  const choices = funnelChoices(
    [deal("d1", "Machines", { is_default: true }), deal("d2", "Spares"), deal("d3", "Service")],
    [deal("l1", "Website", { kind: "lead", feeds_pipeline_id: "d2" })],
  );
  const label = (picked: FunnelPick | null, top: string | null) => shownChoice(choices, picked, top)?.label;
  it("moves the funnel to the leads that lead into it", () => {
    expect(label(null, null)).toBe("Leads → Machines");
    expect(label(null, "d1")).toBe("Leads → Machines");
    expect(label(null, "d2")).toBe("Website → Spares");
  });
  it("shows the deals alone when no leads lead into it, or when the member looked at deals", () => {
    expect(label(null, "d3")).toBe("Service");
    expect(label({ value: "d1", under: "d1" }, "d2")).toBe("Spares");
  });
  it("keeps a pick in the funnel until the next pick at the top, so a chain stays possible", () => {
    expect(label({ value: "chain:l1", under: "d1" }, "d1")).toBe("Website → Spares");
    expect(label({ value: "l1", under: null }, null)).toBe("Website");
    expect(label({ value: "chain:l1", under: "d1" }, "d3")).toBe("Service");
    expect(label({ value: "l1", under: "d1" }, null)).toBe("Leads → Machines");
  });
  it("never shows a pipeline that is gone", () => {
    expect(label({ value: "gone", under: "d1" }, "d1")).toBe("Leads → Machines");
    expect(label(null, "gone")).toBe("Leads → Machines");
  });
  it("does not mount the tab again, so the choices of the funnel stay", () => {
    const key = (id: string | null) => boundaryKey({ tab: "reports", layout: "board" }, id);
    expect(key("d1")).toBe(key("d2"));
    expect(key("d1")).toBe(key(null));
  });
});

describe("the Refresh button of the tab", () => {
  it("reads the funnel again, its sources and its open list too", () => {
    const page = read("../page.tsx");
    const reload = page.slice(page.indexOf("function reload()"), page.indexOf("useLiveRefresh("));
    expect(reload).toMatch(/view\.tab === "reports"\) \{[^}]*setFunnelReload\(\(n\) => n \+ 1\);/);
    const src = read("./FunnelScreen.tsx");
    // The token is in the key of the read, so the effect runs and the old numbers fade.
    expect(src).toContain("`${JSON.stringify(query)}#${reloadToken}`");
    expect(src).toContain("if (reloadToken > 0) refreshSources();");
    expect(src).toContain("<Dropped key={readKey}");
  });
});

describe("the small text (UX_RUBRIC.md U15)", () => {
  it("draws no text under 12 px in the funnel and the strip", () => {
    for (const file of ["./FunnelScreen.tsx", "./ConversionStrip.tsx"]) {
      expect(read(file)).not.toMatch(/text-\[(\d|10|11)px\]/);
    }
  });
});

describe("a report read beside the funnel", () => {
  const card = createElement("i", { "data-new-funnel": "" });
  const tree = (reports: typeof REPORTS | null, loading: boolean) =>
    Reports({ reports, loading, funnelScreen: card }) as ReactElement<{ children: ReactNode[] }>;
  it("keeps the funnel at one place of the tree when the read loads or fails", () => {
    const places = [tree(REPORTS, false), tree(REPORTS, true), tree(null, true), tree(null, false)].map(
      (t) => t.props.children.indexOf(card),
    );
    expect(places[0]).toBeGreaterThanOrEqual(0);
    expect(new Set(places).size).toBe(1);
    expect(new Set([tree(REPORTS, false), tree(null, false)].map((t) => t.type))).toEqual(new Set(["div"]));
  });
  it("says what to do after a failure, and fades the other blocks only", () => {
    expect(renderToStaticMarkup(tree(null, false))).toContain("The other reports are not here yet. Press Refresh.");
    const busy = renderToStaticMarkup(tree(REPORTS, true));
    const faded = busy.match(/<div class="[^"]*opacity-60[^"]*" aria-busy="true">/g) ?? [];
    expect(faded).toHaveLength(2);
    // The funnel stands between the two faded blocks, in neither.
    expect(busy).toMatch(/<\/div><i data-new-funnel=""><\/i><div class="space-y-6 opacity-60"/);
  });
});

describe("the source picker", () => {
  const value = (v: string, records = 3) => ({ value: v, records });
  const online = { id: "0a0a0a0a-0000-4000-8000-000000000001", label: "Online", state: "approved" as const, records: 5, values: [value("Chat"), value("Web")] };
  const waits = { ...online, id: "0a0a0a0a-0000-4000-8000-000000000002", label: "Waits", state: "proposed" as const, values: [value("Expo")] };
  const body = { entity: "leads", field: "lead_source", label: "Lead source", groups: [online, waits], values: [value("Referral, warm", 9)], more: 0, can_edit: false, can_suggest: false };
  it("offers all sources, the groups, then the other sources", () => {
    expect(sourceChoices(body, "")).toEqual([
      { value: "", label: "All sources" },
      { value: `group:${online.id}:Online`, label: "Online", group: "Groups" },
      { value: "value:Referral warm", label: "Referral, warm", group: "Lead sources" },
      { value: "value:Expo", label: "Expo", group: "Lead sources" },
    ]);
  });
  it("draws no heading with no group", () => {
    expect(sourceChoices({ ...body, groups: [] }, "")?.some((o) => o.group)).toBe(false);
  });
  it("gives no list when none came, so the box stays free text", () => {
    expect(sourceChoices(null, "")).toBeNull();
    expect(sourceChoices(null, "web")).toBeNull();
    expect(sourceChoices({ ...body, groups: [], values: [] }, "")).toBeNull();
    expect(read("./FunnelScreen.tsx")).toMatch(/\{sources \|\| groups\.loading \? \(\s*<SelectButton[\s\S]*?\) : \(\s*<Input/);
  });
  it("offers the sources that only deals hold, for a funnel of deals", () => {
    const withDeals = { ...body, deal_values: [value("Brochure form", 4), value("referral, warm", 2)] };
    const labels = (deals: boolean) => sourceChoices(withDeals, "", deals)?.map((o) => o.label);
    expect(labels(false)).toEqual(["All sources", "Online", "Referral, warm", "Expo"]);
    expect(labels(true)).toEqual(["All sources", "Online", "Referral, warm", "Brochure form", "Expo"]);
    // With no lead that has a source, the deals still give a list.
    expect(sourceChoices({ ...withDeals, groups: [], values: [] }, "", true)?.map((o) => o.label)).toEqual(["All sources", "Brochure form", "referral, warm"]);
    // A value of converted leads only counts 0 leads, and the deals still hold it.
    expect(sourceChoices({ ...withDeals, groups: [], values: [value("Brochure form", 0)] }, "", true)?.map((o) => o.label)).toContain("Brochure form");
    expect(sourceChoices({ ...body, groups: [], values: [] }, "", true)).toBeNull();
    expect(read("./FunnelScreen.tsx")).toContain("choice !== null && choice.deal === choice.pipeline");
  });
  it("keeps the picked group in the list after it is gone", () => {
    const token = `group:${online.id}:Online`;
    expect(sourceChoices(null, token)?.map((o) => o.value)).toContain(token);
    expect(sourceChoices({ ...body, groups: [] }, token)?.find((o) => o.value === token)?.label).toBe("Online (no longer a group)");
  });
});

describe("the wiring", () => {
  it("draws the new screen only with the flag, and the old funnel otherwise", () => {
    expect(read("../page.tsx")).toMatch(/funnelScreen=\{funnelFlag \? <FunnelScreen pipelines=\{pipelines\} pipelineId=\{reportPipeline\} reloadToken=\{funnelReload\} flow=\{flowFlag\} mirror=\{ctx\.mode === "mirror"\} saved=\{savedFunnelsFlag \? [^\n]* : null\} \/> : null\}/);
    const draw = (funnelScreen: ReactNode) =>
      renderToStaticMarkup(createElement(Reports, { reports: REPORTS, loading: false, funnelScreen }));
    const card = createElement("i", { "data-new-funnel": "" });
    expect(draw(card)).toContain("data-new-funnel");
    expect(draw(card)).not.toContain("How many deals reached each stage.");
    expect(draw(null)).toContain("How many deals reached each stage.");
    for (const block of ["Forecast by stage", "Win / loss", "By owner"]) {
      expect(draw(card)).toContain(block);
      expect(draw(null)).toContain(block);
    }
    expect(read("../lib/useCrmMode.ts")).toContain("useModeBody(enabled)?.funnel === true");
  });
  it("keeps the numbers when a Refresh of the same question fails, and says so", () => {
    const src = read("./FunnelScreen.tsx");
    expect(src).toContain("{ ...r, key: queryKey, failed: message }");
    expect(src).toContain("These are the numbers from before.");
  });
  it("computes no figure of its own", () => {
    expect(read("./FunnelScreen.tsx")).not.toMatch(/reached\s*[/*+-]|\.reduce\(/);
  });
});
