/**
 * The chart cards of the studio kit (STU-CF-R1, task 5547): BarChartCard, LineChartCard,
 * AreaChartCard and DonutChartCard, and `chartTheme()` for a screen that draws with `recharts`.
 *
 * ⚠️ These charts are plain SVG, not `recharts`. `recharts` is a vendor library: the frame loads it
 * only for a screen that imports it (`screenCompile.ts`, `SCREEN_VENDOR_IMPORTS`). A kit part that
 * imported it would put a second copy into the runtime that every screen pays for. For a chart
 * that these four do not draw, import `recharts` in the screen and take the colours and the number
 * format from `chartTheme()`:
 *
 *     import { BarChart, Bar, XAxis, YAxis, ResponsiveContainer } from "recharts";
 *     const t = chartTheme();
 *     <ResponsiveContainer height={220}><BarChart data={rows}>
 *       <XAxis dataKey="month" stroke={t.axis} /><YAxis stroke={t.axis} tickFormatter={t.format} />
 *       <Bar dataKey="spend" fill={t.series[0]} radius={[4, 4, 0, 0]} />
 *     </BarChart></ResponsiveContainer>
 *
 * Colours are CSS variables of the app, as `var(--name)`. The browser reads them at paint, so a chart
 * follows the colour mode and the accent. The series ramp is the accent first, then the status
 * hues that stay apart from a blue accent, and then a neutral for "Others". The `--cat-*` ramp is not used, because the frame has no category hue (`frameRuntime.ts`).
 * Numbers use `numberFormat.mjs`: lakh and crore by default.
 */
import { useEffect, useRef, useState } from "react";
import type { ReactElement, ReactNode, RefObject } from "react";

import { compactNumber, groupedNumber } from "@/lib/numberFormat.mjs";

import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "./card";
import { kitProps } from "./kitProps";
import type { PartSpec } from "./kitProps";
import { cx } from "./cx";
import { niceScale } from "./chartModel";
import "./utilities";

export interface ChartTheme {
  /** The fill of each series, in order. */
  series: string[];
  /** Grid lines. */
  grid: string;
  /** Axis lines and tick text. */
  axis: string;
  /** Text on the chart. */
  text: string;
  /** The card behind the chart, for a gap between slices. */
  surface: string;
  /** The compact number format: 1.2 L, 3 Cr. */
  format: (value: number) => string;
}

export type NumberSystem = "indian" | "international";

/** The colours and the number format of a chart. Read at render, so it follows the mode and the accent. */
export function chartTheme(system: NumberSystem = "indian"): ChartTheme {
  return {
    series: ["var(--primary)", "var(--warning)", "var(--violet)", "var(--success)", "var(--muted-foreground)", "var(--info)"],
    grid: "var(--border)",
    axis: "var(--muted-foreground)",
    text: "var(--foreground)",
    surface: "var(--card)",
    format: (v) => compactNumber(v, system),
  };
}

export interface ChartSeries {
  key: string;
  label?: string;
}

interface ChartCardBase {
  title: string;
  description?: string;
  /** At the right of the title. */
  actions?: ReactNode;
  /** The rows. */
  data: Record<string, unknown>[];
  /** The key of the label of each row. Default "name". */
  xKey?: string;
  /** The series: keys of a row, or keys with labels. Default: every number key except `xKey`. */
  series?: (string | ChartSeries)[];
  /** The height of the plot in px. Default 220. */
  height?: number;
  numberSystem?: NumberSystem;
  className?: string;
  /** The same as `xKey`. */
  index?: string;
  categoryKey?: string;
  /** The same as `series`, as keys. */
  categories?: string[];
  /** One series by its key: the short form of `series={[key]}`. */
  yKey?: string;
  dataKey?: string;
  /** Bars of one row stack on top of each other, and the plot scales to the sum. Bar charts only. */
  stacked?: boolean;
}

const CHART: PartSpec = {
  known: ["title", "description", "actions", "data", "xKey", "series", "height", "numberSystem", "className", "yKey", "dataKey", "stacked"],
  aliases: { index: "xKey", indexKey: "xKey", categoryKey: "xKey", xAxisKey: "xKey", xField: "xKey", categories: "series", valueKey: "yKey" },
  hint: "Use title, description, data (an array of rows), xKey, series (keys of a row), height and numberSystem.",
  hints: { valueFormatter: "Not read. Numbers print by numberSystem: 'indian' (lakh) or 'international'." },
};

