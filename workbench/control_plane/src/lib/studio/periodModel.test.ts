/**
 * STU-LY-7b fence: the strict period of a dashboard (task 3353) and the link from a tile to its list.
 *
 * Mutation 1: let `dashboardPeriod` take the field of the first tile only. "a mixed-field dashboard has no period" turns red.
 * Mutation 2: drop the upper bound of `periodRange`. "a lower AND an upper bound" turns red.
 * Mutation 3: compute the day in UTC, not in the zone. "the day of the member, at a zone boundary" turns red.
 * Mutation 4: let `dashboardPeriod` skip the MAX_FILTERS room check. "a source with no room" turns red.
 * Mutation 5: let `drawnViews` count a later tab or the side view. "a list in a later tab or a side panel" turns red.
 * Mutation 6: drop `splitsField` from `dashboardPeriod`. "a group by the datetime period field" turns red.
 * Mutation 7: let `readObject` ignore the declared object. "a declared object that is not the read one" turns red.
 * Mutation 8: go back to one offset in `localMidnight`. "a midnight that does not exist" turns red.
 * Mutation 9: let `tileListFilter` take an own condition that is not in the tile. "an own condition outside the tile" turns red.
 * Mutation 10: drop the MAX_FILTERS check of `tileListFilter`. "a join over MAX_FILTERS" turns red.
 */
import { describe, expect, it } from "vitest";

import {
  PERIODS, clearedTile, dashboardPeriod, drawnViews, isPeriod, periodFieldsOf, periodNode, periodRange, periodWords, readObject, tileListFilter,
  tileTarget, withPeriod, withTileLink, type PeriodField, type PeriodFilter,
} from "./periodModel";
import { encodePageState, decodePageState, EMPTY_PAGE_STATE } from "./pageState";
import { MAX_FILTERS } from "./viewBlocks";

const visit: PeriodField[] = [
  { key: "name", type: "text", hot: true },
  { key: "visited", type: "date", label: "Visit date", hot: true },
  { key: "created", type: "datetime", label: "Created", hot: true },
];
const claim: PeriodField[] = [{ key: "created", type: "datetime", label: "Created", hot: true }, { key: "paid", type: "date", hot: true }];
const note: PeriodField[] = [{ key: "body", type: "text", hot: true }];

describe("periods", () => {
  it("names all time, 7, 30 and 90 days, and words each one", () => {
    expect(PERIODS.map((p) => p.id)).toEqual(["all", "7d", "30d", "90d"]);
    expect(isPeriod("30d")).toBe(true);
    expect(isPeriod("1y")).toBe(false);
    expect(periodWords("7d")).toBe("the last 7 days");
    expect(periodWords("all")).toBeNull();
    expect(periodWords("1y")).toBeNull();
  });
});

describe("periodFieldsOf", () => {
  it("keeps the hot date and datetime fields of one value, in order", () => {
    expect(periodFieldsOf(visit).map((f) => f.key)).toEqual(["visited", "created"]);
  });
  it("skips a field that is not hot, a field of many values and a lines relation", () => {
    expect(periodFieldsOf([{ key: "d", type: "date" }, { key: "m", type: "date", hot: true, many: true }, { key: "l", type: "date", hot: true, lines: "x" }])).toEqual([]);
    expect(periodFieldsOf(null)).toEqual([]);
  });
});

describe("dashboardPeriod (rule 1 and rule 6)", () => {
  it("takes the one field that every stat, chart and the worklist share, with its label", () => {
    expect(dashboardPeriod([
      { block: "stat", fields: visit, filters: 0 }, { block: "chart", fields: claim, filters: 1 }, { block: "table", fields: claim, filters: 0 },
    ])).toEqual({ key: "created", label: "Created" });
  });
  it("a mixed-field dashboard has no period: each tile has a date field, but no field is on all of them", () => {
    expect(dashboardPeriod([
      { block: "stat", fields: [{ key: "visited", type: "date", hot: true }], filters: 0 },
      { block: "stat", fields: [{ key: "paid", type: "date", hot: true }], filters: 0 },
    ])).toBeNull();
  });
  it("has no period when one tile has no date field, or reads nothing", () => {
    expect(dashboardPeriod([{ block: "stat", fields: visit, filters: 0 }, { block: "chart", fields: note, filters: 0 }])).toBeNull();
    expect(dashboardPeriod([{ block: "stat", fields: visit, filters: 0 }, { block: "stat", fields: null, filters: 0 }])).toBeNull();
  });
  it("has no period when the worklist lacks the field of the tiles", () => {
    expect(dashboardPeriod([{ block: "stat", fields: visit, filters: 0 }, { block: "table", fields: note, filters: 0 }])).toBeNull();
  });
  it("has no period with no stat and no chart", () => {
    expect(dashboardPeriod([{ block: "table", fields: visit, filters: 0 }])).toBeNull();
    expect(dashboardPeriod([])).toBeNull();
  });
  it("a source with no room for the two conditions of a period gives no period, so no tile can fail", () => {
    expect(dashboardPeriod([{ block: "stat", fields: visit, filters: MAX_FILTERS - 2 }])).not.toBeNull();
    expect(dashboardPeriod([{ block: "stat", fields: visit, filters: MAX_FILTERS - 1 }])).toBeNull();
    expect(dashboardPeriod([{ block: "stat", fields: visit, filters: 0 }, { block: "table", fields: visit, filters: MAX_FILTERS }])).toBeNull();
  });
});

