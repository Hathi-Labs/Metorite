/**
 * The tests of the writes of a survey (`../data.ts`): what a save, an edit, a finish and a review send, and what stops them.
 * They import no test library: vitest's `it` and `expect` fit the `TestKit`.
 */
import {
  MAX_ITEMS, afterPlan, changePlan, clearBox, draftOf, draftProblems, editFormOf, editProblems, itemBoxes, newSurvey, noBoxes, noWork, savePlan, stillOpen, surveyFormOf, type Action, type
  Boxes, type Plan, type SurveyForm, type Work,
} from "../data";
import { isoTime } from "../surveying";


/** The two calls of a test runner that these tests use. */
export interface TestKit {
  test(name: string, run: () => void): void;
  expect(value: unknown): { toBe(expected: unknown): void; toEqual(expected: unknown): void };
}

const NOW = new Date(2026, 11, 24, 10, 0).getTime();
const TODAY = "2026-12-24";
const AT = isoTime(NOW);
const EARLY = isoTime(NOW - 3_600_000);
const BY = { name: "Asha Kulkarni", email: "Asha@Example.in", now: NOW };
const BEN = { name: "Ben Dsouza", email: "ben@example.in", now: NOW + 5000 };
const NO_EMAIL = { ...BY, email: "" };

type Raw = Record<string, unknown>;
const record = (extra: Raw = {}): Raw => ({
  id: "s1", code: "S-7K3QD", site: "Roof of plant 2", customer: "Lotus Packaging", surveyor: "asha@example.in", surveyor_name: "Asha Kulkarni", day: TODAY, address: "Plot 14\nPune", contact: "Farah Shaikh",
  phone: "+91 98000 10101", brief: "Can it carry panels?", status: "planned", files: [{ id: "d1" }], notes: "Gate 2", line_count: 1, last_line_at: EARLY, added_by: "Meera Nair", added_by_email: "meera@example.in", ...extra,
});
const line = (position: number, extra: Raw = {}): Raw => ({ id: `l${position}`, position, kind: "planned", status: "planned", author: "Meera", author_email: "meera@example.in", saved_at: EARLY, ...extra });
const CHECKS: Raw[] = [{ id: "c1", position: 1, label: "Fence" }, { id: "c2", position: 2, label: "Ladder" }, { id: "c3", position: 3, label: "Water" }];
const READINGS: Raw[] = [{ id: "r1", position: 1, label: "Length", value: 42.5, unit: "m", author: "Asha Kulkarni", author_email: "asha@example.in", measured_at: EARLY }];
const PHOTOS: Raw[] = [{ id: "p1", position: 1, photo: { id: "f1" }, label: "Gate", item: { id: "c1" }, author: "Asha Kulkarni", added_at: EARLY }];
const survey = (extra: Raw = {}, more: { checks?: Raw[]; readings?: Raw[]; photos?: Raw[]; lines?: Raw[] } = {}): SurveyForm =>
  surveyFormOf(record(extra), { checks: CHECKS, readings: READINGS, photos: PHOTOS, lines: [line(1)], ...more });
const ANSWERED = CHECKS.map((c) => ({ ...c, answer: "ok", answered_by: "Asha Kulkarni" }));
const inReview = (extra: Raw = {}, checks: Raw[] = ANSWERED) => survey({ status: "in review", started_at: EARLY, finished_at: EARLY, ...extra }, { checks });

const work = (change: Partial<Work>): Boxes => ({ ...noBoxes(), work: { ...noWork(), ...change } });
const ok = (note = "") => ({ answer: "ok" as const, note, at: AT });
const bad = (note = "") => ({ answer: "problem" as const, note, at: AT });
const planOf = (v: SurveyForm, action: Action, b: Boxes = noBoxes(), by = BY, item = "") => changePlan(v, draftOf(b, action, v, item), by);
const dataOf = (p: Plan | null) => (p?.args.data ?? {}) as Raw;
const lineIn = (p: Plan | null) => (dataOf(p).lines as { data: Raw }[])[0].data;
const wrong = (v: SurveyForm, action: Action, b: Boxes = noBoxes(), item = "") => Object.keys(draftProblems(v, draftOf(b, action, v, item))).sort().join(",");
/** The store after a write: the page makes the same change on a sample. */
const store = (v: SurveyForm, p: Plan | null): SurveyForm => afterPlan(v, p!);

