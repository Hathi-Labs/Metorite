// The Funnel screen (CRX 4d, task 6059): the choices, the fold, the wording and the wiring.
import { readFileSync } from "node:fs";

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
  medianLine,
  noSourceNotice,
  rangeDays,
  recordHref,
  type FunnelReportV2,
  type FunnelStep,
} from "../lib/funnel";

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
    expect(noSourceNotice(report({ source_values: [] }))).toBe("No lead has this source.");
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

describe("the wiring", () => {
  it("draws the new screen only with the flag, and the old funnel otherwise", () => {
    expect(read("./Reports.tsx")).toContain("{funnelScreen ?? <Funnel reports={reports} />}");
    expect(read("../page.tsx")).toContain("funnelScreen={funnelFlag ? <FunnelScreen pipelines={pipelines} /> : null}");
    expect(read("../lib/useCrmMode.ts")).toContain("useModeBody(enabled)?.funnel === true");
  });
  it("computes no figure of its own", () => {
    expect(read("./FunnelScreen.tsx")).not.toMatch(/reached\s*[/*+-]|\.reduce\(/);
  });
});
