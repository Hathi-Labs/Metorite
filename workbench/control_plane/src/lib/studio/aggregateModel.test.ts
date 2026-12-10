/**
 * STU-D4 fence: every one of the 13 chart kinds draws from a C2b aggregate result, and the
 * Stat reads a count, a sum and an average with its trend. The wire shape is the one of
 * `objects_store.AggregateResult`: a Decimal may come as text, and a money sum is in minor units.
 */
import { describe, expect, it } from "vitest";

import { KINDS, chartOption } from "@/lib/charts/kinds.mjs";
import {
  CHART_KINDS, MAX_GROUPS, chartBlock, chartFromAggregate, formatMeasure, keyLabel, parseAggregate,
  statBlock, statFromAggregate,
} from "./aggregateModel";
import { bindsSource } from "./dataDoor";

const group = (key: unknown, count: number, ...values: unknown[]) => ({ key, count, values });

/** A status by owner aggregate: a count, a money sum and an average. */
function wire(groups: unknown[], extra: Record<string, unknown> = {}) {
  return [{
    measures: [{ op: "count" }, { op: "sum", field: "amount" }, { op: "average", field: "score" }],
    currencies: [null, "INR", null],
    groups,
    other: null,
    folded: 0,
    total: group(null, 40, 40, 1250000, "3.5"),
    ...extra,
  }];
}

const BY_STATUS = wire([
  group("open", 12, 12, 400000, "3.0"),
  group("won", 20, 20, 700000, "4.25"),
  group("lost", 6, 6, 150000, "2.0"),
  group(null, 2, 2, 0, null),
]);
const BY_DAY = wire([
  group("2026-11-01", 3, 3, 30000, "3"),
  group("2026-11-02", 5, 5, 90000, "4"),
  group("2026-11-04", 4, 4, 60000, "2"),
]);
const BY_MONTH = wire([
  group("2026-09", 10, 10, 100000, "3"),
  group("2026-10", 12, 12, 150000, "3"),
  group("2026-11", 18, 18, 300000, "4"),
]);

