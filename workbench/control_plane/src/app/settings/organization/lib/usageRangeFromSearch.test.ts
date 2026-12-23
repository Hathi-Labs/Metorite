// ORG-USAGE-4b: the Usage tab opens on the week that the link names
// (`launch_surface.md` §12.8).
//
// Mutations (R7), each run on 2026-12-23, then restored:
// (a) `open` in useUsageReport.ts calls `load(null)`. Red: 7 of 229, the reads
//     of a link here.
// (b) The first-open effect of the hook calls `reader.load(null)`. Red: 2 of
//     229, the source fence here and "the default sends no params".
//
// Task 6574, each run on 2026-12-23, then restored with the reverse edit:
// (c) `rangeToday` reads the end day of a chosen range. Red: 2 of 235, one
//     here and one in usageTable.test.ts.
// (d) `refresh` calls `load(wanted.current)` only. Red: 1 of 235.
// (e) `usageTabKey` gives "" for a query with no range. Red: 1 of 235.
// (f) The page keys the tab on `usageTabKey(search, "")`. Red: 1 of 235.
import { readFileSync } from "node:fs";
import { createElement } from "react";
import { renderToStaticMarkup } from "react-dom/server";
import { describe, expect, it } from "vitest";

import UsageTab from "../UsageTab";
import { usageRangeFromSearch, usageTabKey, type UsageReport } from "./usageTable";
import { createUsageReader, type UsageReaderSink } from "./useUsageReport";

const BASE = "/api/admin/usage/members";
const WEEK = { start: "2026-12-14", end: "2026-12-20" };
const WEEK_URL = `${BASE}?start=2026-12-14&end=2026-12-20`;
const NEXT = { start: "2026-12-07", end: "2026-12-13" };
const NEXT_URL = `${BASE}?start=2026-12-07&end=2026-12-13`;
const LINK = "tab=usage&start=2026-12-14&end=2026-12-20";

describe("usageRangeFromSearch", () => {
  it("takes the week of the card's link", () => {
    expect(usageRangeFromSearch(LINK)).toEqual(WEEK);
    expect(usageRangeFromSearch(`?${LINK}`)).toEqual(WEEK);
  });

  it("takes one day, and leaves the length and date-bound rules to the server", () => {
    expect(usageRangeFromSearch("start=2026-12-14&end=2026-12-14")).toEqual({
      start: "2026-12-14",
      end: "2026-12-14",
    });
    expect(usageRangeFromSearch("start=2001-01-01&end=2099-01-01")).toEqual({
      start: "2001-01-01",
      end: "2099-01-01",
    });
  });

  it.each([
    "",
    "tab=usage",
    "tab=usage&start=2026-12-14",
    "tab=usage&end=2026-12-20",
    "start=&end=",
    "start=last&end=week",
    "start=2026-12-14T00:00&end=2026-12-20",
    "start=2026-2-1&end=2026-12-20",
    "start=2025-02-30&end=2025-03-05",
    "start=2026-12-14&end=2026-13-01",
    "start=2026-12-20&end=2026-12-14",
  ])("gives null for %j", (search) => {
    expect(usageRangeFromSearch(search)).toBeNull();
  });
});

function report(start: string, end: string): UsageReport {
  return {
    window: { start, end, days: 7, tz: "Asia/Kolkata" },
    rows: [],
    company: { members: 0, used: 0, questions: 0, credits: "0.0000" },
    rest: { credits: "0.0000" },
    ai: { available: true },
  };
}

/** A reader over a fetch that answers 200, or 422 for a URL in `refused`. */
function harness(refused: string[] = []) {
  const state = { report: null as UsageReport | null, rangeError: "", loading: false };
  const sink: UsageReaderSink = {
    setLoading: (v) => (state.loading = v),
    setReport: (v) => (state.report = v),
    setShownRange: () => {},
    setRangeError: (v) => (state.rangeError = v),
    setError: () => {},
    setClosed: () => {},
  };
  const urls: string[] = [];
  const fetchImpl = (async (url: string) => {
    urls.push(url);
    const bad = refused.includes(url);
    const q = new URL(url, "http://x").searchParams;
    return {
      status: bad ? 422 : 200,
      ok: !bad,
      json: async () =>
        bad
          ? { detail: "'end' is more than 365 days after today" }
          : report(q.get("start") ?? "2026-12-17", q.get("end") ?? "2026-12-23"),
    };
  }) as unknown as typeof fetch;
  return { state, urls, reader: createUsageReader(sink, fetchImpl) };
}