/** The props of a bar, line or area card, with each alias moved and `yKey` read as one series. */
function chartProps(part: string, raw: ChartCardBase): ChartCardBase {
  const p = kitProps(part, raw, CHART);
  const one = p.yKey ?? p.dataKey;
  return { ...p, data: Array.isArray(p.data) ? p.data : [], series: p.series ?? (one ? [one] : undefined) };
}

function useWidth(): [RefObject<HTMLDivElement | null>, number] {
  const ref = useRef<HTMLDivElement | null>(null);
  const [w, setW] = useState(480);
  useEffect(() => {
    const el = ref.current;
    if (!el) return;
    const read = () => setW(Math.max(160, Math.round(el.getBoundingClientRect().width)));
    read();
    if (typeof ResizeObserver === "undefined") return;
    const ro = new ResizeObserver(read);
    ro.observe(el);
    return () => ro.disconnect();
  }, []);
  return [ref, w];
}

function seriesOf(p: ChartCardBase): ChartSeries[] {
  const x = p.xKey ?? "name";
  if (p.series && p.series.length) return p.series.map((s) => (typeof s === "string" ? { key: s } : s));
  const first = p.data[0] ?? {};
  return Object.keys(first).filter((k) => k !== x && typeof first[k] === "number").map((key) => ({ key }));
}

const num = (v: unknown): number => (typeof v === "number" && Number.isFinite(v) ? v : 0);

function Shell({ p, legend, children }: { p: ChartCardBase; legend?: ReactNode; children: ReactNode }): ReactElement {
  return (
    <Card className={cx("min-w-0", p.className)}>
      <CardHeader className="flex-row items-start justify-between gap-2">
        <div className="flex min-w-0 flex-col gap-1">
          <CardTitle>{p.title}</CardTitle>
          {p.description ? <CardDescription>{p.description}</CardDescription> : null}
        </div>
        {p.actions ? <div className="flex shrink-0 items-center gap-2">{p.actions}</div> : null}
      </CardHeader>
      <CardContent>
        {children}
        {legend}
      </CardContent>
    </Card>
  );
}

function Legend({ items, theme }: { items: { label: string; colour: string }[]; theme: ChartTheme }): ReactElement | null {
  void theme;
  if (items.length < 2) return null;
  return (
    <ul className="mt-2 flex flex-wrap gap-x-4 gap-y-1 text-xs text-muted-foreground">
      {items.map((i) => (
        <li key={i.label} className="flex items-center gap-1.5">
          <span aria-hidden className="h-2 w-2 rounded-full" style={{ background: i.colour }} />
          {i.label}
        </li>
      ))}
    </ul>
  );
}

const PAD = { left: 44, right: 8, top: 8, bottom: 24 };

interface PlotProps {
  p: ChartCardBase;
  kind: "bar" | "line" | "area";
}

