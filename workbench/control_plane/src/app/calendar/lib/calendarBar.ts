// CAL-UX-2 (task 6015): the rows of the bar's two menus, and the days of the small month.
// Pure, so a test can pin the words and the reasons.

export interface MenuRow {
  id: string;
  label: string;
  /** One short line that says what the row does. */
  hint: string;
  icon?: string;
  /** Why the row cannot run now. A row with a reason is off. */
  offReason?: string;
}

export interface PlanState {
  dayClosed: boolean;
  canFit: boolean;
  hasTodayActivity: boolean;
}

export function planRows(s: PlanState): MenuRow[] {
  return [
    { id: "start", label: "Start my day", hint: "Pick the one thing that matters", icon: "Sun", offReason: s.dayClosed ? "Your day is closed" : undefined },
    { id: "rebuild", label: "Rebuild my day", hint: "Plan again from your tasks", icon: "Wand2" },
    { id: "fit", label: "Fit what is left", hint: "Use the time that remains today", icon: "CalendarClock", offReason: s.canFit ? undefined : "Nothing left to move today" },
    { id: "review", label: "Review my day", hint: "What got done, what moves on", icon: "ClipboardCheck", offReason: s.hasTodayActivity ? undefined : "Nothing is on today yet" },
  ];
}

export interface NewState {
  /** Month has no time to place a task in. */
  canPlaceTask: boolean;
  /** The New event window of MEET-2: the flag is on and the server sends events. */
  eventsOn: boolean;
  remindersOn: boolean;
}

/** "Event or meeting" opens the window of MEET-2 (task 5916). With its flag off, the row is absent. */
export function newRows(s: NewState): MenuRow[] {
  const rows: MenuRow[] = [
    { id: "task", label: "Task", hint: "Put one of your tasks in the day", icon: "CalendarPlus", offReason: s.canPlaceTask ? undefined : "Switch to Day or Week to place a task" },
  ];
  if (s.eventsOn) rows.push({ id: "event", label: "Event or meeting", hint: "A time and the people to invite", icon: "Users" });
  if (s.remindersOn) rows.push({ id: "reminder", label: "Reminder", hint: "A time and a title", icon: "BellPlus" });
  return rows;
}


export interface MonthCell {
  date: Date;
  inMonth: boolean;
  key: string;
}

export function dayKeyOf(d: Date): string {
  return `${d.getFullYear()}-${String(d.getMonth() + 1).padStart(2, "0")}-${String(d.getDate()).padStart(2, "0")}`;
}

/** Six weeks of days, Monday first, that cover the month of `month`. */
export function monthCells(month: Date): MonthCell[] {
  const first = new Date(month.getFullYear(), month.getMonth(), 1);
  const lead = (first.getDay() + 6) % 7;
  const start = new Date(first.getFullYear(), first.getMonth(), 1 - lead);
  return Array.from({ length: 42 }, (_, i) => {
    const date = new Date(start.getFullYear(), start.getMonth(), start.getDate() + i);
    return { date, inMonth: date.getMonth() === month.getMonth(), key: dayKeyOf(date) };
  });
}

