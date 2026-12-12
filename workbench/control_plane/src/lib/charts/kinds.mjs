/**
 * The chart kinds — a SHORT spec in, a full ECharts option out (WAC-10f).
 *
 * The AI writes only the data (`type`, `title`, labels, values). This file
 * adds everything else: the grid, the type, the colour, the labels. That is
 * where the tokens go: a 12-point line is ~54 tokens of spec against ~362 of
 * ECharts option and ~1665 of SVG (measured 2026-10-11).
 *
 * `chartOption` is the ONE validator of a spec, for the web chat and for
 * WhatsApp: each kind checks its own data before it builds.
 * A refusal says what to fix, in words a model can act on.
 *
 * Every size is in units of a 1080-pixel-wide drawing. `scale` maps them to
 * the real width, so the same chart fits a phone image and a chat bubble.
 */
import { alpha, theme, tone } from "./theme.mjs";
import { compactNumber, numberSystem } from "../numberFormat.mjs";

export class ChartSpecError extends Error {}

/** The chart kinds, and the data each one takes. The AI reads this list. */
export const KINDS = {
  bar: 'labels, values (or series), tones, unit, stacked',
  line: 'labels, values (or series: [{name, values}]), unit',
  area: 'labels, series: [{name, values}] (stacked)',
  donut: 'labels, values, tones, center',
  progress: 'labels, values (done), totals',
  scatter: 'groups: [{name, points: [[x, y, size?]]}], x_name, y_name',
  heatmap: 'x: [col], y: [row], values: [[n per col] per row]',
  radar: 'axes, series: [{name, values}], max',
  box: 'groups: [{name, values: [n]}]',
  waterfall: 'steps: [{label, value} | {label, total: true}]',
  funnel: 'labels, values',
  calendar: 'days: [["2026-10-01", n]]',
  gantt: 'rows: [{label, start, end, progress, status}], today',
};

/**
 * The kinds that a SCREEN of the app draws, and that the AI is not told about:
 * their data is the answer of a route, and no model writes it.
 */
export const APP_KINDS = {
  sankey: 'nodes: [{label, value, column, slot?}], links: [[from, to, n]], columns: [head]',
  valueflow: 'stages: [{label, lines, value, grey?, fade?}], bands: [{from, parts: [{value, slot?}]}], '
    + 'leaks: [{at, label, lines, parts, count?, estimate?, tone?}], labels: [text]',
};

const LIMITS = { labels: 31, series: 6, points: 400, rows: 15, cells: 400, days: 400, text: 60, title: 90 };

// ── The checks ──────────────────────────────────────────────────────────────

function fail(msg) { throw new ChartSpecError(msg); }

function text(v, what, max = LIMITS.text, required = true) {
  if (v === undefined || v === null || v === "") {
    if (required) fail(`"${what}" is required`);
    return "";
  }
  if (typeof v !== "string" && typeof v !== "number") fail(`"${what}" must be text`);
  const s = String(v).replace(/\s+/g, " ").trim();
  return s.length > max ? s.slice(0, max - 1) + "…" : s;
}

function num(v, what) {
  const n = typeof v === "string" && v.trim() !== "" ? Number(v) : v;
  if (typeof n !== "number" || !Number.isFinite(n)) fail(`"${what}" must be a number`);
  return /** @type {number} */ (n);
}

function list(v, what, { min = 1, max = LIMITS.labels } = {}) {
  if (!Array.isArray(v) || v.length < min || v.length > max) {
    fail(`"${what}" must be a list of ${min} to ${max}`);
  }
  return /** @type {any[]} */ (v);
}

function nums(v, what, n) {
  const out = list(v, what, { max: LIMITS.points }).map((x, i) => num(x, `${what}[${i}]`));
  if (n !== undefined && out.length !== n) fail(`"${what}" must have one value per label (${n})`);
  return out;
}

function labels(spec, key = "labels") {
  return list(spec[key], key).map((l, i) => text(l, `${key}[${i}]`, 24));
}

/** `values` or `series`, as a list of named series of the labels' length. */
function series(spec, n, { min = 1, max = LIMITS.series } = {}) {
  if (spec.series !== undefined) {
    const ss = list(spec.series, "series", { min, max });
    return ss.map((s, i) => {
      if (!s || typeof s !== "object") fail(`"series[${i}]" must be {name, values}`);
      return { name: text(s.name ?? `Series ${i + 1}`, `series[${i}].name`, 24), values: nums(s.values, `series[${i}].values`, n) };
    });
  }
  if (min > 1) fail(`"series" must hold ${min} or more series`);
  return [{ name: text(spec.name ?? spec.title ?? "", "name", 24, false), values: nums(spec.values, "values", n) }];
}

const DATE = /^\d{4}-\d{2}-\d{2}$/;
function date(v, what) {
  if (typeof v !== "string" || !DATE.test(v) || Number.isNaN(Date.parse(v))
      || new Date(Date.parse(v)).toISOString().slice(0, 10) !== v) fail(`"${what}" must be a date like 2026-10-11`);
  return Date.parse(/** @type {string} */ (v));
}

// ── The look ────────────────────────────────────────────────────────────────

/**
 * @typedef {{ mode?: "dark" | "light", scale?: number, footer?: boolean,
 *   font?: string, interactive?: boolean, animate?: boolean, maxHeight?: number,
 *   numbering?: "indian" | "international", mark?: string }} Opts
 * `font` is the page's own font list (the web chat, where next/font renames
 * Geist). `interactive` adds the tooltip a live chart shows on hover.
 * `maxHeight` is a card's height cap, in pixels (see {@link chartOption}).
 * `numbering` is the viewer's number system. It wins over the spec's own
 * `numbering` field, and with neither a chart draws in lakh and crore.
 * `mark` is the brand word on an image. With none, it is "Metorite".
 */

const DAY = 86400000;
/** A plot's height below its header. Each kind's height is the header
 * (`c.top`, which a missing title shrinks) plus its body, so a chart with no
 * title is shorter by exactly the header it lacks (WAC-10g review). */
const BODY = 610;

/**
 * Short numbers in the chart's number system: 1.2K, 34K, 12.5 L, 1.35 Cr
 * (indian, the default) or 1.2K, 34K, 1.5M, 1.35B (international). The one
 * formatter is `lib/numberFormat.mjs`.
 * @param {number} v
 * @param {unknown} [numbering]
 */
export function fmt(v, numbering) {
  return compactNumber(v, numbering).replace("-", "\u2212"); // one minus sign, the typographic one
}

/**
 * True when a donut's values are SHARES: its unit is a percent sign. Its
 * total is then about 100 by its nature, so the hole draws no total.
 * @param {string | undefined} unit
 */
export function isShare(unit) {
  return String(unit ?? "").trim() === "%";
}

/** Rich-text braces and bars in a label would pick a style, not print. */
const plain = (s) => String(s).replace(/[{}|]/g, " ");

