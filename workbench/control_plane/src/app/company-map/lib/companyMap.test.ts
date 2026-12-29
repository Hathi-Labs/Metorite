/**
 * The Company map screen (MAP-2, task 5811, `proactive_agent.md` §13.10).
 *
 * R7 fences named here:
 *   • the panel ranks the leaks with money by rupees, and a leak of a count last;
 *   • a part keeps its colour by its key, never by its rank;
 *   • a leak of a count draws no band (MAP-Q3);
 *   • the stages of the books stand grey, with no figure and no band;
 *   • on a phone the stages are a list;
 *   • the canvas spec draws through the one chart renderer;
 *   • the fixture is a state that the route can give: each stage adds up;
 *   • a new leak, scope or split opens a new list of records;
 *   • one read and one drawing of the Sales stretch, in two places (MAP-10, D283).
 */
import { readdirSync, readFileSync } from "node:fs";
import { join } from "node:path";
import { fileURLToPath } from "node:url";

import { describe, expect, it } from "vitest";

import { pickedIndex } from "@/components/LiveChart";
import { productName } from "@/lib/brand";
import { hashSlot } from "@/lib/categorical";
import { chartOption } from "@/lib/charts/kinds.mjs";
import {
  allLeaks,
  askText,
  fateLine,
  LATER_LINE,
  mapError,
  mapNotes,
  mapSpec,
  panelRows,
  phoneStages,
  pagerText,
  pickOf,
  recordsEmpty,
  recordsKey,
  recordsView,
  slotOf,
  stageLines,
  stagePanel,
  stripLine,
  whyLine,
  type CompanyMapReport,
} from "./companyMap";
import { FIXTURE } from "./fixture";
import { MAP_KEYS, mapKey } from "./api";
import { parseStretch, salesMapHref, STRETCH_START, writeStretch } from "./stretchUrl";
import { parseView, selectTab, serializeView } from "../../crm/lib/urlState";

const copy = (): CompanyMapReport => structuredClone(FIXTURE);

describe("the fixture: a state that the route can give", () => {
  const [enq, quo, won] = FIXTURE.stages;
  const leak = (key: string) => allLeaks(FIXTURE).find((l) => l.key === key)!;
  const sum = (xs: { records: number; value: number }[]) =>
    xs.reduce((n, p) => ({ records: n.records + p.records, value: n.value + p.value }), { records: 0, value: 0 });
  it("each enquiry of the period went on, leaked or waits (rule 4)", () => {
    expect(enq.went_on + leak("not_answered").records + leak("lost_before_quote").records + enq.waiting_records)
      .toBe(enq.records);
  });
  it("each quote of the period is won, lost or open, in records and in money (rule 4)", () => {
    expect(won.records + leak("lost").records + quo.waiting_records).toBe(quo.records);
    expect(won.value + (leak("lost") as { value: number }).value + (quo.waiting_value ?? 0)).toBe(quo.value);
    expect(quo.went_on).toBe(won.records);
  });
  it("a quote is a deal, so an enquiry with a quote has one quote or more", () => {
    expect(enq.went_on).toBeLessThanOrEqual(quo.records);
    // An enquiry has no value of its own: it carries the value of its quotes.
    expect(enq.value).toBe(quo.value);
  });
  it("the parts add up to their stage and their leak", () => {
    for (const s of FIXTURE.stages) expect(sum(s.parts)).toEqual({ records: s.records, value: s.value });
    for (const l of FIXTURE.money_leaks) expect(sum(l.parts)).toEqual({ records: l.records, value: l.value });
    for (const l of FIXTURE.count_leaks) expect(sum(l.parts).records).toBe(l.records);
  });
  it("no part of a stage holds less than its leaks", () => {
    const of = (parts: { key: string; records: number; value: number }[], key: string) =>
      parts.find((p) => p.key === key) ?? { records: 0, value: 0 };
    for (const p of quo.parts) {
      const out = sum([of(won.parts, p.key), of(leak("lost").parts, p.key)]);
      expect(out.records).toBeLessThanOrEqual(p.records);
      expect(out.value).toBeLessThanOrEqual(p.value);
    }
    for (const p of enq.parts) {
      const out = sum([of(leak("not_answered").parts, p.key), of(leak("lost_before_quote").parts, p.key)]);
      expect(out.records).toBeLessThanOrEqual(p.records);
    }
  });
  it("each why names the largest named part of its leak, as the route picks it (`_why`)", () => {
    const base = { lost: quo.parts, not_answered: enq.parts, lost_before_quote: enq.parts } as Record<string, typeof quo.parts>;
    for (const l of allLeaks(FIXTURE)) {
      const size = (p: { records: number; value: number }) => ("value" in l ? p.value : p.records);
      const named = l.parts.filter((p) => p.key !== "none" && p.key !== "other");
      const top = named.reduce((a, b) => (size(b) > size(a) ? b : a));
      const whole = size(base[l.key].find((p) => p.key === top.key)!);
      // The route rounds to one decimal, so a figure is within half of 0.1.
      const near = (got: number | null | undefined, want: number) => Math.abs((got ?? NaN) - want) <= 0.05 + 1e-9;
      const total = sum(l.parts as { records: number; value: number }[])["value" in l ? "value" : "records"];
      expect(l.why?.key).toBe(top.key);
      expect(near(l.why?.share, (100 * size(top)) / total), `${l.key} share`).toBe(true);
      expect(near(l.why?.rate, (100 * size(top)) / whole), `${l.key} rate`).toBe(true);
    }
  });
  it("now holds each record that waits in the period, and the ones of older days", () => {
    expect(enq.now_records).toBeGreaterThanOrEqual(enq.waiting_records + leak("not_answered").records);
    expect(quo.now_records).toBeGreaterThanOrEqual(quo.waiting_records);
    expect(quo.now_value ?? 0).toBeGreaterThanOrEqual(quo.waiting_value ?? 0);
  });
});
/** The formatter puts a no-break space before "Cr" and "L". */
const nb = (s: string) => s.replace(/ (Cr|L)\b/g, "\u00a0$1");