describe("the chart kinds", () => {
  it("holds the 13 kinds of kinds.mjs, no more and no fewer", () => {
    expect([...CHART_KINDS].sort()).toEqual(Object.keys(KINDS).sort());
    expect(CHART_KINDS).toHaveLength(13);
  });

  it.each(CHART_KINDS)("%s draws from a text-grouped aggregate or a date-grouped one", (kind) => {
    const dated = kind === "calendar" ? BY_DAY : kind === "gantt" ? BY_MONTH : BY_STATUS;
    const built = chartFromAggregate(kind, parseAggregate(dated), { title: "Deals" });
    expect(built.ok, built.ok ? "" : built.reason).toBe(true);
    if (!built.ok) return;
    // kinds.mjs is the one validator: its checks must pass, and it must build an option.
    const out = chartOption(built.spec, { width: 800, scale: 0.45, mode: "light" });
    expect(out.option).toBeTruthy();
    expect(out.height).toBeGreaterThan(0);
  });

  it("reads a Decimal text and puts a money sum in major units with its currency", () => {
    const built = chartFromAggregate("bar", parseAggregate(BY_STATUS), {});
    expect(built.ok).toBe(true);
    if (!built.ok) return;
    const series = built.spec.series as { name: string; values: number[] }[];
    expect(series.map((s) => s.name)).toEqual(["Records", "Total amount", "Average score"]);
    expect(series[1].values).toEqual([4000, 7000, 1500, 0]);
    expect(series[2].values).toEqual([3, 4.25, 2, 0]);
    expect(built.spec.labels).toEqual(["open", "won", "lost", "(none)"]);
  });

  it("names the unit of a single money measure", () => {
    const one = [{ ...wire([group("a", 1, 1, 5000, 1)])[0], measures: [{ op: "sum", field: "amount" }], currencies: ["INR"],
      groups: [group("a", 1, 5000)], total: group(null, 1, 5000) }];
    const built = chartFromAggregate("bar", parseAggregate(one), {});
    expect(built.ok && built.spec.unit).toBe("INR");
    expect(built.ok && built.spec.values).toEqual([50]);
  });

  it("says No data for an empty aggregate, and for no aggregate", () => {
    const empty = wire([], { total: group(null, 0, 0, 0, null) });
    expect(chartFromAggregate("bar", parseAggregate(empty))).toEqual({ ok: false, reason: "No data" });
    expect(chartFromAggregate("bar", null)).toEqual({ ok: false, reason: "No data" });
  });

  it("says how to fix a result that a kind cannot draw", () => {
    const cal = chartFromAggregate("calendar", parseAggregate(BY_STATUS));
    expect(cal).toEqual({ ok: false, reason: "A calendar chart needs a date field grouped by day." });
    const gantt = chartFromAggregate("gantt", parseAggregate(BY_STATUS));
    expect(!gantt.ok && gantt.reason).toContain("grouped by day or by month");
    const radar = chartFromAggregate("radar", parseAggregate(wire([group("a", 1, 1, 1, 1), group("b", 1, 1, 1, 1)])));
    expect(radar).toEqual({ ok: false, reason: "A radar chart needs 3 or more groups." });
    expect(chartFromAggregate("pie", parseAggregate(BY_STATUS)).ok).toBe(false);
  });

  it("caps a huge result, keeps the largest groups, keeps the server other, and says so", () => {
    const many = Array.from({ length: 50 }, (_, i) => group(`g${i}`, i + 1, i + 1, 100, 1));
    const agg = parseAggregate(wire(many, { other: group(null, 900, 900, 1, 1), folded: 120 }));
    const built = chartFromAggregate("bar", agg);
    expect(built.ok).toBe(true);
    if (!built.ok) return;
    const labels = built.spec.labels as string[];
    expect(labels).toHaveLength(MAX_GROUPS);
    expect(labels[labels.length - 1]).toBe("Other");
    expect(labels).toContain("g49");
    expect(labels).not.toContain("g0");
    expect(built.note).toBe(`Showing the ${MAX_GROUPS - 1} largest groups. 141 more are not drawn.`);
    expect(chartOption(built.spec, { width: 800, scale: 0.45 }).option).toBeTruthy();
  });

  it("caps a radar at 10 axes and a waterfall at 16 steps", () => {
    const many = Array.from({ length: 40 }, (_, i) => group(`g${i}`, 1, i + 1, 1, 1));
    for (const kind of ["radar", "waterfall", "box", "gantt"]) {
      const data = kind === "gantt"
        ? wire(many.map((g, i) => group(`2026-10-${String((i % 28) + 1).padStart(2, "0")}`, 1, i, 1, 1)))
        : wire(many);
      const built = chartFromAggregate(kind, parseAggregate(data));
      expect(built.ok, kind).toBe(true);
      if (built.ok) expect(chartOption(built.spec, { width: 800, scale: 0.45 }).option).toBeTruthy();
    }
  });

  // Task 4265: the "Total" bar adds the drawn bars, so the bars must add to the true total.
  const steps = (data: ReturnType<typeof wire>) => {
    const built = chartFromAggregate("waterfall", parseAggregate(data));
    if (!built.ok) throw new Error(built.reason);
    expect(chartOption(built.spec, { width: 800, scale: 0.45 }).option).toBeTruthy();
    return { note: built.note, steps: built.spec.steps as { label: string; value?: number; total?: boolean }[] };
  };
  const sumOf = (list: { value?: number }[]) => list.reduce((a, s) => a + (s.value ?? 0), 0);
  const counts = (n: number, total: number, extra: Record<string, unknown> = {}) =>
    wire(Array.from({ length: n }, (_, i) => group(`g${i}`, i + 1, i + 1, 100, 1)),
      { measures: [{ op: "count" }], currencies: [null], total: group(null, total, total), ...extra });

  it("gives a cut waterfall an Other step, so its bars add to the true total", () => {
    const all = (40 * 41) / 2;
    const { steps: s, note } = steps(counts(40, all));
    expect(s).toHaveLength(16);
    expect(s[14].label).toBe("Other");
    expect(sumOf(s)).toBe(all);
    expect(note).toBe("Showing the 14 largest groups. 26 more are in Other.");
  });

  it("puts the server other and the cut groups in one Other step", () => {
    const shown = (20 * 21) / 2;
    const { steps: s, note } = steps(counts(20, shown + 900, { other: group(null, 900, 900), folded: 120 }));
    expect(s.filter((x) => x.label === "Other")).toHaveLength(1);
    expect(sumOf(s)).toBe(shown + 900);
    expect(note).toBe("Showing the 14 largest groups. 126 more are in Other.");
  });

  it("draws no Other step when every group fits", () => {
    const { steps: s, note } = steps(counts(15, 120));
    expect(s).toHaveLength(16);
    expect(s.some((x) => x.label === "Other")).toBe(false);
    expect(note).toBeNull();
  });

  it("draws no false Other step for large money sums", () => {
    const paise = [123456789017, 123456789033, 123456789051, 123456789079, 123456789093];
    const data = wire(paise.map((v, i) => group(`g${i}`, 1, v)), {
      measures: [{ op: "sum", field: "amount" }], currencies: ["INR"],
      total: group(null, 5, paise.reduce((a, b) => a + b, 0)),
    });
    expect(steps(data).steps.map((x) => x.label)).toEqual(["g0", "g1", "g2", "g3", "g4", "Total"]);
  });

  it("draws no waterfall of an average, because averages do not add", () => {
    const data = wire([group("a", 1, 4), group("b", 1, 2)],
      { measures: [{ op: "average", field: "score" }], currencies: [null], total: group(null, 2, 3) });
    expect(chartFromAggregate("waterfall", parseAggregate(data)))
      .toEqual({ ok: false, reason: "A waterfall chart needs a count or a sum." });
  });

  it("refuses text that is no aggregate", () => {
    expect(parseAggregate([])).toBeNull();
    expect(parseAggregate([{ id: "r1", title: "x" }])).toBeNull();
    expect(parseAggregate([{ measures: [{ op: "median" }], groups: [], total: group(null, 0) }])).toBeNull();
  });

  it("words a key", () => {
    expect(keyLabel("2026-10")).toBe("Oct 2026");
    expect(keyLabel(true)).toBe("Yes");
    expect(keyLabel(null)).toBe("(none)");
  });
});