describe("the reads of a link with a range", () => {
  it("the first read is the linked week, with no read of the default first", async () => {
    const { reader, urls, state } = harness();
    await reader.link(usageRangeFromSearch(LINK));
    expect(urls).toEqual([]); // a page open costs no read
    await reader.open();
    await reader.open();
    expect(urls).toEqual([WEEK_URL]);
    expect(state.report?.window.start).toBe(WEEK.start);
  });

  it.each(["tab=usage", "tab=usage&start=2026-12-14", "tab=usage&start=2026-12-20&end=2026-12-14"])(
    "reads the default 7 days with no error text for %j",
    async (search) => {
      const { reader, urls, state } = harness();
      await reader.link(usageRangeFromSearch(search));
      await reader.open();
      expect(urls).toEqual([BASE]);
      expect(state.rangeError).toBe("");
    },
  );

  it("a new range in the query reads it, and the same query does not", async () => {
    const { reader, urls } = harness();
    await reader.link(WEEK);
    await reader.open();
    await reader.link({ ...WEEK });
    await reader.link(NEXT);
    expect(urls).toEqual([WEEK_URL, NEXT_URL]);
  });

  it("a link that comes to an open page with the default on screen reads it", async () => {
    const { reader, urls } = harness();
    await reader.link(null);
    await reader.open();
    await reader.link(WEEK);
    expect(urls).toEqual([BASE, WEEK_URL]);
  });

  it("Last 7 days stays, and does not jump back to the link", async () => {
    const { reader, urls } = harness();
    await reader.link(WEEK);
    await reader.open();
    await reader.setRange(null);
    await reader.link(WEEK); // the query did not change
    await reader.open();
    await reader.refresh();
    expect(urls).toEqual([WEEK_URL, BASE, BASE]);
  });

  it("a query with no range reads nothing, and the week can come back after it", async () => {
    const { reader, urls } = harness();
    await reader.link(WEEK);
    await reader.open();
    await reader.link(null);
    expect(urls).toEqual([WEEK_URL]);
    await reader.link(WEEK);
    expect(urls).toEqual([WEEK_URL, WEEK_URL]);
  });

  it("a range that the server refuses on the first read shows the default and the reason", async () => {
    const { reader, urls, state } = harness([WEEK_URL]);
    await reader.link(WEEK);
    await reader.open();
    expect(urls).toEqual([WEEK_URL, BASE]);
    expect(state.report?.window.start).toBe("2026-12-17");
    expect(state.rangeError).toContain("after today");
    expect(state.loading).toBe(false);
  });

  it("a newer link that lands during a refused first read wins", async () => {
    const { reader, urls, state } = harness([WEEK_URL]);
    await reader.link(WEEK);
    const first = reader.open();
    await reader.link(NEXT);
    await first;
    expect(urls).toEqual([WEEK_URL, NEXT_URL]);
    expect(state.report?.window.start).toBe(NEXT.start);
    expect(state.rangeError).toBe("");
  });

  it("a range that the server refuses over a table keeps that table", async () => {
    const { reader, urls, state } = harness([NEXT_URL]);
    await reader.link(WEEK);
    await reader.open();
    await reader.link(NEXT);
    expect(urls).toEqual([WEEK_URL, NEXT_URL]);
    expect(state.report?.window.start).toBe(WEEK.start);
    expect(state.rangeError).toContain("after today");
  });
});

