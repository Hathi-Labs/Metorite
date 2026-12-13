/**
 * The Metorite chart language (WS-47 WAC-10f).
 *
 * R7 fences named here:
 *   • `wac10f-one-palette`: every chart colour is a token of `themes.ts`, or a
 *     `--cat-n` hue lifted for a chart. A drift fails here, not on a phone.
 *   • `wac10f-every-kind-draws`: each kind in `KINDS` builds and draws a PNG.
 *   • `wac10f-spec-refusals`: a bad spec is refused with what to fix.
 */
import { describe, expect, it } from "vitest";
import { THEME } from "@/lib/theme/themes";
import { CAT_HUES, SERIES_SLOTS, hsl, theme, tone } from "./theme.mjs";
import { ChartSpecError, KINDS, chartOption, fmt, isShare } from "./kinds.mjs";
import { classify, handle, renderPng } from "./render.mjs";

const PNG = [0x89, 0x50, 0x4e, 0x47];

/** `hsl(215 85% 61%)` as [215, 85, 61]. */
function parts(token: string): number[] {
  const m = token.match(/hsl\(([\d.]+) ([\d.]+)% ([\d.]+)%\)/);
  if (!m) throw new Error(`not an hsl token: ${token}`);
  return m.slice(1).map(Number);
}
const hex = (token: string) => {
  const [h, s, l] = parts(token);
  return hsl(h, s, l);
};

describe("wac10f-one-palette", () => {
  for (const mode of ["dark", "light"] as const) {
    const c = THEME.colors[mode] as Record<string, string>;
    const t = theme(mode);
    it(`${mode}: the surface and text are the app's tokens`, () => {
      expect(t.card).toBe(hex(c.card));
      expect(t.bg).toBe(hex(c.background));
      expect(t.fg).toBe(hex(c.foreground));
      expect(t.muted).toBe(hex(c.mutedForeground));
    });
    it(`${mode}: each status hue is the app's status token`, () => {
      expect(t.status.green).toBe(hex(c.success));
      expect(t.status.amber).toBe(hex(c.warning));
      expect(t.status.red).toBe(hex(c.destructive));
      expect(t.status.blue).toBe(hex(c.info));
      expect(t.status.violet).toBe(hex(c.violet));
      expect(t.status.gray).toBe(hex(c.mutedForeground));
    });
  }
  it("each series colour is a --cat-n hue", () => {
    const dark = THEME.colors.dark as Record<string, string>;
    for (const slot of SERIES_SLOTS) {
      expect((CAT_HUES as Record<number, number>)[slot]).toBe(parts(dark[`cat-${slot}`])[0]);
    }
  });
  it("a tone names one of statusAccent's six hues, and a status WORD names none", () => {
    // A status word is mapped by statusAccent (web) or whatsapp_cards.hue
    // (WhatsApp) before it reaches a chart: this file holds no second list.
    const t = theme("dark");
    expect(tone(t, "amber")).toBe(t.status.amber);
    expect(tone(t, " Violet ")).toBe(t.status.violet);
    for (const word of ["On hold", "overdue", "In progress", "#ff00ff", "purple"]) expect(tone(t, word)).toBeNull();
  });
});

const SPECS: Record<string, Record<string, unknown>> = {
  bar: { title: "Overdue", labels: ["A", "B"], values: [3, 1], tones: ["red", "amber"] },
  line: { title: "Closed", labels: ["W1", "W2", "W3"], values: [1, 4, 2], unit: "%" },
  area: { title: "Work", labels: ["W1", "W2"], series: [{ name: "Done", values: [1, 2] }, { name: "To do", values: [4, 3] }] },
  donut: { title: "Hours", labels: ["Build", "Meet"], values: [18, 9] },
  progress: { title: "Week", labels: ["Tasks"], values: [23], totals: [30] },
  scatter: { title: "Est vs actual", groups: [{ name: "Ops", points: [[1, 2], [3, 5, 4]] }] },
  heatmap: { title: "Hours", x: ["9a", "10a"], y: ["Mon", "Tue"], values: [[1, 2], [3, 4]] },
  radar: { title: "Vendors", axes: ["Price", "Speed", "Terms"], series: [{ name: "A", values: [8, 6, 9] }], max: 10 },
  box: { title: "Lead time", groups: [{ name: "Ops", values: [2, 3, 5, 8] }] },
  waterfall: { title: "Cash", steps: [{ label: "Open", value: 42 }, { label: "Sales", value: 31 }, { label: "Close", total: true }] },
  funnel: { title: "Pipeline", labels: ["Leads", "Won"], values: [240, 12] },
  calendar: { title: "Streak", days: [["2026-10-01", 3], ["2026-10-02", 0], ["2026-10-05", 7]] },
  gantt: { title: "Plan", today: "2026-10-11", rows: [{ label: "Design", start: "2026-09-01", end: "2026-09-20", progress: 100, status: "green" }] },
};

