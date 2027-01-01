/**
 * More tests of the site survey app (`surveys/screens/surveys/data.ts`): the size of a save, two members at once, an answer
 * that was lost, and the samples. They stand outside the folder of the app, because an installed app held at most 256 KiB
 * of files then (5 MiB now), and its own tests count. `referenceApps.test.ts` runs both. Each one takes the `TestKit`.
 */
import {
  editProblems, newSurvey, MAX_CHANGES, MAX_ITEMS, afterPlan, allows, answered, askedCode, changeDone, changePlan, changedSince, clearBox, copyOf, createdId, draftOf, draftProblems, earlyText, editFormOf, fitBoxes, goneText,
  hasRoom, itemBoxes, lineCount, lineDetail, lineText, movedOn, newsOf, nextAt, noBoxes, noWork, realWork, relocked, rowOf, sameStored, savePlan, searched, settle, settledBoxes, shownChecks, staleNotice,
  stillOpen, surveyFormOf, surveyRowOf, surveyorChoices, typedIn, whoseChange, withLostFile, workCount, workSize, workText, type Action, type Boxes, type Plan, type SurveyForm,
  type Work,
} from "../../surveys/screens/surveys/data";
import { isSampleId, sampleForms, sampleRows } from "../../surveys/screens/surveys/samples";
import { CHECKLISTS, isoTime, mySurveys, needsAction } from "../../surveys/screens/surveys/surveying";


/** The two calls of a test runner that these tests use. */
export interface TestKit {
  test(name: string, run: () => void): void;
  expect(value: unknown): { toBe(expected: unknown): void; toEqual(expected: unknown): void };
}

const NOW = new Date(2026, 11, 24, 10, 0).getTime();
const TODAY = "2026-12-24";
const AT = isoTime(NOW);
const ME = "asha@example.in";
const EARLY = isoTime(NOW - 3_600_000);
const BY = { name: "Asha Kulkarni", email: "Asha@Example.in", now: NOW };
const NO_EMAIL = { ...BY, email: "" };
const BEN = { name: "Ben Dsouza", email: "ben@example.in", now: NOW + 5000 };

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