function ctx(spec, opts) {
  const t = { ...theme(opts.mode), ...(opts.font ? { font: opts.font } : {}) };
  const k = opts.scale ?? 1;
  const u = (/** @type {number} */ n) => Math.round(n * k * 10) / 10;
  const unit = text(spec.unit ?? "", "unit", 8, false);
  // The viewer's own preference wins (the web chat passes it). A PNG has no
  // viewer, so it reads the spec, which the server stamps (`numbering`).
  const numbering = numberSystem(opts.numbering ?? spec.numbering);
  const short = (/** @type {number} */ v) => fmt(v, numbering);
  const label = (v) => `${short(v)}${unit}`;
  const axisText = { color: t.muted, fontFamily: t.font, fontSize: u(24) };
  const hasSub = Boolean(spec.subtitle);
  // A chart with no title (the chat's barChart template may omit it) starts
  // its grid near the top instead of under an empty heading.
  const top = spec.title ? (hasSub ? 190 : 150) : 56;
  // The drawing's width in units. It is 1080 when the scale follows the
  // width. The web chat caps the scale (`LiveChart`), so a wide chart is a
  // wider drawing, not a bigger picture.
  const wu = (opts.width ?? 1080) / k;
  return { t, u, unit, label, short, numbering, axisText, top, k, wu };
}

function base(spec, opts, c) {
  return {
    backgroundColor: c.t.card,
    color: c.t.series,
    animation: Boolean(opts.animate),
    textStyle: { fontFamily: c.t.font, color: c.t.fg },
    title: {
      text: text(spec.title, "title", LIMITS.title, false), subtext: text(spec.subtitle ?? "", "subtitle", 120, false),
      left: c.u(56), top: c.u(48), itemGap: c.u(14),
      // A long title ends in "…" before the brand mark, never off the edge.
      textStyle: { fontFamily: c.t.font, fontSize: c.u(40), fontWeight: 600, color: c.t.fg,
        width: c.u(c.wu - 112 - (opts.footer === false ? 0 : 150)), overflow: "truncate" },
      subtextStyle: { fontFamily: c.t.font, fontSize: c.u(25), color: c.t.muted,
        width: c.u(c.wu - 112 - (opts.footer === false ? 0 : 150)), overflow: "truncate" },
    },
    grid: { left: c.u(56), right: c.u(56), top: c.u(c.top), bottom: c.u(72), containLabel: true },
    // The brand mark sits top right, clear of a legend at the foot.
    graphic: opts.footer === false ? [] : [{
      type: "text", right: c.u(56), top: c.u(58),
      style: { text: opts.mark || "Metorite", fill: c.t.faint, fontWeight: 500, fontSize: c.u(22), fontFamily: c.t.font },
    }],
  };
}

const valueAxis = (c, extra = {}) => ({
  type: "value", splitNumber: 4,
  axisLine: { show: false }, axisTick: { show: false },
  splitLine: { lineStyle: { color: c.t.grid, width: c.u(2) } },
  axisLabel: { ...c.axisText, margin: c.u(20), formatter: c.short },
  ...extra,
});

const categoryAxis = (c, data, extra = {}) => ({
  type: "category", data,
  axisLine: { show: false }, axisTick: { show: false },
  axisLabel: { ...c.axisText, margin: c.u(22), hideOverlap: true },
  ...extra,
});

const legend = (c, extra = {}) => ({
  bottom: c.u(28), left: c.u(56), icon: "roundRect", itemWidth: c.u(22), itemHeight: c.u(22), itemGap: c.u(32),
  textStyle: { color: c.t.muted, fontFamily: c.t.font, fontSize: c.u(24) },
  ...extra,
});

const valueLabel = (c, formatter, extra = {}) => ({
  show: true, color: c.t.fg, fontSize: c.u(26), fontWeight: 600, fontFamily: c.t.font, formatter, ...extra,
});

/** The colour of one place in the palette of a chart. */
function slotColour(c, v, what) {
  const i = num(v, what);
  if (!Number.isInteger(i) || !c.t.series[i]) fail(`"${what}" must be a place in the palette, 0 to ${c.t.series.length - 1}`);
  return c.t.series[i];
}

function tones(c, spec, n) {
  if (spec.tones === undefined) return null;
  return list(spec.tones, "tones", { max: n }).map((w) => tone(c.t, w));
}

// ── The kinds ───────────────────────────────────────────────────────────────

