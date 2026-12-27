/**
 * The tests of the writes of a part (`../data.ts`): what one save, one change of the stock and one order send, what
 * stops them, and when a read is stale. They import no test library: vitest's `it` and `expect` fit the `TestKit`.
 */
import {
  afterPlan, cancelOrderPlan, changedSince, createdId, distinct, editFormOf, holdsPlan, lineText, sameBoxes, editProblems, lineCount, movesOf, newPart, orderPlan, orderProblems, partFormOf, partRowOf,
  partWithNumber, rowOf, savePlan, slotOf, stockDone, stockPlan, stockProblems, whoseChange,
  formGone, sentBefore, settle, staleNotice,
  type EditForm, type PartForm, type StockDraft,
} from "../data";
import { isLate, isLow, isOnOrder, isOut, toReorder, type MoveKind } from "../parts";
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
  id: "p1", number: "BRG-6204", name: "Bearing", bin: "A1", supplier: "Kaveri", unit: "piece", unit_cost: { minor: 18500, currency: "INR" }, on_hand: 7,
  reorder_at: 6, order_qty: 20, ordered_qty: null, ordered_on: null, expected_on: null, photo: { id: "ph" }, files: [{ id: "f1" }], notes: "", move_count: 3,
  last_move_at: "2026-12-20T09:00:00Z", added_by: "Asha", added_by_email: "asha@example.in", ...extra,
});
const saved = (extra: Record<string, unknown> = {}): PartForm => partFormOf(record(extra), []);
const draft = (kind: MoveKind, quantity: string, extra: Partial<StockDraft> = {}): StockDraft => ({ kind, quantity, reason: kind === "out" ? "Job 1184" : "", order: "part", ...extra });
const edit = (extra: Partial<EditForm> = {}): EditForm => ({ ...newPart(" brg-6204 "), name: "Bearing", ...extra });
const dataOf = (plan: { args: Record<string, unknown> } | null) => plan?.args.data as Record<string, unknown>;