describe("the panel: where to look first", () => {
  it("ranks the leaks with money by rupees, then each leak of a count by its records", () => {
    const report = copy();
    report.money_leaks.push({ ...report.money_leaks[0], key: "small", label: "Small", value: 1_000, records: 3 });
    const rows = panelRows(report);
    expect(rows.map((r) => [r.rank, r.key, r.count])).toEqual([
      [1, "lost", false], [2, "small", false],
      [3, "lost_before_quote", true], [4, "not_answered", true],
    ]);
  });
  it("a leak of a count comes last even when it holds the most records", () => {
    const report = copy();
    report.count_leaks[0].records = 10_000;
    expect(panelRows(report).at(-1)?.count).toBe(true);
    expect(panelRows(report)[0].key).toBe("lost");
  });
  it("a leak with no record has no row", () => {
    const report = copy();
    report.money_leaks[0].records = 0;
    expect(panelRows(report).map((r) => r.key)).not.toContain("lost");
  });
  it("splits the bar of each row by its parts, as shares of the row", () => {
    const [lost, , na] = panelRows(copy());
    expect(lost.bar.map((b) => [b.label, Math.round(b.share * 1000) / 10])).toEqual([
      ["Auto parts", 40.5], ["Colleges", 16.2], ["Medical", 28.4], ["No segment", 14.9],
    ]);
    // A count: its bar splits by records, and its words have no rupee.
    expect(na.bar.reduce((n, b) => n + b.share, 0)).toBeCloseTo(1);
    expect(na.figure).toBe("61 enquiries");
    expect(lost.figure).toBe(nb("₹7.4 Cr a year"));
  });
  it("says why in one line, from the figures of the route", () => {
    const report = copy();
    expect(whyLine(report.money_leaks[0])).toBe("Auto parts loses 37% of its quotes by value.");
    expect(whyLine(report.count_leaks[0])).toBe("13% of the enquiries of Auto parts wait with no answer.");
    expect(whyLine({ ...report.count_leaks[0], why: null })).toBeNull();
  });
});

describe("the colours", () => {
  it("a part takes its slot from its key, so a rank changes no colour", () => {
    expect(slotOf("segment:medical")).toBe(hashSlot("segment:medical"));
    expect(slotOf("none")).toBeUndefined();
    expect(slotOf("other")).toBeUndefined();
    const report = copy();
    const before = (mapSpec(report, null).bands as { parts: { slot?: number }[] }[])[0].parts.map((p) => p.slot);
    report.stages[0].parts.reverse();
    const after = (mapSpec(report, null).bands as { parts: { slot?: number }[] }[])[0].parts.map((p) => p.slot);
    expect(after).toEqual([...before].reverse());
  });
});

