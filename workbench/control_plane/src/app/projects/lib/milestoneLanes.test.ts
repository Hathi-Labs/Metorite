/** WS-39 EM-13a: the date axis of the plan (`projects_reports.md` §6.9). */
import { describe, expect, it } from "vitest";

import { monthBoxes, planAxis } from "./milestoneLanes";

const row = (id: string, due_on: string | null, first_on: string | null = null) => ({
  id,
  due_on,
  first_on,
});

describe("planAxis", () => {
  it("puts each date and today on one axis, in order", () => {
    const axis = planAxis(
      [row("a", "2026-12-04"), row("b", "2027-01-15", "2027-01-05"), row("c", "2027-02-20")],
      "2026-12-17",
    );
    const { a, b, c } = axis.marks;
    expect(a!.at).toBeLessThan(axis.today);
    expect(axis.today).toBeLessThan(b!.first!);
    expect(b!.first!).toBeLessThan(b!.at);
    expect(b!.at).toBeLessThan(c!.at);
    expect(axis.months.map((m) => m.label)).toEqual(["Nov 2026", "Dec 2026", "Jan 2027", "Feb 2027"]);
  });

  it("gives each month name the room up to the next one, or to the end", () => {
    const { months } = planAxis([row("a", "2026-12-04"), row("c", "2027-03-02")], "2026-12-17");
    months.forEach((m, i) => {
      const end = months[i + 1]?.at ?? 100;
      expect(m.at + m.room).toBeCloseTo(end, 1);
    });
    expect(months.at(-1)!.at + months.at(-1)!.room).toBeLessThanOrEqual(100.01);
  });

  it("puts the last two names in one box, so the last one can move left", () => {
    const { months } = planAxis([row("a", "2026-12-04"), row("c", "2027-03-02")], "2026-12-17");
    const boxes = monthBoxes(months);
    expect(boxes.flatMap((b) => b.names.map((n) => n.label))).toEqual(months.map((m) => m.label));
    expect(boxes.map((b) => b.names.length)).toEqual([...months.slice(2).map(() => 1), 2]);
    const last = boxes.at(-1)!;
    // With free room, the last name starts at its own month.
    const start = last.at + (last.room * (100 - last.names[1].share)) / 100;
    expect(start).toBeCloseTo(months.at(-1)!.at, 1);
    expect(last.at + last.room).toBeCloseTo(100, 1);
    expect(monthBoxes(months.slice(0, 1))).toHaveLength(1);
    expect(monthBoxes([])).toEqual([]);
  });

  it("keeps the word of a late date inside the chart", () => {
    const axis = planAxis([row("a", "2026-12-04"), row("c", "2027-02-20", "2027-02-13")], "2026-12-17");
    expect(axis.marks.a!.side).toBe("right");
    expect(axis.marks.c!.side).toBe("left");
  });

  it("has no mark for a milestone with no date, and still has today", () => {
    const axis = planAxis([row("a", null)], "2026-12-17");
    expect(axis.marks.a).toBeNull();
    expect(axis.today).toBeGreaterThan(0);
    expect(axis.today).toBeLessThan(100);
  });

  it("draws a date of the year 9999 at the edge, and few month names", () => {
    const axis = planAxis([row("a", "9999-12-31"), row("b", "0001-01-01")], "2026-12-17");
    expect(axis.months.length).toBeLessThanOrEqual(6);
    for (const mark of Object.values(axis.marks)) {
      expect(mark!.at).toBeGreaterThanOrEqual(0);
      expect(mark!.at).toBeLessThanOrEqual(100);
    }
  });
});
