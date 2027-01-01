/**
 * Where the plan of a report draws each milestone (WS-39 EM-13a).
 *
 * One date axis for every lane. ⚠️ It is the axis of the Timeline: the range,
 * the months and the place of a day come from `components/timeline`, and this
 * file only turns their pixels into a share of the width. So the plan fits a
 * phone with no sideways scroll, and no second date axis exists.
 *
 * A picture only. Each date also stands in the row as a word of the server.
 */
import { shiftDay } from "@/components/timeline/days";
import { dayPx, monthCells } from "@/components/timeline/geometry";
import { type TimelineRange, rangeForSpans } from "@/components/timeline/scale";

/** The most month names on the axis. A phone holds six. */
const MAX_LABELS = 6;
/** Past this share of the width, a date stands left of its mark. */
const FLIP_AT = 72;
/** The widest plan that draws: a date of the year 9999 must not make 96 000 months. */
const REACH_DAYS = 3 * 365;

export interface LaneMark {
  /** The place of the date, in percent of the axis. */
  at: number;
  /** The place of the first date, when the date moved. */
  first: number | null;
  /** The side of the mark that its date stands on. */
  side: "left" | "right";
}

export interface PlanAxis {
  /** `room` is the width up to the next name or the end, in percent. */
  months: { key: string; label: string; at: number; room: number }[];
  today: number;
  marks: Record<string, LaneMark | null>;
}

/** One box of month names. `share` is the room of a name, in percent of the box. */
export interface MonthBox {
  at: number;
  room: number;
  names: { key: string; label: string; share: number }[];
}

/**
 * The boxes of the month names: one for each name, and one for the last two.
 * So the last name can move left into the free room of the name before it.
 */
export function monthBoxes(months: PlanAxis["months"]): MonthBox[] {
  const cut = Math.max(months.length - 2, 0);
  const box = (own: PlanAxis["months"]): MonthBox => {
    const room = own.reduce((sum, m) => sum + m.room, 0);
    return {
      at: own[0].at,
      room: Math.round(room * 100) / 100,
      names: own.map(({ key, label, room: one }) => ({
        key,
        label,
        share: Math.round((one / room) * 10_000) / 100,
      })),
    };
  };
  const last = months.slice(cut);
  return [...months.slice(0, cut).map((m) => box([m])), ...(last.length ? [box(last)] : [])];
}

/** The middle of a day, in percent of the axis. */
function share(day: string, range: TimelineRange): number {
  const middle = dayPx(day, range) + range.pxPerDay / 2;
  return Math.round((middle / range.widthPx) * 10_000) / 100;
}

export function planAxis(
  rows: readonly { id: string; due_on: string | null; first_on: string | null }[],
  today: string,
): PlanAxis {
  const low = shiftDay(today, -REACH_DAYS);
  const high = shiftDay(today, REACH_DAYS);
  const near = (day: string) => (day < low ? low : day > high ? high : day);
  const days = [today, ...rows.flatMap((r) => [r.due_on, r.first_on])]
    .filter((d): d is string => Boolean(d))
    .map(near);
  const range = rangeForSpans(days.map((d) => ({ from: d, to: d })), today, "quarter");
  const cells = monthCells(range);
  const step = Math.ceil(cells.length / MAX_LABELS);
  const marks: PlanAxis["marks"] = {};
  for (const row of rows) {
    if (!row.due_on) {
      marks[row.id] = null;
      continue;
    }
    const at = share(near(row.due_on), range);
    const first = row.first_on ? share(near(row.first_on), range) : null;
    marks[row.id] = {
      at,
      first,
      side: Math.max(at, first ?? 0) > FLIP_AT ? "left" : "right",
    };
  }
  const months = cells
    .map((c) => ({ key: c.key, label: c.label, at: Math.round((c.px / range.widthPx) * 10_000) / 100 }))
    .filter((_, i) => i % step === 0);
  return {
    months: months.map((m, i) => ({
      ...m,
      room: Math.round(((months[i + 1]?.at ?? 100) - m.at) * 100) / 100,
    })),
    today: share(today, range),
    marks,
  };
}