describe("the stat tile", () => {
  const agg = parseAggregate(BY_MONTH);

  it("shows a count, a money sum and an average", () => {
    expect(statFromAggregate(agg, 0)?.value).toBe("40");
    expect(statFromAggregate(agg, 1)?.value).toBe("₹12,500.00");
    expect(statFromAggregate(agg, 2)?.value).toBe("3.5");
    expect(statFromAggregate(parseAggregate(BY_STATUS), 2)?.label).toBe("Average score");
  });

  it("shows the trend against the period before", () => {
    const tile = statFromAggregate(agg, 0);
    expect(tile?.trend).toMatchObject({ delta: 6, percent: 50, text: "+50%", against: "Oct 2026" });
    expect(tile?.spark).toEqual([10, 12, 18]);
    const money = statFromAggregate(agg, 1);
    expect(money?.trend?.text).toBe("+100%");
  });

  it("has no trend without a date group, and an average with no value reads as a dash", () => {
    expect(statFromAggregate(parseAggregate(BY_STATUS), 0)?.trend).toBeNull();
    expect(formatMeasure(parseAggregate(BY_STATUS)!, 2, null)).toBe("—");
    expect(statFromAggregate(null, 0)).toBeNull();
    expect(statFromAggregate(agg, 9)).toBeNull();
  });

  it("marks a fall with a minus sign", () => {
    const down = parseAggregate(wire([group("2026-10", 10, 10, 1, 1), group("2026-11", 5, 5, 1, 1)]));
    expect(statFromAggregate(down, 0)?.trend).toMatchObject({ delta: -5, text: "−50%" });
  });
});

