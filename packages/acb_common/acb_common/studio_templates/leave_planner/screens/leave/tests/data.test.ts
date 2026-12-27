/**
 * The tests of the data of the leave planner (`../data.ts`): the rows of the door, what a write sends, and the
 * sample team of the first open. They import no test library: vitest's `it` and `expect` fit the `TestKit`.
 */
import { SAMPLE_PEOPLE, isRequest, isSample, leaveOf, personData, personOf, requestData, sampleLeave } from "../data";
import { clashes, isWorkingDay, monthDays, requestProblems } from "../leave";

/** The two calls of a test runner that these tests use. */
export interface TestKit {
  test(name: string, run: () => void): void;
  expect(value: unknown): { toBe(expected: unknown): void; toEqual(expected: unknown): void };
}

export default function leaveDataTests({ test, expect }: TestKit): void {
  test("a leave row reads its person from the relation, and an unknown kind or status reads safely", () => {
    expect(leaveOf({ id: "l1", teammate: { id: "p1" }, kind: "annual", starts_on: "2026-12-14", ends_on: "2026-12-16", status: "approved" }))
      .toEqual({ id: "l1", person: "p1", kind: "annual", startsOn: "2026-12-14", endsOn: "2026-12-16", status: "approved", reason: "", decidedBy: "" });
    const odd = leaveOf({ id: "l2", teammate: "p2", kind: "sabbatical", status: "lost" });
    expect([odd.person, odd.kind, odd.status]).toEqual(["p2", "annual", "requested"]);
  });

  test("a person row keeps a missing allowance as none", () => {
    expect(personOf({ id: "p1", name: "Asha Nair", team: "Support", allowance_days: 18 }).allowance).toBe(18);
    expect(personOf({ id: "p2", name: "Ravi" }).allowance).toBe(null);
  });

  // Task 6499. The answer of a request was lost, and the list then shows it. "Send request" must still look for it.
  test("a request whose answer was lost is no clash with itself, and any other leave still is", () => {
    const draft = { person: "p1", kind: "annual" as const, startsOn: "2026-12-24", endsOn: "2026-12-24", reason: "" };
    const row = { teammate: { id: "p1" }, kind: "annual", starts_on: "2026-12-24", ends_on: "2026-12-24", status: "requested" };
    const stored = leaveOf({ id: "l1", ...row });
    const other = leaveOf({ id: "l2", ...row, status: "approved" });
    const seen = (lost: Record<string, unknown> | null, ...rows: ReturnType<typeof leaveOf>[]) =>
      requestProblems(draft, rows.filter((l) => !isRequest(l, lost))).length;
    expect(seen(null, stored)).toBe(1);
    expect(seen(requestData(draft), stored)).toBe(0);
    expect(seen(requestData(draft), stored, other)).toBe(1);
  });

  test("a request is sent as requested, with the person as a relation and no empty reason", () => {
    expect(requestData({ person: "p1", kind: "casual", startsOn: "2026-12-14", endsOn: "2026-12-14", reason: "  " })).toEqual({
      teammate: { id: "p1" }, kind: "casual", starts_on: "2026-12-14", ends_on: "2026-12-14", status: "requested",
    });
  });

  test("a new person leaves out an empty value, and an update clears it", () => {
    expect(personData({ name: " Asha Nair ", team: "", email: "", allowance: "18" }, false)).toEqual({ name: "Asha Nair", allowance_days: 18 });
    expect(personData({ name: "Asha Nair", team: "", email: "", allowance: "" }, true)).toEqual({
      name: "Asha Nair", team: null, email: null, allowance_days: null,
    });
  });

  test("the sample team is marked, and its month holds a clash and requests that wait", () => {
    for (const today of ["2026-12-12", "2027-02-01", "2026-08-31"]) {
      const leave = sampleLeave(today);
      const days = monthDays(Number(today.slice(0, 4)), Number(today.slice(5, 7)) - 1);
      expect(leave.every((l) => isSample(l.id) && isSample(l.person))).toBe(true);
      // Each sample leave starts and ends on a working day of the month of today.
      expect(leave.every((l) => isWorkingDay(l.startsOn) && isWorkingDay(l.endsOn) && l.startsOn >= days[0] && l.endsOn <= days[days.length - 1])).toBe(true);
      expect(leave.filter((l) => l.status === "requested").length).toBe(2);
      const found = clashes(leave, SAMPLE_PEOPLE, days[0], days[days.length - 1]);
      expect(found.length > 0 && found.every((c) => c.team === "Support")).toBe(true);
    }
  });
}
