/**
 * The tests of the rules of an expense claim (`../expense.ts`): the numbers, the sums and the summary. They import no
 * test library: vitest's `it` and `expect` fit the `TestKit`.
 */
import {
  byCategory, categoryLabel, categoryOf, isEditable, nextNumber, paiseOf, rupeesText, spanText, statusOf, summaryOf, totalOf,
  type SummaryInput,
} from "../expense";

/** The two calls of a test runner that these tests use. */
export interface TestKit {
  test(name: string, run: () => void): void;
  expect(value: unknown): { toBe(expected: unknown): void; toEqual(expected: unknown): void };
}

const TODAY = "2026-12-21";

const row = (extra: Partial<SummaryInput> = {}): SummaryInput => ({ status: "draft", total: 0, paidOn: "", ...extra });

export default function expenseTests({ test, expect }: TestKit): void {
  test("a claim number is the next one of its year, and a number of another shape is left out", () => {
    expect(nextNumber([], 2026)).toBe("CLM-2026-0001");
    expect(nextNumber(["CLM-2026-0007", "CLM-2026-0012", "CLM-2025-0099", "CLM-SAMPLE-0001", "clm-2026-0500", null], 2026)).toBe("CLM-2026-0013");
    expect(nextNumber(["CLM-2026-12a"], 2026)).toBe("CLM-2026-0001");
  });

  test("an amount is whole paise, and text that is no amount gives null", () => {
    expect(paiseOf("1,250.50")).toBe(1_25_050);
    expect(paiseOf("₹ 99")).toBe(9_900);
    expect(paiseOf("0.1")).toBe(10);
    expect(paiseOf("abc")).toBe(null);
    expect(paiseOf("-5")).toBe(null);
    expect(paiseOf("")).toBe(null);
    expect(rupeesText(1_25_050)).toBe("1250.5");
  });

  test("the total adds each amount above 0, and the parts by category come largest first", () => {
    expect(totalOf([{ amount: 1_840_00 }, { amount: null }, { amount: -5 }, { amount: 620_00 }])).toBe(2_460_00);
    expect(byCategory([
      { category: "local", amount: 620_00 }, { category: "travel", amount: 1_840_00 }, { category: "local", amount: 450_00 },
      { category: "", amount: 99_00 }, { category: "meals", amount: 0 },
    ])).toEqual([{ category: "travel", amount: 1_840_00 }, { category: "local", amount: 1_070_00 }]);
  });

  test("a status and a category read from a stored value, and an unknown one reads safe", () => {
    expect([statusOf("submitted").label, statusOf("lost").id, statusOf(undefined).id]).toEqual(["Waiting for approval", "draft", "draft"]);
    expect([categoryOf("meals"), categoryOf("Meals"), categoryOf(null)]).toEqual(["meals", null, null]);
    expect([categoryLabel("lodging"), categoryLabel("x")]).toEqual(["Hotel", "No category"]);
  });

  test("only a draft, a waiting claim or a rejected claim can change", () => {
    expect(["draft", "submitted", "rejected", "approved", "paid"].map((s) => isEditable(s as SummaryInput["status"]))).toEqual([true, true, true, false, false]);
  });

  test("the summary counts what waits, what is to pay, and what was paid this month", () => {
    const s = summaryOf([
      row({ status: "draft", total: 100 }),
      row({ status: "submitted", total: 2_000 }), row({ status: "submitted", total: 3_000 }),
      row({ status: "approved", total: 500 }),
      row({ status: "paid", total: 700, paidOn: "2026-12-02" }), row({ status: "paid", total: 900, paidOn: "2026-11-30" }),
      row({ status: "rejected", total: 4_000 }),
    ], TODAY);
    expect(s).toEqual({ drafts: 1, waitingCount: 2, waitingAmount: 5_000, toPayCount: 1, toPayAmount: 500, paidCount: 1, paidAmount: 700 });
  });

  test("the days of some expenses read as one day or a span", () => {
    expect(spanText(["2026-12-18", "2026-12-03", ""])).toBe("3 Dec 2026 to 18 Dec 2026");
    expect(spanText(["2026-12-03", "2026-12-03"])).toBe("3 Dec 2026");
    expect(spanText([])).toBe("");
  });
}
