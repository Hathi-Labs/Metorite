/** The date rules of the CalendarMonth (STU-CF-R1, task 5547), pure and with plain `Date` only. */

export interface CalendarEventData {
  id: string | number;
  title: string;
  /** "2026-12-24", an ISO text, or a Date. Only the day counts. `date` is the same. */
  start?: string | Date;
  date?: string | Date;
  end?: string | Date;
  /** A hue by name, as in the KanbanBoard. */
  tone?: string;
}

/** A calendar day as a number, `yyyymmdd`, so days compare and sort with no time zone. */
export type DayNumber = number;

export function dayNumber(y: number, m: number, d: number): DayNumber {
  return y * 10000 + (m + 1) * 100 + d;
}

/** The day of a date text or a Date. A text reads its own `yyyy-mm-dd`. A Date reads local time. */
export function toDay(v: string | Date): DayNumber {
  if (!(typeof v === "string" || v instanceof Date)) return Number.NaN;
  if (typeof v === "string") {
    const m = /^(\d{4})-(\d{2})-(\d{2})/.exec(v);
    if (m) return dayNumber(Number(m[1]), Number(m[2]) - 1, Number(m[3]));
    const d = new Date(v);
    return dayNumber(d.getFullYear(), d.getMonth(), d.getDate());
  }
  return dayNumber(v.getFullYear(), v.getMonth(), v.getDate());
}

export function dayParts(n: DayNumber): { y: number; m: number; d: number } {
  return { y: Math.floor(n / 10000), m: Math.floor((n % 10000) / 100) - 1, d: n % 100 };
}

export interface MonthCell {
  day: DayNumber;
  /** False for a day of the month before or after. */
  inMonth: boolean;
}

/** The weeks of a month, each of seven days, from the first day of the week (0 Sunday, 1 Monday). */
export function monthGrid(year: number, month: number, weekStartsOn: 0 | 1 = 1): MonthCell[][] {
  const first = new Date(year, month, 1);
  const lead = (first.getDay() - weekStartsOn + 7) % 7;
  const count = new Date(year, month + 1, 0).getDate();
  const weeks = Math.ceil((lead + count) / 7);
  const rows: MonthCell[][] = [];
  for (let w = 0; w < weeks; w += 1) {
    const row: MonthCell[] = [];
    for (let i = 0; i < 7; i += 1) {
      const d = new Date(year, month, 1 - lead + w * 7 + i);
      row.push({ day: toDay(d), inMonth: d.getMonth() === month });
    }
    rows.push(row);
  }
  return rows;
}

/** The events that touch `day`, an event with an `end` on each day from start to end. */
export function eventsOn(events: readonly CalendarEventData[], day: DayNumber): CalendarEventData[] {
  return events.filter((e) => {
    // An event with no readable day is left out. It never stops the month from drawing.
    const s = toDay((e.start ?? e.date) as string | Date);
    const t = e.end === undefined ? s : Math.max(s, toDay(e.end));
    return day >= s && day <= t;
  });
}

/** The month before or after `(year, month)`. */
export function shiftMonth(year: number, month: number, by: number): { year: number; month: number } {
  const d = new Date(year, month + by, 1);
  return { year: d.getFullYear(), month: d.getMonth() };
}
