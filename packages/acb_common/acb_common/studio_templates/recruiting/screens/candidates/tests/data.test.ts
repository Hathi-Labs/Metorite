/**
 * The tests of the writes of the hiring app (`../data.ts`): what each save and each step sends, what stops them, that a
 * list row holds no score and no reason, and when a read is stale. They import no test library: vitest's `it` and
 * `expect` fit the `TestKit`.
 */
import {
  MAX_FILES, afterPlan, averageOf, candidateFormOf, candidatePlan, candidateProblems, candidateRowOf, changedSince, createdId, emptyNote,
  filesOf, isMine, joiningText, movePlan, newCandidate, newOpening, notKept, noteProblems, notePlan, notesOf, offerDraftOf, offerOf, offerPlan,
  offerProblems, openingChoices, openingFormOf, openingName, openingPlan, openingProblems, openingRowOf, openingRowOfForm, openingStatusPlan,
  ownerChoices, ownerPlan, reasonProblem, rejectPlan, rejectionOf, rowOf,
  type CandidateForm, type FileItem, type Note, type NoteDraft, type OpeningForm,
} from "../data";
import { isoTime } from "../hiring";
import { copyOfOpening, isSampleId, sampleCandidates, sampleOpenings } from "../samples";

/** The two calls of a test runner that these tests use. */
export interface TestKit {
  test(name: string, run: () => void): void;
  expect(value: unknown): { toBe(expected: unknown): void; toEqual(expected: unknown): void };
}

const NOW = Date.parse("2026-12-21T10:00:00Z");
const TODAY = "2026-12-21";
const ASHA = { name: "Asha Kulkarni", email: "Asha@Example.in" };
const BY = { ...ASHA, now: NOW };
const CV = [{ id: "file-1" }];

const file = (id: string | null, name = ""): FileItem => ({ key: ["f", id ?? name].join("-"), id, name, mime: "", size: 0 });
const note = (extra: Partial<Note> = {}): Note => ({
  key: "n1", id: "l1", kind: "interview", day: "2026-12-20", interviewer: "Rohan", score: 4, recommendation: "yes", amount: null, joiningDate: "",
  body: "Good.", author: "Rohan", authorEmail: "rohan@example.in", writtenAt: "2026-12-20T09:00:00Z", ...extra,
});
const saved = (extra: Partial<CandidateForm> = {}): CandidateForm => ({
  ...newCandidate(ASHA, "o1"), id: "c1", name: "Neha Joshi", stage: "interview", stageSince: "2026-12-15T08:00:00Z", files: [file("file-1")], ...extra,
});
const job = (extra: Partial<OpeningForm> = {}): OpeningForm => ({ ...newOpening(), id: "o1", title: "Sales executive", seats: "2", files: [file("jd-1")], ...extra });
const draft = (extra: Partial<NoteDraft> = {}): NoteDraft => ({ ...emptyNote(TODAY, "Asha"), score: 4, recommendation: "yes", body: " Knows the market. ", ...extra });
const args = (plan: { args: Record<string, unknown> } | null) => plan?.args as { id?: string; data: Record<string, unknown> };
const lineOf = (plan: { args: Record<string, unknown> } | null) => (args(plan).data.notes as { data: Record<string, unknown> }[])[0].data;

