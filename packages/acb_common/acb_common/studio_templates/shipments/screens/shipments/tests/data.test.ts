/**
 * The tests of the writes of a shipment (`../data.ts`): what one save and one change send, what stops them, when a read is
 * stale, and what the page says. They import no test library: vitest's `it` and `expect` fit the `TestKit`.
 */
import {
  MAX_FILES, afterPlan, allows, olderMove, proofNames, proofParts, withLostFile, changeDone, changePlan, changedSince, clearBox, createdId, draftOf, draftProblems, editFormOf, editProblems, fitBoxes, goneText, holdsPlan,
  lineCount, linesOf, movedOn, newShipment, noBoxes, sameDraft, savePlan, scanned, sentBefore, settle, settledBoxes, startTab, lineTitle, lineText, shipFormOf, shipRowOf, slotOf, staleNotice, typedIn,
  whoseChange, withReference,
  type Action, type Boxes, type Draft, type EditForm, type Plan, type ShipForm,
} from "../data";
import { boxTime, hasProblem, isLate, isDelivered, isDueToday, stageOf, whenText } from "../shipping";
import { copyOfSample, isSampleId, sampleForms, sampleRows } from "../samples";

/** The two calls of a test runner that these tests use. */
export interface TestKit {
  test(name: string, run: () => void): void;
  expect(value: unknown): { toBe(expected: unknown): void; toEqual(expected: unknown): void };
}

const NOW = Date.parse("2026-12-23T10:00:00Z");
const TODAY = "2026-12-23";
const ASHA = { name: "Asha Kulkarni", email: "Asha@Example.in" };
const BY = { ...ASHA, now: NOW };
const NOBODY = { name: "Asha", email: "", now: NOW };

const record = (extra: Record<string, unknown> = {}) => ({
  id: "s1", reference: "SO-1", customer: "Lotus Packaging", carrier: "Bluewing", tracking: "BWC1", origin: "Pune", destination: "Nagpur", packages: 3, weight: 42.5,
  due: "2026-12-25", stage: "picked up", last_place: "Pune", problem: null, problem_at: null, receiver: null, delivered_at: null, proof: [], files: [{ id: "f1" }],
  notes: "", event_count: 2, last_event_at: "2026-12-22T09:00:00Z", added_by: "Asha", added_by_email: "asha@example.in", ...extra,
});
const line = (position: number, extra: Record<string, unknown> = {}) => ({
  id: ["l", position].join(""), kind: "moved", stage: "picked up", position, happened_at: "2026-12-22T09:00:00Z", saved_at: "2026-12-22T09:00:00Z", author: "Ben",
  author_email: "ben@example.in", ...extra,
});
const saved = (extra: Record<string, unknown> = {}, lines = [line(2), line(1, { kind: "booked", stage: "booked" })]): ShipForm => shipFormOf(record(extra), linesOf(lines));
const boxesWith = (change: Partial<Boxes>): Boxes => ({ ...noBoxes(), ...change });
const move = (extra: Partial<Boxes["move"]> = {}) => boxesWith({ move: { ...noBoxes().move, ...extra } });
const file = (id: string) => ({ key: id, id, name: "sign.jpg", mime: "image/jpeg", size: 1 });
const deliver = (extra: Partial<Boxes["deliver"]> = {}) => boxesWith({ deliver: { ...noBoxes().deliver, receiver: "Farah Shaikh", ...extra } });
const dataOf = (plan: Plan | null) => (plan?.args.data ?? {}) as Record<string, unknown>;
const lineDataOf = (plan: Plan | null) => (dataOf(plan).events as { data: Record<string, unknown> }[])[0].data;
const edit = (extra: Partial<EditForm> = {}): EditForm => ({ ...newShipment("so-9"), customer: "Lotus", origin: "Pune", destination: "Nagpur", due: "2026-12-25", ...extra });
/** The shipment after a plan landed, as a read gives it. */
const landed = (s: ShipForm, plan: Plan): ShipForm => afterPlan(s, plan);
const planOf = (s: ShipForm, boxes: Boxes, action: Action) => changePlan(s, draftOf(boxes, action, s), BY)!;