const BUILD = {
  bar(spec, opts, c) {
    const ls = labels(spec);
    const ss = series(spec, ls.length);
    const tn = ss.length === 1 ? tones(c, spec, ls.length) : null;
    const long = ls.some((l) => l.length > 10) || ls.length > 8;
    const o = base(spec, opts, c);
    const cat = categoryAxis(c, ls, long ? { inverse: true, axisLabel: { ...c.axisText, color: c.t.fg, margin: c.u(20) } } : {});
    const val = valueAxis(c, long ? { splitLine: { show: false }, axisLabel: { show: false } } : {});
    Object.assign(o, long ? { yAxis: cat, xAxis: val } : { xAxis: cat, yAxis: val });
    const stacked = Boolean(spec.stacked) && ss.length > 1;
    const totals = ls.map((_l, j) => ss.reduce((a, s) => a + s.values[j], 0));
    o.series = ss.map((s, i) => ({
      type: "bar", name: s.name, stack: stacked ? "all" : undefined,
      data: s.values.map((v, j) => ({ value: v, itemStyle: { color: tn?.[j] ?? c.t.series[i] } })),
      barMaxWidth: c.u(ss.length > 1 && !stacked ? 44 : 96), barGap: "20%",
      itemStyle: { borderRadius: long ? [0, c.u(10), c.u(10), 0] : [c.u(12), c.u(12), c.u(4), c.u(4)] },
      label: ss.length === 1 || (stacked && i === ss.length - 1)
        ? valueLabel(c, ({ value, dataIndex }) => c.label(stacked ? totals[dataIndex] : value),
          { position: long ? "right" : "top", distance: c.u(10) })
        : undefined,
    }));
    if (ss.length > 1) { o.legend = legend(c); o.grid.bottom = c.u(110); }
    if (long) o.grid.right = c.u(110);
    // A long bar is a row per label, a fixed step apart: it grows by its rows.
    return { o, h: long ? Math.max(c.top + 410, c.top + 70 + ls.length * 64 + (ss.length > 1 ? 50 : 0)) : c.top + BODY, grows: long };
  },

  line(spec, opts, c) {
    const ls = labels(spec);
    const ss = series(spec, ls.length);
    const o = base(spec, opts, c);
    o.xAxis = categoryAxis(c, ls, { boundaryGap: false });
    o.yAxis = valueAxis(c, { scale: Boolean(spec.from_min) });
    const one = ss.length === 1;
    o.series = ss.map((s, i) => ({
      type: "line", name: s.name, data: s.values, smooth: 0.35,
      symbol: ls.length <= 2 ? "circle" : "none", symbolSize: c.u(14),
      lineStyle: { width: c.u(5), cap: "round" },
      areaStyle: one ? { color: { type: "linear", x: 0, y: 0, x2: 0, y2: 1, colorStops: [
        { offset: 0, color: alpha(c.t.series[i], 0.35) }, { offset: 1, color: alpha(c.t.series[i], 0) }] } } : undefined,
      endLabel: valueLabel(c, ({ value }) => c.label(value), { distance: c.u(12) }),
    }));
    o.grid.right = c.u(130);
    if (!one) { o.legend = legend(c); o.grid.bottom = c.u(110); }
    return { o, h: c.top + BODY };
  },

  area(spec, opts, c) {
    const ls = labels(spec);
    // `slots` (a screen of the app): the colour of each series, by its place in
    // the palette, so the legend of the screen and the chart agree. Then the
    // bands are straight, with a line between two, as each point is a count.
    const slots = spec.slots === undefined ? null
      : list(spec.slots, "slots", { max: c.t.series.length }).map((x, i) => slotColour(c, x, `slots[${i}]`));
    const ss = series(spec, ls.length, { min: slots ? 1 : 2, max: slots ? c.t.series.length : LIMITS.series });
    if (slots && slots.length !== ss.length) fail('"slots" must have one value per series');
    if (ss.some((s) => s.values.some((v) => v < 0))) fail("a stacked area takes no negative value. Use a line");
    const tn = spec.tones !== undefined ? list(spec.tones, "tones", { max: ss.length }).map((w) => tone(c.t, w)) : [];
    const o = base(spec, opts, c);
    o.xAxis = categoryAxis(c, ls, { boundaryGap: false });
    o.yAxis = valueAxis(c);
    o.series = ss.map((s, i) => ({
      type: "line", name: s.name, data: s.values, smooth: slots ? false : 0.4, symbol: "none", stack: "all",
      lineStyle: slots ? { width: c.u(4), color: c.t.card } : { width: 0 },
      areaStyle: { color: alpha(slots?.[i] ?? tn[i] ?? c.t.series[i], 0.85) },
      itemStyle: { color: slots?.[i] ?? tn[i] ?? c.t.series[i] },
    }));
    if (slots) {
      o.grid.right = c.u(40);
      // The last point always has its label: it is the point of now. The one
      // before it would stand against that label, so it has none.
      const near = ls.length > 2 ? ls.length - 2 : -1;
      Object.assign(o.xAxis.axisLabel, {
        showMaxLabel: true, alignMaxLabel: "right", alignMinLabel: "left",
        formatter: (label, at) => (at === near ? "" : label),
      });
    }
    else { o.legend = legend(c); o.grid.bottom = c.u(110); }
    return { o, h: c.top + BODY };
  },

  donut(spec, opts, c) {
    const ls = labels(spec);
    const vs = nums(spec.values, "values", ls.length);
    if (ls.length > 8) fail('a donut takes at most 8 slices. Group the rest as "Other"');
    if (vs.some((v) => v < 0)) fail("a donut takes no negative value");
    const total = vs.reduce((a, v) => a + v, 0);
    if (total <= 0) fail("a donut needs a total above zero");
    const tn = tones(c, spec, ls.length);
    const o = base(spec, opts, c);
    // H is the height DRAWN: under a card's cap the pie is that box's, and the
    // total must sit over its hole, not where an uncapped pie would be.
    const W = c.wu * c.k, H = Math.min((c.top + BODY) * c.k, opts.maxHeight ?? Infinity);
    o.series = [{
      type: "pie", radius: ["50%", "72%"], center: ["31%", "58%"], padAngle: 2.5,
      itemStyle: { borderRadius: c.u(10) }, label: { show: false },
      data: ls.map((name, i) => ({ name: plain(name), value: vs[i], itemStyle: tn?.[i] ? { color: tn[i] } : undefined })),
    }];
    // A split in percent sums to about 100 by its nature, so "100 total" in
    // the hole says nothing. A share has no centre. Any other donut shows
    // its real total, with its unit (visual review of the report, 2026-10-16).
    if (!isShare(c.unit)) {
      const center = text(spec.center ?? "total", "center", 16, false);
      o.graphic.push(
        { type: "text", x: W * 0.31, y: H * 0.58 - c.u(46),
          style: { text: c.label(total), align: "center", fill: c.t.fg, fontWeight: 600, fontSize: c.u(64), fontFamily: c.t.font } },
        { type: "text", x: W * 0.31, y: H * 0.58 + c.u(26),
          style: { text: center, align: "center", fill: c.t.muted, fontSize: c.u(26), fontFamily: c.t.font } },
      );
    }
    o.legend = {
      orient: "vertical", right: c.u(64), top: "middle", icon: "circle", itemWidth: c.u(20), itemHeight: c.u(20), itemGap: c.u(30),
      textStyle: { color: c.t.fg, fontFamily: c.t.font, fontSize: c.u(27), rich: {
        n: { color: c.t.fg, fontSize: c.u(27), width: c.u(270), overflow: "truncate", fontFamily: c.t.font },
        p: { color: c.t.muted, fontSize: c.u(27), fontFamily: c.t.font, align: "right", width: c.u(90) } } },
      formatter: (name) => {
        const v = vs[ls.map(plain).indexOf(name)];
        return `{n|${name}}{p|${Math.round((v / total) * 100)}%}`;
      },
    };
    return { o, h: c.top + BODY };
  },

  progress(spec, opts, c) {
    const ls = labels(spec);
    const done = nums(spec.values, "values", ls.length);
    const totals = spec.totals === undefined ? ls.map(() => 100) : nums(spec.totals, "totals", ls.length);
    if (totals.some((t) => t <= 0)) fail('"totals" must be above zero');
    const o = base(spec, opts, c);
    const pct = done.map((d, i) => Math.max(0, Math.min(100, (d / totals[i]) * 100)));
    const caption = (i) => (spec.totals === undefined ? `${Math.round(pct[i])}%` : `${c.short(done[i])} of ${c.short(totals[i])}`);
    if (ls.length <= 4) {
      // Activity rings: the first row is the outer ring.
      o.angleAxis = { max: 100, show: false, startAngle: 90 };
      o.radiusAxis = { type: "category", data: ls, show: false, inverse: true };
      o.polar = { center: ["30%", "58%"], radius: ["26%", "82%"] };
      const bw = c.u(ls.length <= 3 ? 30 : 24);
      o.series = [
        { type: "bar", coordinateSystem: "polar", barWidth: bw, roundCap: true, silent: true,
          data: ls.map((_l, i) => ({ value: 100, itemStyle: { color: alpha(c.t.series[i], 0.18) } })) },
        { type: "bar", coordinateSystem: "polar", barWidth: bw, roundCap: true, barGap: "-100%",
          data: ls.map((_l, i) => ({ value: pct[i], itemStyle: { color: c.t.series[i] } })) },
      ];
      const H = c.top + 570, step = 380 / ls.length;
      o.graphic.push(...ls.map((l, i) => ({
        type: "group", left: "60%", top: c.u(c.top + 90 + i * step),
        children: [
          { type: "circle", shape: { cx: 0, cy: c.u(22), r: c.u(12) }, style: { fill: c.t.series[i] } },
          { type: "text", left: c.u(32), top: 0, style: { text: l, fill: c.t.muted, fontSize: c.u(26), fontFamily: c.t.font } },
          { type: "text", left: c.u(32), top: c.u(36), style: { text: caption(i), fill: c.t.fg, fontWeight: 600, fontSize: c.u(36), fontFamily: c.t.font } },
        ],
      })));
      return { o, h: H };
    }
    // More rows: one track per row, the value at its end.
    o.yAxis = categoryAxis(c, ls, { inverse: true, axisLabel: { ...c.axisText, color: c.t.fg } });
    o.xAxis = { type: "value", max: 100, show: false };
    o.grid.right = c.u(170);
    o.series = [
      { type: "bar", data: ls.map(() => 100), barWidth: c.u(26), silent: true, itemStyle: { color: c.t.grid, borderRadius: c.u(13) } },
      { type: "bar", data: pct.map((p, i) => ({ value: p, itemStyle: { color: c.t.series[0] } })), barWidth: c.u(26), barGap: "-100%",
        itemStyle: { borderRadius: c.u(13) } },
    ];
    o.graphic.push(...ls.map((_l, i) => ({ type: "text", right: c.u(56), top: c.u(c.top + 22 + i * 64),
      style: { text: caption(i), fill: c.t.fg, fontWeight: 600, fontSize: c.u(25), fontFamily: c.t.font, align: "right" } })));
    return { o, h: Math.max(480, c.top + 90 + ls.length * 64) };
  },

  scatter(spec, opts, c) {
    const groups = list(spec.groups, "groups", { max: LIMITS.series }).map((g, i) => {
      if (!g || typeof g !== "object") fail(`"groups[${i}]" must be {name, points}`);
      const pts = list(g.points, `groups[${i}].points`, { max: LIMITS.points }).map((p, j) => {
        const q = list(p, `groups[${i}].points[${j}]`, { min: 2, max: 3 });
        return q.map((v, k) => num(v, `groups[${i}].points[${j}][${k}]`));
      });
      return { name: text(g.name ?? `Group ${i + 1}`, `groups[${i}].name`, 24), points: pts };
    });
    const sizes = groups.flatMap((g) => g.points.map((p) => p[2] ?? 0));
    const maxSize = Math.max(1, ...sizes);
    const o = base(spec, opts, c);
    const name = (v, what) => text(v ?? "", what, 30, false);
    o.xAxis = valueAxis(c, { scale: true, name: name(spec.x_name, "x_name"), nameLocation: "middle", nameGap: c.u(56),
      nameTextStyle: { ...c.axisText }, splitLine: { show: false } });
    o.yAxis = valueAxis(c, { scale: true, name: name(spec.y_name, "y_name"), nameTextStyle: { ...c.axisText, align: "left" } });
    o.grid.bottom = c.u(110); o.grid.top = c.u(c.top + 60);
    o.series = groups.map((g) => ({
      type: "scatter", name: g.name, data: g.points,
      symbolSize: (p) => c.u(12 + ((p[2] ?? 0) / maxSize) * 20),
      itemStyle: { opacity: 0.85, borderColor: c.t.card, borderWidth: c.u(2) },
    }));
    if (groups.length > 1) o.legend = legend(c, { top: c.u(c.top - 40), bottom: undefined, right: c.u(56), left: undefined });
    return { o, h: c.top + BODY };
  },

  heatmap(spec, opts, c) {
    const xs = list(spec.x, "x", { max: 31 }).map((l, i) => text(l, `x[${i}]`, 10));
    const ys = list(spec.y, "y", { max: 14 }).map((l, i) => text(l, `y[${i}]`, 14));
    const rows = list(spec.values, "values", { min: ys.length, max: ys.length });
    const data = [];
    rows.forEach((r, y) => nums(r, `values[${y}]`, xs.length).forEach((v, x) => data.push([x, y, v])));
    const max = Math.max(1, ...data.map((d) => d[2]));
    const min = Math.min(0, ...data.map((d) => d[2]));
    const o = base(spec, opts, c);
    o.xAxis = categoryAxis(c, xs, { axisLabel: { ...c.axisText, fontSize: c.u(22), interval: xs.length > 12 ? 2 : 0 } });
    o.yAxis = categoryAxis(c, ys, { inverse: true });
    // Below zero runs toward red, so a negative never reads as an empty cell.
    o.visualMap = { show: false, min, max, inRange: { color: min < 0
      ? [c.t.status.red, c.t.grid, c.t.series[0]]
      : [c.t.grid, alpha(c.t.series[0], 0.55), c.t.series[0]] } };
    o.series = [{ type: "heatmap", data, itemStyle: { borderColor: c.t.card, borderWidth: c.u(5), borderRadius: c.u(8) } }];
    return { o, h: Math.max(520, c.top + 120 + ys.length * 64) };
  },

  radar(spec, opts, c) {
    const axes = list(spec.axes, "axes", { min: 3, max: 10 }).map((a, i) => text(a, `axes[${i}]`, 16));
    const ss = list(spec.series, "series", { max: 4 }).map((s, i) => ({
      name: text(s?.name ?? `Series ${i + 1}`, `series[${i}].name`, 24), values: nums(s?.values, `series[${i}].values`, axes.length) }));
    const max = spec.max !== undefined ? num(spec.max, "max") : Math.max(1, ...ss.flatMap((s) => s.values));
    if (max <= 0) fail('"max" must be above zero');
    const o = base(spec, opts, c);
    o.radar = {
      center: ["50%", "58%"], radius: "58%", splitNumber: 4, shape: "polygon",
      indicator: axes.map((name) => ({ name, max })),
      axisName: { color: c.t.muted, fontSize: c.u(25), fontFamily: c.t.font },
      splitLine: { lineStyle: { color: c.t.grid, width: c.u(2) } }, splitArea: { show: false },
      axisLine: { lineStyle: { color: c.t.grid, width: c.u(2) } },
    };
    o.series = [{ type: "radar", symbol: "none", data: ss.map((s, i) => ({
      name: s.name, value: s.values, lineStyle: { width: c.u(5), color: c.t.series[i] }, itemStyle: { color: c.t.series[i] },
      areaStyle: { color: alpha(c.t.series[i], 0.22) } })) }];
    if (ss.length > 1) o.legend = legend(c);
    return { o, h: c.top + 710 };
  },

  box(spec, opts, c) {
    const groups = list(spec.groups, "groups", { max: 8 }).map((g, i) => ({
      name: text(g?.name ?? `Group ${i + 1}`, `groups[${i}].name`, 16),
      values: list(g?.values, `groups[${i}].values`, { min: 3, max: LIMITS.points }).map((v, j) => num(v, `groups[${i}].values[${j}]`)),
    }));
    const o = base(spec, opts, c);
    o.xAxis = categoryAxis(c, groups.map((g) => g.name));
    o.yAxis = valueAxis(c, { scale: true });
    o.series = [{ type: "boxplot", boxWidth: [c.u(40), c.u(90)],
      data: groups.map((g, i) => ({ value: quartiles(g.values), itemStyle: {
        color: alpha(c.t.series[i], 0.3), borderColor: c.t.series[i], borderWidth: c.u(4) } })) }];
    return { o, h: c.top + BODY };
  },

  waterfall(spec, opts, c) {
    const steps = list(spec.steps, "steps", { min: 2, max: 16 }).map((s, i) => ({
      label: text(s?.label, `steps[${i}].label`, 16), total: Boolean(s?.total),
      value: s?.total ? 0 : num(s?.value, `steps[${i}].value`) }));
    // Each step is a FLOATING bar from where the total stood to where it
    // stands after the step. A stacked "invisible base" cannot draw a bar
    // that crosses zero: ECharts stacks each sign apart (review, 2026-10-11).
    let run = 0;
    const bars = steps.map((st, i) => {
      if (st.total) return { lo: Math.min(0, run), hi: Math.max(0, run), kind: "total", show: run };
      if (i === 0) { run = st.value; return { lo: Math.min(0, run), hi: Math.max(0, run), kind: "total", show: run }; }
      const from = run;
      run += st.value;
      return { lo: Math.min(from, run), hi: Math.max(from, run), kind: st.value >= 0 ? "up" : "down", show: st.value };
    });
    const colour = { total: c.t.status.blue, up: c.t.status.green, down: c.t.status.red };
    const o = base(spec, opts, c);
    o.xAxis = categoryAxis(c, steps.map((s) => s.label));
    o.yAxis = valueAxis(c, { scale: false });
    o.series = [{
      type: "custom",
      encode: { x: 0, y: [1, 2] },
      data: bars.map((b, i) => [i, b.lo, b.hi]),
      renderItem: (params, api) => {
        const b = bars[api.value(0)];
        const top = api.coord([api.value(0), b.hi]), bottom = api.coord([api.value(0), b.lo]);
        const w = Math.min(api.size([1, 0])[0] * 0.56, c.u(96));
        const h = Math.max(bottom[1] - top[1], c.u(3));
        const sign = b.kind === "up" ? "+" : "";
        return { type: "group", children: [
          { type: "rect", shape: { x: top[0] - w / 2, y: top[1], width: w, height: h, r: c.u(8) },
            style: { fill: colour[b.kind] } },
          { type: "text", x: top[0], y: top[1] - c.u(10),
            style: { text: `${sign}${c.label(b.show)}`, fill: c.t.fg, fontSize: c.u(24), fontWeight: 600,
              fontFamily: c.t.font, align: "center", verticalAlign: "bottom" } },
        ] };
      },
    }];
    return { o, h: c.top + BODY };
  },

  funnel(spec, opts, c) {
    const ls = labels(spec);
    const vs = nums(spec.values, "values", ls.length);
    if (ls.length > 8) fail("a funnel takes at most 8 stages");
    if (vs.some((v) => v < 0)) fail("a funnel takes no negative value");
    const o = base(spec, opts, c);
    const first = vs[0];
    const share = (v) => {
      if (first <= 0) return "";
      const p = (v / first) * 100;
      return ` \u00b7 ${p > 0 && p < 1 ? "<1" : Math.round(p)}%`;
    };
    o.series = [{
      type: "funnel", sort: "none", min: 0, max: Math.max(1, ...vs), left: c.u(56), right: c.u(320), top: c.u(c.top), bottom: c.u(60),
      minSize: "18%", gap: c.u(6), itemStyle: { borderWidth: 0, borderRadius: c.u(8) },
      label: { show: true, position: "right", color: c.t.fg, fontFamily: c.t.font, fontSize: c.u(26),
        formatter: ({ name, value }) => `{n|${plain(name)}}\n{v|${c.label(value)}${share(value)}}`,
        rich: { n: { color: c.t.muted, fontSize: c.u(24), fontFamily: c.t.font, lineHeight: c.u(34) },
                v: { color: c.t.fg, fontSize: c.u(28), fontWeight: 600, fontFamily: c.t.font } } },
      labelLine: { show: false },
      data: ls.map((name, i) => ({ name, value: vs[i], itemStyle: { color: c.t.series[i % c.t.series.length] } })),
    }];
    return { o, h: Math.max(620, c.top + 110 + ls.length * 90) };
  },

  /** Where a set of records went, column by column (an app kind). */
  sankey(spec, opts, c) {
    const heads = list(spec.columns ?? [], "columns", { min: 0, max: 4 }).map((h, i) => text(h, `columns[${i}]`, 24));
    const nodes = list(spec.nodes, "nodes", { min: 2, max: 24 }).map((n, i) => ({
      label: text(n?.label, `nodes[${i}].label`, 40), value: num(n?.value, `nodes[${i}].value`),
      column: num(n?.column, `nodes[${i}].column`),
      color: n?.slot === undefined ? c.t.faint : slotColour(c, n.slot, `nodes[${i}].slot`) }));
    const links = list(spec.links, "links", { max: 60 }).map((l, i) => {
      const [from, to, value] = list(l, `links[${i}]`, { min: 3, max: 3 }).map((v, j) => num(v, `links[${i}][${j}]`));
      if (!nodes[from] || !nodes[to] || nodes[from].column >= nodes[to].column) fail(`"links[${i}]" must go from a node to one of a later column`);
      if (value <= 0) fail(`"links[${i}][2]" must be above zero`);
      return { from, to, value };
    });
    const last = Math.max(...nodes.map((n) => n.column));
    const o = base(spec, opts, c);
    const head = heads.length ? 44 : 0;
    const wide = (c.wu - 112) / Math.max(1, last);
    // A phone: two lines for a head and for an outcome, and more room between two nodes.
    const narrow = wide < 400;
    const gap = narrow ? 64 : 36;
    o.series = [{
      type: "sankey", left: c.u(56), right: c.u(56), top: c.u(c.top + head), bottom: c.u(48),
      nodeWidth: c.u(28), nodeGap: c.u(gap), nodeAlign: "left", draggable: false,
      // The order of the spec is the order on screen: the screen says it in its table too.
      layoutIterations: 0,
      emphasis: { focus: "adjacency" },
      data: nodes.map((n, i) => ({
        name: String(i), depth: n.column, itemStyle: { color: n.color, borderWidth: 0 },
        label: { position: n.column === last ? "left" : "right",
          ...(narrow && n.column > 0 ? { overflow: "none", lineHeight: c.u(28), align: n.column === last ? "right" : "left" } : {}) },
      })),
      links: links.map((l) => ({ source: String(l.from), target: String(l.to), value: l.value,
        lineStyle: { color: nodes[l.from].color } })),
      lineStyle: { opacity: 0.32, curveness: 0.5 },
      label: { show: true, color: c.t.fg, fontFamily: c.t.font, fontSize: c.u(25), width: c.u(wide * 0.86), overflow: "truncate",
        // A label stands on the bands, so it has an edge of the card's colour.
        textBorderColor: c.t.card, textBorderWidth: 3,
        formatter: ({ dataIndex }) => {
          const n = nodes[dataIndex], count = c.label(n.value);
          // A long name is cut, and its count never is.
          const room = Math.floor((wide * 0.86) / 14.5) - count.length - 1;
          const cut = n.label.lastIndexOf(" ");
          if (narrow && n.column > 0 && cut > 0 && n.label.length + count.length >= 11) {
            return `${plain(n.label.slice(0, cut))}\n${plain(n.label.slice(cut + 1))} ${count}`;
          }
          return `${plain(n.label.length > room && n.column === 0 ? `${n.label.slice(0, Math.max(1, room - 1)).trimEnd()}…` : n.label)} ${count}`;
        } },
      tooltip: { formatter: (p) => {
        if (p.dataType !== "edge") return `${plain(nodes[p.dataIndex].label)}: ${c.label(nodes[p.dataIndex].value)}`;
        const l = links[p.dataIndex];
        return `${plain(nodes[l.from].label)} \u2192 ${plain(nodes[l.to].label)}: ${c.label(l.value)}`;
      } },
    }];
    o.graphic.push(...heads.map((h, i) => ({
      type: "text", top: c.u(c.top - (narrow ? 24 : 12)),
      ...(i === 0 ? { left: c.u(56) } : i === last ? { right: c.u(56) } : { left: "center" }),
      style: { text: narrow ? h.replace(" ", "\n") : h, fill: c.t.muted, fontSize: c.u(24), fontFamily: c.t.font },
    })));
    const most = Math.max(...heads.map((_h, i) => nodes.filter((n) => n.column === i).length), 3);
    return { o, h: c.top + head + 48 + Math.max(440, most * (52 + gap)) };
  },

  /**
   * The value that moves through the stages of a stretch, and what leaks out
   * below each one (an app kind: the Company map, `proactive_agent.md` §13.10).
   * The width of a band is its value, on one scale from end to end. A part
   * keeps its colour (`slot`) on each band and leak. A leak has a hatch, and an
   * estimate has a dashed edge. A leak of a count (`count`) has no width: it
   * draws a dashed tick and its words. A grey stage has no figure and no band.
   * Each stage and each leak is one mark: a click picks its index in the list
   * `[...stages, ...leaks]`, and the screen has a button for each one.
   */
  valueflow(spec, opts, c) {
    const part = (p, what) => ({
      value: Math.max(0, num(p?.value, `${what}.value`)),
      color: p?.slot === undefined || p?.slot === null ? c.t.faint : slotColour(c, p.slot, `${what}.slot`),
    });
    const lines = (v, what) => list(v ?? [], what, { min: 0, max: 4 }).map((l, i) => text(l, `${what}[${i}]`, 48));
    const stages = list(spec.stages, "stages", { min: 2, max: 8 }).map((s, i) => ({
      label: text(s?.label, `stages[${i}].label`, 24), lines: lines(s?.lines, `stages[${i}].lines`),
      value: Math.max(0, num(s?.value ?? 0, `stages[${i}].value`)), grey: Boolean(s?.grey), fade: Boolean(s?.fade),
    }));
    const at = (v, what) => {
      const i = num(v, what);
      if (!Number.isInteger(i) || !stages[i] || stages[i].grey) fail(`"${what}" must be the place of a stage that is not grey`);
      return i;
    };
    const bands = list(spec.bands ?? [], "bands", { min: 0, max: 8 }).map((b, i) => {
      const from = at(b?.from, `bands[${i}].from`);
      if (!stages[from + 1] || stages[from + 1].grey) fail(`"bands[${i}].from" must have a stage after it that is not grey`);
      return { from, parts: list(b?.parts, `bands[${i}].parts`, { max: 9 }).map((p, j) => part(p, `bands[${i}].parts[${j}]`)) };
    });
    const leaks = list(spec.leaks ?? [], "leaks", { min: 0, max: 8 }).map((l, i) => ({
      at: at(l?.at, `leaks[${i}].at`), label: text(l?.label, `leaks[${i}].label`, 32), lines: lines(l?.lines, `leaks[${i}].lines`),
      parts: l?.count ? [] : list(l?.parts, `leaks[${i}].parts`, { max: 9 }).map((p, j) => part(p, `leaks[${i}].parts[${j}]`)),
      count: Boolean(l?.count), estimate: Boolean(l?.estimate),
      tone: tone(c.t, l?.tone) ?? (l?.count ? c.t.status.amber : c.t.status.red),
    }));
    const labels = list(spec.labels ?? [], "labels", { min: 0, max: 9 }).map((l, i) => text(l, `labels[${i}]`, 32));
    if (labels.length && labels.length !== (bands[0]?.parts.length ?? 0)) fail('"labels" must have one label per part of the first band');

    // The frame, in units of the drawing. The heads of a stage stand above it.
    // A gap to a grey stage is narrow, so the stages with figures get the room.
    // The head holds a name and three lines. A fourth line of a stage makes it taller.
    const W = c.wu, NODE = 16, FLOW = 380;
    const HEAD = 138 + 31 * Math.max(0, ...stages.map((s) => s.lines.length - 3));
    const left = labels.length ? 280 : 40, right = 200;
    const gaps = stages.slice(1).map((s, i) => (s.grey ? (stages[i].grey ? 0.42 : 0.62) : 1));
    const step = (W - left - right) / Math.max(1, gaps.reduce((a, g) => a + g, 0));
    const x = stages.map((_s, i) => left + gaps.slice(0, i).reduce((a, g) => a + g * step, 0));
    const y0 = c.top + HEAD;
    const most = Math.max(0, ...stages.filter((s) => !s.grey).map((s) => s.value));
    const k = most > 0 ? FLOW / most : 0;
    const sum = (ps) => ps.reduce((a, p) => a + p.value, 0);
    const out = stages.map((_s, i) => sum(bands.find((b) => b.from === i)?.parts ?? []));
    const tall = stages.map((s, i) => (s.grey ? 70 : Math.max(s.value * k, (out[i] + sum(leaks.filter((l) => l.at === i).flatMap((l) => l.parts))) * k, 4)));
    const ink = alpha(c.t.fg, 0.78), faint = alpha(c.t.muted, 0.5);
    const hatch = { symbol: "rect", symbolSize: 1, dashArrayX: [1, 0], dashArrayY: [c.u(3), c.u(5)], rotation: -Math.PI / 4, color: alpha(c.t.card, 0.6) };
    const sx = (v) => c.u(v);
    // A band from one place to another: two curves and two straight ends.
    const ribbon = (x1, a1, b1, x2, a2, b2) => {
      const m = (x1 + x2) / 2;
      return `M${sx(x1)} ${sx(a1)} C${sx(m)} ${sx(a1)} ${sx(m)} ${sx(a2)} ${sx(x2)} ${sx(a2)} `
        + `L${sx(x2)} ${sx(b2)} C${sx(m)} ${sx(b2)} ${sx(m)} ${sx(b1)} ${sx(x1)} ${sx(b1)} Z`;
    };
    // `room` gives the width of each row, and caps the row to it with an ellipsis,
    // so a long line never runs into the next one.
    const words = (xx, yy, rows, colour, align = "left", lh = 26, room = null) => rows.map(([t, size, weight, col], j) => ({
      type: "text", x: sx(xx), y: sx(yy + j * lh), silent: true,
      style: { text: plain(t), fill: col ?? colour, fontSize: c.u(size), fontWeight: weight, fontFamily: c.t.font, align, verticalAlign: "top",
        ...(room ? { width: sx(room(j)), overflow: "truncate", ellipsis: "…" } : {}) },
    }));
    // The room of row j of the head of stage i (row 0 is the name): up to the
    // next stage that has a row j too, less a gap, or to the right edge. So a
    // line runs on past a grey stage with no line of its own. The tip holds
    // each whole line.
    const room = (i) => (j) => {
      const n = stages.findIndex((t, m) => m > i && t.lines.length >= j);
      return (n > 0 ? x[n] : W) - x[i] - 14;
    };

    /** @type {any[][]} */
    const marks = stages.map(() => []);
    const tips = stages.map((s) => [s.label, ...s.lines].join(" · "));
    let bottom = y0 + FLOW;
    stages.forEach((s, i) => {
      const g = marks[i];
      const dim = s.fade ? 0.35 : 1;
      if (s.grey) {
        g.push({ type: "rect", shape: { x: sx(x[i]), y: sx(y0), width: sx(NODE), height: sx(tall[i]), r: sx(3) },
          style: { fill: "none", stroke: faint, lineWidth: c.u(2), lineDash: [c.u(5), c.u(4)] } });
        g.push(...words(x[i], y0 - HEAD + 6, [[s.label, 26, 600, c.t.muted], ...s.lines.map((l) => [l, 21, 400, c.t.muted])], c.t.muted, "left", 31, room(i)));
        return;
      }
      const band = bands.find((b) => b.from === i);
      let off = 0;
      for (const p of band?.parts ?? []) {
        const h = p.value * k;
        if (h <= 0) continue;
        g.push({ type: "path", shape: { pathData: ribbon(x[i] + NODE, y0 + off, y0 + off + h, x[i + 1], y0 + off, y0 + off + h) },
          style: { fill: alpha(p.color, 0.55 * dim), stroke: c.t.card, lineWidth: c.u(1) } });
        off += h;
      }
      g.push({ type: "rect", shape: { x: sx(x[i]), y: sx(y0), width: sx(NODE), height: sx(tall[i]), r: sx(3) },
        style: { fill: s.fade ? faint : ink } });
      g.push(...words(x[i], y0 - HEAD + 6, [[s.label, 26, 650], ...s.lines.map((l, j) => [l, 22, j ? 400 : 600, j ? c.t.muted : c.t.fg])], s.fade ? c.t.muted : c.t.fg, "left", 31, room(i)));
    });
    // The leaks of each stage drop below the band that goes on, one under the
    // other. A leak of a count has no band, so it waits on one line under them all.
    const drop = stages.map((_s, i) => y0 + out[i] * k);
    const pool = stages.map((_s, i) => y0 + tall[i] + 30);
    /** @type {any[][]} */
    const leakMarks = leaks.map(() => []);
    const leakTips = leaks.map((l) => [l.label, ...l.lines].join(" · "));
    const label = (g, l, lx, ly, dim) => g.push(...words(lx + 18, ly,
      [[`\u25B2 ${l.label}`, 22, 650], ...l.lines.map((t) => [t, 20, 400])], l.tone).map((e) => ({ ...e, style: { ...e.style, opacity: dim } })));
    leaks.forEach((l, n) => {
      const h = sum(l.parts) * k;
      if (l.count || h <= 0) return;
      const g = leakMarks[n];
      const i = l.at, lx = x[i] + NODE + 60;
      const dim = stages[i].fade ? 0.35 : 1;
      const ty = pool[i];
      let a = drop[i], b = ty;
      for (const p of l.parts) {
        const hh = p.value * k;
        if (hh <= 0) continue;
        g.push({ type: "path", shape: { pathData: ribbon(x[i] + NODE, a, a + hh, lx, b, b + hh) },
          style: { fill: alpha(p.color, 0.5 * dim), decal: hatch } });
        a += hh; b += hh;
      }
      g.push({ type: "path", shape: { pathData: ribbon(x[i] + NODE, drop[i], drop[i] + h, lx, ty, ty + h) },
        style: { fill: "none", stroke: alpha(l.tone, 0.7 * dim), lineWidth: c.u(1.5), ...(l.estimate ? { lineDash: [c.u(5), c.u(3)] } : {}) } });
      g.push({ type: "rect", shape: { x: sx(lx), y: sx(ty), width: sx(6), height: sx(Math.max(h, 3)) }, style: { fill: l.tone, opacity: dim } });
      label(g, l, lx, ty + Math.max(h / 2, 14) - 14, dim);
      drop[i] += h;
      pool[i] = ty + h + 34 + l.lines.length * 26;
    });
    // The line of the counts: under the lowest stage and the lowest leak with money.
    const counts0 = Math.max(y0 + FLOW, ...pool) + 10;
    const row = stages.map(() => counts0);
    leaks.forEach((l, n) => {
      if (!(l.count || sum(l.parts) * k <= 0)) return;
      const g = leakMarks[n];
      const i = l.at, tx = x[i] + NODE / 2, lx = x[i] + 30;
      const dim = stages[i].fade ? 0.35 : 1;
      const ty = row[i];
      // A count: a dashed tick from the bar, and no band (MAP-Q3).
      g.push({ type: "path", shape: { pathData: `M${sx(tx)} ${sx(y0 + tall[i])} L${sx(tx)} ${sx(ty + 14)} L${sx(lx)} ${sx(ty + 14)}` },
        style: { fill: "none", stroke: alpha(l.tone, 0.8 * dim), lineWidth: c.u(2), lineDash: [c.u(4), c.u(4)] } });
      g.push({ type: "circle", shape: { cx: sx(lx), cy: sx(ty + 14), r: sx(5) }, style: { fill: l.tone, opacity: dim } });
      label(g, l, lx, ty, dim);
      row[i] = ty + 34 + l.lines.length * 26;
    });
    bottom = Math.max(bottom, ...pool, ...row);
    marks.push(...leakMarks);
    tips.push(...leakTips);
    // The names of the parts, beside the first band.
    if (labels.length) {
      let off = 0;
      bands[0].parts.forEach((p, j) => {
        const h = p.value * k;
        const mid = y0 + off + h / 2;
        marks[0].push({ type: "rect", shape: { x: sx(x[0] - 26), y: sx(mid - 7), width: sx(14), height: sx(14), r: sx(3) }, style: { fill: p.color } });
        marks[0].push(...words(x[0] - 36, mid - 12, [[labels[j], 21, 400, c.t.fg]], c.t.fg, "right"));
        off += h;
      });
    }
    const o = base({ ...spec, title: undefined }, opts, c);
    o.graphic = [];
    o.series = [{
      type: "custom", coordinateSystem: "none", clip: false, animation: false,
      data: marks.map((_m, i) => [i]),
      renderItem: (params) => ({ type: "group", children: marks[params.dataIndex] }),
      tooltip: { formatter: (p) => plain(tips[p.dataIndex] ?? "") },
    }];
    return { o, h: Math.max(c.top + HEAD + FLOW + 60, bottom + 40), grows: true };
  },

  calendar(spec, opts, c) {
    const days = list(spec.days, "days", { max: LIMITS.days }).map((d, i) => {
      const q = list(d, `days[${i}]`, { min: 2, max: 2 });
      date(q[0], `days[${i}][0]`);
      return [q[0], num(q[1], `days[${i}][1]`)];
    });
    const sorted = days.map((d) => d[0]).sort();
    // The entry count bounds nothing here: two dates a century apart draw
    // 36 500 cells and take the whole timeout (review, 2026-10-11).
    if ((Date.parse(sorted[sorted.length - 1]) - Date.parse(sorted[0])) / DAY > LIMITS.days) {
      fail(`a calendar spans at most ${LIMITS.days} days`);
    }
    const max = Math.max(1, ...days.map((d) => d[1]));
    const o = base(spec, opts, c);
    const weeks = Math.ceil((Date.parse(sorted[sorted.length - 1]) - Date.parse(sorted[0])) / DAY / 7) + 2;
    const cell = Math.max(10, Math.min(56, (c.wu - 110 - 56) / weeks));
    const gap = Math.max(2, cell * 0.12);
    o.calendar = { range: [sorted[0], sorted[sorted.length - 1]], top: c.u(c.top + 10), left: c.u(110),
      cellSize: [c.u(cell), c.u(cell)],
      itemStyle: { color: c.t.grid, borderColor: c.t.card, borderWidth: c.u(gap), borderRadius: c.u(cell * 0.18) },
      splitLine: { show: false }, yearLabel: { show: false },
      dayLabel: { color: c.t.muted, fontSize: c.u(20), fontFamily: c.t.font, firstDay: 1, nameMap: ["", "Mon", "", "Wed", "", "Fri", ""] },
      monthLabel: { color: c.t.muted, fontSize: c.u(22), fontFamily: c.t.font } };
    o.visualMap = { show: false, min: 0, max, inRange: { color: [alpha(c.t.status.green, 0.22), c.t.status.green] } };
    o.series = [{ type: "heatmap", coordinateSystem: "calendar", data: days.filter((d) => d[1] > 0),
      itemStyle: { borderColor: c.t.card, borderWidth: c.u(gap), borderRadius: c.u(cell * 0.18) } }];
    return { o, h: c.top + 90 + cell * 7 + 40 };
  },

  gantt(spec, opts, c) {
    const rows = list(spec.rows, "rows", { max: LIMITS.rows }).map((r, i) => {
      const start = date(r?.start, `rows[${i}].start`);
      const end = r?.end !== undefined ? date(r.end, `rows[${i}].end`) : start;
      if (end < start) fail(`"rows[${i}].end" must be on or after its start`);
      const progress = r?.progress === undefined ? 0 : Math.max(0, Math.min(100, num(r.progress, `rows[${i}].progress`)));
      return { label: text(r?.label, `rows[${i}].label`, 22), start, end: end + DAY, progress,
        colour: tone(c.t, r?.status) ?? c.t.series[0] };
    });
    const today = spec.today !== undefined ? date(spec.today, "today") : null;
    const min = Math.min(...rows.map((r) => r.start)) - 2 * DAY;
    const max = Math.max(...rows.map((r) => r.end)) + 2 * DAY;
    const span = (max - min) / DAY;
    const tick = span > 120 ? 30 : span > 49 ? 14 : 7;
    const o = base(spec, opts, c);
    o.grid.top = c.u(c.top + 30); o.grid.bottom = c.u(70);
    const M = "JanFebMarAprMayJunJulAugSepOctNovDec";
    o.xAxis = { type: "value", min, max, position: "top", interval: tick * DAY,
      axisLine: { show: false }, axisTick: { show: false },
      axisLabel: { ...c.axisText, fontSize: c.u(22), margin: c.u(16), hideOverlap: true,
        formatter: (v) => { const d = new Date(v); return `${d.getUTCDate()} ${M.slice(d.getUTCMonth() * 3, d.getUTCMonth() * 3 + 3)}`; } },
      splitLine: { show: true, lineStyle: { color: c.t.grid, width: c.u(2) } } };
    o.yAxis = categoryAxis(c, rows.map((r) => r.label), { inverse: true, axisLabel: { ...c.axisText, color: c.t.fg, fontSize: c.u(25), margin: c.u(24) } });
    o.series = [{
      type: "custom",
      data: rows.map((r, i) => [i, r.start, r.end, r.progress]),
      tooltip: { formatter: (p) => {
        const r = rows[p.value[0]], d = (ms) => new Date(ms).toISOString().slice(0, 10);
        return `${r.label}
${d(r.start)} to ${d(r.end - DAY)} · ${r.progress}%`;
      } },
      renderItem: (_p, api) => {
        const r = rows[api.value(0)];
        const a = api.coord([api.value(1), api.value(0)]), z = api.coord([api.value(2), api.value(0)]);
        const h = c.u(34), w = Math.max(z[0] - a[0], c.u(12)), x = a[0], top = a[1] - h / 2;
        return { type: "group", children: [
          { type: "rect", shape: { x, y: top, width: w, height: h, r: c.u(10) }, style: { fill: alpha(r.colour, 0.28) } },
          { type: "rect", shape: { x, y: top, width: (w * api.value(3)) / 100, height: h, r: c.u(10) }, style: { fill: r.colour } },
        ] };
      },
    }];
    if (today !== null) {
      o.series.push({ type: "line", data: [], markLine: { symbol: "none", silent: true,
        label: { show: true, formatter: "Today", color: c.t.status.red, fontSize: c.u(22), fontWeight: 600, fontFamily: c.t.font, position: "end", distance: c.u(10) },
        lineStyle: { color: c.t.status.red, width: c.u(3), type: "solid" }, data: [{ xAxis: today }] } });
    }
    return { o, h: c.top + 130 + rows.length * 74 };
  },
};