describe("the app kinds", () => {
  const flow = { type: "sankey", columns: ["Source", "Outcome"],
    nodes: [{ label: "Web", value: 3, column: 0, slot: 0 }, { label: "None", value: 1, column: 0 }, { label: "Won {x}", value: 4, column: 1 }],
    links: [[0, 2, 3], [1, 2, 1]] };
  it("draws a sankey, and the AI is not told about it", async () => {
    expect(Object.keys(KINDS)).not.toContain("sankey");
    const png = renderPng(flow) as Uint8Array;
    expect(png.length).toBeGreaterThan(1000);
    const s = chartOption(flow).option.series[0];
    expect(s.links.map((l: { source: string; target: string; value: number }) => [l.source, l.target, l.value])).toEqual([["0", "2", 3], ["1", "2", 1]]);
    expect(s.links[0].lineStyle.color).toBe(theme("dark").series[0]);
    expect(s.label.formatter({ dataIndex: 2 })).toBe("Won  x  4");
    expect(s.tooltip.formatter({ dataType: "edge", dataIndex: 0 })).toBe("Web \u2192 Won  x : 3");
  });
  it("on a phone the count of a long source stays, and a head has two lines", () => {
    const long = { ...flow, columns: ["Source", "Deal outcome"], nodes: [{ ...flow.nodes[0], label: "Trade show 2026, Mumbai" }, ...flow.nodes.slice(1)],
      links: flow.links };
    const at = (width: number) => chartOption(long, { width, scale: 0.5 }).option;
    expect(at(240).series[0].label.formatter({ dataIndex: 0 })).toMatch(/^Trade .*… 3$/);
    expect(at(700).series[0].label.formatter({ dataIndex: 0 })).toBe("Trade show 2026, Mumbai 3");
    const end = { ...long, nodes: [...long.nodes.slice(0, 2), { label: "In another pipeline", value: 4, column: 1 }] };
    expect(chartOption(end, { width: 240, scale: 0.5 }).option.series[0].label.formatter({ dataIndex: 2 })).toBe("In another\npipeline 4");
    expect(JSON.stringify(at(240).graphic)).toContain("Deal\\noutcome");
    expect(JSON.stringify(at(700).graphic)).toContain("Deal outcome");
  });
  it("refuses a band that goes back, and one of nothing", () => {
    for (const links of [[[2, 0, 1]], [[0, 9, 1]], [[0, 1, 1]], [[0, 2, 0]]]) {
      expect(() => chartOption({ ...flow, links })).toThrow(ChartSpecError);
    }
    expect(() => chartOption({ ...flow, nodes: [{ ...flow.nodes[0], slot: 99 }, flow.nodes[2]] })).toThrow(/palette/);
  });
  // MAP-2 (task 5811): the value flow of the Company map.
  const valueflow = {
    type: "valueflow", labels: ["Medical · 1.4 L", "None · 30K"],
    stages: [
      { label: "Enquiries", lines: ["₹1.7 L a year"], value: 170000 },
      { label: "Quotes", lines: ["₹1.7 L a year"], value: 170000 },
      { label: "Orders won", lines: ["₹1 L a year"], value: 100000 },
      { label: "Invoiced", lines: ["Comes when the books are connected"], value: 0, grey: true },
    ],
    bands: [{ from: 0, parts: [{ value: 140000, slot: 2 }, { value: 30000 }] }, { from: 1, parts: [{ value: 100000, slot: 2 }] }],
    leaks: [
      { at: 0, label: "Not answered", lines: ["2 enquiries"], count: true },
      { at: 1, label: "Lost", lines: ["₹50K a year"], parts: [{ value: 50000, slot: 2 }], estimate: true },
    ],
  };
  it("draws a value flow, and the AI is not told about it", () => {
    expect(Object.keys(KINDS)).not.toContain("valueflow");
    const png = renderPng(valueflow) as Uint8Array;
    expect(png.length).toBeGreaterThan(1000);
    const { option } = chartOption(valueflow);
    const marks = option.series[0].data.map((_d: unknown, i: number) => option.series[0].renderItem({ dataIndex: i }).children);
    // One mark for each stage, the grey one too, and one for each leak.
    expect(marks).toHaveLength(6);
    // The leak with money keeps the colour of its part, and it has a hatch and a dashed edge.
    const lost = marks[5];
    expect(lost.some((e: { style: { decal?: unknown; fill?: string } }) => e.style.decal && e.style.fill?.startsWith("rgba"))).toBe(true);
    expect(lost.some((e: { style: { lineDash?: number[] } }) => Array.isArray(e.style.lineDash))).toBe(true);
    // A leak of a count has no band: a dashed tick and a dot, and no hatch.
    const count = marks[4];
    expect(count.some((e: { style: { decal?: unknown } }) => e.style.decal)).toBe(false);
    expect(count.filter((e: { type: string }) => e.type === "path")).toHaveLength(1);
    // A grey stage has a dashed outline and no fill.
    expect(marks[3][0].style).toMatchObject({ fill: "none" });
  });
  it("refuses a band into a grey stage, and a leak of a grey stage", () => {
    expect(() => chartOption({ ...valueflow, bands: [{ from: 2, parts: [{ value: 1 }] }] })).toThrow(/not grey/);
    expect(() => chartOption({ ...valueflow, leaks: [{ at: 3, label: "x", parts: [] }] })).toThrow(/not grey/);
    expect(() => chartOption({ ...valueflow, labels: ["only one"] })).toThrow(/one label per part/);
  });
  it("caps each head line to its room, so two heads never touch", () => {
    // 656 px: a 1280 window with the sidebar open. The tip still holds each whole line.
    const spec = { ...valueflow, stages: [...valueflow.stages, { label: "Cash in", lines: [], value: 0, grey: true }] };
    const { option } = chartOption(spec, { width: 656 });
    type Text = { type: string; x: number; y: number; style: { align: string; overflow?: string; width?: number; ellipsis?: string; text: string } };
    // The head of a stage: its left-aligned words. The part names stand right-aligned at its left.
    const heads = (i: number) => (option.series[0].renderItem({ dataIndex: i }).children as Text[])
      .filter((e) => e.type === "text" && e.style.align === "left");
    for (let i = 0; i < spec.stages.length; i++) {
      for (const t of heads(i)) {
        expect(t.style).toMatchObject({ overflow: "truncate", ellipsis: "…" });
        // Each later head with a row at the same height starts after this row ends.
        for (let n = i + 1; n < spec.stages.length; n++) {
          const same = heads(n).find((u) => u.y === t.y);
          if (same) expect(t.x + (t.style.width ?? Infinity)).toBeLessThan(same.x);
        }
      }
    }
    // The one line of the books runs on past "Cash in", a grey stage with no line of its own.
    const books = heads(3).find((t) => t.style.text.startsWith("Comes when"))!;
    expect(books.style.width).toBeGreaterThan(heads(3)[0].style.width!);
    expect(books.x + books.style.width!).toBeGreaterThan(heads(4)[0].x);
  });
  it("gives a stage with a fourth line a taller head, and refuses a fifth line", () => {
    const four = { ...valueflow, stages: valueflow.stages.map((s, i) => (i === 0 ? { ...s, lines: ["a", "b", "c", "median 3 days here"] } : s)) };
    expect(chartOption(four, { width: 1080 }).height).toBeGreaterThan(chartOption(valueflow, { width: 1080 }).height);
    const five = { ...valueflow, stages: valueflow.stages.map((s, i) => (i === 0 ? { ...s, lines: ["a", "b", "c", "d", "e"] } : s)) };
    expect(() => chartOption(five)).toThrow();
  });
  it("draws an area with the colours of its screen, straight, with no legend of its own", () => {
    const { option } = chartOption({ type: "area", labels: ["a", "b"], slots: [2, 0], series: [{ name: "x", values: [1, 2] }, { name: "y", values: [0, 1] }] });
    expect(option.series.map((s: { itemStyle: { color: string } }) => s.itemStyle.color)).toEqual([theme("dark").series[2], theme("dark").series[0]]);
    expect([option.series[0].smooth, option.legend, option.xAxis.axisLabel.showMaxLabel]).toEqual([false, undefined, true]);
    const drawn = (labels: string[]) => {
      const { formatter } = chartOption({ type: "area", labels, slots: [1], series: [{ name: "x", values: labels.map(() => 1) }] }).option.xAxis.axisLabel;
      return labels.map((label, at) => formatter(label, at));
    };
    expect(drawn(["29 Nov", "6 Dec", "Now"])).toEqual(["29 Nov", "", "Now"]);
    expect(drawn(["6 Dec", "Now"])).toEqual(["6 Dec", "Now"]);
    expect(() => chartOption({ type: "area", labels: ["a"], slots: [1], series: [{ name: "x", values: [1] }, { name: "y", values: [1] }] })).toThrow(/one value per series/);
  });
});