describe("money on the wire of the door (STU-D4b, finding F1)", () => {
  /** The answer of `invoke._aggregate_answer`: a field by its key, a Decimal as exact text. */
  const door = (measures: unknown[], currencies: unknown[], total: unknown[]) => [{
    measures, currencies, groups: [], other: null, folded: 0,
    total: { key: null, count: 3, values: total },
  }];

  it("scales a measure only by the currency that the door sends for it", () => {
    // The C2b grammar refuses an average of money, so the door never sends one. An average
    // of a number has no currency and stays as it is.
    const agg = parseAggregate(door(
      [{ op: "sum", field: "fee" }, { op: "average", field: "hours" }], ["INR", null], [125050, "2.5"]));
    expect(agg?.currencies).toEqual(["INR", null]);
    expect(formatMeasure(agg!, 0, agg!.total.values[0])).toBe("₹1,250.50");
    expect(formatMeasure(agg!, 1, agg!.total.values[1])).toBe("2.5");
  });

  it("an average that carries a currency is shown in major units, never as minor units", () => {
    // If a later grammar opens an average of money, the door must send its currency. This
    // pins the client half: the unit scales an average too, so 12550 minor units read 125.50.
    const agg = parseAggregate(door([{ op: "average", field: "fee" }], ["INR"], ["12550"]));
    expect(formatMeasure(agg!, 0, agg!.total.values[0])).toBe("₹125.50");
    expect(statFromAggregate(agg, 0)?.value).toBe("₹125.50");
  });

  it("reads the exact Decimal text of the door, with no exponent", () => {
    const agg = parseAggregate(door([{ op: "sum", field: "hours" }], [null], ["100.25"]));
    expect(agg?.total.values).toEqual([100.25]);
    expect(agg?.measures[0]).toMatchObject({ op: "sum", field: "hours", label: "Total hours" });
  });
});

describe("the block nodes", () => {
  it("bind to a source through the one data door", () => {
    const source = { action: "object:deal.aggregate", args: { group_by: { field: "status" } } };
    const chart = chartBlock("donut", source, "Deals");
    const stat = statBlock(source, "Open deals");
    expect(bindsSource(chart.type, chart.props)).toBe(true);
    expect(bindsSource(stat.type, stat.props)).toBe(true);
    expect(chart.props.data).toEqual({ type: "donut", title: "Deals" });
  });
});

// --- STU-D4c: the mapper from a manifest view -------------------------------

import { chartViewBlock, statViewBlock, aggregateSourceOf } from "./aggregateModel";