function Plot({ p, kind }: PlotProps): ReactElement {
  const theme = chartTheme(p.numberSystem);
  const sys = p.numberSystem ?? "indian";
  const [ref, width] = useWidth();
  const x = p.xKey ?? "name";
  const series = seriesOf(p);
  const h = p.height ?? 220;
  const stack = kind === "bar" && p.stacked === true;
  const max = stack
    ? Math.max(0, ...p.data.map((r) => series.reduce((sum, s) => sum + num(r[s.key]), 0)))
    : Math.max(0, ...p.data.flatMap((r) => series.map((s) => num(r[s.key]))));
  const scale = niceScale(max, 4);
  const iw = width - PAD.left - PAD.right;
  const ih = h - PAD.top - PAD.bottom;
  const y = (v: number) => PAD.top + ih - (v / scale.max) * ih;
  const n = p.data.length;
  const band = n > 0 ? iw / n : iw;
  const cx0 = (i: number) => PAD.left + band * i + band / 2;
  const every = Math.max(1, Math.ceil(n / Math.max(1, Math.floor(iw / 56))));
  const barW = Math.min(28, (band * 0.7) / Math.max(1, stack ? 1 : series.length));
  return (
    <div ref={ref} className="w-full min-w-0 overflow-hidden">
      <svg width={width} height={h} role="img" aria-label={p.title}>
        {scale.ticks.map((t) => (
          <g key={t}>
            <line x1={PAD.left} x2={width - PAD.right} y1={y(t)} y2={y(t)} style={{ stroke: theme.grid }} strokeWidth={1} strokeDasharray={t === 0 ? undefined : "3 3"} />
            <text x={PAD.left - 6} y={y(t) + 3} textAnchor="end" fontSize={10} style={{ fill: theme.axis }}>
              {compactNumber(t, sys)}
            </text>
          </g>
        ))}
        {p.data.map((r, i) =>
          i % every === 0 ? (
            <text key={i} x={cx0(i)} y={h - 6} textAnchor="middle" fontSize={10} style={{ fill: theme.axis }}>
              {String(r[x] ?? "")}
            </text>
          ) : null,
        )}
        {kind === "bar"
          ? p.data.map((r, i) =>
              series.map((s, si) => {
                const v = num(r[s.key]);
                const below = stack ? series.slice(0, si).reduce((sum, o) => sum + num(r[o.key]), 0) : 0;
                const bx = stack ? cx0(i) - barW / 2 : cx0(i) - (barW * series.length) / 2 + si * barW;
                return (
                  <rect key={`${i}-${s.key}`} x={bx + 1} y={y(below + v)} width={Math.max(1, barW - 2)} height={Math.max(0, y(below) - y(below + v))} rx={stack ? 0 : 3} style={{ fill: theme.series[si % theme.series.length] }}>
                    <title>{`${String(r[x] ?? "")}, ${s.label ?? s.key}: ${groupedNumber(v, sys)}`}</title>
                  </rect>
                );
              }),
            )
          : series.map((s, si) => {
              const colour = theme.series[si % theme.series.length];
              const pts = p.data.map((r, i) => `${cx0(i).toFixed(1)},${y(num(r[s.key])).toFixed(1)}`);
              if (pts.length === 0) return null;
              const base = (PAD.top + ih).toFixed(1);
              return (
                <g key={s.key}>
                  {kind === "area" ? (
                    <polygon points={`${cx0(0).toFixed(1)},${base} ${pts.join(" ")} ${cx0(n - 1).toFixed(1)},${base}`} style={{ fill: colour }} fillOpacity={0.14} />
                  ) : null}
                  <polyline points={pts.join(" ")} fill="none" style={{ stroke: colour }} strokeWidth={2} strokeLinejoin="round" strokeLinecap="round" />
                  {p.data.map((r, i) => (
                    <circle key={i} cx={cx0(i)} cy={y(num(r[s.key]))} r={3} style={{ fill: theme.surface, stroke: colour }} strokeWidth={2}>
                      <title>{`${String(r[x] ?? "")}, ${s.label ?? s.key}: ${groupedNumber(num(r[s.key]), sys)}`}</title>
                    </circle>
                  ))}
                </g>
              );
            })}
      </svg>
      <Legend theme={theme} items={series.map((s, si) => ({ label: s.label ?? s.key, colour: theme.series[si % theme.series.length] }))} />
    </div>
  );
}

export type BarChartCardProps = ChartCardBase;
export type LineChartCardProps = ChartCardBase;
export type AreaChartCardProps = ChartCardBase;

export function BarChartCard(raw: BarChartCardProps): ReactElement {
  const p = chartProps("BarChartCard", raw);
  return (
    <Shell p={p}>
      <Plot p={p} kind="bar" />
    </Shell>
  );
}

export function LineChartCard(raw: LineChartCardProps): ReactElement {
  const p = chartProps("LineChartCard", raw);
  return (
    <Shell p={p}>
      <Plot p={p} kind="line" />
    </Shell>
  );
}

export function AreaChartCard(raw: AreaChartCardProps): ReactElement {
  const p = chartProps("AreaChartCard", raw);
  return (
    <Shell p={p}>
      <Plot p={p} kind="area" />
    </Shell>
  );
}