describe("wac10f-every-kind-draws", () => {
  it("covers every kind the AI is told about", () => {
    expect(Object.keys(SPECS).sort()).toEqual(Object.keys(KINDS).sort());
  });
  for (const [type, spec] of Object.entries(SPECS)) {
    it(`${type} draws a PNG`, () => {
      const png: Buffer = renderPng({ type, ...spec });
      expect([...png.subarray(0, 4)]).toEqual(PNG);
    });
  }
  it("scales every size with the drawing's width", () => {
    const wide = chartOption({ type: "bar", ...SPECS.bar }, { width: 1080 });
    const narrow = chartOption({ type: "bar", ...SPECS.bar }, { width: 540 });
    expect(narrow.height).toBe(Math.round(wide.height / 2));
    expect(narrow.option.title.textStyle.fontSize).toBe(wide.option.title.textStyle.fontSize / 2);
  });
  it("a long label turns the bars sideways", () => {
    const { option } = chartOption({ type: "bar", title: "t", labels: ["A very long project name", "B"], values: [1, 2] });
    expect(option.yAxis.type).toBe("category");
  });
  it("labels a stacked column with its total", () => {
    const { option } = chartOption({ type: "bar", title: "t", labels: ["Q1"], stacked: true,
      series: [{ name: "a", values: [10] }, { name: "b", values: [1] }] });
    const top = option.series[1].label;
    expect(top.formatter({ value: 1, dataIndex: 0 })).toBe("11");
  });
  it("draws a waterfall step as a bar from the old total to the new, below zero too", () => {
    const { option } = chartOption({ type: "waterfall", title: "t", steps: [
      { label: "Open", value: 10 }, { label: "Loss", value: -30 }, { label: "Close", total: true }] });
    expect(option.series[0].data).toEqual([[0, 0, 10], [1, -20, 10], [2, -20, 0]]);
  });
  it("a funnel's share is of its first stage, and a sliver reads <1%", () => {
    const { option } = chartOption({ type: "funnel", title: "t", labels: ["Leads", "Won"], values: [10000, 12] });
    const f = option.series[0].label.formatter;
    expect(f({ name: "Won", value: 12 })).toContain("<1%");
    expect(f({ name: "Leads", value: 10000 })).toContain("100%");
  });
  it("writes short numbers, in lakh and crore by default", () => {
    expect([fmt(999), fmt(1200), fmt(34000), fmt(1250000), fmt(2.345), fmt(-3)])
      .toEqual(["999", "1.2K", "34K", "12.5\u00a0L", "2.35", "\u22123"]);
    expect([fmt(1200, "international"), fmt(34000, "international"), fmt(1500000, "international")])
      .toEqual(["1.2K", "34K", "1.5M"]);
  });
});