/** Kinds that read best with one tooltip for the whole column. */
const AXIS_TOOLTIP = new Set(["bar", "line", "area"]);

/**
 * The live chart's tooltip: the card's own surface and type.
 *
 * ⚠️ `richText`, never ECharts' default HTML tooltip. Every label is the
 * model's text, and an HTML tooltip would put it into the page as markup.
 * Rich text draws it as text, so a label can never become an element.
 */
function tooltip(kind, c) {
  return {
    renderMode: "richText",
    trigger: AXIS_TOOLTIP.has(kind) ? "axis" : "item",
    axisPointer: { type: kind === "bar" ? "shadow" : "line", shadowStyle: { color: alpha(c.t.muted, 0.08) },
      lineStyle: { color: c.t.grid } },
    backgroundColor: c.t.card, borderColor: c.t.grid, borderWidth: 1, padding: [8, 12],
    textStyle: { color: c.t.fg, fontFamily: c.t.font, fontSize: 13 },
    valueFormatter: (v) => (typeof v === "number" ? c.label(v) : v),
  };
}

function quartiles(xs) {
  const v = [...xs].sort((a, b) => a - b);
  const q = (p) => { const i = (v.length - 1) * p, lo = Math.floor(i); return v[lo] + (v[Math.ceil(i)] - v[lo]) * (i - lo); };
  return [v[0], q(0.25), q(0.5), q(0.75), v[v.length - 1]];
}