describe("Try again after a failed first read of a link (task 6574)", () => {
  /** A reader whose answers come from a list, in order. */
  function queued(statuses: number[]) {
    const state = { report: null as UsageReport | null, rangeError: "", error: "" };
    const sink: UsageReaderSink = {
      setLoading: () => {},
      setReport: (v) => (state.report = v),
      setShownRange: () => {},
      setRangeError: (v) => (state.rangeError = v),
      setError: (v) => (state.error = v),
      setClosed: () => {},
    };
    const urls: string[] = [];
    const fetchImpl = (async (url: string) => {
      urls.push(url);
      const status = statuses.shift() ?? 200;
      return {
        status,
        ok: status === 200,
        json: async () =>
          status === 422
            ? { detail: "a range is at most 365 days" }
            : report("2026-12-17", "2026-12-23"),
      };
    }) as unknown as typeof fetch;
    return { state, urls, reader: createUsageReader(sink, fetchImpl) };
  }

  it("a 422 on Try again reads the default 7 days and shows the reason", async () => {
    const { reader, urls, state } = queued([500, 422, 200]);
    await reader.link(WEEK);
    await reader.open();
    expect(state.error).toContain("busy or restarting");
    await reader.refresh();
    expect(urls).toEqual([WEEK_URL, WEEK_URL, BASE]);
    expect(state.report?.window.start).toBe("2026-12-17");
    expect(state.rangeError).toContain("at most 365 days");
    expect(state.error).toBe("");
  });

  it("a 200 on Try again reads the linked week only", async () => {
    const { reader, urls, state } = queued([500, 200]);
    await reader.link(WEEK);
    await reader.open();
    await reader.refresh();
    expect(urls).toEqual([WEEK_URL, WEEK_URL]);
    expect(state.error).toBe("");
    expect(state.rangeError).toBe("");
  });
});

describe("the key of the tab (task 6574)", () => {
  it("changes only when the query names a new good range", () => {
    const first = usageTabKey(LINK, "");
    expect(first).toBe("2026-12-14/2026-12-20");
    expect(usageTabKey("tab=usage", first)).toBe(first);
    expect(usageTabKey("tab=seats", first)).toBe(first);
    expect(usageTabKey("tab=usage&start=2026-12-20&end=2026-12-14", first)).toBe(first);
    expect(usageTabKey("start=2026-12-07&end=2026-12-13", first)).toBe("2026-12-07/2026-12-13");
    expect(usageTabKey("tab=usage", "")).toBe("");
  });

  it("the page keys the tab on the last linked range", () => {
    const page = readFileSync(`${__dirname}/../OrganizationAdmin.tsx`, "utf8");
    expect(page).toContain("const nextUsageKey = usageTabKey(search, usageKey);");
    expect(page).toContain("if (nextUsageKey !== usageKey) setUsageKey(nextUsageKey);");
    expect(page).toContain("key={usageKey}");
  });
});

describe("the inputs of a linked range that ends after today (task 6574)", () => {
  const shown = report("2026-12-21", "2026-12-27");
  const props = {
    report: shown,
    loading: false,
    error: "",
    onRefresh: () => {},
    rangeError: "",
    onRange: () => {},
    now: () => new Date("2026-12-22T10:00:00Z"),
  };

  it("take no day after today in India", () => {
    const html = renderToStaticMarkup(createElement(UsageTab, { ...props, range: WEEK }));
    expect(html.match(/max="2026-12-22"/g)).toHaveLength(2);
  });
});

describe("the hook and the page pass the link to the reader", () => {
  // No DOM runs an effect in this suite, so these two read the source.
  const hook = readFileSync(`${__dirname}/useUsageReport.ts`, "utf8");

  it("the query goes to the reader before the first read", () => {
    const link = hook.indexOf("await reader.link(usageRangeFromSearch(search));");
    const open = hook.indexOf("await reader.open();");
    expect(link).toBeGreaterThan(-1);
    expect(open).toBeGreaterThan(link);
    expect(hook).not.toContain("await reader.load(");
  });

  it("the page gives the hook its query", () => {
    const page = readFileSync(`${__dirname}/../OrganizationAdmin.tsx`, "utf8");
    expect(page).toContain('useUsageReport(canReadUsage, tab === "usage", search)');
  });
});