describe("dashboardPeriod and the buckets of the store (B1)", () => {
  const t = (groupBy: unknown, fields: PeriodField[] = visit) => ({ block: "chart", fields, filters: 0, groupBy });
  it("a group by the datetime period field takes the control away, by day and by month", () => {
    const only: PeriodField[] = [{ key: "created", type: "datetime", label: "Created", hot: true }];
    expect(dashboardPeriod([t({ field: "created", bucket: "day" }, only)])).toBeNull();
    expect(dashboardPeriod([t({ field: "created" }, only)])).toBeNull();
    expect(dashboardPeriod([t({ field: "created", bucket: "month" }, only)])).toBeNull();
  });
  it("a group by a date period field by day keeps the control: a date bucket is a whole calendar day", () => {
    expect(dashboardPeriod([t({ field: "visited", bucket: "day" })])).toEqual({ key: "visited", label: "Visit date" });
  });
  it("a group by month of a date period field takes that field away: a month is never whole under a period of days", () => {
    // `visited` is out, so the next shared field that no tile splits is taken: `created`, which no tile groups by.
    expect(dashboardPeriod([t({ field: "visited", bucket: "month" })])).toEqual({ key: "created", label: "Created" });
    expect(dashboardPeriod([t({ field: "visited", bucket: "month" }, [visit[1]])])).toBeNull();
  });
  it("a group by another field, or no group, keeps the control", () => {
    expect(dashboardPeriod([t({ field: "name" })])?.key).toBe("visited");
    expect(dashboardPeriod([t(undefined)])?.key).toBe("visited");
  });
  it("two objects that call the shared key by two labels have no control: the screen names one field", () => {
    expect(dashboardPeriod([
      { block: "stat", fields: [{ key: "created", type: "datetime", label: "Created", hot: true }], filters: 0 },
      { block: "stat", fields: [{ key: "created", type: "datetime", label: "Logged", hot: true }], filters: 0 },
    ])).toBeNull();
  });
});

describe("readObject (B2)", () => {
  it("is the object of the source action", () => {
    expect(readObject([null, undefined], "object:visit.aggregate")).toBe("visit");
    expect(readObject(["visit"], "object:visit.list")).toBe("visit");
  });
  it("a declared object that is not the read one gives null", () => {
    expect(readObject(["note"], "object:visit.aggregate")).toBeNull();
    expect(readObject([null, "note"], "object:visit.aggregate")).toBeNull();
  });
  it("a source that is not a list or an aggregate gives null", () => {
    expect(readObject([], "object:visit.get")).toBeNull();
    expect(readObject(["visit"], undefined)).toBeNull();
  });
});