export default function tests({ test, expect }: TestKit): void {
  test("a move offers the next stage, and one write holds the stage, the count and the line with its slot", () => {
    const s = saved();
    const plan = planOf(s, move({ place: " Aurangabad ", note: "Night truck" }), "move");
    expect(plan).toEqual({ action: "object:shipment.update", args: { id: "s1", data: {
      stage: "in transit", last_place: "Aurangabad", event_count: 3, last_event_at: "2026-12-23T10:00:00Z", files: [{ id: "f1" }],
      events: [{ data: {
        kind: "moved", stage: "in transit", happened_at: "2026-12-23T10:00:00Z", author: "Asha Kulkarni", author_email: "asha@example.in", saved_at: "2026-12-23T10:00:00Z",
        position: 3, place: "Aurangabad", note: "Night truck", slot: "s1:3",
      } }],
    } } });
    // A move with no place keeps the last place.
    expect("last_place" in dataOf(planOf(s, move({ stage: "customs" }), "move"))).toBe(false);
    expect([changePlan(s, draftOf(move(), "move", s), NOBODY), slotOf("s1", 3)]).toEqual([null, "s1:3"]);
  });

  test("a move to the present stage, and a time in the future, are refused with words", () => {
    const s = saved({ stage: "out for delivery" });
    expect(draftProblems(s, draftOf(move(), "move", s), NOW)).toEqual({ stage: "Choose another stage." });
    const at = (when: string) => draftProblems(saved(), draftOf(move({ when }), "move", saved()), NOW).when;
    expect([at(boxTime(NOW + 120_000)), at(boxTime(NOW)), at(""), at(boxTime(NOW - 86_400_000))])
      .toEqual(["This time is in the future. Enter the time when it happened.", undefined, "Enter a day and a time.", undefined]);
    const early = planOf(saved(), move({ when: boxTime(NOW - 3_600_000) }), "move");
    expect([lineDataOf(early).happened_at, lineDataOf(early).saved_at]).toEqual(["2026-12-23T09:00:00Z", "2026-12-23T10:00:00Z"]);
  });

  const update = (extra: Partial<Boxes["update"]> = {}) => boxesWith({ update: { ...noBoxes().update, ...extra } });

  test("an update is one write: the place, the new day, and one line that holds the old day", () => {
    const s = saved();
    const plan = planOf(s, update({ place: " Vapi ", due: "2026-12-26", note: "Road closed" }), "update");
    expect(plan).toEqual({ action: "object:shipment.update", args: { id: "s1", data: {
      last_place: "Vapi", due: "2026-12-26", event_count: 3, last_event_at: "2026-12-23T10:00:00Z", files: [{ id: "f1" }],
      events: [{ data: {
        kind: "updated", stage: "picked up", happened_at: "2026-12-23T10:00:00Z", author: "Asha Kulkarni", author_email: "asha@example.in", saved_at: "2026-12-23T10:00:00Z",
        position: 3, place: "Vapi", note: "Road closed", due: "2026-12-26", due_before: "2026-12-25", slot: "s1:3",
      } }],
    } } });
    const now = landed(s, plan);
    expect([now.stage, now.lastPlace, now.due, lineTitle(now.lines[0])]).toEqual(["picked up", "Vapi", "2026-12-26", "Update: Vapi. New delivery day: 26 Dec 2026, it was 25 Dec 2026"]);
    expect(changeDone(s, plan, draftOf(update({ place: "Vapi", due: "2026-12-26" }), "update", s))).toEqual({ tone: "success", title: "SO-1 is updated",
      text: "The new delivery day is 26 Dec 2026. The last place is Vapi. The text for the customer says it too." });
    expect([allows(s, "update"), allows(saved({ stage: "delivered", receiver: "F" }), "update")]).toEqual([true, false]);
  });

  test("an update takes each part alone, and it needs one of them", () => {
    const s = saved();
    const only = (extra: Partial<Boxes["update"]>) => planOf(s, update(extra), "update");
    expect(draftProblems(s, draftOf(update({ note: " " }), "update", s), NOW)).toEqual({ place: "Enter a place, a new delivery day or a note." });
    expect(draftProblems(s, draftOf(update({ due: "2026-12-25" }), "update", s), NOW)).toEqual({ due: "It is due on this day already. Enter another day, or leave it empty." });
    const parts = [only({ place: "Vapi" }), only({ due: "2026-12-26" }), only({ note: "Late driver" })];
    expect(parts.map((p) => ["last_place" in dataOf(p), "due" in dataOf(p)])).toEqual([[true, false], [false, true], [false, false]]);
    expect(parts.map((p) => lineTitle(landed(s, p).lines[0]))).toEqual(["Update: Vapi", "New delivery day: 26 Dec 2026, it was 25 Dec 2026", "Update"]);
    expect(parts.map(lineText)).toEqual(["updated the place to Vapi", "updated the delivery day to 26 Dec 2026", "wrote an update"]);
    const none = saved({ due: null });
    expect(lineTitle(landed(none, planOf(none, update({ due: "2026-12-26" }), "update")).lines[0])).toBe("New delivery day: 26 Dec 2026");
  });

  test("a late shipment opens on Update, and an open problem comes before it", () => {
    const late = { due: "2026-12-20" };
    expect([saved(late), saved({ ...late, stage: "out for delivery" }), saved({ ...late, problem: "Lost" }), saved({ ...late, stage: "delivered", receiver: "F" }), saved(), saved({ stage: "out for delivery" })]
      .map((s) => startTab(s, TODAY))).toEqual(["update", "update", "solve", null, "move", "deliver"]);
  });

  test("two members update one shipment: the second one reads the day that is stored, and its text stays", () => {
    const s = saved();
    const boxes = update({ due: "2026-12-26", note: "Road closed" });
    const draft = draftOf(boxes, "update", s);
    const plan = changePlan(s, draft, BY)!;
    const other = (due: string) => saved({ event_count: 3, due }, [line(3, { kind: "updated", due, due_before: "2026-12-25" }), line(2), line(1)]);
    const end = (now: ShipForm) => staleNotice({ plan, draft, boxes, before: s, what: "The change to SO-1" }, "refused", settle([], now, null), now, false).notice.text;
    expect(end(other("2026-12-28"))).toBe("Another change came first. Your change is not saved. The stage is Picked up now. It is due on 28 Dec 2026 now. What you typed is still here.");
    expect(end(other("2026-12-26"))).toBe("Another change came first. Your change is not saved. The stage is Picked up now. It is due on this day already. What you typed is still here.");
    // The same day twice is no news, so a hasty second press sends nothing.
    const after = settledBoxes(boxes, s, other("2026-12-26"), [], draft);
    expect([after.update.note, changePlan(other("2026-12-26"), draftOf(after, "update", other("2026-12-26")), BY)]).toEqual(["Road closed", null]);
  });

  test("a lost answer of an update: the line says whose it is, also when only the day differs", () => {
    const s = saved();
    const boxes = update({ due: "2026-12-26" });
    const draft = draftOf(boxes, "update", s);
    const plan = changePlan(s, draft, BY)!;
    const now = landed(s, plan);
    const ends = settle([{ plan, draft }], now, plan);
    expect([ends.own, typedIn(settledBoxes(boxes, s, now, ends.clear)), whoseChange(plan, s)]).toEqual(["mine", [], "absent"]);
    const twin = landed(s, changePlan(s, { ...draft, due: "2026-12-27" }, BY)!);
    expect(whoseChange(plan, twin)).toBe("other");
  });

  test("a problem needs a reason, keeps the stage, and a solve needs a note", () => {
    const s = saved();
    const plan = planOf(s, boxesWith({ problem: { note: "The truck broke down" } }), "problem");
    const data = dataOf(plan);
    expect([data.problem, data.problem_at, "stage" in data, lineDataOf(plan).kind, lineDataOf(plan).stage]).toEqual(["The truck broke down", "2026-12-23T10:00:00Z", false, "problem", "picked up"]);
    const stuck = landed(s, plan);
    expect([hasProblem(stuck), stuck.stage, allows(stuck, "problem"), allows(stuck, "solve"), allows(stuck, "move"), allows(stuck, "deliver")]).toEqual([true, "picked up", false, true, true, true]);
    expect(draftProblems(stuck, draftOf(noBoxes(), "solve", stuck), NOW)).toEqual({ note: "Say how you solved it." });
    const solved = dataOf(planOf(stuck, boxesWith({ solve: { note: "Another truck came" } }), "solve"));
    expect([solved.problem, solved.problem_at, solved.event_count]).toEqual([null, null, 4]);
    expect(changeDone(stuck, planOf(stuck, move(), "move"), draftOf(move(), "move", stuck))).toEqual({ tone: "success", title: "SO-1 is now: In transit", text: "The problem is still open." });
  });

  test("a delivery needs a receiver, takes the proof, and says when there is none", () => {
    const s = saved();
    expect(draftProblems(s, draftOf(deliver({ receiver: " " }), "deliver", s), NOW)).toEqual({ receiver: "Enter the name of the person who received it." });
    const proof = [{ key: "k", id: "p1", name: "sign.jpg", mime: "image/jpeg", size: 1 }, { key: "k2", id: null, name: "preview.jpg", mime: "image/jpeg", size: 1 }];
    const plan = planOf(s, deliver({ proof }), "deliver");
    const data = dataOf(plan);
    expect([data.stage, data.receiver, data.delivered_at, data.proof, lineDataOf(plan).receiver]).toEqual(["delivered", "Farah Shaikh", "2026-12-23T10:00:00Z", [{ id: "p1" }], "Farah Shaikh"]);
    expect(changeDone(s, plan, draftOf(deliver({ proof }), "deliver", s)).text).toBe(undefined);
    const bare = planOf(s, deliver(), "deliver");
    expect(changeDone(s, bare, draftOf(deliver(), "deliver", s))).toEqual({ tone: "success", title: "SO-1 is delivered to Farah Shaikh", text: "It has no proof yet. You can add one with Edit." });
  });

  test("a wrong delivery opens again with a reason, and its proof stays in its own field", () => {
    const s = saved({ stage: "delivered", receiver: "Farah", delivered_at: "2026-12-22T09:00:00Z", proof: [{ id: "p1" }] });
    const boxes = boxesWith({ reopen: { stage: "out for delivery", note: "Wrong shop" } });
    const plan = planOf(s, boxes, "reopen");
    const data = dataOf(plan);
    // The store ties a file to ONE field, so an id never moves from `proof` to `files`.
    expect([data.stage, data.receiver, data.delivered_at, "proof" in data, data.files]).toEqual(["out for delivery", null, null, false, [{ id: "f1" }]]);
    expect(changeDone(s, plan, draftOf(boxes, "reopen", s)).text).toBe("Its proof stays, as the proof of an earlier delivery.");
    expect(draftProblems(s, draftOf(noBoxes(), "reopen", s), NOW)).toEqual({ note: "Say why you open it again." });
    const full = saved({ stage: "delivered", receiver: "Farah", proof: [{ id: "p1" }], files: Array.from({ length: MAX_FILES }, (_, i) => ({ id: String(i) })) });
    expect(draftProblems(full, draftOf(boxes, "reopen", full), NOW)).toEqual({});
    expect([allows(s, "move"), allows(s, "problem"), allows(saved(), "reopen")]).toEqual([false, true, false]);
  });

  test("a new shipment starts as booked, with the first line in the same write and no null", () => {
    const plan = savePlan(edit({ tracking: " bwc 9 ", weight: "" }), BY);
    expect(plan?.action).toBe("object:shipment.create");
    expect(dataOf(plan)).toEqual({
      reference: "SO-9", customer: "Lotus", tracking: "BWC 9", origin: "Pune", destination: "Nagpur", packages: 1, due: "2026-12-25", files: [], stage: "booked", event_count: 1,
      last_event_at: "2026-12-23T10:00:00Z", added_by: "Asha Kulkarni", added_by_email: "asha@example.in",
      events: [{ data: {
        kind: "booked", stage: "booked", happened_at: "2026-12-23T10:00:00Z", author: "Asha Kulkarni", author_email: "asha@example.in", saved_at: "2026-12-23T10:00:00Z", position: 1,
      } }],
    });
    expect([savePlan(edit(), NOBODY), createdId({ record: { id: "n" } }), createdId(null)]).toEqual([null, "n", null]);
  });

  test("the editor names each missing box, and it never writes the stage", () => {
    expect(Object.keys(editProblems({ ...newShipment(), packages: "0" })).sort()).toEqual(["customer", "destination", "due", "origin", "packages", "reference"]);
    expect(editProblems(edit(), { customer: "Lotus" }).reference).toBe("The shipment for Lotus has this reference already. Open that shipment, or use another reference.");
    expect(editProblems(edit({ weight: "1.2345", due: "2026-02-30" }))).toEqual({ weight: "Use at most 3 decimals.", due: "Enter the day that you promised." });
    const data = dataOf(savePlan(editFormOf(saved()), BY));
    expect(["stage", "problem", "receiver", "events", "event_count", "proof", "due"].filter((k) => k in data)).toEqual([]);
    expect(dataOf(savePlan(editFormOf(saved({ stage: "delivered", receiver: "F", proof: [{ id: "p1" }] })), BY)).proof).toEqual([{ id: "p1" }]);
  });

  test("a second delivery keeps the first proof, and the page can tell the two apart", () => {
    const ids = (files: readonly { id: string | null }[]) => files.map((f) => f.id);
    const s = saved({ proof: [{ id: "p1" }] });
    expect([ids(proofParts(s).earlier), ids(proofParts(s).now)]).toEqual([["p1"], []]);
    const plan = planOf(s, deliver({ proof: [file("p2")] }), "deliver");
    expect(dataOf(plan).proof).toEqual([{ id: "p1" }, { id: "p2" }]);
    const now = landed(s, plan);
    expect([ids(proofParts(now).earlier), ids(proofParts(now).now), changeDone(s, plan, draftOf(deliver({ proof: [file("p2")] }), "deliver", s)).text]).toEqual([["p1"], ["p2"], undefined]);
    // With no new proof, the page does not take the old one for the proof of this delivery.
    const bare = planOf(s, deliver(), "deliver");
    expect([dataOf(bare).proof, ids(proofParts(landed(s, bare)).now)]).toEqual([[{ id: "p1" }], []]);
    expect(changeDone(s, bare, draftOf(deliver(), "deliver", s)).text).toBe("It has no proof of this delivery yet. You can add one with Edit.");
    // The first delivery has no earlier proof, and a third one keeps both.
    expect(ids(proofParts(landed(saved(), planOf(saved(), deliver({ proof: [file("p3")] }), "deliver"))).earlier)).toEqual([]);
    const third = landed({ ...now, stage: "in transit" }, planOf({ ...now, stage: "in transit" }, deliver({ proof: [file("p3")] }), "deliver"));
    expect([ids(proofParts(third).earlier), ids(proofParts(third).now)]).toEqual([["p1", "p2"], ["p3"]]);
    // The page and the editor give each file one name, and an earlier one is named so.
    expect(proofNames(third)).toEqual(["Earlier proof 1", "Earlier proof 2", "Proof 1"]);
    expect([proofNames(s), proofNames({ stage: "delivered", proof: now.proof.slice(1), earlierProof: now.earlierProof })]).toEqual([["Earlier proof 1"], ["Proof 1"]]);
    const full = saved({ proof: Array.from({ length: MAX_FILES }, (_, i) => ({ id: String(i) })) });
    expect(draftProblems(full, draftOf(deliver({ proof: [file("p2")] }), "deliver", full), NOW)).toEqual({
      proof: "A shipment holds at most 20 files of proof, with the ones of earlier deliveries. Deliver it without a new file, then remove an old one with Edit." });
    expect(draftProblems(full, draftOf(deliver(), "deliver", full), NOW)).toEqual({});
  });

  test("a move that happened earlier never puts an old place over a newer one", () => {
    const at = (iso: string) => boxTime(Date.parse(iso));
    const s = saved({ last_place: "Nagpur", stage: "in transit" }, [line(3, { place: "", happened_at: "2026-12-23T09:30:00Z" }), line(2, { place: "Nagpur", happened_at: "2026-12-23T09:00:40Z" }), line(1)]);
    const go = (when: string | null, place = "Vapi") => move({ stage: "customs", place, when });
    const plan = planOf(s, go(at("2026-12-23T07:00:00Z")), "move");
    expect(["last_place" in dataOf(plan), dataOf(plan).stage, lineDataOf(plan).place]).toEqual([false, "customs", "Vapi"]);
    expect(changeDone(s, plan, draftOf(go(at("2026-12-23T07:00:00Z")), "move", s)).text).toBe("The last place stays Nagpur, because it is newer. The history holds Vapi.");
    expect(olderMove(s, draftOf(go(at("2026-12-23T07:00:00Z")), "move", s))).toBe("This is before the newest line, of 23 Dec 2026, 09:30. The shipment still moves to Customs. The last place stays Nagpur, because it is newer.".replace("23 Dec 2026, 09:30", whenText("2026-12-23T09:30:00Z")));
    // After the newest place, and in its own minute, the place is written. So it is with the time of now, and with no place on the shipment.
    expect([go(at("2026-12-23T09:10:00Z")), go(at("2026-12-23T09:00:00Z")), go(null)].map((b) => dataOf(planOf(s, b, "move")).last_place)).toEqual(["Vapi", "Vapi", "Vapi"]);
    const none = saved({ last_place: "" }, [line(1, { place: "" })]);
    expect(dataOf(planOf(none, go(at("2026-12-20T07:00:00Z")), "move")).last_place).toBe("Vapi");
    // The place that it has already is no older place, so nothing is said twice.
    const equal = draftOf(go(at("2026-12-23T07:00:00Z"), " nagpur "), "move", s);
    expect([olderMove(s, equal).includes("last place"), changeDone(s, changePlan(s, equal, BY)!, equal).text]).toEqual([false, undefined]);
    // After a lost answer the page says it too, at once and when a later try finds the change.
    const draft = draftOf(go(at("2026-12-23T07:00:00Z")), "move", s);
    const w = { plan, draft, boxes: go(at("2026-12-23T07:00:00Z")), before: s, what: "x" };
    const kept = "The last place stays Nagpur, because it is newer. The history holds Vapi.";
    expect(staleNotice(w, "unsure", settle([{ plan, draft }], landed(s, plan), plan), landed(s, plan), false).notice.text).toBe(["The connection dropped during it.", kept, "The stage is Customs now."].join(" "));
    expect(staleNotice({ ...w, plan: changePlan(s, draft, { ...BY, now: NOW + 5000 })! }, "before", settle([{ plan, draft }], landed(s, plan), null), landed(s, plan), false).notice.text?.includes(kept)).toBe(true);
    expect([olderMove(s, draftOf(go(null), "move", s)), olderMove(s, draftOf(go(at("2026-12-23T07:00:00Z"), ""), "move", s)).includes("last place")]).toEqual(["", false]);
  });

  test("an update with no day says nothing about the day of a shipment that has none", () => {
    const s = saved({ due: null });
    const boxes = update({ place: "Vapi" });
    const draft = draftOf(boxes, "update", s);
    const now = saved({ due: null, event_count: 3, last_place: "Surat" }, [line(3, { kind: "updated", place: "Surat" }), line(2), line(1)]);
    expect(staleNotice({ plan: changePlan(s, draft, BY)!, draft, boxes, before: s, what: "x" }, "refused", settle([], now, null), now, false).notice.text)
      .toBe("Another change came first. Your change is not saved. The stage is Picked up now. What you typed is still here.");
  });

  test("a file that still uploads is named when its form goes away", () => {
    const n = { tone: "success" as const, title: "SO-1 is now: Customs" };
    expect([withLostFile(n, false), withLostFile(n, true), withLostFile({ ...n, text: "One." }, true).text]).toEqual([n, { ...n, tone: "warning", text: "The file that still uploaded is not kept." }, "One. The file that still uploaded is not kept."]);
    expect(withLostFile({ ...n, tone: "error" }, true).tone).toBe("error");
  });

  test("an edit keeps its text when another member changed the day, because it never writes the day", () => {
    const s = saved();
    const plan = savePlan({ ...editFormOf(s), notes: "New" }, BY)!;
    const now = saved({ due: "2026-12-28", event_count: 3 });
    expect(staleNotice({ plan, before: s, what: "SO-1" }, "before", settle([], now, null), now, false).keep).toBe(true);
    expect(editProblems({ ...editFormOf(saved({ due: null })) })).toEqual({});
  });

  test("a scan finds the reference first, and then each shipment with that tracking number", () => {
    const rows = [record(), record({ id: "s2", reference: "SO-2" }), record({ id: "s3", reference: "BWC1X", tracking: null })].map((r) => shipRowOf(r));
    expect([scanned(rows, " so-2 "), scanned(rows, "bwc1"), scanned(rows, "bwc1x"), scanned(rows, "SO-"), scanned(rows, " ")].map((l) => l.map((r) => r.id)))
      .toEqual([["s2"], ["s1", "s2"], ["s3"], [], []]);
    expect([withReference(rows, "so-1", "s1"), withReference(rows, "")]).toEqual([null, null]);
  });

  test("each field that another member changes makes the read stale, and an equal time in another form does not", () => {
    const s = saved();
    for (const change of [{ stage: "in transit" }, { problem: "x" }, { due: "2026-12-26" }, { notes: "x" }, { files: [] }, { event_count: 3 }, { packages: 4 }, { proof: [{ id: "p" }] }]) {
      expect(changedSince(s, saved(change))).toBe(true);
    }
    expect([changedSince(s, saved({ last_event_at: "2026-12-22T09:00:00.000+00:00" })), changedSince(s, null)]).toEqual([false, true]);
    expect([lineCount(saved({ event_count: 1 })), movedOn("Somebody else changed this shipment at the same time."), movedOn(undefined)]).toEqual([2, true, false]);
  });

  test("the line at the place of a change says whose change is stored", () => {
    const s = saved();
    const plan = planOf(s, move(), "move");
    expect(whoseChange(plan, landed(s, plan))).toBe("mine");
    expect(whoseChange(plan, s)).toBe("absent");
    const ben = saved({ event_count: 3, stage: "in transit" }, [line(3, { stage: "in transit" }), line(2), line(1)]);
    expect(whoseChange(plan, ben)).toBe("other");
    expect(whoseChange(plan, saved({ event_count: 200 }, [line(200), line(101)]))).toBe("unknown");
    expect([whoseChange(savePlan(editFormOf(s), BY)!, s), holdsPlan(s, savePlan(editFormOf(s), BY)!), holdsPlan(landed(s, plan), plan)]).toEqual(["unknown", true, false]);
  });

  test("text of one tab survives a change on another tab, and lost text is named", () => {
    const s = saved();
    const boxes: Boxes = { ...noBoxes(), move: { stage: null, place: "Nashik", note: "", when: null }, problem: { note: "Late driver" } };
    expect(typedIn(boxes)).toEqual(["move", "problem"]);
    const moved = landed(s, planOf(s, boxes, "move"));
    expect([typedIn(fitBoxes(clearBox(boxes, "move"), moved)), goneText(clearBox(boxes, "move"), moved)]).toEqual([["problem"], ""]);
    const done = landed(s, planOf(s, deliver(), "deliver"));
    expect([typedIn(fitBoxes(boxes, done)), goneText(boxes, done)]).toEqual([["problem"], "What you entered under Move on is not kept, because the shipment does not take it any more."]);
    // A chosen stage that the shipment is in already is no text.
    expect([typedIn(move({ stage: "picked up" }), "picked up"), typedIn(move({ stage: "customs" }), "picked up")]).toEqual([[], ["move"]]);
  });

  test("two members at once: the second one reads who was first, and its stage stays in the box", () => {
    const s = saved();
    const boxes = move({ note: "Night truck" });
    const draft = draftOf(boxes, "move", s);
    const plan = changePlan(s, draft, BY)!;
    const ben = saved({ event_count: 3, stage: "in transit" }, [line(3, { stage: "in transit" }), line(2), line(1)]);
    const w = { plan, draft, boxes, before: s, what: "The change to SO-1" };
    const end = staleNotice(w, "refused", settle([], ben, null), ben, false);
    expect([end.held, end.notice.title, end.notice.text]).toEqual([false, "SO-1 changed. Check it, then try again.",
      "Another change came first. Your change is not saved. The stage is In transit now. It is in this stage already, so check before you move it again. What you typed is still here."]);
    // The next stage of the changed shipment is another one. A second press must not send a move that nobody read.
    const after = settledBoxes(boxes, s, ben, [], draft);
    expect([after.move.stage, after.move.note]).toEqual(["in transit", "Night truck"]);
    expect(changePlan(ben, draftOf(after, "move", ben), BY)).toBe(null);
  });

  test("two members deliver one shipment: the second one reads the receiver and that its text is not kept", () => {
    const s = saved();
    const boxes = deliver({ note: "Gate 2" });
    const draft = draftOf(boxes, "deliver", s);
    const ben = saved({ event_count: 3, stage: "delivered", receiver: "Rohit" }, [line(3, { kind: "delivered", stage: "delivered", receiver: "Rohit" }), line(2), line(1)]);
    const end = staleNotice({ plan: changePlan(s, draft, BY)!, draft, boxes, before: s, what: "The change to SO-1" }, "before", settle([], ben, null), ben, false);
    expect(end.notice.text).toBe("Somebody else changed this shipment after you opened it. Nothing is saved. The stage is Delivered now. It is delivered already, to Rohit. What you entered under Deliver is not kept, because the shipment does not take it any more.");
    expect(typedIn(settledBoxes(boxes, s, ben, [], draft))).toEqual([]);
  });

  test("a lost answer: a stored change is yours, and its boxes start empty", () => {
    const s = saved();
    const boxes: Boxes = { ...move({ note: "Night truck" }), problem: { note: "Late driver" } };
    const draft = draftOf(boxes, "move", s);
    const plan = changePlan(s, draft, BY)!;
    const now = landed(s, plan);
    const ends = settle([{ plan, draft }], now, plan);
    const end = staleNotice({ plan, draft, boxes, before: s, what: "The change to SO-1" }, "unsure", ends, now, false);
    expect([ends.own, ends.left.length, end.held, end.notice]).toEqual(["mine", 0, true,
      { tone: "success", title: "Your change to SO-1 is stored", text: "The connection dropped during it. The stage is In transit now." }]);
    expect(typedIn(settledBoxes(boxes, s, now, ends.clear))).toEqual(["problem"]);
  });

  test("a lost answer that lands late: the second press sends nothing and empties the boxes", () => {
    const s = saved();
    const boxes = boxesWith({ problem: { note: "The truck broke down" } });
    const draft = draftOf(boxes, "problem", s);
    const plan = changePlan(s, draft, BY)!;
    expect(settle([{ plan, draft }], s, plan).left.length).toBe(1);
    const now = landed(s, plan);
    const ends = settle([{ plan, draft }], now, null);
    const end = staleNotice({ plan: changePlan(s, draft, { ...BY, now: NOW + 9000 })!, draft, boxes, before: s, what: "The change to SO-1" }, "before", ends, now, false);
    expect([end.held, end.notice.title, end.notice.text]).toEqual([false, "Check SO-1",
      "Your earlier change is stored: reported a problem. The stage is Picked up now. A problem is open. The boxes are empty now, so it does not go out twice."]);
    expect(typedIn(settledBoxes(boxes, s, now, ends.clear, draft))).toEqual([]);
  });

  test("a proof that landed with a lost answer is never sent twice, also after another member opened the shipment again", () => {
    const s = saved({ stage: "out for delivery" });
    const first = deliver({ proof: [file("p1")] });
    const draft = draftOf(first, "deliver", s);
    const plan = changePlan(s, draft, BY)!;
    const reopened: ShipForm = { ...landed(s, plan), stage: "in transit", receiver: "", deliveredAt: "" };
    // The member changed the receiver, so the box is not the one that landed. Its stored file leaves it, and a new one stays.
    const typed = deliver({ proof: [file("p1"), file("p2")], receiver: "Gita" });
    const boxes = settledBoxes(typed, s, reopened, settle([{ plan, draft }], reopened, null).clear);
    expect([boxes.deliver.receiver, boxes.deliver.proof.map((f) => f.id)]).toEqual(["Gita", ["p2"]]);
    expect(dataOf(planOf(reopened, typed, "deliver")).proof).toEqual([{ id: "p1" }, { id: "p2" }]);
  });

  // Mutation: read `rest` with `w.before` alone. The page then says that an empty Deliver form is not kept.
  test("a stored proof alone under Deliver is no lost text", () => {
    const s = saved({ stage: "out for delivery" });
    const sentDraft = draftOf(deliver({ proof: [file("p1")] }), "deliver", s);
    const sent = { plan: changePlan(s, sentDraft, BY)!, draft: sentDraft };
    const fresh = landed(s, sent.plan);
    const say = (receiver: string) => {
      // The member emptied or changed the receiver, then pressed another tab.
      const boxes = { ...deliver({ proof: [file("p1")], receiver }), move: { ...noBoxes().move, stage: "customs" as const } };
      const draft = draftOf(boxes, "move", s);
      return staleNotice({ plan: changePlan(s, draft, BY)!, draft, boxes, before: s, what: "x" }, "before", settle([sent], fresh, null), fresh, false).notice.text ?? "";
    };
    const lost = /What you entered under [^.]*Deliver/;
    expect([lost.test(say("")), lost.test(say("Gita"))]).toEqual([false, true]);
  });

  test("a stored reference in small letters, and a count of 2.5 packages, still match in a stale check", () => {
    const old = { reference: "so-1", tracking: "bwc1", packages: 2.5 };
    const s = saved(old);
    const plan = savePlan({ ...editFormOf(s), notes: "New" }, BY)!;
    expect(editProblems(editFormOf(s)).packages).toBe("Enter a whole number, such as 3.");
    const moved = saved({ ...old, event_count: 3, stage: "in transit" });
    const end = staleNotice({ plan, before: s, what: "SO-1" }, "before", settle([], moved, null), moved, false);
    expect([end.keep, end.notice.text]).toEqual([true,
      "Somebody else changed this shipment after you opened it. Nothing is saved. The stage is In transit now. Your edits are still here, and they are not saved yet. Save them again."]);
    // A delivery adds the proof to the editor, so an editor of before it does not stay open.
    const done = saved({ ...old, event_count: 3, stage: "delivered", receiver: "F" });
    expect(staleNotice({ plan, before: s, what: "SO-1" }, "before", settle([], done, null), done, false).keep).toBe(false);
  });

  test("two members save the same edit: the page names nobody and sends nothing", () => {
    const s = saved();
    const plan = savePlan({ ...editFormOf(s), notes: "Gate 2" }, BY)!;
    const now = saved({ notes: "Gate 2" });
    const w = { plan, before: s, what: "SO-1" };
    expect(staleNotice(w, "before", settle([], now, null), now, false)).toEqual({ held: true, keep: false,
      notice: { tone: "success", title: "SO-1 holds these values already", text: "This save changed nothing. The stage is Picked up now." } });
    expect(sentBefore([{ plan }], savePlan({ ...editFormOf(s), notes: "Gate 2" }, BY)!)).toBe(true);
    expect(staleNotice(w, "before", settle([{ plan }], now, null), now, true).notice.title).toBe("SO-1 holds your change now");
  });

  test("two drafts of one action are equal by what they hold", () => {
    const s = saved();
    const d = (b: Boxes, a: Action): Draft => draftOf(b, a, s);
    expect([sameDraft(d(move(), "move"), d(move({ stage: "in transit", place: " " }), "move")), sameDraft(d(move(), "move"), d(move({ note: "x" }), "move")),
      sameDraft(d(move(), "move"), d(deliver(), "deliver"))]).toEqual([true, false, false]);
  });

  test("the samples show each state, and a copy takes nothing that is made up", () => {
    const forms = sampleForms(NOW, ASHA);
    const rows = sampleRows(forms);
    expect(rows.every((r) => r.sample === true && isSampleId(r.id))).toBe(true);
    expect([rows.filter((r) => isLate(r, TODAY)).length, rows.filter(hasProblem).length, rows.filter((r) => isDueToday(r, TODAY)).length, rows.filter(isDelivered).length]).toEqual([1, 1, 1, 1]);
    expect(new Set(rows.map((r) => stageOf(r.stage).id)).size).toBe(5);
    for (const f of forms) {
      expect([f.lines[0].position, f.lines.length, f.eventCount]).toEqual([f.eventCount, f.eventCount, f.eventCount]);
      expect(isDelivered(f) === !!f.receiver).toBe(true);
    }
    const copy = copyOfSample(forms[0]);
    expect([copy.reference, copy.customer, copy.carrier, copy.tracking, copy.due, copy.origin, copy.packages]).toEqual(["", "", "", "", "", "Pune", "3"]);
  });
}
