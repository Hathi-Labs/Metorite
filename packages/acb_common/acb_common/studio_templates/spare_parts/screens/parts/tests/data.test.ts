/**
 * The tests of the writes of a part (`../data.ts`): what one save, one change of the stock and one order send, what
 * stops them, and when a read is stale. They import no test library: vitest's `it` and `expect` fit the `TestKit`.
 */
import {
  afterPlan, cancelOrderPlan, changedSince, createdId, distinct, editFormOf, holdsPlan, lineText, sameBoxes, editProblems, lineCount, movesOf, newPart, orderPlan, orderProblems, partFormOf, partRowOf,
  partWithNumber, rowOf, savePlan, slotOf, stockDone, stockPlan, stockProblems, whoseChange,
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

  test("a part holds an edit, an order or a cancel when each value of it is stored", () => {
    const bin = savePlan({ ...editFormOf(saved()), bin: "Z9" }, BY)!;
    expect([holdsPlan(saved({ bin: "Z9", on_hand: 5 }), bin), holdsPlan(saved(), bin)]).toEqual([true, false]);
    const order = orderPlan(saved(), { quantity: "5", expected: TODAY }, TODAY, BY)!;
    const on = { ordered_qty: 5, ordered_on: TODAY, expected_on: TODAY };
    expect([holdsPlan(saved(on), order), holdsPlan(saved({ ...on, ordered_qty: 6 }), order), holdsPlan(saved(), cancelOrderPlan(saved(on), BY)!)]).toEqual([true, false, true]);
    // A change of the stock is named by its line, never by its values.
    expect(holdsPlan(saved({ on_hand: 5 }), stockPlan(saved(), draft("out", "2"), BY)!)).toBe(false);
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
