/**
 * The tests of the rules of a purchase request (`../purchase.ts`): the numbers, the comparison of the quotes and
 * the summary. They import no test library: vitest's `it` and `expect` fit the `TestKit`.
 */
import {
  compareQuotes, estimateOf, expectedSpend, isDueSoon, isEditable, neededText, nextNumber, paiseOf, statusOf, suggestedQuote, summaryOf,
  type SummaryInput,
} from "../purchase";

/** The two calls of a test runner that these tests use. */
export interface TestKit {
  test(name: string, run: () => void): void;
  expect(value: unknown): { toBe(expected: unknown): void; toEqual(expected: unknown): void };
}

const TODAY = "2026-12-21";

const row = (extra: Partial<SummaryInput> = {}): SummaryInput => ({
  status: "draft", amount: 0, lowestQuote: 0, estimate: 0, neededBy: "", decidedOn: "", ...extra,
});

export default function purchaseTests({ test, expect }: TestKit): void {
  test("a number is the next one of its prefix and year, and a number of another shape is left out", () => {
    expect(nextNumber("PR", [], 2026)).toBe("PR-2026-0001");
    expect(nextNumber("PO", ["PO-2026-0007", "PO-2026-0012", "PO-2025-0099", "PO-SAMPLE-0001", "po-2026-0500", null], 2026)).toBe("PO-2026-0013");
    expect(nextNumber("PR", ["PR-2026-12a"], 2026)).toBe("PR-2026-0001");
  });

  test("the estimate is the sum of quantity x price, in paise, and a negative value counts as 0", () => {
    expect(estimateOf([{ quantity: 2, unitPrice: 92_000_00 }, { quantity: 2, unitPrice: 1_800_00 }])).toBe(1_87_600_00);
    expect(estimateOf([{ quantity: -3, unitPrice: 100 }, { quantity: 1, unitPrice: null }])).toBe(0);
    expect(paiseOf("1,250.50")).toBe(1_25_050);
    expect(paiseOf("₹ 99")).toBe(9_900);
    expect(paiseOf("abc")).toBe(null);
    expect(paiseOf("-5")).toBe(null);
  });

  test("the comparison names the lowest and the fastest valid quote, and the gap of each one", () => {
    const quotes = [
      { key: "a", vendor: "Pixel", total: 1_89_400_00, deliveryDays: 3, validUntil: "2027-01-02" },
      { key: "b", vendor: "Laxmi", total: 1_86_900_00, deliveryDays: 7, validUntil: "2027-01-10" },
      { key: "c", vendor: "Sai", total: 1_84_500_00, deliveryDays: 5, validUntil: "2026-12-19" },
    ];
    const got = compareQuotes(quotes, TODAY);
    // Sai is the cheapest, but its price expired, so Laxmi is the lowest valid quote.
    expect(got.map((c) => [c.key, c.lowest, c.fastest, c.expired, c.aboveLowest])).toEqual([
      ["a", false, true, false, 2_500_00],
      ["b", true, false, false, 0],
      ["c", false, false, true, 0],
    ]);
    expect(suggestedQuote(quotes, TODAY)).toBe("b");
  });

  test("one quote is neither lowest nor fastest, and equal delivery days name no fastest", () => {
    expect(compareQuotes([{ key: "a", vendor: "A", total: 500 }], TODAY)[0]).toEqual({ key: "a", aboveLowest: 0, lowest: false, fastest: false, expired: false });
    const tie = compareQuotes([{ key: "a", vendor: "A", total: 500, deliveryDays: 2 }, { key: "b", vendor: "B", total: 400, deliveryDays: 2 }], TODAY);
    expect(tie.map((c) => c.fastest)).toEqual([false, false]);
    expect(suggestedQuote([], TODAY)).toBe(null);
  });

  test("when every quote has expired, the comparison still names the lowest", () => {
    const quotes = [
      { key: "a", vendor: "A", total: 900, validUntil: "2026-12-01" },
      { key: "b", vendor: "B", total: 700, validUntil: "2026-12-01" },
    ];
    expect(compareQuotes(quotes, TODAY).map((c) => [c.lowest, c.expired])).toEqual([[false, true], [true, true]]);
    expect(suggestedQuote(quotes, TODAY)).toBe("b");
  });

  test("the summary counts what waits, what was approved this month, what is due and the drafts", () => {
    const rows = [
      row({ status: "submitted", lowestQuote: 36_250_00, estimate: 36_000_00, neededBy: "2026-12-24" }),
      row({ status: "submitted", estimate: 10_000_00, neededBy: "2026-12-18" }),
      row({ status: "approved", amount: 64_900_00, lowestQuote: 64_900_00, decidedOn: "2026-12-17", neededBy: "2027-02-01" }),
      row({ status: "received", amount: 12_690_00, decidedOn: "2026-11-30" }),
      row({ status: "rejected", estimate: 1_00_000_00, neededBy: "2026-12-22" }),
      row({ status: "draft", estimate: 7_760_00 }),
    ];
    expect(summaryOf(rows, TODAY)).toEqual({
      waitingCount: 2, waitingSpend: 46_250_00, approvedCount: 1, approvedSpend: 64_900_00, dueSoon: 2, late: 1, drafts: 1,
    });
    expect(expectedSpend(row({ status: "approved", amount: 0, lowestQuote: 300, estimate: 200 }))).toBe(300);
    expect(isDueSoon(row({ status: "received", neededBy: "2026-12-01" }), TODAY)).toBe(false);
  });

  test("each status has words and a badge, and only an open request can change", () => {
    expect(statusOf("submitted").label).toBe("Waiting for approval");
    expect(statusOf("lost").id).toBe("draft");
    expect(["draft", "submitted", "approved", "rejected", "received"].map((s) => isEditable(statusOf(s).id))).toEqual([true, true, false, true, false]);
  });

  test("the needed date reads as words", () => {
    expect(neededText("2026-12-21", "submitted", TODAY)).toBe("Needed today");
    expect(neededText("2026-12-20", "approved", TODAY)).toBe("1 day late");
    expect(neededText("2026-12-11", "submitted", TODAY)).toBe("10 days late");
    expect(neededText("2026-12-11", "received", TODAY)).toBe("Needed by 11 Dec 2026");
    expect(neededText("", "draft", TODAY)).toBe("No date");
  });
}
