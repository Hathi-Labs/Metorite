/**
 * What happens to unsaved work when another member changes the same survey (`surveys/screens/surveys/data.ts`). Each kind of
 * unsaved work meets each change of another member, and four rules hold for each pair. The boxes come from the functions of
 * the page, and each change of the other member comes from the plan of a real button.
 */
import {
  afterPlan, answered, changePlan, draftOf, draftProblems, editFormOf, editProblems, hasRoom, itemBoxes, newSurvey, noBoxes, noWork, putOn, realWork, relocked, sameStored, whoseChange, workLines, workMoved, savePlan, settle, settledBoxes, shownChecks, staleNotice, surveyFormOf, takes, workCount, workSize,
  type Action, type Boxes, type Plan, type SurveyForm, type Work,
} from "../../surveys/screens/surveys/data";
import { isoTime } from "../../surveys/screens/surveys/surveying";

export interface TestKit {
  test(name: string, run: () => void): void;
  expect(value: unknown): { toBe(expected: unknown): void; toEqual(expected: unknown): void };
}

const NOW = new Date(2026, 11, 24, 10, 0).getTime();
const EARLY = isoTime(NOW - 3_600_000);
const ASHA = { name: "Asha Kulkarni", email: "asha@example.in", now: NOW };
const BEN = { name: "Ben Dsouza", email: "ben@example.in", now: NOW + 5000 };
type Raw = Record<string, unknown>;

const RECORD: Raw = {
  id: "s1", code: "S-7K3QD", site: "Roof of plant 2", surveyor: "asha@example.in", surveyor_name: "Asha Kulkarni", day: "2026-12-24", brief: "Can it carry panels?", status: "in progress", started_at: EARLY,
  line_count: 1, last_line_at: EARLY, files: [],
};
const base = (status: "in progress" | "cancelled" = "in progress"): SurveyForm => surveyFormOf({ ...RECORD, status, ...(status === "cancelled" ? { reason: "Rain" } : {}) }, {
  checks: [{ id: "c1", position: 1, label: "Fence", answer: "ok" }, { id: "c2", position: 2, label: "Ladder" }, { id: "c3", position: 3, label: "Water" }],
  readings: [{ id: "r1", position: 1, label: "Length", value: 42.5, unit: "m" }, { id: "r2", position: 2, label: "Width", value: 9, unit: "m" }],
  photos: [{ id: "p1", position: 1, photo: { id: "f1" }, label: "Gate", item: { id: "c1" } }], lines: [{ id: "l1", position: 1, kind: "started", status: "in progress", author_email: "asha@example.in", saved_at: EARLY }],
});
const store = (v: SurveyForm, p: Plan | null): SurveyForm => {
  if (!p) throw new Error("The change of the test has no plan.");
  return afterPlan(v, p);
};

const boxed = (work: Work): Boxes => ({ ...noBoxes(), work });
const say = (v: SurveyForm, w: Work, label: string, answer: "ok" | "problem", note = ""): Work => {
  const at = (x: Work) => shownChecks(v, x).find((c) => c.label === label)!;
  const one = answered(w, at(w), { answer }, NOW);
  return note ? answered(one, at(one), { note }, NOW) : one;
};
const act = (v: SurveyForm, action: Action, b: Boxes = noBoxes(), by = BEN) => store(v, changePlan(v, draftOf(b, action, v), by));
const edit = (v: SurveyForm, change: (f: ReturnType<typeof editFormOf>) => ReturnType<typeof editFormOf>) => store(v, savePlan(change(editFormOf(v)), BEN, v));
const named = (v: SurveyForm, label: string) => v.checks.find((c) => c.label === label)!.id;