describe("the canvas", () => {
  it("draws through the one chart renderer, as the kind valueflow", () => {
    const spec = mapSpec(copy(), null);
    expect(spec.type).toBe("valueflow");
    const { option, height } = chartOption(spec, { width: 1080 });
    expect(option.series[0].type).toBe("custom");
    expect(height).toBeGreaterThan(400);
  });
  it("draws a map with no order won, with no quote, and with a loss in another currency", () => {
    const noWon = copy();
    noWon.stages[2] = { ...noWon.stages[2], records: 0, value: 0, parts: [] };
    const noQuote = copy();
    for (const s of noQuote.stages) { s.value = 0; s.parts = s.parts.map((p) => ({ ...p, value: 0 })); }
    noQuote.stages[1].records = 0;
    noQuote.money_leaks = [];
    const dollars = copy();
    dollars.money_leaks[0] = { ...dollars.money_leaks[0], value: 0, parts: dollars.money_leaks[0].parts.map((p) => ({ ...p, value: 0 })) };
    for (const report of [noWon, noQuote, dollars]) {
      const spec = mapSpec(report, null);
      expect(() => chartOption(spec, { width: 1080 })).not.toThrow();
    }
    expect((mapSpec(noWon, null).bands as unknown[]).length).toBe(1);
    expect((mapSpec(noQuote, null).bands as unknown[]).length).toBe(0);
    const lost = (mapSpec(dollars, null).leaks as { label: string; count?: boolean; lines: string[] }[])
      .find((l) => l.label === "Quotes lost");
    expect(lost).toMatchObject({ count: true, lines: ["104 quotes"] });
  });
  it("a leak of a count draws no band, and a leak with money draws its parts", () => {
    const leaks = mapSpec(copy(), null).leaks as { label: string; count?: boolean; parts?: unknown[] }[];
    expect(leaks.find((l) => l.label === "Enquiries not answered")).toMatchObject({ count: true });
    expect(leaks.find((l) => l.label === "Enquiries not answered")?.parts).toBeUndefined();
    expect(leaks.find((l) => l.label === "Quotes lost")?.parts).toHaveLength(4);
  });
  it("the stages of the books stand grey, with one line and no figure", () => {
    const stages = mapSpec(copy(), null).stages as { label: string; grey?: boolean; value: number; lines: string[] }[];
    expect(stages.slice(3).map((s) => [s.label, s.grey, s.value])).toEqual([
      ["Invoiced", true, 0], ["Cash in", true, 0], ["Kept", true, 0]]);
    expect(stages[3].lines).toEqual([LATER_LINE]);
    expect(stages.slice(0, 3).every((s) => !s.grey)).toBe(true);
  });
  it("a picked stage stays, and the others fade", () => {
    const stages = mapSpec(copy(), { kind: "stage", key: "quotes" }).stages as { fade?: boolean }[];
    expect(stages.slice(0, 3).map((s) => s.fade)).toEqual([true, false, true]);
  });
  it("a click on the canvas reaches the pick through the chart's own index", () => {
    const report = copy();
    const index = pickedIndex(mapSpec(report, null), { componentType: "series", dataIndex: 6 });
    expect(index).toBe(6);
    expect(pickOf(report, index!)).toEqual({ kind: "leak", key: "lost" });
  });
  it("a click picks a stage or a leak, and a grey stage picks nothing", () => {
    const report = copy();
    expect(pickOf(report, 1)).toEqual({ kind: "stage", key: "quotes" });
    expect(pickOf(report, 3)).toBeNull();
    expect(pickOf(report, 6)).toEqual({ kind: "leak", key: "lost" });
    expect(pickOf(report, 7)).toEqual({ kind: "leak", key: "not_answered" });
  });
  it("each stage says its money a year, what is open now and its median days, each with its noun", () => {
    const report = copy();
    expect(stageLines(report.stages[0], report)).toEqual(
      [nb("₹18.4 Cr a year"), "412 enquiries", "now 131 open with no quote", "median 3 days here"]);
    expect(stageLines(report.stages[1], report)).toEqual(
      [nb("₹18.4 Cr a year"), "236 quotes", nb("now ₹3.3 Cr open"), "median 40 days here"]);
    // "Waiting" has one meaning nowhere: "now" holds the ones not answered too.
    for (const s of report.stages) expect(stageLines(s, report).join(" ")).not.toMatch(/wait/);
    report.stages[0].median_days = null;
    expect(stageLines(report.stages[0], report)).toHaveLength(3);
    expect(stageLines(report.stages[2], report)).toEqual([nb("₹7.9 Cr a year"), "88 orders"]);
    expect(stageLines(report.stages[1], report, "international")[0]).toBe("₹184M a year");
  });
  it("the head of a stage on the canvas has the short words, and the panel the whole line", () => {
    const report = copy();
    const heads = (mapSpec(report, null).stages as { lines: string[] }[]).map((s) => s.lines);
    expect(heads[0]).toEqual([nb("₹18.4 Cr a year"), "412 enquiries", "now 131 open", "median 3 days here"]);
    expect(heads[1]).toEqual([nb("₹18.4 Cr a year"), "236 quotes", nb("now ₹3.3 Cr open"), "median 40 days here"]);
    expect(stagePanel(report, "enquiries").sub).toContain("now 131 open with no quote");
    expect(phoneStages(report)[0].lines).toContain("now 131 open with no quote");
  });
});

