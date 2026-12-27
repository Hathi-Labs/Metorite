/**
 * The tests of the rules of hiring (`../hiring.ts`): the stages, the days in a stage, the scores, the seats, the days
 * and the amounts. They import no test library: vitest's `it` and `expect` fit the `TestKit`.
 */
import {
  averageScore, dayText, daysInStage, emailOf, isDay, isStuck, isoTime, longestFirst, moveKind, nextStage, openingStatusOf, paiseOf,
  phoneOf, rupeesText, samePerson, scoreOf, seatsOf, seatsText, sourceOf, stageOf, stageText, summaryOf, type Stage,
} from "../hiring";

/** The two calls of a test runner that these tests use. */
export interface TestKit {
  test(name: string, run: () => void): void;
  expect(value: unknown): { toBe(expected: unknown): void; toEqual(expected: unknown): void };
}

const NOW = Date.parse("2026-12-21T10:00:00Z");
const ago = (days: number, hours = 0) => isoTime(NOW - days * 86_400_000 - hours * 3_600_000);
const row = (stage: Stage, opening = "o1", days = 1) => ({ stage, opening, stageSince: ago(days), name: stage });

export default function hiringTests({ test, expect }: TestKit): void {
  test("a candidate goes on one stage at a time, and hired and rejected have no next stage", () => {
    expect((["applied", "screen", "interview", "offer", "hired", "rejected"] as Stage[]).map(nextStage))
      .toEqual(["screen", "interview", "offer", "hired", null, null]);
  });

  test("an offer and a rejection need their form, and a hire needs an offer first", () => {
    expect([moveKind("applied", "screen"), moveKind("interview", "applied"), moveKind("rejected", "interview")]).toEqual(["step", "step", "step"]);
    expect([moveKind("applied", "offer"), moveKind("hired", "rejected"), moveKind("offer", "hired")]).toEqual(["offer", "reject", "step"]);
    expect([moveKind("interview", "hired"), moveKind("rejected", "hired"), moveKind("screen", "screen")]).toEqual(["blocked", "blocked", "none"]);
  });

  test("a candidate stands out after the limit of the stage, and hired and rejected never do", () => {
    expect([daysInStage(ago(5, 1), NOW), daysInStage(ago(0, 23), NOW), daysInStage(ago(-1), NOW), daysInStage("", NOW)]).toEqual([5, 0, 0, null]);
    expect([isStuck({ stage: "applied", stageSince: ago(5, 1) }, NOW), isStuck({ stage: "applied", stageSince: ago(6) }, NOW)]).toEqual([false, true]);
    expect([isStuck({ stage: "interview", stageSince: ago(10) }, NOW), isStuck({ stage: "interview", stageSince: ago(11) }, NOW)]).toEqual([false, true]);
    expect([isStuck({ stage: "hired", stageSince: ago(90) }, NOW), isStuck({ stage: "rejected", stageSince: ago(90) }, NOW), isStuck({ stage: "offer", stageSince: "" }, NOW)])
      .toEqual([false, false, false]);
    expect([stageText({ stageSince: ago(0) }, NOW), stageText({ stageSince: ago(1) }, NOW), stageText({ stageSince: ago(8) }, NOW), stageText({ stageSince: "x" }, NOW)])
      .toEqual(["Since today", "1 day in this stage", "8 days in this stage", ""]);
  });

  test("the average takes the real scores only, to one place", () => {
    expect(averageScore([{ score: 4 }, { score: 5 }, { score: 4 }])).toBe(4.3);
    expect(averageScore([{ score: 3 }, { score: null }, { score: 9 }])).toBe(3);
    expect(averageScore([{ score: null }])).toBe(null);
    expect([scoreOf(0), scoreOf(6), scoreOf(2.5), scoreOf("4"), scoreOf(1), scoreOf(5)]).toEqual([null, null, null, null, 1, 5]);
  });

  test("each hired candidate takes a seat of the opening, and a full opening says so", () => {
    const list = [row("hired"), row("hired"), row("offer"), row("rejected"), row("hired", "o2"), row("applied", "")];
    expect(seatsOf({ id: "o1", seats: 2 }, list)).toEqual({ hired: 2, active: 1, left: 0, full: true });
    expect(seatsOf({ id: "o1", seats: 3 }, list)).toEqual({ hired: 2, active: 1, left: 1, full: false });
    expect(seatsOf({ id: "o1", seats: 1 }, list).left).toBe(0);
    // An opening with no id or no seats is never full, so nobody without an opening counts.
    expect([seatsOf({ id: "", seats: 1 }, list).active, seatsOf({ id: "o1", seats: 0 }, list).full]).toEqual([0, false]);
    expect([seatsText(3, 1), seatsText(0, 1)]).toEqual(["1 of 3 filled", "1 hired"]);
  });

  test("the tiles count who is in progress, who waits too long, the offers, and the seats of the open openings", () => {
    const list = [row("applied", "o1", 9), row("screen"), row("offer"), row("hired"), row("hired"), row("hired", "o2"), row("rejected", "o1", 40)];
    const openings = [{ id: "o1", status: "open" as const, seats: 1 }, { id: "o2", status: "closed" as const, seats: 4 }, { id: "o3", status: "open" as const, seats: 2 }];
    // Two hires on one seat fill one seat, so the tile never shows more seats than the openings have.
    expect(summaryOf(list, openings, NOW)).toEqual({ active: 3, openings: 2, fresh: 1, stuck: 1, offers: 1, seats: 3, filled: 1 });
  });

  test("the longest in the stage comes first, and a candidate with no time comes last", () => {
    const list = [{ name: "B", stageSince: ago(1) }, { name: "C", stageSince: "" }, { name: "A", stageSince: ago(1) }, { name: "D", stageSince: ago(9) }];
    expect([...list].sort(longestFirst).map((c) => c.name)).toEqual(["D", "A", "B", "C"]);
  });

  test("two emails are one person only when both are set", () => {
    expect([samePerson(" Asha@Example.in ", "asha@example.in"), samePerson("", ""), samePerson(null, undefined), samePerson("", "a@example.in")])
      .toEqual([true, false, false, false]);
  });

  test("an email, a phone number and an amount are taken in the form that the store takes", () => {
    expect([emailOf(" Neha@Example.IN "), emailOf("neha@example"), emailOf("")]).toEqual(["neha@example.in", null, null]);
    expect([phoneOf("98765 43210"), phoneOf("098765-43210"), phoneOf("+44 20 7946 0958")]).toEqual(["+919876543210", "+919876543210", "+442079460958"]);
    expect([phoneOf("12345"), phoneOf("+0123456789"), phoneOf("call me"), phoneOf("+1234567890123456")]).toEqual([null, null, null, null]);
    expect([paiseOf("6,00,000"), paiseOf("₹ 1250.50"), paiseOf("0"), paiseOf("-5"), paiseOf("6 lakh"), paiseOf("1e5"), paiseOf("9999999999")])
      .toEqual([60_000_000, 125_050, null, null, null, null, null]);
    expect([rupeesText(60_000_000), rupeesText(null)]).toEqual(["600000", ""]);
  });

  test("a day is a real day, and an unknown value reads as the safe default", () => {
    expect([isDay("2026-02-28"), isDay("2026-02-30"), isDay("28/02/2026"), isDay("")]).toEqual([true, false, false, false]);
    expect([dayText("2026-12-01"), dayText("2026-13-01")]).toEqual(["1 Dec 2026", ""]);
    expect([stageOf("lost").id, openingStatusOf(undefined).id, sourceOf("fax")]).toEqual(["applied", "open", null]);
  });
}