describe("wac10f-spec-refusals", () => {
  const refused: [string, Record<string, unknown>, RegExp][] = [
    ["no type", { title: "t" }, /"type" must be one of/],
    ["an unknown type", { type: "pie3d", title: "t" }, /"type" must be one of/],
    ["values that miss a label", { type: "bar", title: "t", labels: ["a", "b"], values: [1] }, /one value per label/],
    ["text for a number", { type: "line", title: "t", labels: ["a"], values: ["lots"] }, /must be a number/],
    ["too many labels", { type: "bar", title: "t", labels: Array(40).fill("a"), values: Array(40).fill(1) }, /1 to 31/],
    ["a donut of nothing", { type: "donut", title: "t", labels: ["a"], values: [0] }, /total above zero/],
    ["a stacked area of one", { type: "area", title: "t", labels: ["a"], series: [{ name: "x", values: [1] }] }, /2 to 6/],
    ["a bad date", { type: "gantt", title: "t", rows: [{ label: "x", start: "soon" }] }, /date like/],
    ["a calendar a century long", { type: "calendar", title: "t", days: [["1926-01-01", 1], ["2026-01-01", 2]] }, /spans at most 400 days/],
    ["a kind from the prototype", { type: "constructor", title: "t" }, /"type" must be one of/],
    ["a stacked area below zero", { type: "area", title: "t", labels: ["a"], series: [{ name: "x", values: [-1] }, { name: "y", values: [1] }] }, /no negative value/],
    ["a date that rolls over", { type: "calendar", title: "t", days: [["2026-02-30", 1]] }, /date like/],
    ["a funnel below zero", { type: "funnel", title: "t", labels: ["a", "b"], values: [5, -1] }, /no negative value/],
    ["an end before its start", { type: "gantt", title: "t", rows: [{ label: "x", start: "2026-10-10", end: "2026-10-01" }] }, /on or after/],
  ];
  for (const [what, spec, says] of refused) {
    it(`refuses ${what}`, () => {
      expect(() => chartOption(spec)).toThrow(ChartSpecError);
      expect(() => chartOption(spec)).toThrow(says);
    });
  }
  it("the child-process door answers each chart, and a bad one with its reason", () => {
    const out = handle(JSON.stringify({ charts: [{ type: "bar", ...SPECS.bar }, { type: "bar", title: "t" }] }));
    expect(out.images[0].png.length).toBeGreaterThan(1000);
    expect(out.images[1].error).toMatch(/"labels" must be a list/);
    expect(handle("not json").error).toMatch(/not JSON/);
  });
  it("a fault inside the engine is a fault, never a spec error for the model", () => {
    expect(classify(new TypeError("boom"))).toEqual({ fault: "TypeError" });
    expect(classify(new ChartSpecError("fix this"))).toEqual({ error: "fix this" });
  });
  it("a live tooltip draws text, never HTML", () => {
    for (const type of Object.keys(SPECS)) {
      const { option } = chartOption({ type, ...SPECS[type] }, { interactive: true });
      expect(option.tooltip.renderMode).toBe("richText");
    }
    const { option } = chartOption({ type: "gantt", ...SPECS.gantt, rows: [{ label: "<img src=x onerror=alert(1)>", start: "2026-09-01" }] }, { interactive: true });
    const text = option.series[0].tooltip.formatter({ value: [0] });
    expect(text).not.toContain("<br");
    expect(text.startsWith("<img")).toBe(true); // drawn as text by richText, not parsed
  });
  it("hostile text stays text", () => {
    const png: Buffer = renderPng({ type: "bar", title: "<script>alert(1)</script>", labels: ["</text><x>"], values: [1] });
    expect([...png.subarray(0, 4)]).toEqual(PNG);
  });
});

