/**
 * The tests of the rules of a support ticket (`../desk.ts`): the numbers, the due times, the person check and the
 * summary. They import no test library: vitest's `it` and `expect` fit the `TestKit`.
 */
import {
  dueText, emailOf, isOverdue, isoOfLocal, isoTime, kindOf, localInput, nextNumber, priorityOf, queueOrder, samePerson, sameTime,
  spanText, statusOf, summaryOf, type SummaryInput,
} from "../desk";

/** The two calls of a test runner that these tests use. */
export interface TestKit {
  test(name: string, run: () => void): void;
  expect(value: unknown): { toBe(expected: unknown): void; toEqual(expected: unknown): void };
}

const NOW = Date.parse("2026-12-21T10:00:00Z");
const HOUR = 3_600_000;
const at = (hours: number) => isoTime(NOW + hours * HOUR);
const row = (extra: Partial<SummaryInput> = {}): SummaryInput => ({ status: "open", due: "", owner: "", solvedAt: "", ...extra });

export default function deskTests({ test, expect }: TestKit): void {
  test("a ticket number is the next one of its year, and a number of another shape is left out", () => {
    expect(nextNumber([], 2026)).toBe("TKT-2026-0001");
    expect(nextNumber(["TKT-2026-0007", "TKT-2026-0012", "TKT-2025-0099", "TKT-SAMPLE-0001", "tkt-2026-0500", null], 2026)).toBe("TKT-2026-0013");
    expect(nextNumber(["TKT-2026-12a"], 2026)).toBe("TKT-2026-0001");
  });

  test("two emails are one person only when both are set: an empty email never matches", () => {
    expect(samePerson(" Asha@Example.in ", "asha@example.in")).toBe(true);
    expect(samePerson("asha@example.in", "dev@example.in")).toBe(false);
    expect(samePerson("", "")).toBe(false);
    expect(samePerson("  ", "  ")).toBe(false);
    expect(samePerson(null, undefined)).toBe(false);
    expect(samePerson("", "asha@example.in")).toBe(false);
  });

  test("a ticket is overdue past its due time until it is solved, and a ticket with no due time never is", () => {
    expect(isOverdue({ status: "open", due: at(-1) }, NOW)).toBe(true);
    expect(isOverdue({ status: "waiting", due: at(-1) }, NOW)).toBe(true);
    expect(isOverdue({ status: "solved", due: at(-1) }, NOW)).toBe(false);
    expect(isOverdue({ status: "new", due: at(1) }, NOW)).toBe(false);
    expect(isOverdue({ status: "new", due: "" }, NOW)).toBe(false);
    expect(isOverdue({ status: "new", due: "soon" }, NOW)).toBe(false);
  });

  test("the due time reads in words", () => {
    expect(dueText({ status: "open", due: at(-3) }, NOW)).toBe("Overdue by 3 h");
    expect(dueText({ status: "open", due: at(50) }, NOW)).toBe("Due in 2 days");
    expect(dueText({ status: "open", due: isoTime(NOW + 20 * 60_000) }, NOW)).toBe("Due in 20 min");
    expect(dueText({ status: "open", due: "" }, NOW)).toBe("No due time");
    expect(dueText({ status: "solved", due: at(-3) }, NOW)).toBe("Solved");
    expect(spanText(24 * HOUR)).toBe("1 day");
  });

  test("the summary counts open, overdue, unowned and solved in the last 7 days", () => {
    const s = summaryOf([
      row({ status: "new", due: at(-2) }), row({ owner: "asha@example.in", due: at(5) }), row({ status: "waiting", owner: "dev@example.in" }),
      row({ status: "solved", solvedAt: at(-24) }), row({ status: "solved", solvedAt: at(-24 * 9) }), row({ status: "solved", due: at(-30) }),
    ], NOW);
    expect(s).toEqual({ open: 3, fresh: 1, overdue: 1, unowned: 1, waiting: 1, solvedWeek: 1 });
  });

  test("the queue puts the nearest due time first, then the most pressing, then the newest", () => {
    const list = [
      { number: "TKT-2026-0001", due: "", priority: "urgent" as const },
      { number: "TKT-2026-0002", due: at(5), priority: "low" as const },
      { number: "TKT-2026-0003", due: at(-1), priority: "low" as const },
      { number: "TKT-2026-0004", due: "", priority: "urgent" as const },
      { number: "TKT-2026-0005", due: "", priority: "normal" as const },
    ];
    expect([...list].sort(queueOrder).map((t) => t.number)).toEqual(["TKT-2026-0003", "TKT-2026-0002", "TKT-2026-0004", "TKT-2026-0001", "TKT-2026-0005"]);
  });

  test("an email is taken in lower case, in the form that the store takes", () => {
    expect(emailOf(" Asha@Example.IN ")).toBe("asha@example.in");
    expect(emailOf("asha@example")).toBe(null);
    expect(emailOf("asha example.in")).toBe(null);
    expect(emailOf("")).toBe(null);
  });

  test("a due time goes from the box to the store and back, to the minute", () => {
    const iso = isoOfLocal("2026-12-22T14:30");
    expect(localInput(iso)).toBe("2026-12-22T14:30");
    expect(iso.endsWith(":00Z")).toBe(true);
    expect(isoOfLocal("2026-12-22T1")).toBe("");
    expect(isoOfLocal("")).toBe("");
    // Two forms of one stored time read the same.
    expect(sameTime("2026-12-22T09:00:00.000Z")).toBe(sameTime("2026-12-22T09:00:00Z"));
    expect(sameTime(null)).toBe("");
  });

  test("an unknown value reads as the safe default", () => {
    expect([statusOf("lost").id, priorityOf(undefined).id, kindOf("mail").id]).toEqual(["new", "normal", "reply"]);
  });
}