export interface DonutChartCardProps {
  title: string;
  description?: string;
  actions?: ReactNode;
  /** The slices. `value` is the size and `name` the label. `nameKey` and `valueKey` name other fields of a row. */
  data: Record<string, unknown>[];
  nameKey?: string;
  valueKey?: string;
  /** The same as `nameKey`. */
  categoryKey?: string;
  index?: string;
  /** The same as `valueKey`. */
  dataKey?: string;
  /** The words under the total in the middle. Default "Total". */
  totalLabel?: string;
  numberSystem?: NumberSystem;
  /** The size of the ring in px. Default 168. */
  size?: number;
  className?: string;
}

const DONUT: PartSpec = {
  known: ["title", "description", "actions", "data", "nameKey", "valueKey", "totalLabel", "numberSystem", "size", "className"],
  aliases: { categoryKey: "nameKey", index: "nameKey", dataKey: "valueKey", yKey: "valueKey" },
  hint: "Use title, description, data (an array of {name, value}), nameKey, valueKey, totalLabel and size.",
  hints: { valueFormatter: "Not read. Numbers print by numberSystem: 'indian' (lakh) or 'international'." },
};

export function DonutChartCard(raw: DonutChartCardProps): ReactElement {
  const { title, description, actions, data: rows, nameKey = "name", valueKey = "value", totalLabel = "Total", numberSystem, size = 168, className } =
    kitProps("DonutChartCard", raw, DONUT);
  const data = (Array.isArray(rows) ? rows : []).map((r) => ({
    name: String(r[nameKey] ?? ""),
    value: typeof r[valueKey] === "number" ? (r[valueKey] as number) : Number(r[valueKey]) || 0,
  }));
  const theme = chartTheme(numberSystem);
  const sys = numberSystem ?? "indian";
  const total = data.reduce((a, d) => a + Math.max(0, d.value), 0);
  const r = size / 2 - 12;
  const circ = 2 * Math.PI * r;
  let offset = 0;
  return (
    <Card className={cx("min-w-0", className)}>
      <CardHeader className="flex-row items-start justify-between gap-2">
        <div className="flex min-w-0 flex-col gap-1">
          <CardTitle>{title}</CardTitle>
          {description ? <CardDescription>{description}</CardDescription> : null}
        </div>
        {actions ? <div className="flex shrink-0 items-center gap-2">{actions}</div> : null}
      </CardHeader>
      <CardContent className="flex flex-wrap items-center gap-6">
        <svg width={size} height={size} role="img" aria-label={title} className="shrink-0">
          <circle cx={size / 2} cy={size / 2} r={r} fill="none" style={{ stroke: theme.grid }} strokeWidth={16} />
          <g transform={`rotate(-90 ${size / 2} ${size / 2})`}>
            {total > 0
              ? data.map((d, i) => {
                  const len = (Math.max(0, d.value) / total) * circ;
                  const el = (
                    <circle
                      key={d.name}
                      cx={size / 2}
                      cy={size / 2}
                      r={r}
                      fill="none"
                      style={{ stroke: theme.series[i % theme.series.length] }}
                      strokeWidth={16}
                      strokeDasharray={`${Math.max(0, len - 2)} ${circ - Math.max(0, len - 2)}`}
                      strokeDashoffset={-offset}
                    >
                      <title>{`${d.name}: ${groupedNumber(d.value, sys)}`}</title>
                    </circle>
                  );
                  offset += len;
                  return el;
                })
              : null}
          </g>
          <text x="50%" y={size / 2 - 2} textAnchor="middle" fontSize={20} fontWeight={600} style={{ fill: theme.text }}>
            {compactNumber(total, sys)}
          </text>
          <text x="50%" y={size / 2 + 16} textAnchor="middle" fontSize={11} style={{ fill: theme.axis }}>
            {totalLabel}
          </text>
        </svg>
        <ul className="flex min-w-40 flex-1 flex-col gap-1.5 text-sm">
          {data.map((d, i) => (
            <li key={d.name} className="flex items-center gap-2">
              <span aria-hidden className="h-2 w-2 shrink-0 rounded-full" style={{ background: theme.series[i % theme.series.length] }} />
              <span className="min-w-0 flex-1 truncate text-foreground">{d.name}</span>
              <span className="tabular-nums text-muted-foreground">{compactNumber(d.value, sys)}</span>
              <span className="w-10 text-right text-xs tabular-nums text-muted-foreground">{total > 0 ? Math.round((d.value / total) * 100) : 0}%</span>
            </li>
          ))}
        </ul>
      </CardContent>
    </Card>
  );
}