export default function tests({ test, expect }: TestKit): void {
  test("a new survey is one write, with its checklist and the first line of its history", () => {
    const form = newSurvey(TODAY, { code: "S-AAAAA", site: " Roof ", brief: "Look", checks: itemBoxes([" Fence ", "Water"]), surveyor: { email: "ben@example.in", name: "Ben" } });
    expect(savePlan(form, BY)).toEqual({ action: "object:survey.create", args: { data: {
      code: "S-AAAAA", site: "Roof", brief: "Look", day: TODAY, surveyor: "ben@example.in", surveyor_name: "Ben", status: "planned", line_count: 1, last_line_at: AT, added_by: "Asha Kulkarni", added_by_email: "asha@example.in",
      checks: [{ data: { label: "Fence", position: 1 } }, { data: { label: "Water", position: 2 } }],
      lines: [{ data: { kind: "planned", status: "planned", author: "Asha Kulkarni", author_email: "asha@example.in", saved_at: AT, position: 1, day: TODAY, surveyor_name: "Ben" } }],
    } } });
    expect([savePlan(form, NO_EMAIL), savePlan({ ...form, day: "" }, BY)]).toEqual([null, null]);
    // The largest checklist and its line fit the 49 lines of one save.
    expect(MAX_ITEMS + 1 <= 49).toBe(true);
  });

  // Mutation: write the day, the surveyor or the status in `savePlan`. The plan of a saved survey has one owner, and it is not the editor.
  test("an edit writes what differs, names the files, and leaves a line with a place", () => {
    const v = survey();
    const plan = savePlan({ ...editFormOf(v), site: "Roof 3", notes: " " , day: "2027-01-01" }, BY, v);
    expect(plan).toEqual({ action: "object:survey.update", args: { id: "s1", data: {
      site: "Roof 3", notes: null, files: [{ id: "d1" }], line_count: 2, last_line_at: AT,
      lines: [{ data: { kind: "details changed", status: "planned", author: "Asha Kulkarni", author_email: "asha@example.in", saved_at: AT, position: 2, note: "Changed: Site, Notes.", slot: "s1:2" } }],
    } } });
  });

  // The heart of the app: one save, one update, one line. Mutation: send a row with no label, and the card names an id only.
  test("one save holds the answers, the measurements and the photos in one update with one line", () => {
    const v = survey();
    const b = work({
      answers: { c1: ok(), c2: { ...bad(" Broken "), at: EARLY } }, items: [{ key: "k1", label: " Gutter ", ...bad("Loose") }], readings: [{ key: "k2", label: "Width", value: 18.2, unit: "m", at: AT }],
      fixes: { r1: { label: "Length", value: "43", unit: "m" } }, photos: [{ key: "k3", id: "f9", name: "a.png", label: "Ladder", item: "c2", at: AT }], photoFixes: { p1: { label: "Main gate", item: "" } },
    });
    const who = { answered_by: "Asha Kulkarni", answered_by_email: "asha@example.in" };
    expect(planOf(v, "save", b)).toEqual({ action: "object:survey.update", args: { id: "s1", data: {
      checks: [{ id: "c1", data: { label: "Fence", answer: "ok", note: null, ...who, answered_at: AT } }, { id: "c2", data: { label: "Ladder", answer: "problem", note: "Broken", ...who, answered_at: EARLY } },
        { data: { label: "Gutter", position: 4, answer: "problem", note: "Loose", ...who, answered_at: AT } }],
      readings: [{ data: { label: "Width", value: 18.2, unit: "m", author: "Asha Kulkarni", author_email: "asha@example.in", measured_at: AT, position: 2 } },
        { id: "r1", data: { label: "Length", value: 43, unit: "m", was: "42.5 m", corrected_by: "Asha Kulkarni", corrected_by_email: "asha@example.in", corrected_at: AT } }],
      photos: [{ data: { photo: { id: "f9" }, label: "Ladder", item: { id: "c2" }, author: "Asha Kulkarni", author_email: "asha@example.in", added_at: AT, position: 2 } }, { id: "p1", data: { label: "Main gate", item: null } }],
      // The first press on the site is the start, and not the time of the save.
      started_at: EARLY, status: "in progress", line_count: 2, last_line_at: AT, files: [{ id: "d1" }],
      lines: [{ data: { kind: "started", status: "in progress", author: "Asha Kulkarni", author_email: "asha@example.in", saved_at: AT, position: 2, note: "3 answers, 2 measurements and 2 photos.", before: "Length: 42.5 m, now 43 m", slot: "s1:2" } }],
    } } });
    expect([planOf(v, "save", b, NO_EMAIL), planOf(v, "save"), planOf(inReview(), "save", b)]).toEqual([null, null, null]);
  });

  // Mutation: leave out the check of the note, or of a new item.
  test("a finish needs an answer to each item, and a note for each problem", () => {
    const v = survey();
    const b = work({ answers: { c1: ok(), c2: bad() }, items: [{ key: "k1", label: "Gutter", answer: "", note: "", at: AT }] });
    expect(stillOpen(v, b.work).map((o) => [o.label, o.why])).toEqual([["Ladder", "needs a note"], ["Water", "no answer"], ["Gutter", "no answer"]]);
    expect([planOf(v, "finish", b), wrong(v, "finish", b), wrong(v, "save", b)]).toEqual([null, "open", ""]);
    const all = work({ answers: { c1: ok(), c2: bad("Broken"), c3: { answer: "not applicable", note: "", at: AT } } });
    const p = planOf(v, "finish", all);
    expect([dataOf(p).status, dataOf(p).finished_at, lineIn(p).kind, lineIn(p).note]).toEqual(["in review", AT, "finished", "3 answers."]);
    const after = store(v, p);
    expect([after.openItems, after.openProblems, after.items]).toEqual([0, 1, 3]);
  });
}