/** The unsaved work: how the member made it, and the words that must never go away in silence. */
export const MINE: Record<string, { work: (v: SurveyForm) => Work; typed: string[] }> = {
  "answer with a note": { work: (v) => say(v, noWork(), "Water", "problem", "Tall tree"), typed: ["Tall tree"] },
  "new item": { work: () => ({ ...noWork(), items: [{ key: "k1", label: "Gutter", answer: "problem", note: "Loose end", at: EARLY }] }), typed: ["Gutter", "Loose end"] },
  "new measurement": { work: () => ({ ...noWork(), readings: [{ key: "k2", label: "Height", value: 3.25, unit: "m", at: EARLY }] }), typed: ["Height", "3.25"] },
  "correction": { work: () => ({ ...noWork(), fixes: { r1: { label: "Length", value: "43.75", unit: "m" } } }), typed: ["43.75"] },
  "take a measurement out": { work: () => ({ ...noWork(), drops: ["r1"] }), typed: [] },
  "new photo of an item": { work: (v) => ({ ...noWork(), photos: [{ key: "k3", id: "f9", name: "a.png", label: "South side", item: named(v, "Water"), of: "Water", at: EARLY }] }) as Work, typed: ["f9", "South side"] },
  "photo moved to an item": { work: (v) => ({ ...noWork(), photoFixes: { p1: { label: "Main gate", item: named(v, "Water"), of: "Water" } } }) as Work, typed: ["Main gate"] },
  "take a photo out": { work: () => ({ ...noWork(), photoDrops: ["p1"] }), typed: [] },
};

const cancelled = (v: SurveyForm) => act(v, "cancel", { ...noBoxes(), cancel: { note: "Rain" } });
const finished = (v: SurveyForm) => act(v, "finish", boxed(say(v, say(v, noWork(), "Ladder", "ok"), "Water", "ok")));
const back = (v: SurveyForm) => act(v, "back", { ...noBoxes(), back: { note: "Look again" } });
/** What Ben does before Asha saves. `theirs`: the words of Ben that a save of Asha would replace, by the kind of her work. */
export const THEIRS: Record<string, { act: (v: SurveyForm) => SurveyForm; theirs?: Record<string, string> }> = {
  "answers the same item": { act: (v) => act(v, "save", boxed(say(v, noWork(), "Water", "ok", "Dry"))), theirs: { "answer with a note": "Water" } },
  "adds the same item": { act: (v) => act(v, "save", boxed({ ...noWork(), items: [{ key: "b1", label: "Gutter", answer: "ok", note: "Fine", at: EARLY }] })), theirs: { "new item": "Gutter" } },
  "corrects the measurement": { act: (v) => act(v, "save", boxed({ ...noWork(), fixes: { r1: { label: "Length", value: "44", unit: "m" } } })), theirs: { correction: "Length", "take a measurement out": "Length" } },
  "takes the measurement out": { act: (v) => act(v, "save", boxed({ ...noWork(), drops: ["r1"] })) },
  "changes the photo": { act: (v) => act(v, "save", boxed({ ...noWork(), photoFixes: { p1: { label: "North gate", item: "", of: "" } } } as Work)), theirs: { "photo moved to an item": "North gate", "take a photo out": "North gate" } },
  "takes the photo out": { act: (v) => act(v, "save", boxed({ ...noWork(), photoDrops: ["p1"] })) },
  "renames the item": { act: (v) => edit(v, (f) => ({ ...f, checks: f.checks.map((c) => (c.label === "Water" ? { ...c, label: "Water on the site" } : c)) })) },
  "removes the item": { act: (v) => edit(v, (f) => ({ ...f, checks: f.checks.filter((c) => c.label !== "Water") })) },
  "removes it and adds another": { act: (v) => edit(v, (f) => ({ ...f, checks: [...f.checks.filter((c) => c.label !== "Water"), ...itemBoxes(["Asbestos sheets"])] })) },
  "changes the order": { act: (v) => edit(v, (f) => ({ ...f, checks: [...f.checks].reverse() })) },
  "swaps two names": { act: (v) => edit(v, (f) => ({ ...f, checks: f.checks.map((c) => ({ ...c, label: { Water: "Ladder", Ladder: "Water" }[c.label] ?? c.label })) })) },
  "sets a new list": { act: (v) => edit(v, (f) => ({ ...f, checks: [...f.checks.filter((c) => c.locked), ...itemBoxes(["Permit", "Lift", "Road"])] })) },
  finishes: { act: finished, theirs: { "answer with a note": "Water" } },
  "finishes, and the lead sends it back": { act: (v) => back(finished(v)), theirs: { "answer with a note": "Water" } },
  "finishes, and the lead accepts": { act: (v) => act(finished(v), "accept"), theirs: { "answer with a note": "Water" } },
  cancels: { act: cancelled },
  "cancels, and plans it again": { act: (v) => act(cancelled(v), "plan", { ...noBoxes(), plan: { ...noBoxes().plan, day: "2027-01-04" } }) },
  "gives it to another surveyor": { act: (v) => act(v, "plan", { ...noBoxes(), plan: { ...noBoxes().plan, surveyor: { email: "ben@example.in", name: "Ben Dsouza" } } }) },
};