export default function dataTests({ test, expect }: TestKit): void {
  test("a new candidate is one write, in Applied, with the resume and no empty value", () => {
    const plan = candidatePlan({ ...newCandidate(ASHA, "o1"), name: " Neha Joshi ", phone: "98765 43210", files: [file("file-1", "cv.pdf"), file(null, "preview.pdf")] }, NOW);
    expect(plan.action).toBe("object:candidate.create");
    expect(args(plan).data).toEqual({
      name: "Neha Joshi", phone: "+919876543210", opening: { id: "o1" }, resume: CV, owner: "asha@example.in", owner_name: "Asha Kulkarni", stage: "applied",
      stage_since: isoTime(NOW), added_by: "Asha Kulkarni", added_by_email: "asha@example.in", added_at: isoTime(NOW),
    });
    expect("resume" in args(candidatePlan({ ...newCandidate(ASHA, "o1"), name: "Neha" }, NOW)).data).toBe(false);
  });

  test("an owner email in the open box is taken when it is whole, and stops the save when it is not", () => {
    const form = { ...newCandidate(ASHA, "o1"), name: "Neha" };
    const data = args(candidatePlan({ ...form, ownerTyped: " Ravi@Example.in " }, NOW)).data;
    expect([data.owner, data.owner_name, "ownerTyped" in data]).toEqual(["ravi@example.in", "ravi@example.in", false]);
    expect(Object.keys(candidateProblems({ ...form, ownerTyped: "ravi@" }))).toEqual(["owner"]);
    expect(Object.keys(candidateProblems({ ...form, ownerTyped: "" }))).toEqual(["owner"]);
    expect(candidateProblems({ ...form, ownerTyped: "ravi@example.in" })).toEqual({});
    expect(candidateProblems(form)).toEqual({});
  });

  test("the words name each typed text that a page drops", () => {
    expect(notKept([])).toBe("");
    expect(notKept(["note"])).toBe("The interview note that you typed is not kept.");
    expect(notKept(["note", "offer", "owner"])).toBe("The interview note, the offer and the owner email that you typed are not kept.");
  });

  test("a save of a candidate names the resume, and never the stage or the owner", () => {
    const plan = candidatePlan(saved({ email: " Neha@Example.IN ", source: "referral" }), NOW);
    expect([plan.action, args(plan).id]).toEqual(["object:candidate.update", "c1"]);
    expect(args(plan).data).toEqual({ name: "Neha Joshi", email: "neha@example.in", phone: null, opening: { id: "o1" }, source: "referral", resume: CV });
  });

  test("a step is one write with the time of the stage, and only a step that needs no form", () => {
    expect(args(movePlan(saved({ stage: "applied" }), "screen", NOW))).toEqual({ id: "c1", data: { stage: "screen", stage_since: isoTime(NOW), joining_date: null, resume: CV } });
    // A hire keeps the joining date of the offer.
    expect(args(movePlan(saved({ stage: "offer" }), "hired", NOW)).data).toEqual({ stage: "hired", stage_since: isoTime(NOW), resume: CV });
    expect([movePlan(saved(), "hired", NOW), movePlan(saved(), "offer", NOW), movePlan(saved(), "rejected", NOW), movePlan(saved(), "interview", NOW), movePlan(saved({ id: undefined }), "screen", NOW)])
      .toEqual([null, null, null, null, null]);
  });

  test("an interview note is one write of one line. It changes no stage and writes no score on the candidate", () => {
    const plan = notePlan(saved({ notes: [note()] }), draft(), TODAY, BY);
    expect(args(plan)).toEqual({
      id: "c1",
      data: {
        notes: [{ data: { kind: "interview", day: TODAY, interviewer: "Asha", score: 4, recommendation: "yes", body: "Knows the market.", author: "Asha Kulkarni", author_email: "asha@example.in", written_at: isoTime(NOW), position: 2 } }],
        resume: CV,
      },
    });
    expect([notePlan(saved(), draft({ score: null }), TODAY, BY), notePlan(saved(), draft(), TODAY, { ...BY, email: " " }), notePlan(saved({ id: undefined }), draft(), TODAY, BY)])
      .toEqual([null, null, null]);
  });

  test("an interview note needs a day of today or before, an interviewer, a score, a recommendation and a text", () => {
    expect(noteProblems(draft(), TODAY)).toEqual({});
    expect(noteProblems(draft({ day: "2026-12-22" }), TODAY)).toEqual({ day: "The day is after today. Add the note after the interview." });
    expect(Object.keys(noteProblems({ day: "", interviewer: " ", score: null, recommendation: "", body: " " }, TODAY))).toEqual(["day", "interviewer", "score", "recommendation", "body"]);
    expect(Object.keys(noteProblems(draft({ score: 6 }), TODAY))).toEqual(["score"]);
  });

  test("an offer needs an amount and a joining date of today or later, and it is one write", () => {
    expect(Object.keys(offerProblems({ amount: "", joiningDate: "", note: "" }, TODAY))).toEqual(["amount", "joiningDate"]);
    expect(Object.keys(offerProblems({ amount: "6,00,000", joiningDate: "2026-12-20", note: "" }, TODAY))).toEqual(["joiningDate"]);
    const offer = { amount: "6,00,000", joiningDate: "2027-01-15", note: "" };
    expect(offerProblems({ ...offer, joiningDate: TODAY }, TODAY)).toEqual({});
    const plan = offerPlan(saved(), offer, TODAY, BY);
    expect(args(plan).data).toEqual({
      stage: "offer", stage_since: isoTime(NOW), joining_date: "2027-01-15", resume: CV,
      notes: [{ data: { kind: "offer", day: TODAY, amount: { minor: 60_000_000, currency: "INR" }, joining_date: "2027-01-15", author: "Asha Kulkarni", author_email: "asha@example.in", written_at: isoTime(NOW), position: 1 } }],
    });
    // A new offer in Offer keeps the time of the stage.
    expect("stage_since" in args(offerPlan(saved({ stage: "offer" }), offer, TODAY, BY)).data).toBe(false);
    expect([offerPlan(saved(), { ...offer, amount: "" }, TODAY, BY), offerPlan(saved(), offer, TODAY, { ...BY, email: "" })]).toEqual([null, null]);
  });

  test("a rejection needs a reason. The reason goes on its own line, and never on the candidate", () => {
    expect([reasonProblem("  "), reasonProblem("Wants no travel.")]).toEqual(["Write the reason, so the team knows it later.", null]);
    const plan = rejectPlan(saved({ stage: "offer", joiningDate: "2027-01-15" }), " Wants no travel. ", TODAY, BY);
    expect([args(plan).data.stage, args(plan).data.joining_date, lineOf(plan).kind, lineOf(plan).body]).toEqual(["rejected", null, "rejection", "Wants no travel."]);
    expect([rejectPlan(saved(), "", TODAY, BY), rejectPlan(saved({ stage: "rejected" }), "Again.", TODAY, BY)]).toEqual([null, null]);
  });

  test("no list row and no write on the candidate holds a score, an offer amount or a reason", () => {
    const keys = Object.keys(candidateRowOf({ id: "c1", name: "Neha", score: 4, rejection_reason: "x", offer_amount: 1 }));
    expect(keys).toEqual(["id", "name", "email", "phone", "opening", "source", "owner", "ownerName", "stage", "stageSince", "joiningDate", "addedAt"]);
    const form = saved({ notes: [note(), note({ kind: "rejection", body: "Hidden words" })] });
    expect(JSON.stringify(rowOf(form)).includes("Hidden words")).toBe(false);
    const plans = [notePlan(form, draft(), TODAY, BY), rejectPlan(form, "Hidden words", TODAY, BY), offerPlan(form, { amount: "5", joiningDate: TODAY, note: "" }, TODAY, BY)];
    const onCandidate = plans.flatMap((p) => Object.keys(args(p).data));
    expect([...new Set(onCandidate)].sort()).toEqual(["joining_date", "notes", "resume", "stage", "stage_since"]);
  });

  test("an opening saves in one write, names its files, and its status is one step", () => {
    expect(args(openingPlan({ ...newOpening(), title: " Sales " }))).toEqual({ data: { title: "Sales", seats: 1, status: "open" } });
    expect(args(openingPlan(job({ team: "Sales" })))).toEqual({ id: "o1", data: { title: "Sales executive", team: "Sales", location: null, seats: 2, target_date: null, files: [{ id: "jd-1" }] } });
    expect(args(openingStatusPlan(job(), "closed"))).toEqual({ id: "o1", data: { status: "closed", files: [{ id: "jd-1" }] } });
    expect(openingStatusPlan(job(), "open")).toBe(null);
    expect(openingProblems(job())).toEqual({});
    expect(["0", "1.5", "-1", "two", "1000", ""].map((seats) => Object.keys(openingProblems(job({ seats }))))).toEqual(Array(6).fill(["seats"]));
    expect(Object.keys(openingProblems(job({ title: "", targetDate: "2026-02-30" })))).toEqual(["title", "targetDate"]);
  });

  test("a save of a candidate stops on a missing name or opening, and on a bad email or phone", () => {
    expect(Object.keys(candidateProblems({ ...newCandidate(ASHA), email: "neha at mail", phone: "123" }))).toEqual(["name", "email", "phone", "opening"]);
    expect(candidateProblems(saved())).toEqual({});
  });

  test("a change of owner is one write, and an unknown email or no change is none", () => {
    expect(args(ownerPlan(saved(), { email: "Dev@Example.in", name: "Dev" })).data).toEqual({ owner: "dev@example.in", owner_name: "Dev", resume: CV });
    expect(args(ownerPlan(saved(), null)).data).toEqual({ owner: null, owner_name: null, resume: CV });
    expect([ownerPlan(saved(), ASHA), ownerPlan(saved(), { email: "dev", name: "" })]).toEqual([null, null]);
  });

  test("Mine fails closed, and the owner box offers no made-up person of a sample", () => {
    expect([isMine({ owner: "asha@example.in" }, ASHA), isMine({ owner: "" }, { email: "" }), isMine({ owner: "" }, null), isMine({ owner: "asha@example.in" }, { name: "Asha" })])
      .toEqual([true, false, false, false]);
    const rows = [{ owner: "dev@example.in", ownerName: "Dev" }, { owner: "made@example.in", ownerName: "Made", sample: true }, { owner: "ben@example.in", ownerName: "Ben" }];
    expect(ownerChoices(rows, ASHA).map((p) => p.email)).toEqual(["asha@example.in", "ben@example.in", "dev@example.in"]);
    expect(newCandidate({ name: "Asha" }).owner).toBe("");
  });

  test("a record that changed after the read is stale: each field, a note, a file, or gone", () => {
    const read = saved({ notes: [note()] });
    // A second read gives new React keys. The same record is not stale.
    expect(changedSince(read, { ...read, notes: [note({ key: "x" })], files: [{ ...read.files[0], key: "y" }] })).toBe(false);
    const heads: Partial<CandidateForm>[] = [{ name: "N" }, { email: "x@example.in" }, { phone: "+919876543210" }, { opening: "o2" }, { source: "agency" }, { owner: "" },
      { ownerName: "D" }, { stage: "offer" }, { stageSince: isoTime(NOW) }, { joiningDate: TODAY }, { notes: [] }, { notes: [note({ score: 1 })] }, { files: [] }];
    expect(heads.map((h) => changedSince(read, { ...read, ...h }))).toEqual(heads.map(() => true));
    expect(changedSince(read, null)).toBe(true);
    expect([changedSince(job(), job()), changedSince(job(), job({ seats: "3" })), changedSince(job(), job({ status: "closed" })), changedSince(job(), job({ files: [] }))])
      .toEqual([false, true, true, true]);
  });

  test("a candidate and an opening read back from the rows of the door", () => {
    const notes = notesOf([
      { id: "l2", kind: "rejection", body: "No travel", day: "2026-12-20", position: 2 },
      { id: "l1", kind: "interview", score: 5, recommendation: "strong yes", day: "2026-12-18", position: 1 },
      { id: "l3", kind: "offer", amount: { minor: 500, currency: "INR" }, joining_date: "2027-01-01", score: 9, position: 3 },
    ]);
    expect(notes.map((n) => [n.id, n.kind, n.score, n.amount])).toEqual([["l1", "interview", 5, null], ["l2", "rejection", null, null], ["l3", "offer", null, 500]]);
    const form = candidateFormOf({ id: "c1", name: "Neha", opening: { id: "o1" }, owner: "Asha@Example.in", stage: "rejected", stage_since: "2026-12-20T10:00:00.000Z", resume: [{ id: "file-1" }, { x: 1 }] }, notes);
    expect([form.opening, form.owner, form.stage, form.stageSince, form.files.length, rejectionOf(form)?.body, averageOf(form)])
      .toEqual(["o1", "asha@example.in", "rejected", "2026-12-20T10:00:00Z", 1, "No travel", 5]);
    // A candidate who came back shows no old reason.
    expect(rejectionOf({ ...form, stage: "interview" })).toBe(null);
    expect(openingRowOf({ id: "o1", title: "Sales", seats: 2, status: "on hold", target_date: "2027-01-31" }))
      .toEqual({ id: "o1", title: "Sales", team: "", location: "", status: "on hold", seats: 2, targetDate: "2027-01-31" });
    expect([openingFormOf({ id: "o1" }).seats, filesOf(null).length, createdId({ record: { id: "c9" } }), createdId(null), MAX_FILES]).toEqual(["", 0, "c9", null, 20]);
  });

  test("the box of openings leaves out a closed one, but keeps the one that the candidate has", () => {
    const rows = [openingRowOfForm(job({ id: "a", title: "Z", status: "on hold", location: "Pune" })), openingRowOfForm(job({ id: "b", title: "B", status: "closed" })), openingRowOfForm(job({ id: "c", title: "A" }))];
    expect(openingChoices(rows, "").map((o) => o.id)).toEqual(["c", "a"]);
    expect(openingChoices(rows, "b").map((o) => o.id)).toEqual(["c", "b", "a"]);
    expect([openingName(rows[0]), openingName(rows[2])]).toEqual(["Z, Pune (on hold)", "A"]);
  });

  test("the offer form starts with the offer that holds now, and a list shows the joining day only after an offer", () => {
    const form = saved({ stage: "offer", notes: [note({ kind: "offer", amount: 100_00, joiningDate: "2027-01-01" }), note({ kind: "offer", amount: 200_00, joiningDate: "2027-02-01" })] });
    expect(offerDraftOf(form)).toEqual({ amount: "200", joiningDate: "2027-02-01", note: "" });
    expect(offerDraftOf({ ...form, stage: "interview" }).amount).toBe("");
    expect([joiningText({ stage: "offer", joiningDate: "2027-02-01" }), joiningText({ stage: "interview", joiningDate: "2027-02-01" })]).toEqual(["Joins 1 Feb 2027", ""]);
  });

  test("the samples show each stage, are marked, and a step of one changes the page only", () => {
    const forms = sampleCandidates(NOW, ASHA);
    const jobs = sampleOpenings(NOW);
    expect([...new Set(forms.map((f) => f.stage))].length).toBe(6);
    expect([...forms, ...jobs].every((f) => isSampleId(f.id) && f.files.length === 0)).toBe(true);
    expect(forms.every((f) => jobs.some((o) => o.id === f.opening) && f.email.endsWith("example.in") && f.phone === "")).toBe(true);
    expect(sampleCandidates(NOW, null).every((f) => f.owner === "" || f.owner === "asha@example.in")).toBe(true);
    const divya = forms.find((f) => f.stage === "interview") as CandidateForm;
    const offered = afterPlan(divya, offerPlan(divya, { amount: "500000", joiningDate: "2027-01-01", note: "" }, TODAY, BY) as never);
    expect([offered.stage, offered.joiningDate, offerOf(offered)?.amount, offered.notes.length]).toEqual(["offer", "2027-01-01", 50_000_000, divya.notes.length + 1]);
    expect(afterPlan(divya, ownerPlan(divya, null) as never).owner).toBe("");
    const copy = copyOfOpening(jobs[0]);
    expect([copy.id, copy.title, copy.seats, copy.location, copy.targetDate]).toEqual([undefined, "Sales executive", "2", "", ""]);
  });
}
