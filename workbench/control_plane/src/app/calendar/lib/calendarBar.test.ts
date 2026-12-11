// CAL-UX-2 (task 6015): the words of the bar's menus, and the small month.
import { describe, expect, it } from "vitest";

import { monthCells, newRows, planRows } from "./calendarBar";

describe("Plan my day", () => {
  const rows = planRows({ dayClosed: false, canFit: true, hasTodayActivity: true });
  it("has four rows, each with one short line", () => {
    expect(rows.map((r) => r.label)).toEqual(["Start my day", "Rebuild my day", "Fit what is left", "Review my day"]);
    for (const r of rows) expect(r.hint.length).toBeGreaterThan(5);
  });
  it("turns a row off, with the reason, when it cannot run", () => {
    const off = planRows({ dayClosed: true, canFit: false, hasTodayActivity: false });
    expect(off.map((r) => r.offReason)).toEqual(["Your day is closed", undefined, "Nothing left to move today", "Nothing is on today yet"]);
  });
});

describe("New", () => {
  it("holds Task, Event or meeting, and Reminder", () => {
    const labels = newRows({ canPlaceTask: true, eventsOn: true, remindersOn: true }).map((r) => r.label);
    expect(labels).toEqual(["Task", "Event or meeting", "Reminder"]);
  });
  it("has no event row when the event window is off", () => {
    const labels = newRows({ canPlaceTask: true, eventsOn: false, remindersOn: true }).map((r) => r.label);
    expect(labels).toEqual(["Task", "Reminder"]);
  });
  it("turns Task off in Month, and drops Reminder when reminders are off", () => {
    const rows = newRows({ canPlaceTask: false, eventsOn: false, remindersOn: false });
    expect(rows).toHaveLength(1);
    expect(rows[0].offReason).toMatch(/Day or Week/);
  });
});

describe("the small month", () => {
  it("is six weeks, Monday first, and covers the month", () => {
    const cells = monthCells(new Date(2026, 11, 10));
    expect(cells).toHaveLength(42);
    expect(cells[0].date.getDay()).toBe(1);
    expect(cells.filter((c) => c.inMonth)).toHaveLength(31);
  });
});
