/**
 * The tests of the leave rules (`../leave.ts`). They import no test library, so they run under any runner that
 * gives a `test` and an `expect`: vitest's `it` and `expect` fit. Metorite runs them in its own suite.
 */
import {
  balanceOf, clashes, clashesWith, daysText, eachDay, isDay, monthDays, rangeText, requestProblems, workingDays,
  type Leave, type Person,
} from "../leave";

/** The two calls of a test runner that these tests use. */
export interface TestKit {
  test(name: string, run: () => void): void;
  expect(value: unknown): { toBe(expected: unknown): void; toEqual(expected: unknown): void };
}

const PEOPLE: Person[] = [
  { id: "asha", name: "Asha Nair", team: "Support", allowance: 18 },
  { id: "ravi", name: "Ravi Kulkarni", team: "Support", allowance: 18 },
  { id: "meera", name: "Meera Iyer", team: "Sales", allowance: 12 },
  { id: "imran", name: "Imran Sheikh", allowance: 20 },
];

const leave = (id: string, person: string, startsOn: string, endsOn: string, extra: Partial<Leave> = {}): Leave => ({
  id, person, startsOn, endsOn, kind: "annual", status: "approved", ...extra,
});

export default function leaveTests({ test, expect }: TestKit): void {
  test("a leave counts working days, Monday to Friday, both ends included", () => {
    // Fri 11 Dec 2026 to Tue 15 Dec 2026: Fri, Mon and Tue.
    expect(workingDays("2026-12-11", "2026-12-15")).toEqual(["2026-12-11", "2026-12-14", "2026-12-15"]);
    expect(workingDays("2026-12-12", "2026-12-13")).toEqual([]);
  });

  test("a range runs across a month end and a leap day", () => {
    expect(eachDay("2028-02-28", "2028-03-01")).toEqual(["2028-02-28", "2028-02-29", "2028-03-01"]);
    expect(monthDays(2026, 1).length).toBe(28);
    expect(monthDays(2028, 1).length).toBe(29);
  });

  test("a day that is not real, or a range that runs back, gives no days", () => {
    expect(isDay("2026-02-30")).toBe(false);
    expect(eachDay("2026-12-15", "2026-12-14")).toEqual([]);
    expect(eachDay("2026-01-01", "2027-06-01")).toEqual([]);
  });

  test("a balance splits taken, booked and waiting days, and only counted kinds use the allowance", () => {
    const leaves = [
      leave("l1", "asha", "2026-03-02", "2026-03-06"), // 5 days, taken
      leave("l2", "asha", "2026-12-21", "2026-12-23"), // 3 days, booked
      leave("l3", "asha", "2026-12-28", "2026-12-29", { status: "requested" }), // 2 days, waiting
      leave("l4", "asha", "2026-06-01", "2026-06-02", { kind: "sick" }), // sick: not counted
      leave("l5", "asha", "2026-07-01", "2026-07-03", { status: "declined" }), // declined: not counted
      leave("l6", "ravi", "2026-04-06", "2026-04-10"), // another person
    ];
    expect(balanceOf(PEOPLE[0], leaves, 2026, "2026-12-12")).toEqual({ allowance: 18, taken: 5, booked: 3, waiting: 2, left: 10 });
  });

  test("a leave across the new year counts each day in its own year", () => {
    // Thu 31 Dec 2026 to Mon 4 Jan 2027: 31 Dec in 2026; 1 Jan and 4 Jan in 2027.
    const leaves = [leave("l1", "asha", "2026-12-31", "2027-01-04")];
    expect(balanceOf(PEOPLE[0], leaves, 2026, "2026-12-12").booked).toBe(1);
    expect(balanceOf(PEOPLE[0], leaves, 2027, "2026-12-12").booked).toBe(2);
  });

  test("a person over the allowance has a balance below zero", () => {
    const leaves = [leave("l1", "meera", "2026-05-04", "2026-05-22")]; // 15 working days
    expect(balanceOf(PEOPLE[2], leaves, 2026, "2026-12-12").left).toBe(-3);
  });

  test("a person with no allowance has none", () => {
    expect(balanceOf({ id: "x", name: "X" }, [], 2026, "2026-12-12").allowance).toBe(0);
  });

  test("two people of one team away on one working day clash, and other teams do not", () => {
    const leaves = [
      leave("l1", "asha", "2026-12-14", "2026-12-16"),
      leave("l2", "ravi", "2026-12-16", "2026-12-18", { status: "requested" }),
      leave("l3", "meera", "2026-12-14", "2026-12-18"),
      leave("l4", "imran", "2026-12-14", "2026-12-18"),
    ];
    expect(clashes(leaves, PEOPLE, "2026-12-01", "2026-12-31")).toEqual([{ day: "2026-12-16", team: "Support", people: ["asha", "ravi"] }]);
  });

  test("a declined or cancelled leave never clashes, and a weekend is no clash", () => {
    const leaves = [
      leave("l1", "asha", "2026-12-12", "2026-12-14"),
      leave("l2", "ravi", "2026-12-12", "2026-12-13"),
      leave("l3", "ravi", "2026-12-14", "2026-12-14", { status: "cancelled" }),
    ];
    expect(clashes(leaves, PEOPLE, "2026-12-01", "2026-12-31")).toEqual([]);
  });

  test("a request names who else in the team is away, and for how many days", () => {
    const leaves = [
      leave("l1", "asha", "2026-12-14", "2026-12-18", { status: "requested" }),
      leave("l2", "ravi", "2026-12-17", "2026-12-21"),
      leave("l3", "meera", "2026-12-14", "2026-12-18"),
    ];
    expect(clashesWith(leaves[0], leaves, PEOPLE)).toEqual([{ person: "ravi", days: 2 }]);
  });

  test("a request names what is missing, a range that runs back and a clash with the same person", () => {
    expect(requestProblems({}, [])).toEqual(["Choose the person.", "Choose the first day.", "Choose the last day."]);
    expect(requestProblems({ person: "asha", startsOn: "2026-12-15", endsOn: "2026-12-14" }, [])).toEqual(["The last day is before the first day."]);
    expect(requestProblems({ person: "asha", startsOn: "2026-12-12", endsOn: "2026-12-13" }, [])).toEqual(["These dates hold no working day."]);
    const held = [leave("l1", "asha", "2026-12-14", "2026-12-16")];
    expect(requestProblems({ person: "asha", startsOn: "2026-12-16", endsOn: "2026-12-18" }, held)).toEqual([
      "This person already has leave from 14 to 16 Dec 2026.",
    ]);
    expect(requestProblems({ person: "ravi", startsOn: "2026-12-16", endsOn: "2026-12-18" }, held)).toEqual([]);
  });

  test("dates and counts read the same in India and in the US", () => {
    expect(rangeText("2026-12-14", "2026-12-14")).toBe("14 Dec 2026");
    expect(rangeText("2026-11-30", "2026-12-02")).toBe("30 Nov to 2 Dec 2026");
    expect(rangeText("2026-12-31", "2027-01-04")).toBe("31 Dec 2026 to 4 Jan 2027");
    expect(daysText(1)).toBe("1 working day");
    expect(daysText(3)).toBe("3 working days");
  });
}