describe("periodRange (rule 2)", () => {
  // 18:00 UTC on 15 November is 23:30 on 15 November in Kolkata.
  const NOW = new Date("2026-11-15T18:00:00Z");
  it("a date field: a lower AND an upper bound, the last 7 calendar days with today included", () => {
    expect(periodRange("d", "date", "7d", NOW, "UTC")).toEqual([
      { field: "d", op: "gte", value: "2026-11-09" }, { field: "d", op: "lte", value: "2026-11-15" },
    ]);
    expect(periodRange("d", "date", "30d", NOW, "UTC")?.[0].value).toBe("2026-10-17");
    expect(periodRange("d", "date", "90d", NOW, "UTC")?.[0].value).toBe("2026-08-18");
  });
  it("a datetime field: two instants, from the local midnight of the first day to the local midnight of tomorrow", () => {
    expect(periodRange("t", "datetime", "7d", NOW, "Asia/Kolkata")).toEqual([
      { field: "t", op: "gte", value: "2026-11-08T18:30:00.000Z" }, { field: "t", op: "lt", value: "2026-11-15T18:30:00.000Z" },
    ]);
  });
  it("the day of the member, at a zone boundary: 01:00 UTC is still yesterday in Los Angeles and already today in Kolkata", () => {
    const at = new Date("2026-11-16T01:00:00Z");
    expect(periodRange("d", "date", "7d", at, "America/Los_Angeles")?.[1].value).toBe("2026-11-15");
    expect(periodRange("d", "date", "7d", at, "Asia/Kolkata")?.[1].value).toBe("2026-11-16");
    expect(periodRange("d", "date", "7d", at, "UTC")?.[1].value).toBe("2026-11-16");
    // Los Angeles is UTC-8 in November: the local midnight of 16 November is 08:00 UTC.
    expect(periodRange("t", "datetime", "7d", at, "America/Los_Angeles")).toEqual([
      { field: "t", op: "gte", value: "2026-11-09T08:00:00.000Z" }, { field: "t", op: "lt", value: "2026-11-16T08:00:00.000Z" },
    ]);
  });
  it("keeps a later record of today and drops a record of tomorrow", () => {
    const [lo, hi] = periodRange("t", "datetime", "7d", NOW, "Asia/Kolkata")!;
    const inside = (iso: string) => iso >= lo.value && iso < hi.value;
    expect(inside("2026-11-15T18:29:59.000Z")).toBe(true); // 23:59:59 today in Kolkata
    expect(inside("2026-11-15T18:30:00.000Z")).toBe(false); // 00:00 tomorrow in Kolkata
    expect(inside("2026-11-08T18:30:00.000Z")).toBe(true); // 00:00 on the first day
    expect(inside("2026-11-08T18:29:59.000Z")).toBe(false);
  });
  it("crosses a change of the clock: each bound is the local midnight of its own day", () => {
    // New York leaves daylight time on 1 November 2026. 27 October starts at 04:00 UTC, 3 November at 05:00 UTC.
    const r = periodRange("t", "datetime", "7d", new Date("2026-11-02T15:00:00Z"), "America/New_York")!;
    expect(r[0].value).toBe("2026-10-27T04:00:00.000Z");
    expect(r[1].value).toBe("2026-11-03T05:00:00.000Z");
  });
  it("a midnight that does not exist: the day starts at the first instant that the clock shows", () => {
    // Havana jumps from 00:00 to 01:00 on 8 March 2026: the day starts at 05:00 UTC, not at 04:00 UTC (7 March).
    expect(periodRange("t", "datetime", "7d", new Date("2026-03-14T17:00:00Z"), "America/Havana")).toEqual([
      { field: "t", op: "gte", value: "2026-03-08T05:00:00.000Z" }, { field: "t", op: "lt", value: "2026-03-15T04:00:00.000Z" },
    ]);
    // Santiago jumps from 00:00 to 01:00 on 6 September 2026.
    expect(periodRange("t", "datetime", "7d", new Date("2026-09-12T15:00:00Z"), "America/Santiago")?.[0].value).toBe("2026-09-06T04:00:00.000Z");
    // The Azores jump from 00:00 to 01:00 on 29 March 2026.
    expect(periodRange("t", "datetime", "7d", new Date("2026-04-04T12:00:00Z"), "Atlantic/Azores")?.[0].value).toBe("2026-03-29T01:00:00.000Z");
  });
  it("all time, an unknown period, a type that is not a date or a bad date add no condition", () => {
    expect(periodRange("d", "date", "all", NOW, "UTC")).toBeNull();
    expect(periodRange("d", "date", undefined, NOW, "UTC")).toBeNull();
    expect(periodRange("d", "date", "8d", NOW, "UTC")).toBeNull();
    expect(periodRange("d", "text", "7d", NOW, "UTC")).toBeNull();
    expect(periodRange("d", "date", "7d", new Date("nope"), "UTC")).toBeNull();
  });
  it("a time zone that the browser does not know falls back to UTC, and never throws", () => {
    expect(periodRange("d", "date", "7d", NOW, "Nowhere/Land")?.[1].value).toBe("2026-11-15");
  });
});