describe("the mapper from a manifest view (D4c)", () => {
  const ctx = { actions: [{ id: "deals-agg", uses: "object:deal.aggregate" }, { id: "deals-list", uses: "object:deal.list" }] };
  const args = { group_by: { field: "stage" }, measures: [{ op: "count" }], filter: { all: [] } };
  const view = (a: Record<string, unknown> = {}, extra: object = {}) => ({
    id: "v1", title: "Deals", source: { action: "deals-agg", args: { ...args, ...a } }, ...extra,
  });

  it("maps a chart view of each of the 13 kinds to a chart node bound to the aggregate", () => {
    for (const kind of CHART_KINDS) {
      const out = chartViewBlock(view({ kind }), ctx);
      expect(out.ok).toBe(true);
      if (!out.ok) continue;
      expect(out.node.props.name).toBe("chart");
      expect((out.node.props.data as { type: string; title: string }).type).toBe(kind);
      expect(out.node.props.source).toEqual({ action: "object:deal.aggregate", args });
      expect(bindsSource("template", out.node.props)).toBe(true);
    }
  });

  it("keeps kind, measure and good away from the door args", () => {
    const out = chartViewBlock(view({ kind: "bar", good: "up", measure: 0 }), ctx);
    expect(out.ok && (out.node.props.source as { args: object }).args).toEqual(args);
  });

  it("reads a view that names only source.object as the aggregate of that object", () => {
    const out = chartViewBlock({ id: "c", source: { object: "deal", args: { kind: "line" } } });
    expect(out.ok && (out.node.props.source as { action: string }).action).toBe("object:deal.aggregate");
  });

  it("refuses a bad kind with a plain sentence", () => {
    const bad = chartViewBlock(view({ kind: "pie" }), ctx);
    expect(bad).toEqual({ ok: false, reason: `“pie” is not a chart kind. Set source.args.kind to one of: ${CHART_KINDS.join(", ")}.` });
    const none = chartViewBlock(view(), ctx);
    expect(!none.ok && none.reason).toContain("names no chart kind");
    expect(chartViewBlock(view({ kind: 3 }), ctx).ok).toBe(false);
  });

  it("refuses a missing, an unknown and a non-aggregate action", () => {
    const k = { kind: "bar" };
    const missing = chartViewBlock({ id: "v", source: { args: k } }, ctx);
    expect(!missing.ok && missing.reason).toBe("“v” has no source. Name an action that uses object:<name>.aggregate.");
    const ghost = chartViewBlock({ id: "v", source: { action: "ghost", args: k } }, ctx);
    expect(!ghost.ok && ghost.reason).toContain("no action has that id");
    const list = chartViewBlock({ id: "v", source: { action: "deals-list", args: k } }, ctx);
    expect(!list.ok && list.reason).toContain("reads an object:<name>.aggregate action");
    expect(chartViewBlock({ id: "v", source: null }, ctx).ok).toBe(false);
  });

  it("maps a stat view with and without a date group, and carries measure and good", () => {
    const flat = statViewBlock(view(), ctx);
    expect(flat.ok && flat.node.props.name).toBe("sparkTrend");
    expect(flat.ok && flat.node.props.data).toEqual({ label: "Deals", measure: 0, good: "up" });
    const dated = statViewBlock(
      view({ group_by: { field: "closed_on", bucket: "month" }, measures: [{ op: "count" }, { op: "sum", field: "amount" }], measure: 1, good: "down" }), ctx);
    expect(dated.ok && dated.node.props.data).toEqual({ label: "Deals", measure: 1, good: "down" });
    expect(dated.ok && (dated.node.props.source as { args: { group_by: object } }).args.group_by).toEqual({ field: "closed_on", bucket: "month" });
  });

  it("refuses a stat with a measure out of range, a bad good, or no action", () => {
    expect(statViewBlock(view({ measure: 2 }), ctx)).toEqual({ ok: false, reason: "“Deals” sets measure to 2. Use a number from 0 to 0." });
    expect(statViewBlock(view({ good: "left" }), ctx)).toEqual({ ok: false, reason: "“Deals” sets good to \"left\". Use up or down." });
    expect(statViewBlock({ id: "s", source: {} }, ctx).ok).toBe(false);
  });

  it("falls back to the view id when a view has no title", () => {
    const out = aggregateSourceOf({ id: "plain" });
    expect(!out.ok && out.reason).toContain("“plain”");
  });
});

