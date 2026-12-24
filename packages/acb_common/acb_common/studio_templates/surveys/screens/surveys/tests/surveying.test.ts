/**
 * The tests of the rules of a survey (`../surveying.ts`): the days, the lists, the numbers and the text of the report. They
 * import no test library: vitest's `it` and `expect` fit the `TestKit`. They hold in each time zone.
 */
import {
  addDays, dayText, daysBetween, isDay, isLate, isoDay, isoTime, lateText, mySurveys, nearDay, needsAction, sameTime, whenText, type Standing, type Status,
} from "../surveying";

/** The two calls of a test runner that these tests use. */
export interface TestKit {
  test(name: string, run: () => void): void;
  expect(value: unknown): { toBe(expected: unknown): void; toEqual(expected: unknown): void };
}

const TODAY = "2026-12-24";
const row = (code: string, status: Status, day: string, surveyor = "asha@example.in"): Standing & { code: string } => ({ code, status, day, surveyor });
const codes = (rows: readonly { code: string }[]) => rows.map((r) => r.code).join(",");

export default function tests({ test, expect }: TestKit): void {
  test("a day is the day of the member, at each edge of it", () => {
    const local = (h: number, m: number, s = 0) => new Date(2026, 11, 24, h, m, s).getTime();
    expect([isoDay(local(0, 0)), isoDay(local(23, 59, 59)), isoDay(local(24, 0))]).toEqual([TODAY, TODAY, "2026-12-25"]);
    expect([addDays("2026-12-31", 1), addDays("2027-03-01", -1), addDays("2028-02-28", 1)]).toEqual(["2027-01-01", "2027-02-28", "2028-02-29"]);
    expect([daysBetween("2026-12-22", TODAY), daysBetween(TODAY, "2027-01-01")]).toEqual([2, 8]);
    expect([isDay("2026-02-30"), isDay("2026-2-3"), isDay(""), isDay(TODAY)]).toEqual([false, false, false, true]);
    expect([nearDay(TODAY, TODAY), nearDay("2026-12-25", TODAY), nearDay("2026-12-23", TODAY), nearDay("2026-12-28", TODAY), nearDay("", TODAY)])
      .toEqual(["Today", "Tomorrow", "Yesterday", "Mon 28 Dec 2026", "No day"]);
    expect([dayText("2026-12-05"), dayText("x"), whenText(isoTime(local(9, 5))), whenText("")]).toEqual(["5 Dec 2026", "", "24 Dec 2026, 09:05", ""]);
    expect([sameTime("2026-12-24T04:00:00.123Z"), sameTime("2026-12-24T09:30:00+05:30"), sameTime(null)]).toEqual(["2026-12-24T04:00:00Z", "2026-12-24T04:00:00Z", ""]);
  });

  // Mutation: compare with `<=`, or count a survey that was sent back. A survey of today is not late.
  test("a survey is late when its day is over and nobody finished it", () => {
    const late = (status: Status, day: string) => isLate(row("A", status, day), TODAY);
    expect([late("planned", "2026-12-23"), late("in progress", "2026-12-23"), late("planned", TODAY), late("planned", "2026-12-25")]).toEqual([true, true, false, false]);
    expect((["in review", "sent back", "accepted", "cancelled"] as const).map((s) => late(s, "2026-12-01"))).toEqual([false, false, false, false]);
    expect([lateText(row("A", "planned", "2026-12-23"), TODAY), lateText(row("A", "planned", "2026-12-21"), TODAY), lateText(row("A", "planned", TODAY), TODAY)]).toEqual(["1 day late", "3 days late", ""]);
  });

  test("My surveys holds the work of one member: sent back first, then the started one, then the plan by its day", () => {
    const rows = [row("A", "planned", TODAY), row("B", "planned", "2026-12-22"), row("C", "in progress", TODAY), row("D", "sent back", "2026-12-20"), row("E", "planned", "2026-12-26"), row("F", "in review", "2026-12-23"),
      row("G", "accepted", TODAY), row("H", "cancelled", TODAY), row("I", "planned", TODAY, "ben@example.in"), row("J", "planned", TODAY, ""), row("K", "in progress", "2026-12-30")];
    const mine = mySurveys(rows, " Asha@example.in", TODAY);
    expect([codes(mine.todo), codes(mine.coming), codes(mine.waiting)]).toEqual(["D,C,K,B,A", "E", "F"]);
    // With no email, the surveys that nobody has are not the ones of the viewer.
    expect(codes(mySurveys(rows, "", TODAY).todo)).toBe("");
  });

  // Mutation: drop a test of `needsAction`. A survey then stands in two lists.
  test("Needs action holds each survey once", () => {
    const rows = [row("A", "in review", "2026-12-20"), row("B", "planned", "2026-12-20", ""), row("C", "planned", "2026-12-28", ""), row("D", "sent back", "2026-12-20"), row("E", "sent back", "2026-12-20", ""),
      row("F", "in progress", "2026-12-23"), row("G", "planned", TODAY), row("H", "accepted", "2026-12-01"), row("I", "cancelled", "2026-12-01", "")];
    const n = needsAction(rows, TODAY);
    expect([codes(n.review), codes(n.late), codes(n.free), codes(n.back)]).toEqual(["A", "B,F", "E,C", "D"]);
  });
}