describe("periodNode (rule 3)", () => {
  const conds = periodRange("d", "date", "7d", new Date("2026-11-15T10:00:00Z"), "UTC")!;
  const stat = Object.freeze({ type: "template", props: Object.freeze({ name: "sparkTrend", data: Object.freeze({ label: "Open", target: 10 }), source: Object.freeze({ action: "object:v.aggregate", args: Object.freeze({ filter: Object.freeze([{ field: "s", op: "eq", value: "open" }]) }) }) }) });
  it("appends both conditions to the existing filters and never changes its input", () => {
    const out = periodNode(stat, conds);
    expect(out.props.source.args.filter).toEqual([{ field: "s", op: "eq", value: "open" }, ...conds]);
    expect(stat.props.source.args.filter).toHaveLength(1);
    expect(out).not.toBe(stat);
  });
  it("marks a stat as cut, so it draws no trend and no target", () => {
    expect(periodNode(stat, conds).props.data).toEqual({ label: "Open", target: 10, period: true });
    expect((stat.props.data as Record<string, unknown>).period).toBeUndefined();
  });
  it("leaves the data of a chart as it is", () => {
    const chart = { props: { name: "chart", data: { type: "bar" }, source: { action: "object:v.aggregate" } } };
    expect(periodNode(chart, conds).props.data).toEqual({ type: "bar" });
  });
  it("returns the node itself for no conditions or no source", () => {
    expect(periodNode(stat, null)).toBe(stat);
    expect(periodNode(stat, [])).toBe(stat);
    const none = { props: { title: "x" } };
    expect(periodNode(none, conds)).toBe(none);
  });
});

describe("withPeriod and the URL", () => {
  it("sets a period, and takes the key away for all time or an unknown one", () => {
    expect(withPeriod(EMPTY_PAGE_STATE, "30d").period).toBe("30d");
    expect(withPeriod({ ...EMPTY_PAGE_STATE, period: "30d" }, "all").period).toBeUndefined();
    expect(withPeriod(EMPTY_PAGE_STATE, "1y").period).toBeUndefined();
  });
  it("keeps the period through the URL, and drops a value that is not a period", () => {
    const q = encodePageState(withPeriod(EMPTY_PAGE_STATE, "7d"));
    expect(q).toContain("period=7d");
    expect(decodePageState(q).period).toBe("7d");
    expect(decodePageState("period=1y").period).toBeUndefined();
  });
});

describe("drawnViews and tileTarget (rule 4)", () => {
  const page = (o: Partial<Parameters<typeof drawnViews>[0]>): Parameters<typeof drawnViews>[0] => ({ layout: null, regions: {}, cells: [], tabs: [], ...o });
  it("a list in a later tab or a side panel does not count", () => {
    expect(drawnViews(page({ tabs: [{ id: "a", title: "A", cells: [{ view: "stat", span: 1 }] }, { id: "b", title: "B", cells: [{ view: "all", span: 1 }] }] }))).toEqual(["stat"]);
    expect(drawnViews(page({ cells: [{ view: "form", span: 1 }] }))).toEqual(["form"]);
  });
  it("a table workspace and a board draw their main view, and a dashboard draws no full list", () => {
    expect(drawnViews(page({ layout: "table_workspace", regions: { main: ["all"] } }))).toEqual(["all"]);
    expect(drawnViews(page({ layout: "board", regions: { main: ["pipe"] } }))).toEqual(["pipe"]);
    expect(drawnViews(page({ layout: "dashboard", regions: { kpis: ["k"], worklist: ["all"] } }))).toEqual([]);
  });

  const views = [{ id: "open", block: "stat" }, { id: "all", block: "table" }, { id: "pipe", block: "board" }, { id: "rep", block: "chart" }];
  const objectOf = (id: string) => (id === "pipe" || id === "all" || id === "open" || id === "rep" ? "visit" : null);
  const pages = [{ id: "home", viewIds: ["open", "rep"] }, { id: "list", viewIds: ["all"] }, { id: "board", viewIds: ["pipe"] }];
  it("gives the first other page that holds a table or a board of the object", () => {
    expect(tileTarget(pages, views, objectOf, "home", "visit")).toBe("list");
  });
  it("never returns the page it starts from, and gives null for no list or no object", () => {
    expect(tileTarget(pages, views, objectOf, "list", "visit")).toBe("board");
    expect(tileTarget([{ id: "home", viewIds: ["open"] }], views, objectOf, "home", "visit")).toBeNull();
    expect(tileTarget(pages, views, objectOf, "home", null)).toBeNull();
    expect(tileTarget(pages, views, objectOf, "home", "other")).toBeNull();
  });
});