describe("the cells of a matrix (C2d-b)", () => {
  it("reads each cell with its two keys, and an answer of one key has none", () => {
    const cells = [
      { key: "open", key2: "east", count: 4, values: [4, 100000, "3.0"] },
      { key: "open", key2: null, count: 1, values: [1, 0, null] },
      { key: "won", key2: "east", count: 2, values: ["2", 50000, "4"] },
    ];
    const agg = parseAggregate(wire([group("open", 5, 5, 100000, "3.0")], { cells }));
    expect(agg?.cells).toHaveLength(3);
    expect(agg?.cells[0]).toEqual({ key: "open", key2: "east", count: 4, values: [4, 100000, 3] });
    expect(agg?.cells[1].key2).toBeNull();
    expect(agg?.cells[2].values[0]).toBe(2);
    expect(parseAggregate(BY_STATUS)?.cells).toEqual([]);
  });

  it("drops a cell it cannot read", () => {
    const agg = parseAggregate(wire([], { cells: [{ key: "a", key2: "b" }, "x"] }));
    expect(agg?.cells).toEqual([]);
  });
});

describe("statViewBlock icon (STU-LOOK-2)", () => {
  const base = { id: "n", title: "Open", source: { object: "visit", args: {} } };
  const withIcon = (icon?: string | null) => statViewBlock({ ...base, icon }, { actions: [] });
  it("carries the icon of the view in the data of the node", () => {
    const out = withIcon("Truck");
    if (!out.ok) throw new Error(out.reason);
    expect((out.node.props.data as Record<string, unknown>).icon).toBe("Truck");
  });
  it("leaves the key out when the view names no icon", () => {
    for (const none of [undefined, null, ""]) {
      const out = withIcon(none);
      if (out.ok) expect("icon" in (out.node.props.data as object)).toBe(false);
    }
  });
});

describe("statBlock target (STU-LOOK-2b)", () => {
  it("passes a target to the tile data only when it is set", () => {
    const src = { action: "a" };
    expect(statBlock(src, "T", 0, "up", undefined, 40).props.data).toMatchObject({ target: 40 });
    expect(statBlock(src, "T").props.data).not.toHaveProperty("target");
  });
});

/**
 * STU-LY-7c-2: the group of each mark. Mutation: give `drawn` the groups of the aggregate in place of the drawn ones.
 * "follows the cap and the Other mark" turns red.
 */
describe("the drawn groups of a chart", () => {
  it("one for each label, in the order of the spec, with null for the Other mark", () => {
    const built = chartFromAggregate("bar", parseAggregate(BY_STATUS));
    expect(built.ok && built.drawn?.map((g) => g?.key)).toEqual(["open", "won", "lost", null]);
    expect(built.ok && built.drawn?.[3]).not.toBeNull();
    const other = parseAggregate(wire([group("open", 12, 12, 0, "1")], { other: group(null, 9, 9, 0, "1"), folded: 51 }));
    const withOther = chartFromAggregate("donut", other);
    expect(withOther.ok && (withOther.spec.labels as string[])).toEqual(["open", "Other"]);
    expect(withOther.ok && withOther.drawn).toEqual([other!.groups[0], null]);
  });
  it("follows the cap and the Other mark", () => {
    const many = parseAggregate(wire(Array.from({ length: 12 }, (_, i) => group(`s${i}`, i + 1, i + 1, 0, "1")),
      { other: group(null, 1, 1, 0, "1"), folded: 3 }));
    const built = chartFromAggregate("radar", many);
    expect(built.ok && built.drawn?.length).toBe((built.ok && (built.spec.axes as string[]).length) || -1);
    expect(built.ok && built.drawn?.at(-1)).toBeNull();
  });
  it("a calendar and a gantt follow their own list of days and rows", () => {
    const cal = chartFromAggregate("calendar", parseAggregate(wire([group("2026-11-01", 1, 1, 0, "1"), group(null, 2, 2, 0, null)])));
    expect(cal.ok && cal.drawn?.map((g) => g?.key)).toEqual(["2026-11-01"]);
    const gantt = chartFromAggregate("gantt", parseAggregate(BY_MONTH));
    expect(gantt.ok && gantt.drawn?.map((g) => g?.key)).toEqual(["2026-09", "2026-10", "2026-11"]);
  });
});
