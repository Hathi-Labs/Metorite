/**
 * Where the look back draws the planned date of each milestone (WS-39 EM-13d,
 * `projects_reports.md` §6.12).
 *
 * The day of the report goes across, and the planned date goes up. So a line that
 * steps up is a date that moved later, and a flat line is a date that held.
 *
 * ⚠️ The up axis is the date axis of the plan (`planAxis`), turned on its side. So
 * no second date axis exists. It is a picture only: each date also stands in the
 * list under it, as a word of the server.
 */
import { fromDayKey, shiftDay, DAY_MS } from "@/components/timeline/days";

import type { DateMovesReport } from "./api";
import { planAxis } from "./milestoneLanes";

/** More lines than this do not read. The table shows each milestone. */
export const MAX_LINES = 8;
/** The least room between two names at the right, in percent of the height. */
const NAME_GAP = 8;
/** The most month lines. The plan axis gives six, and one more at its edge. */
const MAX_MONTH_LINES = 6;

type Row = DateMovesReport["milestones"][number];

export interface TrendLine {
  id: string;
  row: Row;
  /** An SVG path in a box of 100 by 100. A gap is a time with no date. */
  path: string;
  /** Each day that the date changed, in percent of the box. */
  marks: { on: string; x: number; y: number }[];
  /** Where the line ends, and where its name stands. */
  end: number;
  name: number;
}

export interface Trend {
  lines: TrendLine[];
  /** The months up the side, `y` in percent from the top. */
  months: { key: string; label: string; y: number }[];
  /** How many milestones with a date the picture does not draw. */
  left: number;
}

const round = (n: number) => Math.round(n * 100) / 100;
const span = (from: string, to: string) =>
  Math.round((fromDayKey(to).getTime() - fromDayKey(from).getTime()) / DAY_MS);

/** Put the names apart. They keep their order, and they stay in the box. */
export function spreadNames(ends: readonly number[], gap = NAME_GAP): number[] {
  const order = ends.map((_, i) => i).sort((a, b) => ends[a] - ends[b] || a - b);
  const at: number[] = [];
  let low = -Infinity;
  for (const i of order) {
    at[i] = Math.max(ends[i], low + gap);
    low = at[i];
  }
  let high = 100;
  for (const i of [...order].reverse()) {
    at[i] = round(Math.min(at[i], high));
    high = at[i] - gap;
  }
  return at;
}

export function trendOf(data: Pick<DateMovesReport, "milestones" | "from_on" | "to_on">): Trend {
  const dated = data.milestones.filter((m) => m.points.some((p) => p.due));
  const rows = dated.slice(0, MAX_LINES);
  if (!data.from_on || !data.to_on || rows.length === 0) return { lines: [], months: [], left: 0 };
  const from = data.from_on;
  const days = Math.max(span(from, data.to_on), 1);
  // One report day alone still draws a line of full width.
  const across = (day: string) => round(Math.min(Math.max(span(from, day) / days, 0), 1) * 100);
  const axis = planAxis(
    rows.flatMap((r) => r.points.map((p, i) => ({ id: `${r.id}:${i}`, due_on: p.due, first_on: null }))),
    data.to_on,
  );
  const up = (r: Row, i: number) => {
    const mark = axis.marks[`${r.id}:${i}`];
    return mark ? round(100 - mark.at) : null;
  };
  const lines = rows.map((row) => {
    let path = "";
    let held: number | null = null;
    let end = 0;
    const marks: TrendLine["marks"] = [];
    row.points.forEach((p, i) => {
      const x = across(p.on);
      const y = up(row, i);
      // The date holds until the day of the change, so the line is a step.
      if (held !== null) path += `H${x}`;
      if (y !== null) {
        path += held === null ? `M${x} ${y}` : y === held ? "" : `V${y}`;
        end = y;
        const last = i === row.points.length - 1;
        if (i > 0 && !last) marks.push({ on: p.on, x, y });
      }
      held = y;
    });
    return { id: row.id, row, path, marks, end, name: 0 };
  });
  const names = spreadNames(lines.map((l) => l.end));
  return {
    lines: lines.map((l, i) => ({ ...l, name: names[i] })),
    months: axis.months.slice(0, MAX_MONTH_LINES + 1).map((m) => ({
      key: m.key,
      label: m.label,
      y: round(100 - m.at),
    })),
    left: dated.length - rows.length,
  };
}

/** The first, the middle and the last day of the picture. */
export function trendDays(from: string, to: string): string[] {
  const days = span(from, to);
  return days < 2 ? [...new Set([from, to])] : [from, shiftDay(from, Math.round(days / 2)), to];
}
