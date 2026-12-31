/**
 * The tests of the writes of a visit (`../data.ts`): what one save and one change send, what stops them, when a read is
 * stale, and what the page says. They import no test library: vitest's `it` and `expect` fit the `TestKit`.
 */
import {
  MAX_FILES, afterPlan, allows, askedCode, changeDone, changePlan, changedSince, clearBox, createdId, draftOf, draftProblems, editFormOf, editProblems, engineerChoices, fitBoxes, followUpOf,
  followersOf, goneText, holdsDraft, holdsPlan, knownSites, lineCount, lineDetail, linesOf, movedOn, newVisit, noBoxes, rowOf, savePlan, settle, settledBoxes, staleNotice, startPanel, typedIn, visitFormOf,
  visitRowOf, waitsForVisit, whoseChange, withLostFile,
  type Action, type Boxes, type Plan, type VisitForm,
} from "../data";
import { copyOfSample, isSampleId, sampleForms, sampleRows } from "../samples";
import { isLate, isoDay, isoTime, myDay, startOfDay, typedTime } from "../visiting";

/** The two calls of a test runner that these tests use. */
export interface TestKit {
  test(name: string, run: () => void): void;
  expect(value: unknown): { toBe(expected: unknown): void; toEqual(expected: unknown): void };
}

const NOW = typedTime("2026-12-23T10:00")!;
const ME = "asha@example.in";
const TODAY = "2026-12-23";
const START = isoTime(typedTime("2026-12-23T11:00")!);
const BY = { name: "Asha Kulkarni", email: "Asha@Example.in", now: NOW };
const NO_EMAIL = { ...BY, email: "" };

const record = (extra: Record<string, unknown> = {}) => ({
  id: "v1", code: "V-7K3QD", customer: "Lotus Packaging", engineer: "asha@example.in", engineer_name: "Asha Kulkarni", starts_at: START, minutes: 60, address: "Plot 14\nPune",
  contact: "Farah Shaikh", phone: "+91 98000 10101", job: "Check the heater", status: "planned", photos: [{ id: "f1" }], notes: "Gate 2", line_count: 1, last_line_at: "2026-12-22T09:00:00Z",
  added_by: "Asha Kulkarni", added_by_email: "asha@example.in", ...extra,
});
const line = (position: number, extra: Record<string, unknown> = {}) => ({ id: `l${position}`, position, kind: "planned", status: "planned", author: "Asha", author_email: "asha@example.in", saved_at: "2026-12-22T09:00:00Z", ...extra });
const visit = (extra: Record<string, unknown> = {}, lines = [line(1)]): VisitForm => visitFormOf(record(extra), linesOf(lines));
const onSite = (extra: Record<string, unknown> = {}) => visit({ status: "on site", ...extra });
const done = (extra: Record<string, unknown> = {}) => visit({ status: "done", work_done: "Changed the heater.", closed_at: "2026-12-23T08:00:00Z", ...extra });
const boxes = (change: { [K in keyof Boxes]?: Partial<Boxes[K]> }): Boxes => {
  const b = noBoxes();
  return { plan: { ...b.plan, ...change.plan }, miss: { ...b.miss, ...change.miss }, cancel: { ...b.cancel, ...change.cancel }, report: { ...b.report, ...change.report } };
};
const planOf = (v: VisitForm, action: Action, b: Boxes = noBoxes(), by = BY) => changePlan(v, draftOf(b, action, v), by);
const dataOf = (p: Plan | null) => (p?.args.data ?? {}) as Record<string, unknown>;
const lineIn = (p: Plan | null) => (dataOf(p).lines as { data: Record<string, unknown> }[])[0].data;
const problems = (v: VisitForm, action: Action, b: Boxes = noBoxes()) => Object.keys(draftProblems(v, draftOf(b, action, v))).sort().join(",");