/**
 * The kinds that grow by their rows. Each places a mark (a caption, a bar of
 * a fixed height, a cell) a fixed step below the last, so a smaller box would
 * move the marks off their rows. Under a cap such a chart keeps its height,
 * and its box scrolls (`LiveChart`). Every other kind lays its plot out in
 * the box, and draws at the capped height. A long bar grows too: its builder
 * says so (`grows`).
 */
export const GROWS_BY_ROWS = new Set(["progress", "heatmap", "funnel", "calendar", "gantt"]);

/**
 * A spec as a full ECharts option, and the drawing's size.
 *
 * `fits` is true when the chart lays out at any height: then a `maxHeight`
 * caps it, and every graphic is placed from the height drawn. False for a
 * chart that grows by its rows: it keeps its height, whatever the cap.
 * @param {any} spec  the AI's short spec, with a `type`
 * @param {Opts & { width?: number, animate?: boolean }} [opts]
 * @returns {{ option: any, width: number, height: number, fits: boolean }}
 */
export function chartOption(spec, opts = {}) {
  if (!spec || typeof spec !== "object" || Array.isArray(spec)) fail("a chart is an object with a \"type\"");
  const kind = typeof spec.type === "string" ? spec.type.trim().toLowerCase() : "";
  // An own key only: "constructor" or "toString" is not a kind.
  const build = Object.hasOwn(BUILD, kind) ? /** @type {Record<string, Function>} */ (BUILD)[kind] : null;
  if (!build) fail(`"type" must be one of: ${Object.keys(KINDS).join(", ")}`);
  const width = opts.width ?? 1080;
  const scale = opts.scale ?? width / 1080;
  const c = ctx(spec, { ...opts, scale });
  const built = build(spec, { ...opts, scale }, c);
  const { o, h } = built;
  if (opts.interactive) o.tooltip = tooltip(kind, c);
  // The bands of a screen read from the top down, as the chart stacks them.
  if (opts.interactive && kind === "area" && spec.slots) o.tooltip.order = "seriesDesc";
  const fits = !(GROWS_BY_ROWS.has(kind) || built.grows);
  const natural = Math.round(h * scale);
  const height = fits && opts.maxHeight ? Math.min(natural, opts.maxHeight) : natural;
  return { option: o, width, height, fits };
}
