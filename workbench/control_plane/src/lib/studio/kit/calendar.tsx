/**
 * CalendarMonth (STU-CF-R1, task 5547): a month grid of events, like the Calendar view of Projects.
 * Today is marked with the accent. It uses plain `Date`: `date-fns` is a vendor library, and a kit
 * part may not import one (see `kanban.tsx`). An event takes the hue of its `tone` by name.
 */
import type { ReactElement } from "react";

import Button from "@/components/ui/Button";
import { statusAccent } from "@/lib/statusAccent";

import { dayParts, eventsOn, monthGrid, shiftMonth, toDay } from "./calendarModel";
import type { CalendarEventData, DayNumber } from "./calendarModel";
import { cx, useControllable } from "./cx";
import { kitItems, kitProps } from "./kitProps";
import type { ItemSpec, PartSpec } from "./kitProps";
import "./utilities";

export type { CalendarEventData } from "./calendarModel";

export interface CalendarMonthProps {
  events: CalendarEventData[];
  /**
   * The month now shown, as `{ year, month }` with a month from 0 to 11, or as a Date of any day in it.
   * With a Date, `onMonthChange` gets a Date too. Leave it out to let the part keep it.
   */
  month?: { year: number; month: number } | Date;
  /** The first month, for an uncontrolled part. Default: the month of today. */
  defaultMonth?: { year: number; month: number };
  onMonthChange?: (month: { year: number; month: number } | Date) => void;
  onEventClick?: (event: CalendarEventData) => void;
  onDayClick?: (day: string) => void;
  /** Mark another day as today, as "2026-12-07". Default: the clock. */
  today?: string | Date;
  /** The day marked as chosen, as "2026-12-08" or a Date. The month of it shows first. `selectedDate` works too. */
  date?: string | Date;
  /** The first day of the week. Default Monday (1). */
  weekStartsOn?: 0 | 1;
  /** Events that one day shows before "+N more". Default 3. */
  maxPerDay?: number;
  className?: string;
}

const MONTHS = ["January", "February", "March", "April", "May", "June", "July", "August", "September", "October", "November", "December"];
const WEEKDAYS = ["Sun", "Mon", "Tue", "Wed", "Thu", "Fri", "Sat"];

const text = (n: DayNumber): string => {
  const p = dayParts(n);
  return `${p.y}-${String(p.m + 1).padStart(2, "0")}-${String(p.d).padStart(2, "0")}`;
};

const CALENDAR: PartSpec = {
  known: ["events", "date", "month", "defaultMonth", "onMonthChange", "onEventClick", "onDayClick", "today", "weekStartsOn", "maxPerDay", "className"],
  aliases: {
    items: "events", onSelectEvent: "onEventClick", onEventSelect: "onEventClick", onSelectDay: "onDayClick", onSelectDate: "onDayClick", onDateClick: "onDayClick",
    selectedDate: "date", selected: "date", value: "date",
  },
  hint: "Use events (an array of {id, title, date}), date (the day marked as chosen), month, onMonthChange, onEventClick(event), onDayClick(day) and today.",
};

const CALENDAR_EVENT: ItemSpec = {
  known: ["id", "title", "start", "date", "end", "tone"],
  aliases: { name: "title", label: "title", summary: "title", day: "date", startDate: "start", start_date: "start", endDate: "end", end_date: "end", color: "tone" },
  hint: "Use {id, title, date, end?, tone?}. Keep your own record in `data`.",
};