describe("the stage panel", () => {
  it("says where the stage leaks and what moves it", () => {
    const p = stagePanel(copy(), "quotes");
    expect(p.title).toBe("Quotes");
    expect(p.leaks.map((l) => l.label)).toEqual([
      "Quotes lost: Price", "Quotes lost: No decision", "Quotes lost: Not recorded"]);
    expect(p.moves[0]).toBe("37% of quotes (by count) reach orders won.");
    expect(p.moves[1]).toBe("The median time to orders won is 40 days, over 61 records.");
  });
  it("the rate of Enquiries counts enquiries, never the quotes of their deals", () => {
    // 236 quotes came from 220 enquiries: the rate is 220 / 412, not 236 / 412.
    expect(stagePanel(copy(), "enquiries").moves[0]).toBe("53% of enquiries (by count) reach quotes.");
  });
  it("says what became of the records of the stage, and the figures add up", () => {
    const report = copy();
    expect(stagePanel(report, "enquiries").fate).toBe(
      "Of 412 enquiries: 220 went on to a quote, 61 not answered, 77 lost before a quote, 54 still open.");
    // "Still open" claims no answer: a lead of the last 3 days that nobody answered is in it too.
    expect(stagePanel(report, "enquiries").fate).not.toMatch(/answered and/);
    expect(fateLine(report, report.stages[1])).toBe(nb("Of 236 quotes: 88 won, 104 lost, 44 still open (₹3.1 Cr)."));
    expect(stagePanel(report, "won").fate).toBeNull();
  });
  it("says so when too few dates give a median", () => {
    const report = copy();
    report.stages[1].median_days = null;
    expect(stagePanel(report, "quotes").moves[1]).toMatch(/^Too few records/);
  });
});

describe("the phone", () => {
  it("draws the stages as a list, the books grey", () => {
    const rows = phoneStages(copy());
    expect(rows.map((r) => [r.label, r.grey])).toEqual([
      ["Enquiries", false], ["Quotes", false], ["Orders won", false],
      ["Invoiced", true], ["Cash in", true], ["Kept", true],
    ]);
    expect(rows[1].figure).toBe(nb("₹18.4 Cr"));
    expect(rows[2].share).toBeCloseTo(79 / 184);
    expect(rows[0].leaks).toEqual([
      { text: "Enquiries not answered 61 enquiries", count: true },
      { text: "Lost before a quote 77 enquiries", count: true },
    ]);
    expect(rows[1].leaks).toEqual([{ text: nb("Quotes lost ₹7.4 Cr a year"), count: false }]);
    expect(rows[3]).toMatchObject({ figure: "", lines: [LATER_LINE], leaks: [] });
  });
});

