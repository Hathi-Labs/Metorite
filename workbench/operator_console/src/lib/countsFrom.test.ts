// OPC-8: the line "Counts from …" says it only when an older record is out.

import { describe, expect, it } from "vitest";

import { countsFromLine } from "./countsFrom";
import { consoleQuery, rangeFrom } from "./range";
import { moneyHref } from "./fleet";
import { tabHref } from "./lifecycle";

const NOW = new Date("2026-12-30T06:00:00Z");
const START = { counts_from: "2026-12-29T00:00:00+05:30" };
const line = (orgs: { counts_from?: string | null }[], p = {}) => countsFromLine(orgs, "/money", rangeFrom(p, NOW), NOW);

describe("countsFromLine", () => {
  it("names the day, and its link shows the older records", () => {
    expect(line([START, { counts_from: null }])).toEqual({
      text: "Counts from 29 Dec", link: "Show older", href: "/money?older=1",
    });
  });

  it("says nothing with no start date, also from a Console before the field", () => {
    expect(line([{ counts_from: null }, {}])).toBeNull();
  });

  it("says nothing for a period that begins on or after the start", () => {
    expect(line([START], { range: "custom", from: "2026-12-29", to: "2026-12-30" })).toBeNull();
    expect(line([START], { range: "custom", from: "2026-12-28", to: "2026-12-30" })).not.toBeNull();
  });

  it("names no single day for two start dates", () => {
    expect(line([START, { counts_from: "2026-12-30T00:00:00+05:30" }])?.text).toBe("Counts from each start date");
  });

  it("goes back, and keeps the period both ways", () => {
    const p = { range: "custom", from: "2026-12-01", to: "2026-12-30" };
    expect(line([START], p)?.href).toBe("/money?from=2026-12-01&to=2026-12-30&older=1&range=custom");
    expect(line([START], { ...p, older: "1" })).toEqual({
      text: "Older records counted", link: "Hide older", href: "/money?from=2026-12-01&to=2026-12-30&range=custom",
    });
  });
});

describe("the tabs", () => {
  it("🔴 keeps the tab in the link, and keeps older on a click to another tab", () => {
    const at = countsFromLine([START], "/customers/kite", rangeFrom({}, NOW), NOW, { tab: "usage" });
    expect(at?.href).toBe("/customers/kite?tab=usage&older=1");
    expect(tabHref("kite", "usage", { older: "1" })).toBe("/customers/kite?tab=usage&older=1");
  });
});

describe("older in the address", () => {
  it("reaches the Console only when it is on, and the tabs keep it", () => {
    expect(consoleQuery(rangeFrom({}, NOW))).toBe("days=30");
    const on = rangeFrom({ range: "month", older: "1" }, NOW);
    expect(consoleQuery(on)).toBe("from=2026-12-01&to=2026-12-30&older=true");
    expect(moneyHref(on, "vendor")).toBe("/money?older=1&by=vendor&range=month");
  });
});
