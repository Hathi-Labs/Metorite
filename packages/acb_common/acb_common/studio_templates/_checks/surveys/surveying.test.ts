/**
 * More tests of the rules of the site survey app (`surveys/screens/surveys/surveying.ts`): the numbers, the checklists and the
 * text of the report. `data.test.ts` beside it says why they stand here. They hold in each time zone.
 */
import {
  CHECKLISTS, answerOf, boxValue, codeOf, emailOf, isoTime, kindOf, names, newCode, nextStep, sizeText, statusOf, surveyReport, typedValue, type ForReport, type Standing, type Status,
} from "../../surveys/screens/surveys/surveying";

/** The two calls of a test runner that these tests use. */
export interface TestKit {
  test(name: string, run: () => void): void;
  expect(value: unknown): { toBe(expected: unknown): void; toEqual(expected: unknown): void };
}

const TODAY = "2026-12-24";
const row = (code: string, status: Status, day: string, surveyor = "asha@example.in"): Standing & { code: string } => ({ code, status, day, surveyor });

export default function tests({ test, expect }: TestKit): void {
  test("the next step says what to do in each status", () => {
    expect(nextStep(row("A", "planned", TODAY, ""))).toBe("Choose the surveyor who goes there.");
    expect(nextStep({ ...row("A", "accepted", TODAY), openProblems: 2 })).toBe("Solve the problems that are open.");
    expect([nextStep(row("A", "accepted", TODAY)), nextStep(row("A", "cancelled", TODAY))]).toEqual(["", ""]);
  });

  test("a typed value takes a point and groups of digits, and nothing that is not clear", () => {
    expect(["12.5", " 7 ", "-3.25", "1,200", "1,20,000.5", ".5", "0", "-0"].map(typedValue)).toEqual([12.5, 7, -3.25, 1200, 120000.5, 0.5, 0, 0]);
    expect(["", "-", ".", "12,5", "1,2,3", "12.5 m", "1e5", "0.12345", "5.", "9999999999", "1.2.3", "Infinity"].map(typedValue)).toEqual(Array.from({ length: 12 }, () => null));
    expect([boxValue(0.1 + 0.2), boxValue(120000.5), sizeText({ value: 0.1 + 0.2, unit: "m" }), sizeText({ value: 120000, unit: "" })]).toEqual(["0.3", "120000.5", "0.3 m", "1,20,000"]);
  });

  test("a survey number, an email, and the values that the store does not know", () => {
    expect([codeOf(" s-7k3qd "), codeOf("7K3QD"), codeOf("roof"), newCode(() => 0)]).toEqual(["S-7K3QD", "S-7K3QD", "ROOF", "S-22222"]);
    expect([emailOf(" Ben@Example.IN "), emailOf("ben@"), emailOf("Ben")]).toEqual(["ben@example.in", null, null]);
    expect([statusOf("x").id, kindOf("toString"), answerOf("maybe"), names(["A", "B"]), names(["A", "B", "C", "D", "E"])]).toEqual(["planned", "details changed", "", "A, B", "A, B, C and 2 more"]);
  });

  test("each ready checklist has different items, and each one fits", () => {
    for (const c of CHECKLISTS) expect([c.items.length > 5 && c.items.length <= 40, new Set(c.items.map((i) => i.toLowerCase())).size]).toEqual([true, c.items.length]);
    expect(CHECKLISTS.map((c) => c.id)).toEqual(["general", "solar", "telecom", "fitout"]);
  });

  // Mutation: put the notes, the reason or an email in the text.
  test("the report holds the checklist, the measurements and the problems, and no email", () => {
    const v: ForReport & { notes: string; reason: string } = {
      code: "S-7K3QD", site: "Roof of plant 2", address: "Plot 14\nPune", customer: "Lotus", surveyorName: "Asha Kulkarni", brief: "Can it carry panels?", startedAt: isoTime(new Date(2026, 11, 24, 23, 30).getTime()),
      status: "accepted", day: "2026-12-20", surveyor: "asha@example.in", notes: "Gate 2", reason: "Look again",
      checks: [{ label: "Fence", answer: "ok", note: "New", solvedNote: "" }, { label: "Ladder", answer: "problem", note: "Broken", solvedNote: "New one" }, { label: "Board", answer: "problem", note: "Full", solvedNote: "" }, { label: "Water", answer: "not applicable", note: "", solvedNote: "" }],
      readings: [{ label: "Length", value: 42.5, unit: "m" }], photos: [{ label: "Roof" }],
    };
    const text = surveyReport(v);
    expect(text).toBe([
      "Site survey S-7K3QD\nSite: Roof of plant 2\nAddress: Plot 14, Pune\nCustomer: Lotus\nDay: 24 Dec 2026\nSurveyor: Asha Kulkarni", "What to find out:\nCan it carry panels?",
      "Problems (1 open):\n- Ladder: Broken. Solved: New one\n- Board: Full", "Checklist:\n- Fence: OK, New\n- Ladder: Problem\n- Board: Problem\n- Water: Not applicable", "Measurements:\n- Length: 42.5 m",
      "1 photo is in the app, and not in this text.",
    ].join("\n\n"));
    expect(/@|Gate 2|Look again/.test(text)).toBe(false);
    // A member with no name shows by the email in the app, and never in the report.
    const plain = surveyReport({ ...v, surveyorName: "asha@example.in", status: "in review", startedAt: "", checks: [], readings: [], photos: [] });
    expect([/@/.test(plain), plain.includes("Day: 20 Dec 2026"), plain.includes("not accepted yet"), plain.includes("Problems:\nNone.")]).toEqual([false, true, true, true]);
  });
}
