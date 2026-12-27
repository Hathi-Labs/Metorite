/**
 * The tests of the one write of a survey (`../data.ts`). They import no test library: vitest's `it` and `expect` fit the
 * `TestKit`. Metorite keeps more tests of this app outside its folder, because an app holds at most 256 KiB of files.
 */
import { afterPlan, changePlan, draftOf, itemBoxes, newSurvey, noBoxes, noWork, savePlan, shownChecks, answered, stillOpen, surveyFormOf, type Boxes, type SurveyForm, type Work } from "../data";

/** The two calls of a test runner that these tests use. */
export interface TestKit {
  test(name: string, run: () => void): void;
  expect(value: unknown): { toBe(expected: unknown): void; toEqual(expected: unknown): void };
}

const NOW = new Date(2026, 11, 24, 10, 0).getTime();
const BY = { name: "Asha Kulkarni", email: "asha@example.in", now: NOW };
const row = { id: "s1", code: "S-7K3QD", site: "Roof", surveyor: "asha@example.in", day: "2026-12-24", brief: "Look", status: "planned", line_count: 1 };
const survey = (): SurveyForm => surveyFormOf(row, { checks: [{ id: "c1", position: 1, label: "Fence" }, { id: "c2", position: 2, label: "Ladder" }], readings: [], photos: [], lines: [{ id: "l1", position: 1, kind: "planned" }] });
const say = (v: SurveyForm, w: Work, i: number, answer: "ok" | "problem"): Work => answered(w, shownChecks(v, w)[i], { answer }, NOW);
const boxed = (work: Work): Boxes => ({ ...noBoxes(), work });

export default function tests({ test, expect }: TestKit): void {
  test("a new survey is one write, with its checklist and the first line of its history", () => {
    const form = newSurvey("2026-12-24", { site: "Roof", brief: "Look", checks: itemBoxes(["Fence", "Water"]) });
    const plan = savePlan(form, BY)!;
    const data = plan.args.data as Record<string, unknown[]>;
    expect([plan.action, data.checks.length, data.lines.length]).toEqual(["object:survey.create", 2, 1]);
    expect(savePlan(form, { ...BY, email: "" })).toBe(null);
  });

  // Mutation: send a row with no label, and the approval card names an id only.
  test("one save holds each answer in one update with one line of the history", () => {
    const v = survey();
    const plan = changePlan(v, draftOf(boxed(say(v, noWork(), 0, "ok")), "save", v), BY)!;
    const data = plan.args.data as { status: string; checks: { id: string; data: { label: string; answer: string } }[]; lines: { data: { slot: string } }[] };
    expect([data.status, data.checks.map((c) => [c.id, c.data.label, c.data.answer]), data.lines.map((l) => l.data.slot)]).toEqual(["in progress", [["c1", "Fence", "ok"]], ["s1:2"]]);
    expect(afterPlan(v, plan).checks[0].answer).toBe("ok");
  });

  // Mutation: leave out the check of the note.
  test("a finish needs an answer to each item, and a note for each problem", () => {
    const v = survey();
    const w = say(v, noWork(), 1, "problem");
    expect(stillOpen(v, w).map((o) => [o.label, o.why])).toEqual([["Fence", "no answer"], ["Ladder", "needs a note"]]);
    expect(changePlan(v, draftOf(boxed(w), "finish", v), BY)).toBe(null);
  });
}
