// The words of the real-use cards (operator_usage_analytics.md, USG-3).
//
// 🔴 A count that nobody measured is null here, and the page says "Not
// measured". It is never 0. Pure functions, and `RealUse.test.ts` of the page is the fence.

import { changeOf, minutesWords, type ActiveUse } from "./activeUse";
import { formatDay } from "./format";
import { daysBefore, peopleWords, type PeopleUse } from "./peopleUse";
import { todayIst, type UsageRange } from "./range";

const whole = (n: number): string => n.toLocaleString("en-IN");

/** "1 day", "3 days". */
export const daysWords = (n: number): string => `${whole(n)} ${n === 1 ? "day" : "days"}`;

/** "2 days not measured", or null with no such day. *open*: the days hold today,
 *  and today has no report yet. Just after midnight that alone is no fault. */
const lostWords = (days: number | null, open: boolean): string | null =>
  days === null || days === 0 || (days === 1 && open) ? null : `${daysWords(days)} not measured`;

/** The line beside the heading, or null when the count runs as it must. */
export function stateWords(use: ActiveUse, countsFrom: string | null, now: Date): string | null {
  if (use.tracking === "never") return "Not measured";
  if (use.tracking === "stopped") {
    return use.lastDay === null ? "Not measured" : `Not measured since ${formatDay(use.lastDay, now)}`;
  }
  // The count runs, and no day since the start date has a report yet.
  if (use.since === null) return countsFrom ? `Counts start on ${formatDay(countsFrom, now)}` : "No counts yet";
  // Each card of the period misses these days. A period with none measured says so itself.
  if (use.days.every((d) => d.people === null)) return null;
  const last = use.days[use.days.length - 1];
  return lostWords(use.unmeasuredDays, last.day === todayIst(now) && last.people === null);
}

/** The lost days of the period, for a customer whose heading says another thing. */
export const lostOfPeriod = (use: ActiveUse): string | null =>
  use.tracking === "stopped" ? lostWords(use.unmeasuredDays, false) : null;

/** The first measured day, when it is after the first day of the period. */
export function activeSince(use: ActiveUse, range: UsageRange, today: string): string | null {
  const first = range.from ?? daysBefore(today, range.days - 1);
  const inside = use.since !== null && use.since > first && use.since <= (range.to ?? today);
  return inside ? use.since : null;
}

export type ActiveFigure = {
  days: number;
  label: string;
  /** Null: no day of this window has a report. */
  value: string | null;
  tip: string;
  change: { way: "up" | "down" | "same"; words: string; tip: string } | null;
  /** Today is a part of a day, and a longer window can miss days. */
  note: string | null;
};

/** The figures of 1, 7 and 30 days. 🔴 Each ends today, for each period, so a
 *  period that ended before today needs the words. */
export function activeFigures(use: ActiveUse, range: UsageRange, now: Date): ActiveFigure[] {
  const today = todayIst(now);
  return use.active.map((a) => {
    const past = range.to !== undefined && range.to !== null && range.to < today;
    const name = a.days === 1 ? "Active today" : `Active in ${a.days} days${past ? " to today" : ""}`;
    const part = a.people !== null && use.since !== null && use.since > daysBefore(today, a.days - 1);
    // 🔴 A part of a day against a full day reads as a loss each morning.
    const way = a.days === 1 ? null : changeOf(a);
    return {
      days: a.days,
      label: part ? `${name}, since ${formatDay(use.since, now)}` : name,
      value: a.people === null ? null : whole(a.people),
      tip: a.days === 1 ? "People who used the product today. The count can be an hour late" : `Different people in the last ${a.days} days, today included`,
      change:
        way === null || a.before === null
          ? null
          : {
              way,
              words: way === "same" ? "Same as before" : `was ${whole(a.before)}`,
              tip: `The ${a.days} days before: ${whole(a.before)}. Today is not over`,
            },
      note: a.people === null ? null : a.days === 1 ? "So far today" : lostWords(a.unmeasured, use.tracking === "on" && use.active[0].unmeasured === 1),
    };
  });
}

/** The line when more people used AI than were active, or null. It names the
 *  window and both counts, because the AI cards show the period of the page.
 *  🔴 Only a window with a report for each day counts, and the first measured day
 *  is before it, because that day is a part of a day. Else a gap is the reason. */
export function aiAboveWords(use: ActiveUse, ai: PeopleUse, now: Date): string | null {
  for (const a of use.active) {
    const used = a.days === 7 ? ai.people7 : a.days === 30 ? ai.people30 : null;
    const full = a.unmeasured === 0 && use.since !== null && use.since < daysBefore(todayIst(now), a.days - 1);
    if (!full || a.people === null || used === null || used <= a.people) continue;
    return `In the last ${a.days} days, ${peopleWords(used)} used AI and ${whole(a.people)} ${a.people === 1 ? "was" : "were"} active. AI use is an estimate, and real use can be an hour late.`;
  }
  return null;
}

/** The time of the period, or null when it is not known or nobody opened a module. */
export const totalTime = (use: ActiveUse): string | null =>
  use.minutes === null || use.modules.length === 0 ? null : `${minutesWords(use.minutes)} in total`;