export function CalendarMonth(raw: CalendarMonthProps): ReactElement {
  const { events: eventsIn, date, month, defaultMonth, onMonthChange, onEventClick, onDayClick, today, weekStartsOn = 1, maxPerDay = 3, className } =
    kitProps("CalendarMonth", raw, CALENDAR);
  const events = kitItems<CalendarEventData>("CalendarMonth", eventsIn, CALENDAR_EVENT);
  const now = today === undefined ? toDay(new Date()) : toDay(today);
  const nowParts = dayParts(now);
  const asDate = month instanceof Date;
  const chosen = date === undefined || date === "" || Number.isNaN(toDay(date)) ? undefined : toDay(date);
  const [shown, setShown] = useControllable<{ year: number; month: number }>(
    month instanceof Date ? { year: month.getFullYear(), month: month.getMonth() } : month,
    defaultMonth ?? (chosen === undefined ? { year: nowParts.y, month: nowParts.m } : { year: dayParts(chosen).y, month: dayParts(chosen).m }),
    onMonthChange && ((m) => onMonthChange(asDate ? new Date(m.year, m.month, 1) : m)),
  );
  const weeks = monthGrid(shown.year, shown.month, weekStartsOn);
  const heads = Array.from({ length: 7 }, (_, i) => WEEKDAYS[(i + weekStartsOn) % 7]);
  const go = (by: number) => setShown(shiftMonth(shown.year, shown.month, by));
  return (
    <div className={cx("flex min-w-0 flex-col gap-3", className)}>
      <div className="flex items-center justify-between gap-2">
        <h2 className="text-sm font-semibold text-foreground" aria-live="polite">
          {MONTHS[shown.month]} {shown.year}
        </h2>
        <div className="flex items-center gap-1">
          <Button variant="secondary" size="sm" onClick={() => setShown({ year: nowParts.y, month: nowParts.m })}>
            Today
          </Button>
          <Button variant="ghost" size="icon-sm" icon="ChevronLeft" aria-label="Previous month" onClick={() => go(-1)} />
          <Button variant="ghost" size="icon-sm" icon="ChevronRight" aria-label="Next month" onClick={() => go(1)} />
        </div>
      </div>
      <div className="overflow-hidden rounded-xl border border-border bg-card">
        <div className="grid grid-cols-7 border-b border-border bg-muted/30">
          {heads.map((h) => (
            <div key={h} className="px-2 py-1.5 text-center text-[11px] font-medium uppercase text-muted-foreground">
              {h}
            </div>
          ))}
        </div>
        {weeks.map((week, wi) => (
          <div key={wi} className={cx("grid grid-cols-7", wi > 0 && "border-t border-border")}>
            {week.map((cell, ci) => {
              const p = dayParts(cell.day);
              const list = eventsOn(events, cell.day);
              const isToday = cell.day === now;
              return (
                <div
                  key={cell.day}
                  data-day={text(cell.day)}
                  aria-current={isToday ? "date" : undefined}
                  data-chosen={cell.day === chosen ? "" : undefined}
                  className={cx("min-h-20 min-w-0 p-1 sm:min-h-24 sm:p-1.5", ci > 0 && "border-l border-border", !cell.inMonth && "bg-muted/20", cell.day === chosen && "bg-primary/5 ring-1 ring-inset ring-primary/40")}
                >
                  <button
                    type="button"
                    onClick={() => onDayClick?.(text(cell.day))}
                    aria-label={`${MONTHS[p.m]} ${p.d}, ${p.y}${isToday ? ", today" : ""}`}
                    className={cx(
                      "tech-transition mb-0.5 inline-flex h-5 min-w-5 items-center justify-center rounded-full px-1 text-[11px] tabular-nums",
                      isToday ? "bg-primary font-semibold text-primary-foreground" : cell.inMonth ? "text-foreground hover:bg-secondary" : "text-muted-foreground hover:bg-secondary",
                    )}
                  >
                    {p.d}
                  </button>
                  <div className="flex flex-col gap-0.5">
                    {list.slice(0, maxPerDay).map((e) => {
                      const accent = statusAccent({ color: e.tone, index: 1 });
                      return (
                        <button
                          key={e.id}
                          type="button"
                          title={e.title}
                          onClick={() => onEventClick?.(e)}
                          className={cx("tech-transition block w-full truncate rounded px-1.5 py-0.5 text-left text-[11px] leading-4", accent.chip)}
                        >
                          {e.title}
                        </button>
                      );
                    })}
                    {list.length > maxPerDay ? (
                      <span className="px-1 text-[11px] text-muted-foreground">+{list.length - maxPerDay} more</span>
                    ) : null}
                  </div>
                </div>
              );
            })}
          </div>
        ))}
      </div>
    </div>
  );
}