// The report's visual review, 2026-10-16: a split in percent drew "100 total"
// in the hole of its donut. A share has no centre. Any other donut shows its
// real total, with its unit.
describe("the donut's centre", () => {
  const centre = (spec: Record<string, unknown>) =>
    (chartOption({ type: "donut", title: "Mix", labels: ["a", "b"], ...spec }).option.graphic as { style?: { text?: string } }[])
      .map((g) => g.style?.text)
      .filter((t) => t !== "Metorite");

  it("draws no total for shares in percent", () => {
    expect(isShare("%")).toBe(true);
    expect(isShare(" % ")).toBe(true);
    expect(centre({ values: [52, 48], unit: "%" })).toEqual([]);
  });

  it("draws the real total with its unit for anything else", () => {
    expect(isShare("h")).toBe(false);
    expect(isShare(undefined)).toBe(false);
    expect(centre({ values: [18, 9], unit: "h" })).toEqual(["27h", "total"]);
    expect(centre({ values: [18, 9] })).toEqual(["27", "total"]);
    expect(centre({ values: [60, 40], center: "hours" })).toEqual(["100", "hours"]);
  });
});

// Owner, 2026-10-19: lakh and crore by default, million and billion by
// choice (whatsapp_assistant_channel.md §13.10). Every place a kind writes a
// number goes through the chart's one formatter, so no "M" survives.
describe("numbering: every number a chart writes follows it", () => {
  const BIG = 13500000; // 1.35 Cr, or 13.5M
  const texts = (o: unknown): string[] => {
    const out: string[] = [];
    const walk = (v: unknown) => {
      if (typeof v === "string") out.push(v);
      else if (Array.isArray(v)) v.forEach(walk);
      else if (v && typeof v === "object") Object.values(v).forEach(walk);
    };
    walk(o);
    return out;
  };

  it("an axis, a bar label, a line's end label and the tooltip", () => {
    for (const type of ["bar", "line"] as const) {
      const spec = { type, title: "t", labels: ["a", "b"], values: [BIG, 1] };
      const indian = chartOption(spec, { interactive: true }).option;
      const intl = chartOption({ ...spec, numbering: "international" }, { interactive: true }).option;
      const axis = (o: typeof indian) => (type === "bar" ? o.yAxis : o.yAxis).axisLabel.formatter;
      expect(axis(indian)(BIG)).toBe("1.35\u00a0Cr");
      expect(axis(intl)(BIG)).toBe("13.5M");
      const label = (o: typeof indian) => (type === "bar" ? o.series[0].label : o.series[0].endLabel).formatter;
      expect(label(indian)({ value: BIG, dataIndex: 0 })).toBe("1.35\u00a0Cr");
      expect(label(intl)({ value: BIG, dataIndex: 0 })).toBe("13.5M");
      expect(indian.tooltip.valueFormatter(BIG)).toBe("1.35\u00a0Cr");
      expect(intl.tooltip.valueFormatter(BIG)).toBe("13.5M");
    }
  });

  it("a donut's total, a progress caption, a waterfall step and a funnel stage", () => {
    const donut = (n?: string) => texts(chartOption({ type: "donut", title: "t", labels: ["a", "b"], values: [BIG, BIG], numbering: n }).option.graphic);
    expect(donut()).toContain("2.7\u00a0Cr");
    expect(donut("international")).toContain("27M");
    const progress = (n?: string) => texts(chartOption({ type: "progress", title: "t", labels: ["a"], values: [250000], totals: [BIG], numbering: n }).option.graphic);
    expect(progress()).toContain("2.5\u00a0L of 1.35\u00a0Cr");
    expect(progress("international")).toContain("250K of 13.5M");
    const funnel = (n?: string) => chartOption({ type: "funnel", title: "t", labels: ["a"], values: [BIG], numbering: n }).option.series[0].label.formatter({ name: "a", value: BIG });
    expect(funnel()).toContain("1.35\u00a0Cr");
    expect(funnel("international")).toContain("13.5M");
  });

  it("the axes of a scatter and a box plot", () => {
    const scatter = chartOption({ type: "scatter", title: "t", groups: [{ name: "g", points: [[1, BIG]] }] }).option;
    expect(scatter.yAxis.axisLabel.formatter(BIG)).toBe("1.35\u00a0Cr");
    const box = chartOption({ type: "box", title: "t", groups: [{ name: "g", values: [1, 2, BIG] }], numbering: "international" }).option;
    expect(box.yAxis.axisLabel.formatter(BIG)).toBe("13.5M");
  });

  it("the viewer's numbering wins over the spec's, and a bad value is the default", () => {
    const spec = { type: "bar", title: "t", labels: ["a"], values: [BIG], numbering: "indian" };
    expect(chartOption(spec, { numbering: "international" }).option.yAxis.axisLabel.formatter(BIG)).toBe("13.5M");
    expect(chartOption({ ...spec, numbering: "roman" }).option.yAxis.axisLabel.formatter(BIG)).toBe("1.35\u00a0Cr");
  });

  it("a PNG reads the spec's numbering, which the server stamps", () => {
    const one = renderPng({ type: "bar", title: "t", labels: ["a"], values: [BIG], numbering: "international" });
    const two = renderPng({ type: "bar", title: "t", labels: ["a"], values: [BIG] });
    expect([...one.subarray(0, 4)]).toEqual(PNG);
    expect(Buffer.compare(one, two)).not.toBe(0);
  });
});