export default function tests({ test, expect }: TestKit): void {
  test("a new visit is one write, with the first line of its history", () => {
    const form = newVisit(NOW, { code: "V-AAAAA", customer: " Lotus ", address: "Pune", job: "Service", when: "2026-12-24T09:00", engineer: { email: "ben@example.in", name: "Ben" } });
    const plan = savePlan(form, BY)!;
    const start = isoTime(typedTime("2026-12-24T09:00")!);
    expect(plan).toEqual({ action: "object:visit.create", args: { data: {
      code: "V-AAAAA", customer: "Lotus", address: "Pune", job: "Service", starts_at: start, minutes: 60, engineer: "ben@example.in", engineer_name: "Ben", status: "planned", line_count: 1,
      last_line_at: isoTime(NOW), added_by: "Asha Kulkarni", added_by_email: "asha@example.in",
      lines: [{ data: { kind: "planned", status: "planned", author: "Asha Kulkarni", author_email: "asha@example.in", saved_at: isoTime(NOW), position: 1, starts_at: start, engineer_name: "Ben" } }],
    } } });
    expect([savePlan(form, NO_EMAIL), savePlan({ ...form, when: "" }, BY)]).toEqual([null, null]);
    expect("engineer" in dataOf(savePlan({ ...form, engineer: { email: "", name: "" } }, BY))).toBe(false);
    // The next full hour, so a plan never starts in the past.
    expect(newVisit(typedTime("2026-12-23T10:20")!).when).toBe("2026-12-23T11:00");
  });

  // Mutation: write the start or the status in `boxData`. The plan of a saved visit has one owner, and it is not the editor.
  test("the editor of a saved visit writes no plan, no step and no report, and it names the photos", () => {
    const v = visit();
    const plan = savePlan({ ...editFormOf(v), notes: "Gate 3", when: "2027-01-01T09:00" }, BY, v)!;
    expect(Object.keys(dataOf(plan)).sort()).toEqual(["address", "contact", "customer", "job", "notes", "phone", "photos"]);
    expect([dataOf(plan).notes, dataOf(plan).photos]).toEqual(["Gate 3", [{ id: "f1" }]]);
    expect([holdsPlan(v, plan), holdsPlan({ ...v, notes: "Gate 3" }, plan)]).toEqual([false, true]);
    expect(Object.keys(editProblems({ ...newVisit(NOW), when: "" })).sort()).toEqual(["address", "customer", "job", "when"]);
    expect(Object.keys(editProblems({ ...editFormOf(v), when: "", phone: "9".repeat(201) }))).toEqual(["phone"]);
  });

  test("each step fits its status, and a visit with no engineer takes none", () => {
    const can = (v: VisitForm) => (["go", "arrive", "plan", "miss", "cancel", "draft", "finish", "correct"] as const).filter((a) => allows(v, a)).join(",");
    expect(can(visit())).toBe("go,arrive,plan,miss,cancel");
    expect(can(visit({ engineer: null, engineer_name: null }))).toBe("plan,miss,cancel");
    expect(can(visit({ status: "on the way" }))).toBe("arrive,plan,miss,cancel");
    expect(can(onSite())).toBe("plan,miss,cancel,draft,finish");
    expect(can(visit({ status: "missed", why: "x" }))).toBe("plan,cancel");
    expect(can(visit({ status: "cancelled", why: "x" }))).toBe("plan");
    expect(can(done())).toBe("correct");
    expect([startPanel(visit()), startPanel(visit({ engineer: null })), startPanel(onSite()), startPanel(visit({ status: "missed" })), startPanel(done())]).toEqual([null, "plan", "report", "plan", null]);
  });

  test("a step is one write with one line, on the next place of the history", () => {
    const plan = planOf(visit(), "go");
    expect(plan).toEqual({ action: "object:visit.update", args: { id: "v1", data: {
      status: "on the way", line_count: 2, last_line_at: isoTime(NOW), photos: [{ id: "f1" }],
      lines: [{ data: { kind: "on the way", status: "on the way", author: "Asha Kulkarni", author_email: "asha@example.in", saved_at: isoTime(NOW), position: 2, slot: "v1:2" } }],
    } } });
    expect([planOf(visit(), "go", noBoxes(), NO_EMAIL), planOf(visit(), "finish"), planOf(done(), "go")]).toEqual([null, null, null]);
    // A stored count that is too low never gives a place that is taken.
    expect([lineCount(visit({ line_count: 0 }, [line(4)])), lineIn(planOf(visit({ line_count: 0 }, [line(4)]), "go")).slot]).toEqual([4, "v1:5"]);
  });

  test("a new time and a new engineer go out with what was before, and only what differs", () => {
    const v = visit();
    const plan = planOf(v, "plan", boxes({ plan: { when: "2026-12-24T09:00", note: "The customer asked" } }));
    const data = dataOf(plan);
    const start = isoTime(typedTime("2026-12-24T09:00")!);
    expect(["minutes" in data, "engineer" in data, "status" in data, "why" in data, data.starts_at]).toEqual([false, false, false, false, start]);
    const l = lineIn(plan);
    expect([l.kind, l.starts_at, l.starts_before, l.note, "engineer_name" in l]).toEqual(["plan changed", start, START, "The customer asked", false]);
    const free = planOf(v, "plan", boxes({ plan: { engineer: { email: "", name: "" }, minutes: 90 } }));
    expect([dataOf(free).engineer, dataOf(free).engineer_name, dataOf(free).minutes, lineIn(free).engineer_name, lineIn(free).note]).toEqual([null, null, 90, "No engineer", "Length: 1 h 30 min."]);
    expect([problems(v, "plan"), problems(v, "plan", boxes({ plan: { when: "" } })), problems(visit({ status: "on the way" }), "plan")]).toEqual(["same", "when", ""]);
  });

  // Mutation: drop `engineerProblem`. A save then plans the visit with nobody, and the typed email is lost with no word.
  test("half of an email stops the save, and an empty engineer does not", () => {
    const half = { email: "", name: "chitra@" };
    expect([problems(visit(), "plan", boxes({ plan: { engineer: half } })), problems(visit({ engineer: null }), "plan", boxes({ plan: { engineer: { email: "", name: " " } } }))]).toEqual(["engineer", "engineer"]);
    expect(problems(visit(), "plan", boxes({ plan: { engineer: { email: "", name: "" } } }))).toBe("");
    expect([Object.keys(editProblems({ ...newVisit(NOW, { customer: "a", address: "b", job: "c" }), engineer: half })), Object.keys(editProblems(newVisit(NOW, { customer: "a", address: "b", job: "c" })))]).toEqual([["engineer"], []]);
  });

  test("a missed visit needs a reason, and a new time to be planned again", () => {
    expect([problems(visit(), "miss"), problems(visit(), "cancel"), problems(visit(), "miss", boxes({ miss: { note: "Nobody there" } }))]).toEqual(["note", "note", ""]);
    const missed = afterPlan(visit(), planOf(visit(), "miss", boxes({ miss: { note: "Nobody there" } }))!);
    expect([missed.status, missed.why, missed.closedAt, missed.lines[0].kind, missed.lines[0].note]).toEqual(["missed", "Nobody there", "", "missed", "Nobody there"]);
    expect(problems(missed, "plan")).toBe("when");
    const again = planOf(missed, "plan", boxes({ plan: { when: "2026-12-24T09:00" } }));
    expect([dataOf(again).why, dataOf(again).status, lineIn(again).kind, afterPlan(missed, again!).why]).toEqual([null, "planned", "planned again", ""]);
    const off = afterPlan(visit(), planOf(visit(), "cancel", boxes({ cancel: { note: "Fixed it" } }))!);
    expect([off.status, off.closedAt, dataOf(planOf(off, "plan", boxes({ plan: { when: "2026-12-24T09:00" } }))).closed_at]).toEqual(["cancelled", isoTime(NOW), null]);
  });

  test("a visit is done with its report, and a draft needs no word of what was done", () => {
    const v = onSite();
    expect([problems(v, "finish"), problems(v, "draft"), problems(v, "draft", boxes({ report: { parts: "1 belt" } }))]).toEqual(["work", "same", ""]);
    const b = boxes({ report: { work: " Changed the heater. ", followUp: "Replace the rail", acceptedBy: "Farah", added: [{ key: "a", id: "f2", name: "a.png" }] } });
    const plan = planOf(v, "finish", b);
    const data = dataOf(plan);
    expect([data.status, data.work_done, data.parts_used, data.follow_up, data.accepted_by, data.closed_at, data.photos]).toEqual(["done", "Changed the heater.", null, "Replace the rail", "Farah", isoTime(NOW), [{ id: "f1" }, { id: "f2" }]]);
    const draft = planOf(v, "draft", b);
    expect(["status" in dataOf(draft), lineIn(draft).kind, lineIn(draft).status]).toEqual([false, "draft saved", "on site"]);
    const many = Array.from({ length: MAX_FILES }, (_, i) => ({ key: `n${i}`, id: `n${i}`, name: "a.png" }));
    expect(problems(v, "finish", boxes({ report: { work: "Done it", added: many } }))).toBe("photos");
  });

  // Mutation: drop `before`. A corrected report then hides what the customer accepted.
  test("a correction keeps the words of before in its line", () => {
    const v = done({ parts_used: "1 heater" });
    expect(problems(v, "correct")).toBe("same");
    const l = lineIn(planOf(v, "correct", boxes({ report: { work: "Changed the heater and the belt.", removed: ["f1"] } })));
    expect([l.kind, l.status, l.note, l.before]).toEqual(["report corrected", "done", "Changed: What was done, Photos", "What was done: Changed the heater."]);
    expect(lineDetail(linesOf([l])[0])).toBe("Changed: What was done, Photos\nBefore:\nWhat was done: Changed the heater.");
    expect(problems(v, "correct", boxes({ report: { work: "" } }))).toBe("work");
  });

  test("the follow-up of a report is open until a visit follows it, and again when that visit is cancelled", () => {
    const v = done({ follow_up: "Replace the rail" });
    const edit = followUpOf(v, NOW);
    expect([edit.customer, edit.address, edit.contact, edit.phone, edit.job, edit.engineer.email, edit.when, edit.follows]).toEqual(["Lotus Packaging", "Plot 14\nPune", "Farah Shaikh", "+91 98000 10101", "Replace the rail", "asha@example.in", "", "v1"]);
    expect(dataOf(savePlan({ ...edit, when: "2026-12-30T09:00" }, BY)).follows).toEqual({ id: "v1" });
    const next = (status: string) => followersOf([visitRowOf(record({ id: "v2", follows: { id: "v1" }, status }))]).get("v1");
    expect([waitsForVisit(v, undefined), waitsForVisit(v, next("planned")), waitsForVisit(v, next("missed")), waitsForVisit(v, next("cancelled")), waitsForVisit(done(), undefined), waitsForVisit(onSite({ follow_up: "x" }), undefined)])
      .toEqual([true, false, false, true, false, false]);
  });

  test("text that the member typed asks before it goes, and the words of a report always stay", () => {
    const v = onSite();
    expect([typedIn(noBoxes(), v), typedIn(boxes({ report: { work: "" } }), v), typedIn(boxes({ report: { work: "x" }, miss: { note: "y" } }), v)]).toEqual([[], [], ["miss", "report"]]);
    const b = boxes({ report: { work: "A long report" }, miss: { note: "Nobody" } });
    const off = visit({ status: "cancelled", why: "x" });
    const kept = fitBoxes(b, off);
    expect([kept.report.work, kept.miss.note]).toEqual(["A long report", ""]);
    expect(goneText(b, v, off)).toBe("What you entered under Missed is not kept, because the visit does not take it any more. Your report is not saved. Its words stay on this page, and they show again when the visit is on site.");
    expect(clearBox(b, "report").miss.note).toBe("Nobody");
  });

  // Mutations: drop `freshPhotos` from `fitBoxes`; send `report.added` as it is in `draftOf`; keep a double id in `filesOf`.
  test("a photo that landed with a lost answer is one photo, and it goes out once", () => {
    const v = onSite({ photos: [] });
    const draft = boxes({ report: { work: "Half", added: [{ key: "a", id: "file-1", name: "a.png" }] } });
    const sent = { plan: planOf(v, "draft", draft)!, draft: draftOf(draft, "draft", v) };
    const fresh = afterPlan(v, sent.plan);
    // The member typed more, so the boxes are not the draft that landed.
    const more = boxes({ report: { work: "Half and more", added: [{ key: "a", id: "file-1", name: "a.png" }, { key: "b", id: "file-2", name: "b.png" }] } });
    const rest = settledBoxes(more, v, fresh, settle([sent], fresh, null).clear);
    expect([rest.report.work, rest.report.added.map((f) => f.id)]).toEqual(["Half and more", ["file-2"]]);
    expect(draftOf(rest, "finish", fresh).photos.map((f) => f.id)).toEqual(["file-1", "file-2"]);
    // Also when the boxes were never settled, and when the store holds one id twice already.
    expect(dataOf(planOf(fresh, "finish", more)).photos).toEqual([{ id: "file-1" }, { id: "file-2" }]);
    expect(done({ photos: [{ id: "file-1" }, { id: "file-1" }] }).photos.length).toBe(1);
    expect(typedIn(settledBoxes(boxes({ report: { added: [{ key: "a", id: "file-1", name: "a.png" }] } }), v, fresh, []), fresh)).toEqual([]);
  });

  // Mutations: keep `added` in `settledBoxes`; drop `photosMoved` from the notice.
  test("after a lost answer, a photo that another member removed leaves the box, and the notice says each photo that moved", () => {
    const v = onSite({ photos: [] });
    const a = { key: "a", id: "file-1", name: "a.png" };
    const draft = boxes({ report: { work: "Half", added: [a] } });
    const sent = { plan: planOf(v, "draft", draft)!, draft: draftOf(draft, "draft", v) };
    const landed = afterPlan(v, sent.plan);
    const removed: typeof landed = { ...landed, photos: [], lineCount: landed.lineCount + 1 };
    const say = (b: Boxes, fresh: typeof landed) => {
      const next = draftOf(b, "finish", v);
      return staleNotice({ plan: changePlan(v, next, BY)!, what: "x", before: v, me: ME, draft: next, boxes: b }, "before", settle([sent], fresh, null), fresh, false).notice.text ?? "";
    };
    const more = boxes({ report: { work: "Half and more", added: [a, { key: "b", id: "file-2", name: "b.png" }] } });
    const rest = settledBoxes(more, v, removed, settle([sent], removed, null).clear);
    expect([rest.report.work, rest.report.added.map((f) => f.id)]).toEqual(["Half and more", ["file-2"]]);
    const gone = "A photo of your earlier change is not in the report any more.";
    expect([say(more, removed).includes(gone), say(more, landed).includes(gone), say(more, landed).includes("Check the photos.")]).toEqual([true, false, false]);
    // The member took the photo out of the box, and the stored change still holds it.
    const out = boxes({ report: { work: "Half and more" } });
    expect([say(out, landed).includes("Check the photos."), say(out, removed).includes("Check the photos."), say(out, removed).includes(gone)]).toEqual([true, false, false]);
  });

  // Mutation: send `boxes.report` as the whole list of photos. A photo of another member then leaves with the save.
  test("a photo that another member added stays in the report", () => {
    const b = boxes({ report: { work: "Done it", added: [{ key: "a", id: "mine", name: "a.png" }] } });
    const fresh = onSite({ photos: [{ id: "f1" }, { id: "theirs" }] });
    expect(dataOf(planOf(fresh, "finish", b)).photos).toEqual([{ id: "f1" }, { id: "theirs" }, { id: "mine" }]);
  });

  test("the press on site keeps its time, and a new plan clears it", () => {
    const there = afterPlan(visit(), planOf(visit(), "arrive")!);
    expect([dataOf(planOf(visit(), "arrive")).arrived_at, there.arrivedAt, "arrived_at" in dataOf(planOf(visit(), "go"))]).toEqual([isoTime(NOW), isoTime(NOW), false]);
    const back = planOf(there, "plan", boxes({ plan: { when: "2026-12-24T09:00" } }));
    expect([dataOf(back).arrived_at, afterPlan(there, back!).arrivedAt, "arrived_at" in dataOf(planOf(visit(), "plan", boxes({ plan: { minutes: 90 } })))]).toEqual([null, "", false]);
    expect("arrived_at" in dataOf(planOf(there, "finish", boxes({ report: { work: "Done it" } })))).toBe(false);
  });

  // Mutation: drop `ours` of `reportMoved`. The page then blames another member for the words of this one.
  test("the page never says that somebody else wrote the words that this page sent", () => {
    const v = onSite();
    const first = boxes({ report: { work: "Half" } });
    const sent = { plan: planOf(v, "draft", first)!, draft: draftOf(first, "draft", v) };
    const landed = { ...afterPlan(v, sent.plan) };
    const more = boxes({ report: { work: "Half and more" } });
    const draft = draftOf(more, "finish", v);
    const w = { plan: changePlan(v, draft, BY)!, what: "x", before: v, me: ME, draft, boxes: more };
    const text = staleNotice(w, "before", settle([sent], landed, null), landed, false).notice.text ?? "";
    expect([text.includes("Your earlier change is stored"), text.includes("Somebody else")]).toEqual([true, false]);
    const theirs = { ...landed, workDone: "Theirs", lineCount: landed.lineCount + 1 };
    expect((staleNotice(w, "before", settle([sent], theirs, null), theirs, false).notice.text ?? "").includes("Somebody else also changed this part of the report: What was done")).toBe(true);
  });

  // Mutation: keep `already` for a new plan. The notice then hides the time that the other member chose.
  test("two new plans of one missed visit: the notice names the plan that stands", () => {
    const missed = visit({ status: "missed", why: "x" });
    const draft = draftOf(boxes({ plan: { when: "2026-12-24T09:00" } }), "plan", missed);
    const fresh = visit({ status: "planned", line_count: 2, starts_at: isoTime(typedTime("2026-12-25T15:00")!) });
    const w = { plan: changePlan(missed, draft, BY)!, what: "x", before: missed, me: ME, draft, boxes: boxes({ plan: { when: "2026-12-24T09:00" } }) };
    const text = staleNotice(w, "refused", settle([], fresh, null), fresh, false).notice.text ?? "";
    expect([text.includes("25 Dec 2026, 15:00"), text.includes("already")]).toEqual([true, false]);
  });

  test("a visit that left its site says that it holds a draft", () => {
    const at = (extra: Record<string, unknown>) => holdsDraft(visit(extra));
    expect([at({ status: "planned", parts_used: "1 belt", photos: [] }), at({ status: "missed", why: "x", photos: [{ id: "f1" }] }), at({ status: "planned", photos: [] })]).toEqual([true, true, false]);
    expect([holdsDraft(onSite({ work_done: "x" })), holdsDraft(done())]).toEqual([false, false]);
  });

  test("a lost answer is settled by the line at its place", () => {
    const v = visit();
    const plan = planOf(v, "go")!;
    const landed = visitFormOf(record({ status: "on the way", line_count: 2 }), linesOf([line(1), { id: "l2", ...lineIn(plan) }]));
    const other = visitFormOf(record({ status: "cancelled", why: "Fixed", line_count: 2 }), linesOf([line(1), line(2, { kind: "cancelled", status: "cancelled", note: "Fixed", author_email: "ben@example.in" })]));
    expect([whoseChange(plan, landed), whoseChange(plan, other), whoseChange(plan, v)]).toEqual(["mine", "other", "absent"]);
    const w = { plan, what: "The change to V-7K3QD, Lotus Packaging", before: v, me: ME, draft: draftOf(noBoxes(), "go", v), boxes: noBoxes() };
    const say = (fresh: VisitForm, state: "before" | "unsure" | "refused", just: Plan | null = plan) => staleNotice(w, state, settle([{ plan, draft: w.draft }], fresh, just), fresh, false);
    expect([say(landed, "unsure").held, say(landed, "unsure").notice.title]).toEqual([true, "Your change to V-7K3QD, Lotus Packaging is stored"]);
    expect(say(other, "unsure").notice).toEqual({ tone: "error", title: "V-7K3QD, Lotus Packaging changed. Check it, then try again.", text: "Another change came first. Your change is not saved. The status is Cancelled." });
    expect(say(landed, "refused", null).notice.title).toBe("Check V-7K3QD, Lotus Packaging");
  });

  test("two members who write one report: the page says whose words win", () => {
    const v = onSite();
    const b = boxes({ report: { work: "Mine" } });
    const fresh = onSite({ work_done: "Theirs", line_count: 2 });
    const draft = draftOf(b, "finish", v);
    const w = { plan: changePlan(v, draft, BY)!, what: "x", before: v, me: ME, draft, boxes: b };
    const end = staleNotice(w, "before", settle([], fresh, null), fresh, false);
    expect(end.notice.text).toBe("Somebody else changed this visit after you opened it. Nothing is saved. The status is On site. What you typed is still here. Somebody else also changed this part of the report: What was done. Your words take the place of theirs when you save.");
    expect(settledBoxes(b, v, fresh, []).report.work).toBe("Mine");
  });

  // The fault of task 6940. The save of before a reload landed, and the page knows nothing of it. Mutation: read `own` as empty.
  test("an own save that the page did not know is named as the change of the member, with what is stored", () => {
    const v = onSite();
    const b = boxes({ report: { work: "New belt" } });
    const draft = draftOf(b, "draft", v);
    const plan = changePlan(v, draft, BY)!;
    const said = (fresh: VisitForm, me = ME) => staleNotice({ plan, what: "x", before: v, me, draft, boxes: b }, "before", settle([], fresh, null), fresh, false).notice.text ?? "";
    const ben = { name: "Ben", email: "ben@example.in", now: NOW };
    const half = boxes({ report: { work: "Half." } });
    const mine = afterPlan(v, planOf(v, "draft", half)!);
    const own = "You changed this visit after this page read it, and that change is stored: the draft of the report. It holds: What was done: Half. This press saved nothing. Look at it first";
    expect([said(mine).startsWith(own), said(mine).includes("You also changed this part of the report: What was done."), said(mine).includes("Somebody else")]).toEqual([true, true, false]);
    const theirs = afterPlan(v, planOf(v, "draft", half, ben)!);
    expect([said(theirs).startsWith("Somebody else changed this visit after you opened it. Nothing is saved."), said(theirs).includes("You ")]).toEqual([true, false]);
    expect(said(mine, "").startsWith("Somebody else changed this visit")).toBe(true);
    const two = said(afterPlan(mine, planOf(mine, "draft", boxes({ report: { parts: "Belt" } }), ben)!));
    expect([two.startsWith("You changed this visit"), two.includes("Somebody else changed it too."), two.includes("It holds")]).toEqual([true, true, false]);
    // The first write is known here, and the second one is of this member too, from another place.
    const later = afterPlan(mine, planOf(mine, "draft", boxes({ report: { work: "Other" } }))!);
    const known = { plan: planOf(v, "draft", half)!, draft: draftOf(half, "draft", v) };
    const both = staleNotice({ plan, what: "x", before: v, me: ME, draft, boxes: b }, "before", settle([known], later, null), later, false).notice.text ?? "";
    expect([both.startsWith("Your earlier change is stored"), both.includes("You also changed this part of the report"), both.includes("Somebody else")]).toEqual([true, true, false]);
    // An edit of the details has no line, so the page does not say whose it is, also beside an own line or an open write.
    const details = "by you in another place or by somebody else";
    expect(said({ ...mine, address: "Mumbai" }).includes(`The details of the visit changed too, ${details}.`)).toBe(true);
    const open = staleNotice({ plan, what: "x", before: v, me: ME, draft, boxes: b }, "before", settle([known], { ...v, address: "Mumbai" }, null), { ...v, address: "Mumbai" }, false).notice.text ?? "";
    expect([open.startsWith(`The details of this visit changed, ${details}, and the page does not find your`), open.startsWith("Somebody else")]).toEqual([true, false]);
    expect(said({ ...v, phone: "1" }).startsWith("The details of this visit changed after you opened it, by you in another place or by somebody else. Nothing is saved.")).toBe(true);
  });

  test("the page sees each change of another member, and knows the words of a refusal", () => {
    const v = visit();
    expect([changedSince(v, visit()), changedSince(v, null), changedSince(v, visit({ phone: "1" })), changedSince(v, visit({ photos: [] })), changedSince(v, visit({ line_count: 2 }))]).toEqual([false, true, true, true, true]);
    expect([movedOn("Somebody else changed this visit at the same time."), movedOn("This record changed after the card was made"), movedOn("The visit cannot take this step from its status."), movedOn(undefined)]).toEqual([true, true, false, false]);
    expect([createdId({ id: "a" }), createdId({ record: { id: "b" } }), createdId(null)]).toEqual(["a", "b", null]);
    expect(withLostFile({ tone: "success", title: "x" }, true)).toEqual({ tone: "warning", title: "x", text: "The photo that still uploaded is not kept." });
  });

  test("the words after a change are true", () => {
    const say = (v: VisitForm, action: Action, b: Boxes = noBoxes()) => { const d = draftOf(b, action, v); return changeDone(v, changePlan(v, d, BY)!, d, TODAY); };
    expect(say(visit(), "plan", boxes({ plan: { when: "2026-12-24T09:00" } }))).toEqual({ tone: "success", title: "V-7K3QD, Lotus Packaging has a new plan", text: "Tomorrow, 09:00 to 10:00, with Asha Kulkarni." });
    expect(say(visit(), "plan", boxes({ plan: { engineer: { email: "", name: "" } } })).text).toBe("Today, 11:00 to 12:00, with no engineer yet.");
    expect([say(onSite(), "finish", boxes({ report: { work: "Done it" } })).text, !!say(onSite(), "finish", boxes({ report: { work: "Done it", followUp: "More" } })).text]).toEqual([undefined, true]);
  });

  test("the site of an earlier visit fills the editor, and the search finds a visit", () => {
    const rows = [visitRowOf(record()), visitRowOf(record({ id: "v2", code: "V-22222", starts_at: "2026-12-30T05:00:00Z", contact: "Ravi" })), visitRowOf(record({ id: "v3", code: "V-33333", customer: "Apex", address: "Mumbai" }))];
    expect(knownSites(rows, "lot").map((s) => [s.customer, s.contact])).toEqual([["Lotus Packaging", "Ravi"]]);
    expect([knownSites(rows, "l").length, askedCode(rows, "22222"), askedCode(rows, "v-44444"), askedCode(rows, "apex"), askedCode(rows, "lotus")]).toEqual([0, "V-22222", "V-44444", "", ""]);
  });

  // Mutation: offer the engineer of a sample. A save would then name a made-up person.
  test("the samples show each state, and nothing of them reaches the store", () => {
    const me = { name: "Asha Kulkarni", email: "asha@example.in" };
    for (const now of [NOW, startOfDay(TODAY) + 60_000, startOfDay("2026-12-24") - 60_000]) {
      const rows = sampleRows(sampleForms(now, me));
      expect(rows.every((r) => isSampleId(r.id) && r.sample === true)).toBe(true);
      expect(rows.filter((r) => ["V-7K3QD", "V-4M8XA", "V-9P2HT"].includes(r.code)).every((r) => isoDay(Date.parse(r.startsAt)) === isoDay(now))).toBe(true);
      expect(myDay(rows, me.email, isoDay(now)).todo.length).toBe(2);
      expect(new Set(rows.map((r) => r.status)).size).toBe(4);
    }
    const forms = sampleForms(NOW, me);
    expect(sampleRows(forms).filter((r) => isLate(r, NOW)).map((r) => r.code).includes("V-9P2HT")).toBe(true);
    expect(engineerChoices(sampleRows(forms), me)).toEqual([me]);
    const copy = copyOfSample(forms[0], NOW);
    expect([copy.customer, copy.address, copy.contact, copy.phone, copy.engineer.email, copy.job === forms[0].job]).toEqual(["", "", "", "", "", true]);
    expect(rowOf(forms[0]).customer).toBe(forms[0].customer);
  });
}