const words = (id: string) => String(CHECKS.find((c) => c.id === id)?.label ?? id.replace(/^x/, "Item "));
type Loose = Partial<Omit<Work, "answers" | "photos" | "photoFixes"> & { answers: Record<string, Omit<Work["answers"][string], "of">>; photos: Omit<Work["photos"][number], "of">[]; photoFixes: Record<string, { label: string; item: string }> }>;
const withWords = <T extends { item: string }>(p: T) => ({ ...p, of: p.item ? words(p.item) : "" });
/** The work of the page. An answer and a photo carry the words of their item. */
const work = ({ answers = {}, photos = [], photoFixes = {}, ...change }: Loose): Boxes => ({ ...noBoxes(), work: {
  ...noWork(), ...change, answers: Object.fromEntries(Object.entries(answers).map(([id, a]) => [id, { ...a, of: words(id) }])), photos: photos.map(withWords),
  photoFixes: Object.fromEntries(Object.entries(photoFixes).map(([id, f]) => [id, withWords(f)])),
} });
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
      lines: [{ data: { kind: "started", status: "in progress", author: "Asha Kulkarni", author_email: "asha@example.in", saved_at: AT, position: 2, note: "3 answers, 2 measurements and 2 photos.", before: "Length: 42.5 m, now 43 m\nOK: Fence\nProblem: Ladder, Gutter", slot: "s1:2" } }],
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

  test("the editor names each thing that stops a save", () => {
    const form = newSurvey("");
    expect(Object.keys(editProblems(form)).sort()).toEqual(["brief", "checks", "day", "site"]);
    const good = newSurvey(TODAY, { site: "Roof", brief: "Look", checks: itemBoxes(["Fence", "", "fence "]) });
    expect([editProblems(good)[good.checks[1].key], editProblems(good)[good.checks[2].key]]).toEqual(["Enter the item, or remove it.", "The list has this item already."]);
    expect("checks" in editProblems({ ...good, checks: itemBoxes(Array.from({ length: 41 }, (_, i) => `I${i}`)) })).toBe(true);
    expect(editProblems({ ...good, checks: itemBoxes(["Fence"]), surveyor: { email: "", name: "Ben" } })).toEqual({ surveyor: "Enter a whole email, such as name@company.in, or choose Nobody yet." });
    const v = survey();
    expect(editProblems(editFormOf(v), v)).toEqual({ same: "Nothing is different yet." });
  });

  test("the review: accept, send back with a reason, take back, and the note about an own survey", () => {
    const v = inReview({ reason: "Old words" });
    expect(lineIn(planOf(v, "accept")).note).toBe("The surveyor accepted this survey.");
    const other = planOf(v, "accept", noBoxes(), BEN);
    expect(["note" in lineIn(other), dataOf(other).reviewed_by_email, dataOf(other).reason, dataOf(other).status]).toEqual([false, "ben@example.in", null, "accepted"]);
    const b = { ...noBoxes(), back: { note: " Measure the north side " } };
    expect([wrong(v, "back"), dataOf(planOf(v, "back", b)).reason, lineIn(planOf(v, "back", b)).kind]).toEqual(["note", "Measure the north side", "sent back"]);
    expect([dataOf(planOf(v, "take back")).status, dataOf(planOf(v, "take back")).finished_at]).toEqual(["in progress", null]);
    const accepted = store(v, other);
    expect([dataOf(planOf(accepted, "back", b)).reviewed_at, planOf(accepted, "accept"), planOf(accepted, "cancel", { ...noBoxes(), cancel: { note: "No need" } })]).toEqual([null, null, null]);
  });

  test("a problem is solved with words, one by one, and it can open again", () => {
    const v = store(inReview({}, [{ ...ANSWERED[0], answer: "problem", note: "Bent" }, { ...ANSWERED[1], answer: "problem", note: "Broken" }, ANSWERED[2]]), planOf(inReview(), "accept"));
    const b = { ...noBoxes(), solve: { c1: "Straight again", c2: "x" } };
    expect([wrong(v, "solve", b, "c2"), wrong(v, "solve", b, "c1"), planOf(v, "solve", b, BY, "c3")]).toEqual(["solve-c2", "", null]);
    const p = planOf(v, "solve", b, BY, "c1");
    expect([(dataOf(p).checks as unknown[]).length, "status" in dataOf(p), lineIn(p).note]).toEqual([1, false, "Fence: Straight again"]);
    const after = store(v, p);
    expect([v.openProblems, after.openProblems, clearBox(b, draftOf(b, "solve", v, "c1")).solve]).toEqual([2, 1, { c2: "x" }]);
    expect([store(after, planOf(after, "open", noBoxes(), BY, "c1")).openProblems, planOf(v, "open", noBoxes(), BY, "c1")]).toEqual([2, null]);
  });

  // Mutation: let a locked row leave the list. Mutation: remove a row and make a new one, so a whole new list passes the 49 lines.
  test("an edited checklist keeps each row with an answer or a photo, and a new line takes the row of one that left", () => {
    const v = survey({ status: "in progress" }, { checks: [{ ...CHECKS[0] }, { ...CHECKS[1], answer: "ok" }, { ...CHECKS[2] }, { id: "c4", position: 4, label: "Road" }] });
    const form = editFormOf(v);
    expect(form.checks.map((c) => !!c.locked)).toEqual([true, true, false, false]);
    const checksOf = (checks: typeof form.checks) => dataOf(savePlan({ ...form, checks }, BY, v)).checks;
    expect(checksOf([form.checks[1], form.checks[0], ...itemBoxes(["Permit"])])).toEqual([
      { id: "c2", data: { label: "Ladder", position: 1 } }, { id: "c1", data: { label: "Fence", position: 2 } }, { id: "c3", data: { label: "Permit", position: 3 } }, { id: "c4", data: { label: "Road", removed: "yes" } },
    ]);
    const many = survey({}, { checks: Array.from({ length: 40 }, (_, i) => ({ id: `x${i}`, position: i + 1, label: `Old ${i}` })), photos: [] });
    const next = dataOf(savePlan({ ...editFormOf(many), checks: itemBoxes(Array.from({ length: 40 }, (_, i) => `New ${i}`)) }, BY, many)).checks as { id?: string }[];
    expect([next.length, next.every((c) => !!c.id)]).toEqual([40, true]);
    // Another member answered a line while this form was open: the row stays.
    expect((dataOf(savePlan({ ...form, checks: form.checks.slice(0, 1) }, BY, { ...v, checks: v.checks.map((c) => ({ ...c, answer: "ok" as const })) })).checks ?? null)).toBe(null);
  });

  test("a copy takes the checklist and the brief, and nothing of the site", () => {
    const c = copyOf(survey(), TODAY);
    expect([c.site, c.customer, c.address, c.surveyor.email, c.files.length, c.id, c.brief, c.checks.map((x) => x.label), c.checks.some((x) => x.id)]).toEqual(["", "", "", "", 0, undefined, "Can it carry panels?", ["Fence", "Ladder", "Water"], false]);
  });

  test("a changed answer and a measurement that leaves keep the old value in the history", () => {
    const v = survey({ status: "sent back", started_at: EARLY, reason: "Again" }, { checks: [{ ...CHECKS[0], answer: "problem", note: "Bent", solved_note: "Fixed" }, ...CHECKS.slice(1)] });
    const p = planOf(v, "save", work({ answers: { c1: ok() }, drops: ["r1"], photoDrops: ["p1"] }));
    expect(lineIn(p).before).toBe("Fence: OK, it was Problem, Bent, solved: Fixed\nLength: 42.5 m, taken out\nPhoto Gate: taken out");
    expect((dataOf(p).checks as { data: Raw }[])[0].data.solved_note).toBe(null);
    expect([dataOf(p).readings, dataOf(p).photos, "status" in dataOf(p), "started_at" in dataOf(p)]).toEqual([[{ id: "r1", data: { label: "Length", removed: "yes" } }], [{ id: "p1", data: { label: "Gate", photo: null } }], false, false]);
    const after = store(v, p);
    expect([after.readings.length, after.photos.length, after.status, after.last.readings]).toEqual([0, 0, "sent back", 1]);
  });

  test("a survey with no surveyor becomes the survey of the member who starts it, and the page says so", () => {
    const v = survey({ surveyor: null, surveyor_name: null });
    const p = planOf(v, "start");
    expect([dataOf(p).surveyor, dataOf(p).surveyor_name, dataOf(p).status, dataOf(p).started_at, lineIn(p).surveyor_name]).toEqual(["asha@example.in", "Asha Kulkarni", "in progress", AT, "Asha Kulkarni"]);
    expect(changeDone(v, p!, draftOf(noBoxes(), "start", v), BY).text?.startsWith("It had no surveyor, so it is yours now.")).toBe(true);
    expect("surveyor" in dataOf(planOf(survey(), "start", noBoxes(), BEN))).toBe(false);
  });

  test("the plan: a new day or a new surveyor leaves a line with the old day, and a cancelled survey needs a new day", () => {
    const v = survey();
    const plan = (change: Partial<Boxes["plan"]>) => ({ ...noBoxes(), plan: { ...noBoxes().plan, ...change } });
    const p = planOf(v, "plan", plan({ day: "2026-12-28", note: "Rain" }));
    expect([dataOf(p).day, "surveyor" in dataOf(p), "status" in dataOf(p), lineIn(p).day_before, lineIn(p).note]).toEqual(["2026-12-28", false, false, TODAY, "Rain"]);
    expect([wrong(v, "plan"), wrong(v, "plan", plan({ day: "" })), wrong(v, "plan", plan({ surveyor: { email: "", name: "Ben" } })), wrong(survey({ status: "in progress" }), "plan", plan({ surveyor: { email: "", name: "" } }))]).toEqual(["same", "day", "surveyor", "surveyor"]);
    const off = store(v, planOf(v, "cancel", { ...noBoxes(), cancel: { note: "No budget" } }));
    expect([off.status, off.reason, wrong(off, "plan"), allows(off, "save")]).toEqual(["cancelled", "No budget", "day", false]);
    const again = store(off, planOf(off, "plan", plan({ day: TODAY })));
    expect([again.status, again.reason, again.lines[0].kind]).toEqual(["planned", "", "planned again"]);
  });

  test("a press on the same answer takes it away, and a note goes with it", () => {
    const v = survey();
    const at = (w: Work, id = "c1") => shownChecks(v, w).find((c) => c.id === id)!;
    const one = answered(noWork(), at(noWork()), { answer: "problem" }, NOW);
    const two = answered(one, at(one), { note: "Bent" }, NOW);
    expect([at(two).answer, at(two).note, at(two).fresh]).toEqual(["problem", "Bent", true]);
    const three = answered(two, at(two), { answer: "problem" }, NOW);
    expect([at(three).answer, at(three).note, workCount(realWork(three, v))]).toEqual(["", "", 0]);
    expect(nextAt({ ...noWork(), readings: [{ key: "k", label: "A", value: 1, unit: "", at: AT }] }, NOW)).toBe(isoTime(NOW + 1000));
  });

  // Mutation: drop the count of rows or of bytes. The store then refuses a save, and an hour of work has no way out.
  test("the page refuses work that one save cannot take, and it never refuses what makes the work smaller", () => {
    const v = survey({}, { checks: Array.from({ length: 40 }, (_, i) => ({ id: `x${i}`, position: i + 1, label: `Item ${i}` })), photos: [] });
    const answers = Object.fromEntries(v.checks.map((c) => [c.id, ok()]));
    const readings = (n: number) => Array.from({ length: n }, (_, i) => ({ key: `k${i}`, label: `Side ${i}`, value: i, unit: "m", at: isoTime(NOW + i * 1000) }));
    const [full, over] = [work({ answers, readings: readings(8) }), work({ answers, readings: readings(9) })];
    expect([workSize(v, full, BY).rows, MAX_CHANGES, hasRoom(v, noBoxes(), full, BY), hasRoom(v, full, over, BY), hasRoom(v, over, full, BY), hasRoom(v, noBoxes(), full, BY, 1)]).toEqual([48, 48, true, false, true, false]);
    const sent = dataOf(planOf(v, "save", full));
    expect((["checks", "readings", "photos", "lines"] as const).reduce((n, k) => n + ((sent[k] as unknown[] | undefined)?.length ?? 0), 0)).toBe(49);
    // A note in Hindi takes three bytes for each letter. What the page takes always fits a card of 32 KB.
    const long = (n: number) => work({ answers: Object.fromEntries(v.checks.slice(0, n).map((c) => [c.id, bad("क".repeat(500))])) });
    const most = Array.from({ length: 40 }, (_, i) => i + 1).filter((n) => hasRoom(v, noBoxes(), long(n), BY)).pop()!;
    const bytes = new TextEncoder().encode(JSON.stringify(planOf(v, "finish", work({ ...long(most).work, answers: { ...Object.fromEntries(v.checks.slice(most).map((c) => [c.id, ok()])), ...long(most).work.answers } }))?.args ?? {})).length;
    expect([most > 10, most < 40, new TextEncoder().encode(JSON.stringify(planOf(v, "save", long(most))!.args)).length < 30_000, bytes < 32_768]).toEqual([true, true, true, true]);
    const photos = Array.from({ length: 16 }, (_, i) => ({ key: `p${i}`, id: `f${i}`, name: "a", label: "", item: "", at: AT }));
    expect([hasRoom(v, noBoxes(), work({ photos: photos.slice(0, 15) }), BY), hasRoom(v, noBoxes(), work({ photos }), BY)]).toEqual([true, false]);
  });

  test("a save says what stops it: a typed measurement with no Add, a wrong correction, a photo of the preview", () => {
    const v = survey();
    expect([wrong(v, "save"), wrong(v, "save", { ...work({ answers: { c1: ok() } }), typing: { label: "Wid", value: "", unit: "m", item: "" } })]).toEqual(["same", "typing"]);
    expect([wrong(v, "save", work({ fixes: { r1: { label: "Length", value: "12,5", unit: "m" } } })), wrong(v, "save", work({ photos: [{ key: "k", id: null, name: "a", label: "", item: "", at: AT }] }))]).toEqual(["fix-r1", "photos"]);
    // The unit that stays for the next measurement is no text of the member.
    expect(typedIn({ ...noBoxes(), typing: { label: "", value: "", unit: "kW", item: "" } }, v)).toEqual([]);
    expect(clearBox({ ...work({ answers: { c1: ok() } }), typing: { label: "a", value: "", unit: "kW", item: "" } }, { action: "save", item: "" }).typing).toEqual({ label: "", value: "", unit: "kW", item: "" });
  });

  test("the words of the work", () => {
    expect([workText(noWork()), workText(work({ answers: { c1: ok() }, drops: ["r1"] }).work), workText(work({ items: [{ key: "k", label: "A", answer: "", note: "", at: AT }] }).work)]).toEqual(["", "1 answer and 1 measurement", "1 new item"]);
  });

  // ── two members, and an answer that was lost ────────────────────────────────
  const settled = (writes: Plan[], fresh: SurveyForm, just: Plan | null, b: Boxes, action: Action = "save", before = survey()) => settle(writes.map((plan) => ({ plan, draft: draftOf(b, action, before) })), fresh, just);

  test("a change of somebody else is seen in each field, in each row and in the count of lines", () => {
    const v = survey();
    expect([changedSince(v, survey()), changedSince(v, null), changedSince(v, survey({ phone: "1" })), changedSince(v, survey({ files: [] })), changedSince(v, survey({}, { checks: CHECKS.slice(1) })), changedSince(v, survey({}, { readings: [{ ...READINGS[0], value: 43 }] })),
      changedSince(v, survey({}, { photos: [] })), changedSince(v, survey({ line_count: 2 }))]).toEqual([false, true, true, true, true, true, true, true]);
    expect([movedOn("Somebody else changed this survey at the same time."), movedOn("This record changed after the card was made."), movedOn("No"), createdId({ record: { id: "a" } }), createdId(null)]).toEqual([true, true, false, "a", null]);
    // A count of lines that is too low never takes a place twice.
    expect(lineCount(survey({ line_count: 1 }, { lines: [line(4), line(3)] }))).toBe(4);
  });

  // Mutation: keep the sent answers or the sent photo in the boxes. The next save then stores them twice.
  test("a save whose answer was lost, and that landed, leaves the boxes, and the work of after it stays", () => {
    const v = survey();
    const b = work({ answers: { c1: ok(), c2: bad("Broken") }, items: [{ key: "k1", label: "Gutter", ...bad("Loose") }], readings: [{ key: "k2", label: "Width", value: 18, unit: "m", at: AT }], photos: [{ key: "k3", id: "f9", name: "a.png", label: "Roof", item: "", at: AT }] });
    const plan = planOf(v, "save", b)!;
    const fresh = store(v, plan);
    const ends = settled([plan], fresh, plan, b);
    expect([ends.own, ends.left.length, whoseChange(plan, fresh)]).toEqual(["mine", 0, "mine"]);
    expect(workCount(settledBoxes(b, v, fresh, ends.clear).work)).toBe(0);
    // The member went on after the drop: another answer, a new note on a sent item, new words of a sent photo, and one more measurement.
    const more: Boxes = { ...b, work: { ...b.work, answers: { ...b.work.answers, c1: { ...bad("Bent"), of: "Fence" }, c3: { ...ok(), of: "Water" } }, items: [{ ...b.work.items[0], note: "Loose at the corner" }], readings: [...b.work.readings, { key: "k9", label: "Height", value: 3, unit: "m", at: AT }], photos: [{ ...b.work.photos[0], label: "Roof, north" }] } };
    const left = settledBoxes(more, v, fresh, ends.clear).work;
    const gutter = fresh.checks.find((c) => c.label === "Gutter")!.id;
    const shot = fresh.photos.find((p) => p.file === "f9")!.id;
    expect([Object.keys(left.answers).sort(), left.answers[gutter].note, left.items.length, left.readings.map((r) => r.label), left.photos.length, left.photoFixes[shot]])
      .toEqual([["c1", "c3", gutter].sort(), "Loose at the corner", 0, ["Height"], 0, { label: "Roof, north", item: "", of: "" }]);
    const again = dataOf(planOf(fresh, "save", { ...more, work: left }));
    expect([JSON.stringify(again).includes("f9"), (again.readings as unknown[]).length]).toEqual([false, 1]);
  });

  test("a stored photo that another member took out leaves the boxes too, because the store takes its file no more", () => {
    const v = survey();
    const b = work({ photos: [{ key: "k3", id: "f9", name: "a.png", label: "", item: "", at: AT }] });
    const plan = planOf(v, "save", b)!;
    const landed = store(v, plan);
    const gone = store(landed, planOf(landed, "save", work({ photoDrops: [landed.photos[1].id] }), BEN));
    const ends = settled([plan], gone, null, b);
    expect([ends.mine.length, settledBoxes(b, v, gone, ends.clear).work.photos.length]).toEqual([1, 0]);
    const said = staleNotice({ plan, what: "The change", before: v, me: ME, draft: draftOf(b, "save", v), boxes: b }, "before", ends, gone).notice;
    expect([said.title.startsWith("Check"), said.text?.includes("A photo of your earlier change is not in the survey any more.")]).toEqual([true, true]);
  });

  test("something that left the page after it went out, and that is stored, has its name in the notice", () => {
    const v = survey();
    const b = work({ readings: [{ key: "k2", label: "Width", value: 18, unit: "m", at: AT }] });
    const plan = planOf(v, "save", b)!;
    const fresh = store(v, plan);
    const text = staleNotice({ plan, what: "The change", before: v, me: ME, draft: draftOf(b, "save", v), boxes: noBoxes() }, "before", settled([plan], fresh, null, b), fresh).notice.text ?? "";
    expect(text.includes("You took this out of the page after it went out, and it is stored: Width.")).toBe(true);
  });

  test("another member came first: the work stays, and the page names what both changed", () => {
    const v = survey();
    const b = work({ answers: { c1: ok(), c2: bad("Broken") } });
    const plan = planOf(v, "save", b)!;
    const fresh = store(v, planOf(v, "save", work({ answers: { c1: bad("Bent") } }), BEN));
    const said = (state: "before" | "unsure" | "refused", just: Plan | null) => {
      const ends = settled(just ? [plan] : [], fresh, just, b);
      return [staleNotice({ plan, what: "The change to it", before: v, me: ME, draft: draftOf(b, "save", v), boxes: b }, state, ends, fresh).notice, workCount(settledBoxes(b, v, fresh, ends.clear).work)] as const;
    };
    const [before, count] = said("before", null);
    expect([before.title, count]).toEqual(["S-7K3QD, Roof of plant 2 changed. Check it, then try again.", 2]);
    expect(before.text).toBe("Somebody else changed this survey after you opened it. Nothing is saved. The status is In progress. What you did not save is still here. Somebody else also changed this: Fence, now Problem, Bent. Yours takes the place of theirs when you save. Press Undo to keep theirs.");
    expect([whoseChange(plan, fresh), said("unsure", plan)[0].text?.startsWith("Another change came first. Your change is not saved.")]).toEqual(["other", true]);
    // Not there yet: it can still land, so it stays open, and nothing leaves the boxes.
    const absent = settled([plan], v, plan, b);
    expect([absent.own, absent.left.length, absent.clear.length]).toEqual(["absent", 1, 0]);
  });

  // The fault of task 6940. The write of before the reload landed, and `settle` knows nothing of it. Mutation: read `own` as empty.
  test("an own save that the page did not know is named as the change of the member, with what is stored", () => {
    const v = survey();
    const height = { readings: [{ key: "k2", label: "Height", value: 3, unit: "m", at: AT }], photos: [{ key: "k3", id: "f9", name: "a.png", label: "Mast", item: "", at: AT }], answers: { c1: ok() } };
    const b = work(height);
    const plan = planOf(v, "save", b)!;
    const said = (fresh: SurveyForm, state: "before" | "refused" = "before", me = ME) =>
      staleNotice({ plan, what: "The change to it", before: v, me, draft: draftOf(b, "save", v), boxes: b }, state, settled([], fresh, null, b), fresh).notice.text ?? "";
    const mine = store(v, plan);
    const own = "You changed this survey after this page read it, and that change is stored: it is started, with 1 answer, 1 measurement and 1 photo. It holds: Height 3 m, OK: Fence, photo Mast.";
    const look = "This press saved nothing. Look at it first, so you do not save the same thing twice.";
    for (const state of ["before", "refused"] as const) expect([said(mine, state).startsWith(`${own} ${look}`), said(mine, state).includes("Somebody else")]).toEqual([true, false]);
    // The other member does the same: nothing of it is of this member. With no email, the page claims nothing.
    const theirs = store(v, planOf(v, "save", b, BEN));
    expect([said(theirs).startsWith("Somebody else changed this survey after you opened it. Nothing is saved."), said(theirs).includes("You changed")]).toEqual([true, false]);
    expect(said(mine, "before", "").startsWith("Somebody else changed this survey")).toBe(true);
    // Both of them: the page names the own part only, and it says that there is more.
    const two = store(mine, planOf(mine, "save", work({ readings: [{ key: "k4", label: "Depth", value: 9, unit: "m", at: AT }] }), BEN));
    expect([said(two).includes("Height 3 m"), said(two).includes("Depth"), said(two).includes("Somebody else changed it too.")]).toEqual([true, false, true]);
    // Ben corrects the row of Asha, and it keeps her name. Mutation: drop the filter of `fixedAt`, or list the new photos always. The page then says that she entered 5 m.
    const fixed = said(store(mine, planOf(mine, "save", work({ fixes: { [mine.readings.find((r) => r.label === "Height")!.id]: { label: "Height", value: "5", unit: "m" } } }), BEN)));
    expect([fixed.startsWith("You changed this survey"), fixed.includes("Height"), fixed.includes("Mast"), fixed.includes("OK: Fence")]).toEqual([true, false, false, true]);
    // A line that the page did not read can be of anybody.
    expect(newsOf(1, { ...mine, lineCount: 5 }, ME).others).toBe(true);
  });

  test("the page never says that somebody else gave the answer that this member stored in another place", () => {
    const v = survey();
    const b = work({ answers: { c1: ok() } });
    const plan = planOf(v, "save", b)!;
    const fresh = store(v, planOf(v, "save", work({ answers: { c1: bad("Bent") } })));
    const text = staleNotice({ plan, what: "The change to it", before: v, me: ME, draft: draftOf(b, "save", v), boxes: b }, "before", settled([], fresh, null, b), fresh).notice.text ?? "";
    // The page knows its first write, and not the second one of this member from another place. Mutation: give `workMoved` no news then.
    const sent = { plan, draft: draftOf(b, "save", v) };
    const landed = store(v, plan);
    const later = store(landed, planOf(landed, "save", work({ answers: { c1: bad("Bent") } })));
    const again = work({ answers: { c1: { ...ok("Dry"), at: AT } } });
    const two = staleNotice({ plan: planOf(v, "save", again)!, what: "The change to it", before: v, me: ME, draft: draftOf(again, "save", v), boxes: again }, "before", settle([sent], later, null), later).notice.text ?? "";
    expect([two.startsWith("Your earlier change is stored"), two.includes("You also changed this: Fence"), two.includes("Somebody else")]).toEqual([true, true, false]);
    expect([text.includes("You also changed this: Fence, now Problem, Bent. What is on this page takes its place when you save. Press Undo to keep the stored one."), text.includes("Somebody else")]).toEqual([true, false]);
  });

  test("an item, a measurement or a survey that is gone takes its box with it, and the page says it", () => {
    const v = survey();
    const b = work({ answers: { c1: ok(), c3: ok() }, fixes: { r1: { label: "Length", value: "43", unit: "m" } } });
    const fresh = survey({}, { checks: CHECKS.slice(0, 2), readings: [{ ...READINGS[0], removed: "yes" }] });
    expect([Object.keys(fitBoxes(b, fresh).work.answers), goneText(b, v, fresh)]).toEqual([["c1"], "The checklist does not have this item any more, or it has other words now: Water (OK). Your answer stays on this page as an item of its own, with its note. Somebody took this out, so your change of it is not kept: Length, 43 m."]);
    expect(goneText(b, v, inReview()).startsWith("Your answers, measurements and photos are not saved. They stay on this page")).toBe(true);
    expect(workCount(fitBoxes(b, survey({ status: "cancelled" })).work)).toBe(3);
    const c = { ...noBoxes(), cancel: { note: "No budget" }, plan: { ...noBoxes().plan, day: "2027-01-01" } };
    expect([goneText(c, v, inReview()), fitBoxes(c, inReview()).cancel.note]).toEqual(["What you entered under the plan and Cancel is not kept, because the survey does not take it any more.", ""]);
  });

  test("an item that two members add is one item, and the second answer goes to it", () => {
    const b = work({ items: [{ key: "k1", label: "gutter", ...bad("Loose") }] });
    const fresh = survey({}, { checks: [...CHECKS, { id: "c9", position: 4, label: "Gutter", answer: "ok" }] });
    const w = realWork(b.work, fresh);
    expect([w.items.length, w.answers.c9.note]).toEqual([0, "Loose"]);
  });

  test("an edit whose answer was lost says its end, and an open editor stays when none of its boxes moved", () => {
    const v = survey();
    const plan = savePlan({ ...editFormOf(v), site: "Roof 3" }, BY, v)!;
    const landed = { ...store(v, plan), site: "Roof 3" };
    const w = { plan, what: "S-7K3QD", before: v, me: ME };
    expect(staleNotice(w, "unsure", settle([{ plan }], landed, plan), landed).held).toBe(true);
    const later = store(v, planOf(v, "start", noBoxes(), BEN));
    const kept = staleNotice(w, "before", settle([], later, null), later);
    expect([kept.keep, sameStored(v, later), kept.notice.text?.includes("Your edits are still here")]).toEqual([true, true, true]);
    // Mutation: drop `relocked`. A surveyor who answers an item would then close the editor of the lead, or lose the answer.
    const worked = store(v, planOf(v, "save", work({ answers: { c2: ok(), c3: ok() } }), BEN));
    const mine = { ...editFormOf(v), checks: editFormOf(v).checks.slice(0, 2).map((c) => ({ ...c, label: `${c.label}!` })) };
    expect([sameStored(v, worked), relocked(mine, worked, v).checks.map((c) => [c.label, !!c.locked])]).toEqual([true, [["Fence", true], ["Ladder", true], ["Water", true]]]);
    const moved = survey({ phone: "1", line_count: 2 }, { lines: [line(2), line(1)] });
    expect(staleNotice(w, "refused", settle([], moved, null), moved).keep).toBe(false);
    // Mutation: keep the editor on each status. The next Save would then change a survey that is in review or accepted.
    const ends = ["in review", "accepted", "cancelled", "sent back"].map((status) => { const s = survey({ status, line_count: 2 }, { checks: ANSWERED, lines: [line(2), line(1)] }); return staleNotice(w, "before", settle([], s, null), s); });
    expect(ends.map((e) => [e.keep, !!e.notice.text?.includes("It takes no edit now, so your typed edits are not kept.")])).toEqual([[false, true], [false, true], [false, true], [true, false]]);
    // The first try landed while the second one was on its way.
    const twice = staleNotice(w, "refused", settle([{ plan }], landed, null), landed);
    expect([twice.keep, twice.notice.text?.startsWith("Your earlier change is stored: the details.")]).toEqual([false, true]);
  });

  test("the words of an earlier change, of a lost file and of a line", () => {
    const v = survey();
    const p = planOf(v, "save", work({ answers: { c1: ok() } }))!;
    expect([lineText(p), earlyText({ mine: [{ plan: p }], other: [] }), lineText(planOf(survey({ status: "in progress" }), "save", work({ answers: { c1: ok() } }))!)]).toEqual(["it is started, with 1 answer", "Your earlier change is stored: it is started, with 1 answer.", "1 answer"]);
    expect([withLostFile({ tone: "success", title: "A" }, true).tone, withLostFile({ tone: "success", title: "A" }, false).tone]).toEqual(["warning", "success"]);
    const l = store(v, planOf(v, "plan", { ...noBoxes(), plan: { day: "2026-12-28", surveyor: { email: "", name: "" }, note: "" } })).lines[0];
    expect(lineDetail(l)).toBe("New day: 28 Dec 2026, it was 24 Dec 2026\nSurveyor: No surveyor");
  });

  test("the lists, the search and the people", () => {
    const rows = [surveyRowOf(record({ open_problems: 2, item_count: 3, open_items: 1 })), surveyRowOf(record({ id: "s2", code: "S-22222", site: "Tower", surveyor: "ben@example.in", surveyor_name: "Ben" }))];
    expect([rows[0].openProblems, rows[0].items, rows[0].openItems, searched(rows, "tower").length, searched(rows, " BEN ").length]).toEqual([2, 3, 1, 1, 1]);
    expect([askedCode(rows, "s-22222"), askedCode(rows, "33333"), askedCode(rows, "tower"), askedCode(rows, "tower2")]).toEqual(["S-22222", "S-33333", "", ""]);
    expect(surveyorChoices([...rows, { surveyor: "x@example.in", surveyorName: "X", sample: true }], { name: "Asha", email: "ASHA@example.in" }).map((p) => p.name)).toEqual(["Asha", "Ben"]);
  });

  test("the samples show each state, and the page can run each one", () => {
    const forms = sampleForms(NOW, { name: "Asha", email: "asha@example.in" });
    const rows = sampleRows(forms);
    expect([rows.every((r) => r.sample && isSampleId(r.id)), new Set(rows.map((r) => r.status)).size, forms.every((f) => f.checks.length === CHECKLISTS.find((c) => f.checks[0].label === c.items[0])!.items.length)]).toEqual([true, 5, true]);
    const n = needsAction(rows, TODAY);
    expect([n.review.length, n.late.length, n.free.length, n.back.length, mySurveys(rows, "asha@example.in", TODAY).todo.map((r) => r.status).join(",")]).toEqual([1, 1, 1, 1, "sent back,in progress,planned"]);
    // A finished sample has no open item, so its state is one that the store takes.
    expect(forms.filter((f) => f.status === "in review" || f.status === "accepted").map((f) => f.openItems)).toEqual([0, 0]);
    const mine = forms.find((f) => f.status === "in progress")!;
    const w: Work = { ...noWork(), answers: Object.fromEntries(stillOpen(mine, noWork()).map((o) => [o.id, { ...ok(), of: o.label }])) };
    const next = store(mine, planOf(mine, "finish", { ...noBoxes(), work: w }));
    expect([next.status, next.openItems, rowOf(next).openItems, next.lines.length]).toEqual(["in review", 0, 0, mine.lines.length + 1]);
  });
}