export default function dataTests({ test, expect }: TestKit): void {
  test("a use is ONE write: the stock, its line, the count of lines and the files", () => {
    const plan = stockPlan(saved(), draft("out", "2"), BY);
    expect(plan).toEqual({
      action: "object:part.update",
      args: {
        id: "p1",
        data: {
          on_hand: 5, move_count: 4, last_move_at: "2026-12-23T10:00:00Z", files: [{ id: "f1" }],
          moves: [{ data: {
            kind: "out", quantity: 2, stock_after: 5, reason: "Job 1184", author: "Asha Kulkarni", author_email: "asha@example.in",
            moved_at: "2026-12-23T10:00:00Z", position: 4, slot: "p1:4",
          } }],
        },
      },
    });
  });

  test("two changes that rest on one stock name one slot, so the store takes only the first", () => {
    const slot = (d: StockDraft) => (dataOf(stockPlan(saved(), d, BY)).moves as { data: { slot: string } }[])[0].data.slot;
    expect(slot(draft("out", "2"))).toBe(slot(draft("in", "9")));
    expect(slot(draft("count", "0"))).toBe(slotOf("p1", 4));
    const next = afterPlan(saved(), stockPlan(saved(), draft("out", "2"), BY)!);
    expect((dataOf(stockPlan(next, draft("out", "2"), BY)).moves as { data: { slot: string } }[])[0].data.slot).toBe("p1:5");
  });

  test("a count of lines that another door set too low does not stop the next change", () => {
    const low = partFormOf(record({ move_count: 1 }), movesOf([{ id: "m3", kind: "in", quantity: 1, position: 3 }, { id: "m2", kind: "in", quantity: 1, position: 2 }]));
    const data = dataOf(stockPlan(low, draft("out", "2"), BY));
    const line = (data.moves as { data: { slot: string; position: number } }[])[0].data;
    expect([data.move_count, line.position, line.slot]).toEqual([4, 4, "p1:4"]);
    expect([lineCount(low), lineCount(saved()), lineCount(saved({ move_count: 0 }))]).toEqual([3, 3, 0]);
    expect(lineCount(partFormOf(record({ move_count: 9 }), low.moves))).toBe(9);
  });

  test("after a lost answer, the line at the place of the change says whose change is stored", () => {
    const sent = stockPlan(saved(), draft("out", "2"), BY)!;
    const mine = afterPlan(saved(), sent);
    const after = (extra: Record<string, unknown>) => partFormOf(record({ move_count: 4 }), movesOf([{ kind: "out", quantity: 3, position: 4, author_email: "ben@example.in", moved_at: "2026-12-23T10:00:00Z", ...extra }]));
    expect(whoseChange(sent, mine)).toBe("mine");
    // Another change can follow mine, and mine is still stored.
    expect(whoseChange(sent, afterPlan(mine, stockPlan(mine, draft("in", "1"), { ...BY, email: "ben@example.in" })!))).toBe("mine");
    expect(whoseChange(sent, after({}))).toBe("other");
    expect(whoseChange(sent, after({ author_email: "asha@example.in", moved_at: "2026-12-23T09:59:00Z" }))).toBe("other");
    // The part changed in another way, and no line stands at the place: the change can still land.
    expect(whoseChange(sent, saved({ name: "X" }))).toBe("absent");
    // One member can send two changes in one second. The kind, the quantity, the stock and the reason tell them apart.
    for (const d of [draft("in", "2"), draft("out", "3"), draft("out", "2", { reason: "Job 7" })]) expect(whoseChange(sent, afterPlan(saved(), stockPlan(saved(), d, BY)!))).toBe("other");
    expect(whoseChange(sent, afterPlan(saved({ on_hand: 9 }), stockPlan(saved({ on_hand: 9 }), draft("out", "2"), BY)!))).toBe("other");
    // An order has no line of the history, so nobody can tell.
    expect(whoseChange(orderPlan(saved(), { quantity: "5", expected: TODAY }, TODAY, BY)!, saved())).toBe("unknown");
    // More lines followed than one read takes, so the place is out of sight.
    expect(whoseChange(sent, partFormOf(record({ move_count: 300 }), movesOf([{ position: 300, kind: "in", quantity: 1 }])))).toBe("unknown");
  });

  test("the words of a sent line name the change", () => {
    const words = (d: StockDraft) => lineText(stockPlan(saved(), d, BY)!, "piece");
    expect([words(draft("out", "2")), words(draft("in", "1")), words(draft("count", "5"))]).toEqual(["used 2 pieces", "received 1 piece", "counted 5 pieces"]);
    expect(lineText(orderPlan(saved(), { quantity: "5", expected: TODAY }, TODAY, BY)!, "piece")).toBe("");
  });

  test("an edit still fits when only the stock or the order moved, and not when a box or a file did", () => {
    expect(sameBoxes(saved(), saved({ on_hand: 5, move_count: 4, ordered_qty: 3 }))).toBe(true);
    for (const change of [{ name: "X" }, { files: [] }, { photo: null }, { reorder_at: 5 }, { unit: "box" }]) expect(sameBoxes(saved(), saved(change))).toBe(false);
  });

  test("a stored value that a box cannot hold is not empty, so an edit never writes empty over it", () => {
    const empty = saved({ reorder_at: null, order_qty: null, unit_cost: null });
    for (const change of [{ reorder_at: 100_000_000 }, { order_qty: 1.5 }, { unit_cost: { minor: 9_000_000_000, currency: "INR" } }]) {
      const large = saved({ reorder_at: null, order_qty: null, unit_cost: null, ...change });
      expect([sameBoxes(empty, large), holdsPlan(large, savePlan(editFormOf(empty), BY)!)]).toEqual([false, false]);
    }
  });

  test("a part holds an edit, an order or a cancel when each value of it is stored", () => {
    const bin = savePlan({ ...editFormOf(saved()), bin: "Z9" }, BY)!;
    expect([holdsPlan(saved({ bin: "Z9", on_hand: 5 }), bin), holdsPlan(saved(), bin)]).toEqual([true, false]);
    const order = orderPlan(saved(), { quantity: "5", expected: TODAY }, TODAY, BY)!;
    const on = { ordered_qty: 5, ordered_on: TODAY, expected_on: TODAY };
    expect([holdsPlan(saved(on), order), holdsPlan(saved({ ...on, ordered_qty: 6 }), order), holdsPlan(saved(), cancelOrderPlan(saved(on), BY)!)]).toEqual([true, false, true]);
    // A change of the stock is named by its line, never by its values.
    expect(holdsPlan(saved({ on_hand: 5 }), stockPlan(saved(), draft("out", "2"), BY)!)).toBe(false);
  });

  // An earlier use of 2 is open, and a new use of 3 is checked. Each row: how the store stands, and what the page says.
  const early = { plan: stockPlan(saved(), draft("out", "2"), BY)!, draft: draft("out", "2") };
  const next = draft("out", "3");
  const mine = afterPlan(saved(), early.plan);
  const other = afterPlan(saved(), stockPlan(saved(), draft("in", "1"), { ...BY, email: "ben@example.in" })!);
  const absent = saved({ name: "By Ben" });
  const unknown = partFormOf(record({ move_count: 300, on_hand: 4 }), movesOf([{ position: 300, kind: "in", quantity: 1 }]));
  const check = (state: "before" | "unsure" | "refused", fresh: PartForm, d: StockDraft = next) => {
    const plan = stockPlan(saved(), d, { ...BY, now: NOW + 60_000 })!;
    const sent = state === "unsure" ? [early, { plan, draft: d }] : [early];
    const ends = settle(sent, fresh, state === "unsure" ? plan : null);
    const end = staleNotice({ plan, what: "The change to BRG-6204", before: saved(), draft: d, dropped: "KEPT." }, state, ends, fresh, false);
    return { ends, end, says: [end.notice.title, end.notice.text ?? ""].join(" | ") };
  };
  const CHANGED = "Part BRG-6204 changed. Check it, then try again.";

  test("an earlier change that is stored is named in each state, and the typed one is not saved", () => {
    const says = "Check part BRG-6204 | Your earlier change is stored: used 2 pieces. The stock is 5 pieces now. KEPT. It is not saved, and it would be one more change.";
    for (const state of ["before", "unsure", "refused"] as const) {
      const { ends, end } = check(state, mine);
      expect([check(state, mine).says, end.held, end.clear, ends.left.length, ends.stored?.quantity]).toEqual([says, false, false, 0, "2"]);
    }
    expect(check("before", mine, early.draft).says).toBe("Check part BRG-6204 | Your earlier change is stored: used 2 pieces. The stock is 5 pieces now. The boxes are empty now, so it does not go out twice.");
  });

  test("a change of another member at that place ends the earlier one in each state", () => {
    const says = [CHANGED, "Another change of the stock came first. Your change is not saved. The stock is 8 pieces now. KEPT."].join(" | ");
    for (const state of ["before", "unsure", "refused"] as const) expect([check(state, other).says, check(state, other).ends.left.length]).toEqual([says, 0]);
  });

  test("a change that no line shows yet stays open in each state, and nothing says that it is lost", () => {
    const looks = "The stock is 7 pieces now. KEPT. Try again: the page looks for it first, so it is not stored twice.";
    expect([check("before", absent).says, check("before", absent).ends.left.length]).toEqual([
      [CHANGED, "Somebody else changed this part, and the page does not find your earlier change yet: used 2 pieces.", looks].join(" | ").replace("pieces. | ", "pieces. "), 1,
    ]);
    expect([check("unsure", absent).says, check("unsure", absent).ends.left.length]).toEqual([
      ["The change to BRG-6204 may not be saved | Somebody else changed this part, and the page does not find your change yet.", looks].join(" "), 2,
    ]);
    expect([check("refused", absent).says, check("refused", absent).ends.left.length]).toEqual([[CHANGED, "Another change of the stock came first. Your change is not saved.", looks].join(" | ").replace("saved. | ", "saved. "), 1]);
  });

  test("a place that is out of sight empties the boxes in each state, and names the change to look for", () => {
    const tail = "The stock is 4 pieces now. The boxes are empty now. Look in the history for this change: used 2 pieces.";
    const lost = "The connection dropped during your last change. The page now shows what is stored.";
    for (const [state, why] of [["before", lost], ["unsure", lost], ["refused", "Another change of the stock came first. Your change is not saved."]] as const) {
      expect([check(state, unknown).says, check(state, unknown).end.clear]).toEqual([[CHANGED, [why, tail].join(" ")].join(" | "), true]);
    }
  });

  test("the change of this click is the only one that the page calls stored in the good tone", () => {
    const plan = stockPlan(saved(), next, BY)!;
    const fresh = afterPlan(saved(), plan);
    const end = staleNotice({ plan, what: "", before: saved(), draft: next, dropped: "" }, "unsure", settle([{ plan, draft: next }], fresh, plan), fresh, false);
    expect([end.held, end.notice]).toEqual([true, { tone: "success", title: "Your change to part BRG-6204 is stored", text: "The connection dropped during it. The stock is 4 pieces now." }]);
  });

  test("the same order of another member warns, and only an open order of this page is mine", () => {
    const plan = orderPlan(saved(), { quantity: "20", expected: TODAY }, TODAY, BY)!;
    const fresh = saved({ ordered_qty: 20, ordered_on: TODAY, expected_on: TODAY });
    const end = (open: { plan: typeof plan }[]) => staleNotice({ plan, what: "", before: saved(), dropped: "" }, "before", settle(open, fresh, null), fresh, sentBefore(open, plan)).notice;
    expect(end([])).toEqual({ tone: "warning", title: "Part BRG-6204 holds these values already",
      text: "This save changed nothing. Check that the order did not go out twice. The stock is 7 pieces now." });
    expect([end([{ plan }]).tone, end([{ plan }]).title]).toEqual(["success", "Part BRG-6204 holds your change now"]);
    // An open use, or an open order of another quantity, is not this order.
    expect(end([early]).tone).toBe("warning");
    expect(end([{ plan: orderPlan(saved(), { quantity: "9", expected: TODAY }, TODAY, BY)! }]).tone).toBe("warning");
    // An order that did not land yet stays open after a read, and its end is told once.
    const first = settle([{ plan }], saved({ name: "X" }), plan);
    expect([first.own, first.left.length, settle(first.left, saved({ name: "X" }), null).unknown.length, settle(first.left, fresh, null).left.length]).toEqual(["unknown", 1, 0, 0]);
    const bin = savePlan({ ...editFormOf(saved()), bin: "Z9" }, BY)!;
    const held = saved({ bin: "Z9" });
    expect(staleNotice({ plan: bin, what: "", before: saved(), editor: true, dropped: "" }, "before", settle([], held, null), held, false).notice.text)
      .toBe("This save changed nothing. The stock is 7 pieces now.");
    // An order that the member saves with no change is not a second order.
    expect(staleNotice({ plan, what: "", before: fresh, dropped: "" }, "before", settle([], { ...fresh, onHand: 5 }, null), { ...fresh, onHand: 5 }, false).notice)
      .toEqual({ tone: "success", title: "Part BRG-6204 holds these values already", text: "This save changed nothing. The stock is 5 pieces now." });
    expect(end([{ plan }]).text).toBe("If another member marked it too, check that the order did not go out twice. The stock is 7 pieces now.");
  });

  test("an order that closes under typed text says that the text is not kept", () => {
    const open = saved({ ordered_qty: 5 });
    const plan = stockPlan(open, draft("in", "5"), BY)!;
    const fresh = afterPlan(open, plan);
    const gone = "The order is closed now, so its form is closed too. What you typed in the form is not kept.";
    expect([formGone(open, fresh, true), formGone(open, fresh, false), formGone(open, open, true), formGone(saved(), fresh, true)]).toEqual([gone, "", "", ""]);
    const w = { plan, what: "", before: open, draft: draft("in", "5"), orderTyped: true, dropped: "" };
    const text = (state: "before" | "unsure", just: typeof plan | null) => staleNotice(w, state, settle([{ plan, draft: w.draft }], fresh, just), fresh, false).notice.text ?? "";
    expect([text("unsure", plan).endsWith(gone), text("before", null).endsWith(gone)]).toEqual([true, true]);
  });

  test("a row that a read gives twice counts once, and the last read of it wins", () => {
    expect(distinct([{ id: "a", n: 1 }, { id: "b", n: 1 }, { id: "a", n: 2 }])).toEqual([{ id: "a", n: 2 }, { id: "b", n: 1 }]);
  });

  test("a unit that is whole needs a whole order too", () => {
    const form = editFormOf(saved({ unit: "metre", on_hand: 2 }));
    expect(editProblems({ ...form, unit: "piece", reorderAt: "", orderQty: "" }, 2, null, 2.5).unit).toBe("The order is 2.5, and a piece is whole. Change the order to a whole number first.");
    expect(editProblems({ ...form, unit: "piece", reorderAt: "", orderQty: "" }, 2, null, 3)).toEqual({});
  });

  test("use of more than the stock is refused with words, and a use needs the job or the customer", () => {
    expect(stockProblems(saved(), draft("out", "8")).quantity).toBe("Only 7 pieces are in stock. Take less, or count the part first.");
    expect(stockProblems(saved({ on_hand: 1 }), draft("out", "2")).quantity).toBe("Only 1 piece is in stock. Take less, or count the part first.");
    expect(stockProblems(saved({ on_hand: 0 }), draft("out", "1")).quantity).toBe("No stock is left, so nothing can go out. Receive the part or count it first.");
    expect(stockProblems(saved(), draft("out", "7"))).toEqual({});
    expect(stockProblems(saved(), draft("out", "7", { reason: " " })).reason).toBe("Say where it goes: the job or the customer.");
    expect([stockPlan(saved(), draft("out", "8"), BY), stockPlan(saved(), draft("out", "0"), BY), stockPlan(saved(), draft("in", "1.5"), BY)]).toEqual([null, null, null]);
    expect(stockPlan(saved(), draft("out", "2"), NOBODY)).toBe(null);
  });

  test("a count of 0 is legal, and its line holds the difference", () => {
    const data = dataOf(stockPlan(saved(), draft("count", "0"), BY));
    const line = (data.moves as { data: Record<string, unknown> }[])[0].data;
    expect([data.on_hand, line.quantity, line.stock_after, "reason" in line]).toEqual([0, -7, 0, false]);
    expect(movesOf([line])[0].change).toBe(-7);
    expect(stockDone(saved(), stockPlan(saved(), draft("count", "5"), BY)!, "count")).toBe("BRG-6204 is counted, with a difference of -2. 5 pieces are in stock now.");
  });

  test("a stock of metres stays exact through many small uses", () => {
    let p = saved({ unit: "metre", on_hand: 1 });
    for (let i = 0; i < 10; i += 1) p = afterPlan(p, stockPlan(p, draft("out", "0.1"), BY)!);
    expect([p.onHand, p.moveCount, p.moves.length, p.moves[0].after]).toEqual([0, 13, 10, 0]);
  });

  test("a receipt comes off the open order, closes it, or leaves it", () => {
    const open = saved({ ordered_qty: 20, ordered_on: "2026-12-10", expected_on: "2026-12-20" });
    const none = { ordered_qty: null, ordered_on: null, expected_on: null };
    const pick = (d: Record<string, unknown>) => ["ordered_qty", "ordered_on", "expected_on"].map((k) => (k in d ? d[k] : "same"));
    expect(pick(dataOf(stockPlan(open, draft("in", "8"), BY)))).toEqual([12, "same", "same"]);
    expect(pick(dataOf(stockPlan(open, draft("in", "20"), BY)))).toEqual(Object.values(none));
    expect(pick(dataOf(stockPlan(open, draft("in", "25"), BY)))).toEqual(Object.values(none));
    expect(pick(dataOf(stockPlan(open, draft("in", "8", { order: "close" }), BY)))).toEqual(Object.values(none));
    expect(pick(dataOf(stockPlan(open, draft("in", "8", { order: "leave" }), BY)))).toEqual(["same", "same", "same"]);
    expect(pick(dataOf(stockPlan(open, draft("out", "1"), BY)))).toEqual(["same", "same", "same"]);
    expect(pick(dataOf(stockPlan(saved(), draft("in", "8"), BY)))).toEqual(["same", "same", "same"]);
  });

  test("an order needs a quantity and a day of today or later, and never touches the stock", () => {
    expect(orderProblems(saved(), { quantity: "0", expected: "2026-12-22" }, TODAY)).toEqual({ quantity: "Enter a quantity above 0.", expected: "Enter today or a later day." });
    expect(orderProblems(saved(), { quantity: "5", expected: "" }, TODAY).expected).toBe("Enter the day that the supplier promised.");
    expect(dataOf(orderPlan(saved(), { quantity: "5", expected: TODAY }, TODAY, BY))).toEqual({ ordered_qty: 5, ordered_on: TODAY, expected_on: TODAY, files: [{ id: "f1" }] });
    // A change of an open order keeps the day of the order.
    expect(dataOf(orderPlan(saved({ ordered_qty: 9, ordered_on: "2026-12-01" }), { quantity: "5", expected: TODAY }, TODAY, BY)).ordered_on).toBe("2026-12-01");
    expect(cancelOrderPlan(saved(), BY)).toBe(null);
    expect(dataOf(cancelOrderPlan(saved({ ordered_qty: 9 }), BY))).toEqual({ ordered_qty: null, ordered_on: null, expected_on: null, files: [{ id: "f1" }] });
  });

  test("a new part with a stock writes the first line of the history in the same write", () => {
    const plan = savePlan(edit({ startStock: "12", reorderAt: "0", unitCost: "185" }), BY);
    expect(plan?.action).toBe("object:part.create");
    expect(dataOf(plan)).toEqual({
      number: "BRG-6204", name: "Bearing", unit: "piece", unit_cost: { minor: 18500, currency: "INR" }, reorder_at: 0, files: [], on_hand: 12, move_count: 1,
      last_move_at: "2026-12-23T10:00:00Z", added_by: "Asha Kulkarni", added_by_email: "asha@example.in",
      moves: [{ data: {
        kind: "count", quantity: 12, stock_after: 12, reason: "First stock", author: "Asha Kulkarni", author_email: "asha@example.in",
        moved_at: "2026-12-23T10:00:00Z", position: 1,
      } }],
    });
    const none = dataOf(savePlan(edit(), BY));
    expect([none.on_hand, none.move_count, "moves" in none, "last_move_at" in none]).toEqual([0, 0, false, false]);
    expect(savePlan(edit(), NOBODY)).toBe(null);
  });

  test("an edit writes each box and names the files, and never the stock, its lines or the order", () => {
    const data = dataOf(savePlan({ ...editFormOf(saved()), bin: "", reorderAt: "" }, BY));
    expect(data).toEqual({
      number: "BRG-6204", name: "Bearing", bin: null, supplier: "Kaveri", unit: "piece", unit_cost: { minor: 18500, currency: "INR" }, reorder_at: null,
      order_qty: 20, notes: null, photo: { id: "ph" }, files: [{ id: "f1" }],
    });
  });

  test("a second part with one number is refused with words, in any case of the letters", () => {
    const rows = [rowOf(saved())];
    expect(partWithNumber(rows, " brg-6204")?.id).toBe("p1");
    expect(partWithNumber(rows, "BRG-6204", "p1")).toBe(null);
    expect(partWithNumber(rows, "")).toBe(null);
    expect(editProblems(edit(), 0, rows[0]).number).toBe("Bearing has this number already. Open that part, or use another number.");
    expect(editProblems(edit())).toEqual({});
  });

  test("the editor says what is wrong with each box", () => {
    const bad = editProblems({ ...newPart(), unitCost: "1.234", reorderAt: "1.5", orderQty: "0", startStock: "-1" });
    expect(Object.keys(bad).sort()).toEqual(["name", "number", "orderQty", "reorderAt", "startStock", "unitCost"]);
    expect(editProblems({ ...editFormOf(saved({ unit: "metre", on_hand: 2.5 })), unit: "box" }, 2.5).unit)
      .toBe("The stock is 2.5, and a box is whole. Count the part to a whole number first.");
  });

  test("a part reads as changed when its stock, its order, a field or a file moved, and not when only its lines loaded", () => {
    expect(changedSince(saved(), partFormOf(record(), movesOf([{ id: "m", kind: "in", quantity: 1, position: 1 }])))).toBe(false);
    for (const change of [{ on_hand: 6 }, { move_count: 4 }, { ordered_qty: 1 }, { name: "X" }, { files: [] }, { photo: null }, { notes: "n" }]) expect(changedSince(saved(), saved(change))).toBe(true);
    expect(changedSince(saved(), null)).toBe(true);
  });

  test("a bare record reads as a part with no stock, and the history reads newest first", () => {
    const p = partRowOf({ id: "x", number: "N", name: "M", on_hand: 0.1 + 0.2, unit: "ton" });
    expect([p.onHand, p.unit, p.reorderAt, p.orderedQty, p.moveCount]).toEqual([0.3, "piece", null, null, 0]);
    expect(movesOf([{ position: 1, kind: "in", quantity: 4 }, { position: 2, kind: "out", quantity: 1 }]).map((m) => m.change)).toEqual([-1, 4]);
    expect([createdId({ id: "a" }), createdId({ record: { id: "b" } }), createdId(null)]).toEqual(["a", "b", null]);
  });

  test("the samples show each state, their history adds up, and a copy takes nothing that is made up", () => {
    const forms = sampleForms(NOW, ASHA);
    const day = "2026-12-23";
    const has = (f: (p: PartForm) => boolean) => forms.some(f);
    expect([has((p) => !isLow(p) && !isOut(p)), has((p) => isLow(p) && toReorder(p)), has((p) => isOut(p) && toReorder(p)), has((p) => isOnOrder(p) && !isLate(p, day)), has((p) => isLate(p, day))])
      .toEqual([true, true, true, true, true]);
    for (const f of forms) {
      expect(f.moves[0].after).toBe(f.onHand);
      f.moves.slice(1).forEach((m, i) => expect(Math.round((m.after + f.moves[i].change) * 1000) / 1000).toBe(f.moves[i].after));
    }
    expect(sampleRows(forms).every((r) => r.sample && isSampleId(r.id))).toBe(true);
    const copy = copyOfSample(forms[0]);
    expect([copy.number, copy.name, copy.reorderAt, copy.supplier, copy.unitCost, copy.startStock, copy.id]).toEqual(["BRG-6204", "Ball bearing 6204", "6", "", "", "", undefined]);
  });
}