/** What the page holds and says after the read that finds the change of Ben. */
export function met(kind: string, change: string) {
  const v = base();
  const boxes = boxed(MINE[kind].work(v));
  const plan = changePlan(v, draftOf(boxes, "save", v), ASHA)!;
  const fresh = THEIRS[change].act(v);
  const ends = settle([], fresh, null);
  const { notice } = staleNotice({ plan, what: "The change", before: v, draft: draftOf(boxes, "save", v), boxes }, "before", ends, fresh);
  const left = settledBoxes(boxes, v, fresh, ends.clear);
  return { v, fresh, left, text: notice.text ?? "", next: takes(fresh, "work") && workCount(realWork(left.work, fresh)) ? store(fresh, changePlan(fresh, draftOf(left, "save", fresh), { ...ASHA, now: NOW + 9000 })) : null };
}

export default function tests({ test, expect }: TestKit): void {
  const pairs = Object.keys(MINE).flatMap((kind) => Object.keys(THEIRS).map((change) => [kind, change] as const));
  const bad = (check: (m: ReturnType<typeof met>, kind: string, change: string) => boolean) => pairs.filter(([k, c]) => !check(met(k, c), k, c)).map(([k, c]) => `${k} | ${c}`);

  // Mutation: match an answer or a photo by the id of its row only. The row can carry another question by now.
  test("no answer, note or photo ever stands under a question that it was not given for", () => {
    expect(bad(({ next }) => {
      const label = (id: string) => next!.checks.find((c) => c.id === id)?.label ?? "";
      return !next || (next.checks.every((c) => c.note !== "Tall tree" || c.label === "Water") && next.photos.every((p) => !/South side|Main gate/.test(p.label) || ["", "Water", "Fence"].includes(label(p.item))));
    })).toEqual([]);
  });

  test("nothing that a member typed goes away in silence: it is on the page, or the notice says it", () => {
    expect(bad(({ left, text }, kind) => MINE[kind].typed.every((t) => JSON.stringify(left.work).includes(t) || text.includes(t)))).toEqual([]);
  });

  test("the notice names each value of another member that the next save replaces", () => {
    expect(bad(({ text }, kind, change) => !THEIRS[change].theirs?.[kind] || (/Somebody else also changed this/.test(text) && text.includes(THEIRS[change].theirs![kind])))).toEqual([]);
  });

  test("the notice names an item that left, with the answer that was given for it", () => {
    for (const change of ["renames the item", "removes the item", "removes it and adds another", "sets a new list"]) {
      const { text, left, fresh } = met("answer with a note", change);
      expect([change, text.includes("Water (Problem)"), realWork(left.work, fresh).items.map((i) => [i.label, i.answer, i.note])]).toEqual([change, true, [["Water", "problem", "Tall tree"]]]);
      const photo = met("new photo of an item", change);
      expect([change, photo.left.work.photos.map((p) => p.item), /photo/i.test(photo.text)]).toEqual([change, [""], true]);
    }
  });

  // Mutation: merge an empty new item over the stored one. It then clears the answer of the other member.
  test("a new item with no answer never clears the answer of another member to the same item", () => {
    const v = base();
    const mine = boxed({ ...noWork(), items: [{ key: "k1", label: "gutter", answer: "", note: "", at: EARLY }], readings: [{ key: "k2", label: "Height", value: 3, unit: "m", at: EARLY }] });
    const fresh = THEIRS["adds the same item"].act(v);
    const left = settledBoxes(mine, v, fresh, []);
    const next = store(fresh, changePlan(fresh, draftOf(left, "save", fresh), { ...ASHA, now: NOW + 9000 }));
    expect([workCount(left.work), next.checks.find((c) => c.label === "Gutter")!.answer, workMoved(v, left.work, fresh)]).toEqual([1, "ok", ""]);
  });

  test("one press puts the answer of an item that left on the item in its place, with its photo", () => {
    const v = base();
    const id = named(v, "Water");
    const photo = MINE["new photo of an item"].work(v).photos;
    const fresh = THEIRS["renames the item"].act(v);
    const left = settledBoxes(boxed({ ...say(v, noWork(), "Water", "problem", "Tall tree"), photos: photo }), v, fresh, []).work;
    const w = putOn(left, left.items[0].key, fresh.checks.find((c) => c.id === id)!);
    const next = store(fresh, changePlan(fresh, draftOf(boxed(w), "save", fresh), ASHA));
    const row = next.checks.find((c) => c.id === id)!;
    expect([left.items[0].from, w.items.length, row.label, row.note, next.photos.find((p) => p.label === "South side")!.item]).toEqual([id, 0, "Water on the site", "Tall tree", id]);
  });

  test("a write that another change passed never lands on a row with other words, and the history names what was answered", () => {
    const v = base();
    const late = changePlan(v, draftOf(boxed(MINE["answer with a note"].work(v)), "save", v), ASHA)!;
    const fresh = THEIRS["renames the item"].act(v);
    // Both changes name the same place of the history, and the store holds one line for each place.
    expect(whoseChange(late, fresh)).toBe("other");
    const data = late.args.data as { checks: { data: { label: string } }[]; lines: { data: { before: string } }[] };
    expect([data.checks[0].data.label, data.lines[0].data.before]).toEqual(["Water", "Problem: Water"]);
  });

  // Mutation: keep `started_at` in the plan of a cancelled survey. The report then says the day of the first visit.
  test("a survey that is planned again keeps no day and no name of the first round", () => {
    const again = (v: SurveyForm) => act(v, "plan", { ...noBoxes(), plan: { ...noBoxes().plan, day: "2027-01-04" } });
    const clean = (v: SurveyForm) => [v.status, v.day, v.startedAt, v.finishedAt, v.reviewedAt, v.reviewedBy, v.reason];
    const empty = ["planned", "2027-01-04", "", "", "", "", ""];
    expect(clean(again(cancelled(base())))).toEqual(empty);
    expect(clean(again(cancelled(back(finished(base())))))).toEqual(empty);
    expect(clean(again(cancelled(back(act(finished(base()), "accept")))))).toEqual(empty);
    // An old review that another door left behind goes too.
    expect(clean(again({ ...cancelled(base()), reviewedAt: EARLY, reviewedBy: "Ben Dsouza", finishedAt: EARLY }))).toEqual(empty);
    // A press from before the new plan is not the start of the new round.
    const v = again(cancelled(base()));
    const w = say(v, { ...noWork(), readings: [{ key: "k", label: "Height", value: 3, unit: "m", at: EARLY }] }, "Water", "ok");
    const start = (changePlan(v, draftOf(boxed(w), "save", v), { ...ASHA, now: NOW + 9000 })!.args.data as Raw).started_at;
    expect([start !== EARLY, Date.parse(String(start)) >= NOW]).toEqual([true, true]);
  });

  const HINDI = "\u0915";
  test("the editor stops a survey that is larger than a card, and says what to shorten", () => {
    const form = newSurvey("2026-12-24", { site: "Roof", brief: "Look", checks: itemBoxes(["Fence"]) });
    const large = { ...form, brief: HINDI.repeat(4000), address: HINDI.repeat(3000), notes: HINDI.repeat(3900) };
    const wrong = editProblems(large);
    expect([Object.keys(wrong), /^One save cannot take all of this\. Make this text shorter, by about [\d]+ characters\.$/.test(wrong.brief)]).toEqual([["brief"], true]);
    const by = Number(/about (\d+)/.exec(wrong.brief)![1]);
    const good = { ...large, brief: HINDI.repeat(4000 - by) };
    expect([editProblems(good), new TextEncoder().encode(JSON.stringify(savePlan(good, ASHA)!.args)).length < 32_768]).toEqual([{}, true]);
    expect(Object.keys(editProblems({ ...form, checks: itemBoxes(Array.from({ length: 40 }, (_, i) => `${i} ${HINDI.repeat(190)}`)), brief: HINDI.repeat(3900) }))).toEqual(["checks"]);
    // An edit writes what differs, so a large survey still takes a small change.
    const v = { ...base(), brief: HINDI.repeat(4000), notes: HINDI.repeat(4000), address: HINDI.repeat(4000) };
    expect(editProblems({ ...editFormOf(v), site: "Roof 3" }, v)).toEqual({});
  });

  test("a list that grew over 40 lines blocks no edit, and one save never changes too many lines", () => {
    const v = surveyFormOf({ ...RECORD }, { checks: Array.from({ length: 60 }, (_, i) => ({ id: `x${i}`, position: i + 1, label: `Item ${i}`, answer: "ok" })), readings: [], photos: [], lines: [] });
    expect(editProblems({ ...editFormOf(v), site: "Roof 3" }, v)).toEqual({});
    expect([Object.keys(editProblems({ ...editFormOf(v), checks: [...editFormOf(v).checks].reverse() }, v)), Object.keys(editProblems({ ...editFormOf(v), checks: [...editFormOf(v).checks, ...itemBoxes(["One more"])] }, v))]).toEqual([["checks"], ["checks"]]);
  });

  // Mutation: put the whole `before` in the line. A change of another member then makes a save too large for its card.
  test("work that the page took still fits a card after each change of another member", () => {
    const v = surveyFormOf({ ...RECORD }, { checks: Array.from({ length: 40 }, (_, i) => ({ id: `x${i}`, position: i + 1, label: `Item ${i}` })), readings: Array.from({ length: 40 }, (_, i) => ({ id: `r${i}`, position: i + 1, label: `Side ${i}`, value: i, unit: "m" })), photos: [], lines: [] });
    const at = (n: number): Boxes => boxed({ ...noWork(), answers: Object.fromEntries(v.checks.slice(0, n).map((c) => [c.id, { answer: "problem" as const, note: HINDI.repeat(400), at: EARLY, of: c.label }])), drops: v.readings.slice(0, 48 - n).map((r) => r.id) });
    const n = Array.from({ length: 40 }, (_, i) => i + 1).filter((x) => hasRoom(v, noBoxes(), at(x), ASHA)).pop()!;
    const full = at(n);
    const theirs = boxed({ ...noWork(), answers: Object.fromEntries(v.checks.slice(0, 16).map((c) => [c.id, { answer: "problem" as const, note: HINDI.repeat(450), at: EARLY, of: c.label }])) });
    const fresh = store(v, changePlan(v, draftOf(theirs, "save", v), BEN));
    const left = settledBoxes(full, v, fresh, []);
    const plan = changePlan(fresh, draftOf(left, "save", fresh), { ...ASHA, now: NOW + 9000 })!;
    const before = String((plan.args.data as { lines: { data: Raw }[] }).lines[0].data.before);
    expect([n > 10, workSize(fresh, left, ASHA).bytes > 28_000, draftProblems(fresh, draftOf(left, "save", fresh)), new TextEncoder().encode(JSON.stringify(plan.args)).length < 32_000, before.endsWith("The rest has no room here.")]).toEqual([true, true, {}, true, true]);
    // Work that no save can take has words, and a member can make it smaller.
    const huge = boxed({ ...noWork(), readings: Array.from({ length: 49 }, (_, i) => ({ key: `k${i}`, label: "A", value: i, unit: "", at: EARLY })) });
    expect(Object.keys(draftProblems(v, draftOf(huge, "save", v)))).toEqual(["size"]);
  });

  test("work that a survey takes no more has a text to copy, and it can go out again when the survey is open", () => {
    const v = base();
    const w: Work = { ...say(v, noWork(), "Water", "problem", "Tall tree"), items: [{ key: "k1", label: "Gutter", answer: "ok", note: "", at: EARLY }], readings: [{ key: "k2", label: "Height", value: 3.5, unit: "m", at: EARLY }], fixes: { r1: { label: "Length", value: "43", unit: "m" } }, drops: ["r2"],
      photos: [{ key: "k3", id: "f9", name: "a.png", label: "South side", item: "", of: "", at: EARLY }], photoFixes: { p1: { label: "Main gate", item: "c1", of: "Fence" } } };
    const boxes: Boxes = { ...boxed(w), typing: { label: "Door", value: "2", unit: "m", item: "Broken step" } };
    for (const close of [finished, cancelled, (x: SurveyForm) => act(finished(x), "accept")]) {
      const fresh = close(v);
      const left = settledBoxes(boxes, v, fresh, []);
      expect(workLines(fresh, left)).toEqual(["Water: Problem, Tall tree", "Gutter: OK", "Height: 3.5 m", "Length: 42.5 m, corrected to Length 43 m", "Width: 9 m, to take out", "New photo: South side", "Photo Gate, changed to: Main gate, Fence", "Typed, not added: Door 2 m", "Typed, not added: Broken step"]);
      const again = fresh.status === "cancelled" ? act(fresh, "plan", { ...noBoxes(), plan: { ...noBoxes().plan, day: "2027-01-04" } }) : back(fresh);
      expect(workCount(realWork(settledBoxes(left, fresh, again, []).work, again))).toBe(7);
    }
  });

  // ── the lead with an open editor ───────────────────────────────────────────
  test("an open editor takes the answers and the new items of the surveyor, and keeps the edits of the lead", () => {
    const v = base();
    const mine = { ...editFormOf(v), brief: "Look at the west side", checks: [...editFormOf(v).checks.map((c) => (c.label === "Water" ? { ...c, label: "Water on the site" } : c)), ...itemBoxes(["gutter"])] };
    const plan = savePlan(mine, BEN, v)!;
    const fresh = act(v, "save", boxed({ ...say(v, noWork(), "Water", "ok"), items: [{ key: "k1", label: "Gutter", answer: "ok", note: "", at: EARLY }] }), ASHA);
    expect(sameStored(v, fresh)).toBe(true);
    const { notice, keep } = staleNotice({ plan, what: "S-7K3QD", before: v }, "before", settle([], fresh, null), fresh);
    expect([keep, notice.text!.includes("This item has an answer now, so its words stay: Water.")]).toEqual([true, true]);
    const next = relocked(mine, fresh, v);
    expect([next.brief, next.checks.map((c) => c.label), Object.keys(editProblems(next, fresh))]).toEqual(["Look at the west side", ["Fence", "Ladder", "Water", "Gutter"], []]);
    // A line that the lead took out stays out.
    const less = relocked({ ...mine, checks: mine.checks.filter((c) => c.label !== "Ladder") }, fresh, v);
    expect(less.checks.map((c) => c.label).includes("Ladder")).toBe(false);
  });
}
