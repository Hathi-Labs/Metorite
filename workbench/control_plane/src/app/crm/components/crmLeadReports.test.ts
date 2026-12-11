// "Leads by month" and "Which source pays" (CRX 5d, task 6105): the wording and the wiring.
import { readFileSync } from "node:fs";

import { createElement } from "react";
import { renderToStaticMarkup } from "react-dom/server";
import { describe, expect, it } from "vitest";

import { JourneyView } from "./JourneyStrip";
import LeadReports, { MonthsView, SourcesView } from "./LeadReports";
import Reports from "./Reports";
import {
  monthText,
  reportParams,
  reportRecordHref,
  undatedLine,
  usualTime,
  wonText,
  type MonthRow,
  type SourcesReport,
} from "../lib/leadReports";

const read = (rel: string) => readFileSync(new URL(rel, import.meta.url), "utf-8");
const month = (over: Partial<MonthRow> = {}): MonthRow => ({
  month: "2026-10", entered: 9, deals: 4, won: 0, days_to_deal: null, deal_samples: 0, days_to_won: null, won_samples: 0, ...over,
});
const numbers = (leads: number, won_amounts: SourcesReport["total"]["won_amounts"] = []) => ({ leads, deals: 2, won: 1, won_amounts });
const sources = (over: Partial<SourcesReport> = {}): SourcesReport => ({
  date_from: "2026-01-01", date_to: "2026-12-11", zone: "UTC", touch: "first", undated: 2,
  total: numbers(7, [{ currency: "INR", amount: 1500 }, { currency: "USD", amount: 40 }]),
  rows: [
    { key: "value:website", name: "Website", group: false, ...numbers(5, [{ currency: "INR", amount: 1500 }, { currency: "USD", amount: 40 }]) },
    { key: "none", name: "No source", group: false, ...numbers(2) },
  ],
  ...over,
});
const asked = { from: "2026-01-01", to: "2026-12-11", touch: "first" as const };

describe("the words of the two reports", () => {
  it("names a month, and a usual time only with a median", () => {
    expect(monthText("2026-10")).toBe("Oct 2026");
    expect(usualTime(month())).toBeNull();
    expect(usualTime(month({ days_to_deal: 1, days_to_won: 9.5 }))).toBe("Usually 1 day to a deal, 9.5 days to won");
    expect(usualTime(month({ days_to_won: 0 }))).toBe("Usually 0 days to won");
  });
  it("never adds two currencies", () => {
    expect(wonText([{ currency: "INR", amount: 1500 }, { currency: "USD", amount: 40 }])).toBe("₹1,500 + $40");
    expect(wonText([])).toBe("");
  });
  it("says what a record with no date does", () => {
    expect(undatedLine(0, true)).toBeNull();
    expect(undatedLine(1, true)).toBe("1 record has no entry date, so the dates leave it out.");
    expect(undatedLine(2, false)).toBe("2 records have no entry date, so they are in no month.");
  });
  it("sends only a set input, and escapes a source", () => {
    expect(reportParams({ from: "", to: "", touch: "first" })).toBe("?touch=first");
    expect(reportParams({ from: "", to: "" })).toBe("");
    expect(reportParams({ source: "value:a&b=c", page: 1 })).toBe("?source=value%3Aa%26b%3Dc&page=1");
    expect(reportRecordHref({ kind: "deal", id: "a b" })).toBe("/crm?deal=a%20b");
  });
});

describe("the two cards", () => {
  it("draws each month, and a press only on a number above 0", () => {
    const html = renderToStaticMarkup(createElement(MonthsView, {
      report: { date_from: null, date_to: null, zone: "UTC", undated: 1, months: [month()] }, dates: { from: "", to: "" },
    }));
    expect(html).toContain("Oct 2026");
    expect(html).toContain("New leads, Oct 2026: 9. Open the records");
    expect(html).toContain("Became deals, Oct 2026: 4. Open the records");
    expect(html).not.toContain("Won, Oct 2026");
    expect(html).toContain("1 record has no entry date");
  });
  it("draws each source with its money, and the total with no press", () => {
    const html = renderToStaticMarkup(createElement(SourcesView, { report: sources(), asked }));
    expect(html).toContain("₹1,500 + $40");
    expect(html).toContain("New leads, No source: 2. Open the records");
    expect(html).toContain("All sources");
    expect(html).not.toContain("New leads, All sources");
    expect(renderToStaticMarkup(createElement(SourcesView, { report: sources({ rows: [] }), asked }))).toContain(
      "No lead came in during these dates.",
    );
  });
  it("says no word of the trade, and draws no text under 12 px", () => {
    const html = renderToStaticMarkup(createElement(LeadReports));
    expect(html).toContain("Leads by month");
    expect(html).toContain("Which source pays");
    expect(html).not.toMatch(/cohort/i);
    expect(read("./LeadReports.tsx")).not.toMatch(/text-\[(\d|10|11)px\]/);
    // The touch switch waits for an answer that has a touch.
    expect(html).not.toContain("Latest touch");
  });
  it("reads only when a card comes into view", () => {
    const src = read("./LeadReports.tsx");
    expect(src).toContain("useCachedResource<T>(seen ? ");
    expect(src).toContain("setOffered(res.data.touch !== null)");
  });
  it("shows on Reports under the funnel, for an org on the flag only", () => {
    const draw = (leadReports: React.ReactNode) =>
      renderToStaticMarkup(createElement(Reports, {
        reports: null, loading: false, funnelScreen: createElement("i"), leadReports,
      }));
    expect(draw(createElement("b", { "data-x": "" }))).toContain("data-x");
    expect(draw(null)).not.toContain("data-x");
    expect(read("../page.tsx")).toContain("leadReports={leadReportsFlag ? <LeadReports reloadToken={funnelReload} /> : null}");
    expect(read("../lib/useCrmMode.ts")).toContain("useModeBody(enabled)?.cohorts === true");
  });
});

describe("the first touch on the journey strip", () => {
  const item = {
    kind: "stage", half: "lead", stage: "New", gone: false, at: "2026-10-01T09:00:00Z", seconds: 60,
    basis: "recorded", note: null, now: true, outcome: null, lost_reason: null, reopened: false,
  } as const;
  it("shows the cell only when the route sent a touch", () => {
    const draw = (first_touch?: { words: string; at: string | null }) =>
      renderToStaticMarkup(createElement(JourneyView, {
        journey: { lead: null, deal: null, items: [item], first_touch }, entity: "leads",
      }));
    expect(draw({ words: "Contact us form, ads <b>", at: null })).toContain("First touch");
    expect(draw({ words: "Contact us form, ads <b>", at: null })).toContain("ads &lt;b&gt;");
    expect(draw()).not.toContain("First touch");
  });
});
