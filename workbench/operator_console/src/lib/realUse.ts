// The words of the real-use cards (operator_usage_analytics.md, USG-3).
//
// 🔴 A count that nobody measured is null here, and the page says "Not
// measured". It is never 0. Pure functions, and `RealUse.test.ts` of the page is the fence.

import { changeOf, minutesWords, type ActiveUse } from "./activeUse";
import { formatDay } from "./format";
import { daysBefore, type PeopleUse } from "./peopleUse";
import { todayIst, type UsageRange } from "./range";

const whole = (n: number): string => n.toLocaleString("en-IN");

/** "1 day", "3 days". */
export const daysWords = (n: number): string => `${whole(n)} ${n === 1 ? "day" : "days"}`;

/** The line beside the heading, or null when the count runs as it must. */
export function stateWords(use: ActiveUse, countsFrom: string | null, now: Date): string | null {
  if (use.tracking === "never") return "Not measured";
  if (use.tracking === "stopped") {
    return use.lastDay === null ? "Not measured" : `Not measured since ${formatDay(use.lastDay, now)}`;
  }
  // The count runs, and no day since the start date has a report yet.
  if (use.since === null) return countsFrom ? `Counts start on ${formatDay(countsFrom, now)}` : "No counts yet";
  return null;
}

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
  /** Under a count of today, which is a part of a day. */
  note: string | null;
};

/** The figures of 1, 7 and 30 days. Each ends today, for each period. */
export function activeFigures(use: ActiveUse, now: Date): ActiveFigure[] {
  const today = todayIst(now);
  return use.active.map((a) => {
    const name = a.days === 1 ? "Active today" : `Active in ${a.days} days`;
    const part = a.people !== null && use.since !== null && use.since > daysBefore(today, a.days - 1);
    // 🔴 A part of a day against a full day reads as a loss each morning.
    const way = a.days === 1 ? null : changeOf(a);
    return {
      days: a.days,
      label: part ? `${name}, since ${formatDay(use.since, now)}` : name,
      value: a.people === null ? null : whole(a.people),
      tip: a.days === 1 ? "People who used the product today" : `Different people in the last ${a.days} days, today included`,
      change:
        way === null || a.before === null
          ? null
          : {
              way,
              words: way === "same" ? "Same as before" : `was ${whole(a.before)}`,
              tip: `The ${a.days} days before: ${whole(a.before)}. Today is not over`,
            },
      note: a.days === 1 && a.people !== null ? "So far today" : null,
    };
  });
}

/** True when more people used AI than were active. AI use is an estimate, and
 *  real use is measured. 🔴 Only a window with a known window before it counts:
 *  its days all have a report, so the difference is not a gap. */
export const aiIsAbove = (use: ActiveUse, ai: PeopleUse): boolean =>
  use.active.some((a) => {
    const people = a.days === 7 ? ai.people7 : a.days === 30 ? ai.people30 : null;
    return a.people !== null && a.before !== null && people !== null && people > a.people;
  });

/** The time of the period, or null when it is not known or nobody opened a module. */
export const totalTime = (use: ActiveUse): string | null =>
  use.minutes === null || use.modules.length === 0 ? null : `${minutesWords(use.minutes)} in total`;
