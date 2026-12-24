/**
 * The tests of the rules of a spare part (`../parts.ts`): the quantities, the states, the money and the reorder list.
 * They import no test library: vitest's `it` and `expect` fit the `TestKit`.
 */
import {
  MAX_QUANTITY, costOf, daysBetween, isDay, isLate, isLow, isOnOrder, isOut, minus, moveStock, numberText, orderQuantity, orderText, paiseOf, partNumber, plus,
  quantityOf, quantityText, readQuantity, reorderGroups, rupeesText, signedText, stockBadge, summaryOf, toReorder, urgency,
  type ReorderInput,
} from "../parts";

/** The two calls of a test runner that these tests use. */
export interface TestKit {
  test(name: string, run: () => void): void;
  expect(value: unknown): { toBe(expected: unknown): void; toEqual(expected: unknown): void };
}

const TODAY = "2026-12-23";
const part = (extra: Partial<ReorderInput> = {}): ReorderInput => ({
  number: "P-1", supplier: "", unit: "piece", unitCost: null, onHand: 10, reorderAt: 4, orderQty: null, orderedQty: null, expectedOn: "", ...extra,
});

export default function partsTests({ test, expect }: TestKit): void {
  test("the sums of quantities carry no float noise", () => {
    expect([plus(0.1, 0.2), minus(0.3, 0.1), minus(1.1, 1), plus(2.675, 0.005), minus(100.1, 99.9)]).toEqual([0.3, 0.2, 0.1, 2.68, 0.2]);
    let stock = 0;
    for (let i = 0; i < 1000; i += 1) stock = plus(stock, 0.001);
    expect(stock).toBe(1);
    expect(moveStock("out", 0.3, 0.1)).toEqual({ after: 0.2, change: -0.1 });
    expect(quantityOf(0.1 + 0.2)).toBe(0.3);
    expect([quantityOf("3"), quantityOf(null), quantityOf(Number.NaN)]).toEqual([null, null, null]);
  });

  test("a typed quantity is above 0, with 3 decimals at most, and whole for a piece, a set and a box", () => {
    expect([readQuantity("2", "piece").value, readQuantity(" 1,250 ", "piece").value, readQuantity("1,00,000", "box").value]).toEqual([2, 1250, 100000]);
    expect([readQuantity("2.5", "metre").value, readQuantity(".125", "kg").value, readQuantity("2.500000", "litre").value, readQuantity("2.0", "set").value]).toEqual([2.5, 0.125, 2.5, 2]);
    for (const unit of ["piece", "set", "box"] as const) expect(readQuantity("2.5", unit).value).toBe(undefined);
    expect(readQuantity("1.2345", "metre").problem).toBe("Use at most 3 decimals.");
    expect(readQuantity("0", "metre").problem).toBe("Enter a quantity above 0.");
    expect(readQuantity("0.0000", "metre").problem).toBe("Enter a quantity above 0.");
    for (const bad of ["-2", "2e3", "two", "1,5", "1.2.3", "+4", "0x10", "Infinity", "."]) expect(readQuantity(bad, "metre").value).toBe(undefined);
    expect(readQuantity(String(MAX_QUANTITY + 1), "piece").value).toBe(undefined);
    expect(readQuantity("", "piece").problem).toBe("Enter a quantity.");
  });

  test("a first group of 0 before a comma is refused, because 0,500 can mean half", () => {
    for (const bad of ["0,500", "00,500", "0,500.5", "01,500"]) expect(readQuantity(bad, "litre").problem).toBe("Enter a number, such as 2 or 1.5.");
    expect([readQuantity("1,500", "litre").value, readQuantity("0.500", "litre").value, readQuantity("007", "piece").value]).toEqual([1500, 0.5, 7]);
  });

  test("a count takes 0, and its change is the difference", () => {
    expect(readQuantity("0", "piece", true).value).toBe(0);
    expect(moveStock("count", 7, 5)).toEqual({ after: 5, change: -2 });
    expect(moveStock("count", 7, 7)).toEqual({ after: 7, change: 0 });
    expect(moveStock("in", 7, 5)).toEqual({ after: 12, change: 5 });
    expect([signedText(5), signedText(-2.5), signedText(0)]).toEqual(["+5", "-2.5", "0"]);
  });

  test("low is at or under the level, and only with a level. Out is 0", () => {
    expect([isLow(part({ onHand: 4 })), isLow(part({ onHand: 5 })), isLow(part({ onHand: 0, reorderAt: null })), isLow(part({ onHand: 0, reorderAt: 0 }))]).toEqual([true, false, false, true]);
    expect([isOut(part({ onHand: 0 })), isOut(part({ onHand: 0.001 }))]).toEqual([true, false]);
    expect([stockBadge(part({ onHand: 0 })).label, stockBadge(part({ onHand: 4 })).label, stockBadge(part()).label]).toEqual(["Out", "Low", "In stock"]);
  });

  test("an order is late the day after its expected day, and an order with no day is never late", () => {
    expect([isLate(part({ orderedQty: 5, expectedOn: "2026-12-22" }), TODAY), isLate(part({ orderedQty: 5, expectedOn: TODAY }), TODAY)]).toEqual([true, false]);
    expect([isLate(part({ orderedQty: 5 }), TODAY), isLate(part({ expectedOn: "2026-12-01" }), TODAY)]).toEqual([false, false]);
    expect([isOnOrder(part({ orderedQty: 0 })), isOnOrder(part())]).toEqual([false, false]);
    expect(orderText(part({ orderedQty: 1, expectedOn: "2026-12-22" }), TODAY)).toBe("1 piece, 1 day late");
    expect(orderText(part({ orderedQty: 5, expectedOn: "2027-01-03" }), TODAY)).toBe("5 pieces, expected 3 Jan 2027");
    expect(orderText(part({ orderedQty: 5, expectedOn: TODAY }), TODAY)).toBe("5 pieces, expected today");
    expect(daysBetween("2026-12-30", "2027-01-02")).toBe(3);
    expect([isDay("2026-02-30"), isDay("2026-02-28")]).toEqual([false, true]);
  });

  test("the quantity to order is the usual one, or what brings the stock above the level", () => {
    expect(orderQuantity(part({ onHand: 1, orderQty: 20 }))).toBe(20);
    expect(orderQuantity(part({ onHand: 1 }))).toBe(4);
    expect(isLow({ onHand: 1 + 4, reorderAt: 4 })).toBe(false);
    expect(orderQuantity(part({ onHand: 0, reorderAt: null }))).toBe(1);
    expect(orderQuantity(part({ onHand: 0.4, reorderAt: 2, unit: "metre" }))).toBe(2.6);
    // A box that the store holds as a part of one still orders whole boxes.
    expect(orderQuantity(part({ onHand: 0.5, reorderAt: 2, unit: "box" }))).toBe(3);
  });

  test("the reorder list holds the parts that are low or out and not on order, by supplier, with none last", () => {
    const rows = [
      part({ number: "A", supplier: "Volt House", onHand: 1, orderQty: 3, unitCost: 1050 }),
      part({ number: "B", supplier: " volt  house ", onHand: 0, orderQty: 2 }),
      part({ number: "C", onHand: 0, reorderAt: null }),
      part({ number: "D", supplier: "Deccan", onHand: 2, orderQty: 1, unitCost: 200 }),
      part({ number: "E", supplier: "Deccan", onHand: 0, orderedQty: 5 }),
      part({ number: "F", supplier: "Deccan" }),
    ];
    expect(rows.map(toReorder)).toEqual([true, true, true, true, false, false]);
    const groups = reorderGroups(rows);
    expect(groups.map((g) => [g.supplier, g.parts.map((p) => p.part.number).join(""), g.cost, g.noCost])).toEqual([["Deccan", "D", 200, 0], ["Volt House", "AB", 3150, 1], ["", "C", 0, 1]]);
  });

  test("the summary counts each state, and says how many parts have no cost", () => {
    const rows = [part({ onHand: 2.5, unit: "metre", unitCost: 999 }), part({ onHand: 0, orderedQty: 2, expectedOn: "2026-12-01" }), part({ onHand: 9 })];
    expect(summaryOf(rows, TODAY)).toEqual({ all: 3, low: 2, out: 1, lowOrOut: 2, onOrder: 1, late: 1, reorder: 1, value: 2498, noCost: 1 });
    expect(rows.map((r) => urgency(r, TODAY))).toEqual([2, 0, 4]);
  });

  test("money is in whole paise", () => {
    expect([paiseOf("1,250.50"), paiseOf("₹185"), paiseOf("0"), paiseOf("1.005"), paiseOf("-5"), paiseOf("abc")]).toEqual([125050, 18500, 0, null, null, null]);
    // A comma stands where a group ends, as in a quantity. So "185,50" is no amount, and never ₹18,550.
    expect([paiseOf("185,50"), paiseOf("0,500"), paiseOf("1,2"), paiseOf("1,25,000"), paiseOf(" ₹ 1,250 "), paiseOf("")]).toEqual([null, null, null, 12500000, 125000, null]);
    expect([costOf(1999, 3), costOf(333, 0.5), costOf(null, 3)]).toEqual([5997, 167, null]);
    expect([rupeesText(125050), rupeesText(null)]).toEqual(["1250.5", ""]);
  });

  test("a part number has one form, and a quantity names its unit", () => {
    expect([partNumber("  brg-6204 "), partNumber("a  b"), partNumber("   ")]).toEqual(["BRG-6204", "A B", ""]);
    expect([quantityText(1, "box"), quantityText(2, "box"), quantityText(0, "piece"), quantityText(2.5, "metre"), numberText(125000)]).toEqual(["1 box", "2 boxes", "0 pieces", "2.5 metres", "1,25,000"]);
  });
}