/** STU-LY-7c: the list that a tile opens keeps the filter of the tile and the period (task 5113). */
describe("tileListFilter", () => {
  const open = { field: "status", op: "eq", value: "open" };
  const mine = { field: "owner", op: "eq", value: "asha@example.com" };
  const week: PeriodFilter[] = [{ field: "visited", op: "gte", value: "2026-11-28" }, { field: "visited", op: "lte", value: "2026-12-04" }];
  it("adds the tile filter and then the period", () => {
    expect(tileListFilter([open], week, [])).toEqual([open, ...week]);
    expect(tileListFilter([open], null, [])).toEqual([open]);
    expect(tileListFilter([], null, [])).toEqual([]);
  });
  it("sends an own condition that is in the tile once, whatever its key order", () => {
    expect(tileListFilter([open, mine], week, [{ value: "open", op: "eq", field: "status" }])).toEqual([mine, ...week]);
  });
  it("an own condition outside the tile gives no link", () => {
    expect(tileListFilter([open], week, [mine])).toBeNull();
    expect(tileListFilter([], null, [open])).toBeNull();
  });
  it("a tile filter that cannot resolve (`me` with no email) gives no link", () => {
    expect(tileListFilter(null, week, [])).toBeNull();
  });
  it("a join over MAX_FILTERS gives no link, and a join of exactly MAX_FILTERS keeps it", () => {
    const many = (n: number) => Array.from({ length: n }, (_, i) => ({ field: "title", op: "ne", value: `x${i}` }));
    expect(tileListFilter(many(MAX_FILTERS - 2), week, [])).toHaveLength(MAX_FILTERS);
    expect(tileListFilter(many(MAX_FILTERS - 1), week, [])).toBeNull();
    expect(tileListFilter(many(MAX_FILTERS + 1), null, [])).toBeNull();
    // An own condition counts once: it is in the read, and the tile copy is not sent.
    expect(tileListFilter(many(MAX_FILTERS - 2), week, many(1))).toHaveLength(MAX_FILTERS - 1);
  });
  it("a repeated tile condition counts once", () => {
    expect(tileListFilter([open, open], null, [])).toEqual([open]);
  });
});

describe("withTileLink and clearedTile", () => {
  it("keeps the tile, its page and a period, and no period for all time", () => {
    const s = withTileLink(EMPTY_PAGE_STATE, "open", "home", "7d");
    expect(decodePageState(encodePageState(s))).toMatchObject({ tile: "open", tpage: "home", tperiod: "7d" });
    expect(withTileLink(s, "open", "home", "all").tperiod).toBeUndefined();
    expect(withTileLink(s, "open", "home", null).tperiod).toBeUndefined();
  });
  it("Clear takes the three keys away and keeps the rest", () => {
    const s = clearedTile({ ...withTileLink(EMPTY_PAGE_STATE, "open", "home", "30d"), page: "list", q: "x" });
    expect(s).toEqual({ ...EMPTY_PAGE_STATE, page: "list", q: "x" });
  });
  it("a chart group joins as `bucket` (STU-LY-7c-2), a new link with no group drops it, and Clear takes it away", () => {
    const s = withTileLink(EMPTY_PAGE_STATE, "byst", "home", null, "v.won");
    expect(decodePageState(encodePageState(s))).toMatchObject({ tile: "byst", tpage: "home", bucket: "v.won" });
    expect(withTileLink(s, "byst", "home", null).bucket).toBeUndefined();
    expect(clearedTile({ ...s, page: "list" })).toEqual({ ...EMPTY_PAGE_STATE, page: "list" });
  });
  it("the conditions of a group come last, and count toward MAX_FILTERS", () => {
    const open = { field: "status", op: "eq", value: "open" };
    const won = { field: "stage", op: "eq", value: "won" };
    const p = [{ field: "d", op: "gte" as const, value: "2026-01-01" }, { field: "d", op: "lte" as const, value: "2026-01-07" }];
    expect(tileListFilter([open], p, [], [won])).toEqual([open, ...p, won]);
    const many = Array.from({ length: MAX_FILTERS - 1 }, (_, i) => ({ field: "t", op: "ne", value: `x${i}` }));
    expect(tileListFilter(many, null, [], [won])).toHaveLength(MAX_FILTERS);
    expect(tileListFilter(many, null, [], [won, won, { ...won, value: "lost" }])).toBeNull();
  });
});