describe("the words", () => {
  it("the strip names the stretch and its biggest leak", () => {
    expect(stripLine(copy())).toBe(nb(
      "412 enquiries became ₹7.9 Cr of orders won. The biggest leak is quotes lost: ₹7.4 Cr a year."));
  });
  it("the notes name each rule that shapes a figure", () => {
    const notes = mapNotes(copy());
    expect(notes[0]).toMatch(/^Every enquiry and deal/);
    expect(notes.some((n) => n.startsWith("Discounts do not show"))).toBe(true);
    expect(notes.some((n) => n.startsWith("12 records have no entry date"))).toBe(true);
    expect(notes.some((n) => n.includes("converted lead"))).toBe(false);
    // Both ways the rule of "not answered" can read wrong are named.
    expect(notes).toContain("Two cases can read wrong. A reply by mail or a call that nobody logged in the CRM "
      + "counts as no answer. A task that an import or a workflow made counts as an answer.");
    expect(mapNotes({ ...copy(), converted_apart: 2 })).toContain(
      "2 converted leads count as their deals, because no deal names them.");
    const mine = { ...copy(), scope: "owner" as const, discounts_known: true, undated: 0 };
    expect(mapNotes(mine)[0]).toBe("Only the enquiries you own, with each of their deals.");
    expect(mapNotes(mine).some((n) => n.startsWith("Discounts"))).toBe(false);
  });
  it("the split by team names the owner of the enquiry", () => {
    expect(mapNotes(copy()).some((n) => n.startsWith("Team is"))).toBe(false);
    expect(mapNotes({ ...copy(), split: "team" })).toContain(
      "Team is the owner of the enquiry. A deal counts in the part of its enquiry, also when another person owns the deal.");
  });
  it("a new leak, scope or split opens a new list of records", () => {
    const keys = new Set([
      recordsKey("lost", false, "segment"), recordsKey("not_answered", false, "segment"),
      recordsKey("lost", true, "segment"), recordsKey("lost", false, "team"),
    ]);
    expect(keys.size).toBe(4);
    expect(recordsKey("lost", true, "segment")).toBe(recordsKey("lost", true, "segment"));
    expect(recordsEmpty(true)).toMatch(/Only mine/);
    expect(recordsEmpty(false)).toMatch(/^No record/);
  });
  it("a page turn keeps the old rows, busy, and only the first read shows a skeleton", () => {
    const one = { total: 60, page: 1, page_size: 50, rows: [] };
    expect(recordsView({ key: "", data: null, failed: false }, "lost|1")).toEqual({ kind: "first" });
    expect(recordsView({ key: "lost|1", data: one, failed: false }, "lost|1")).toEqual({ kind: "list", data: one, busy: false });
    // Next: the read of page 2 runs, and page 1 stays on screen.
    expect(recordsView({ key: "lost|1", data: one, failed: false }, "lost|2")).toEqual({ kind: "list", data: one, busy: true });
    // A failed read keeps the old rows, under its alert.
    expect(recordsView({ key: "lost|2", data: one, failed: true }, "lost|2")).toEqual({ kind: "failed", data: one });
    expect(recordsView({ key: "lost|1", data: null, failed: true }, "lost|1")).toEqual({ kind: "failed", data: null });
    expect(pagerText(2, 60, 50, "busy")).toBe("Reading page 2 of 2");
    expect(pagerText(2, 60, 50, "here")).toBe("Page 2 of 2");
    expect(pagerText(2, 60, 50, "failed")).toBe("Page 2 of 2 did not load");
  });
  it("Ask Mira names the leak, its figure and its period", () => {
    expect(askText(copy(), "lost")).toBe(nb(
      'In our sales flow, "Quotes lost" is ₹7.4 Cr a year over the last 12 months (2025-12-13 to 2026-12-12). '
      + "Auto parts loses 37% of its quotes by value. Look at these records in the CRM and tell me why they leak, and what to do first."));
    expect(askText(copy(), "nothing")).toBe("");
  });
  it("each refusal says what it means", () => {
    expect(mapError(404)).toMatch(/not on/);
    expect(mapError(403)).toMatch(/cannot open the CRM/);
    expect(mapError(409)).toMatch(/Mirror CRM/);
    // The product name comes from the brand seam, never a literal word.
    expect(mapError(409)).toContain(`a CRM that ${productName()} runs`);
    expect(mapError(500)).toBe("The map did not load. Try again.");
  });
});

describe("one section, two places (MAP-10, D283)", () => {
  const SRC = fileURLToPath(new URL("../../../", import.meta.url));
  const files = (readdirSync(SRC, { recursive: true }) as string[])
    .map((f) => f.replace(/\\/g, "/"))
    .filter((f) => /\.tsx?$/.test(f) && !/\.test\.tsx?$/.test(f));
  const holding = (re: RegExp) => files.filter((f) => re.test(readFileSync(join(SRC, f), "utf8"))).sort();

  it("one file reads the stretch, and one file calls that read", () => {
    expect(holding(/["'`](\/api\/crm)?\/reports\/company-map\b/)).toEqual(["app/company-map/lib/api.ts"]);
    expect(holding(/\bgetCompanyMap\(/)).toEqual(["app/company-map/components/CompanyMap.tsx", "app/company-map/lib/api.ts"]);
  });
  it("one file draws the stretch, and both places use its component", () => {
    expect(holding(/\bmapSpec\(/)).toEqual(["app/company-map/components/CompanyMap.tsx", "app/company-map/lib/companyMap.ts"]);
    expect(holding(/<SalesStretch\b/)).toEqual(["app/company-map/components/CompanyMap.tsx", "app/crm/page.tsx"]);
  });
  it("a stage of the map opens the CRM with the same split and owner filter", () => {
    const split = "channel" as const;
    const href = salesMapHref({ split, mine: true, pick: { kind: "stage", key: "quotes" } });
    const view = parseView(new URLSearchParams(href.split("?")[1]));
    expect(view.tab).toBe("sales-map");
    expect(view.stretch).toEqual({ split, mine: true, pick: { kind: "stage", key: "quotes" } });
    expect(`/crm?${serializeView(view)}`).toBe(href);
    const map = readFileSync(join(SRC, "app/company-map/components/CompanyMap.tsx"), "utf8");
    expect(map).toContain('if (view.pick?.kind === "stage") return router.push(salesMapHref(view));');
  });
  it("the address holds no default, keeps other parameters and drops a wrong value", () => {
    const params = new URLSearchParams("tab=sales-map&split=rubbish&stage=nope&x=1");
    expect(parseStretch(params)).toEqual(STRETCH_START);
    writeStretch(params, STRETCH_START);
    expect(params.toString()).toBe("tab=sales-map&x=1");
  });
  it("another tab drops what the map showed", () => {
    const view = parseView(new URLSearchParams("tab=sales-map&mine=1"));
    expect(serializeView(selectTab(view, "leads"))).not.toContain("mine");
    expect(serializeView(selectTab(view, "leads"))).toBe("tab=leads");
  });
  it("the tab and its row show only while the gateway gives the map", () => {
    const page = readFileSync(join(SRC, "app/crm/page.tsx"), "utf8");
    expect(page).toContain('view.tab === "sales-map" && salesMapRead.on ? (');
    expect(page.match(/salesMap=\{salesMapRead\.on\}/g)).toHaveLength(2);
    expect(page).toContain('useSalesMapRead(ctx.mode !== "mirror")');
    expect(page).toContain('view.tab === "sales-map" ? (');
    // A panel below the map comes into view, in the order of the DOM, and its list reads again with the map.
    const map = readFileSync(join(SRC, "app/company-map/components/CompanyMap.tsx"), "utf8");
    expect(map).not.toContain("order-first");
    expect(map).toContain('panel.scrollIntoView({ block: "start" })');
    expect(map).toContain("ref={panel}");
    expect(map).toContain("if (before === key) return;");
    expect(map).toContain('getComputedStyle(panel.parentElement).flexDirection !== "column") return;');
    expect(map).toContain("[row.key, report, mine, page, want]");
    expect(map).toContain("if (inCrm) pushOnPlainClick(e, recordHref(r));");
    // A Refresh, and a write of the assistant, read the open map again.
    expect(page).toContain('else if (view.tab === "sales-map") invalidate(MAP_KEYS);');
    expect(mapKey("team", true).startsWith(MAP_KEYS)).toBe(true);
    expect(page).toContain('const salesMapGone = view.tab === "sales-map" && salesMapRead.settled && !salesMapRead.on;');
  });
});
