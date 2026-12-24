/**
 * The tests of the quote arithmetic (`../quote.ts`). They import no test library, so they run under any runner
 * that gives a `test` and an `expect`: vitest's `it` and `expect` fit. Metorite runs them in its own suite.
 */
import {
  addDays, clampPercent, dayText, isExpired, lineAmounts, lineProblem, nextQuoteNumber, paiseOf, quoteTotals, rupeesText,
  statusOf,
} from "../quote";

/** The two calls of a test runner that these tests use. */
export interface TestKit {
  test(name: string, run: () => void): void;
  expect(value: unknown): { toBe(expected: unknown): void; toEqual(expected: unknown): void };
}

export default function quoteTests({ test, expect }: TestKit): void {
  test("a line is quantity times unit price", () => {
    expect(lineAmounts({ quantity: 3, unitPrice: 25_000 })).toEqual({ gross: 75_000, discount: 0, net: 75_000 });
  });

  test("a line discount comes off the line, rounded to the paisa", () => {
    // 7 x Rs 33.33 = Rs 233.31, and 12.5% of it is Rs 29.16375, which rounds to Rs 29.16.
    expect(lineAmounts({ quantity: 7, unitPrice: 3_333, discountPercent: 12.5 })).toEqual({ gross: 23_331, discount: 2_916, net: 20_415 });
  });

  test("a part quantity, such as 2.5 hours, rounds the line to the paisa", () => {
    expect(lineAmounts({ quantity: 2.5, unitPrice: 99_999 }).gross).toBe(249_998);
  });

  test("a negative quantity or price adds nothing", () => {
    expect(lineAmounts({ quantity: -2, unitPrice: 10_000 }).net).toBe(0);
    expect(lineAmounts({ quantity: 2, unitPrice: -10_000 }).net).toBe(0);
  });

  test("a discount above 100% counts as 100%, and below 0 as 0", () => {
    expect(clampPercent(150)).toBe(100);
    expect(clampPercent(-5)).toBe(0);
    expect(lineAmounts({ quantity: 1, unitPrice: 5_000, discountPercent: 120 }).net).toBe(0);
  });

  test("the quote discount comes off after the line discounts, and GST is on the rest", () => {
    const lines = [
      { quantity: 2, unitPrice: 1_50_000_00 }, // 2 x Rs 1,50,000 = Rs 3,00,000
      { quantity: 10, unitPrice: 2_500_00, discountPercent: 10 }, // Rs 25,000 less 10% = Rs 22,500
    ];
    expect(quoteTotals(lines, 5, 18)).toEqual({
      subtotal: 3_25_000_00,
      lineDiscounts: 2_500_00,
      quoteDiscount: 16_125_00, // 5% of Rs 3,22,500
      taxable: 3_06_375_00,
      tax: 55_147_50, // 18% of Rs 3,06,375
      total: 3_61_522_50,
    });
  });

  test("GST rounds half up to the paisa", () => {
    // 18% of Rs 0.25 is Rs 0.045, which rounds to Rs 0.05.
    expect(quoteTotals([{ quantity: 1, unitPrice: 25 }], 0, 18).tax).toBe(5);
  });

  test("a quote with no lines totals zero", () => {
    expect(quoteTotals([], 10, 18)).toEqual({ subtotal: 0, lineDiscounts: 0, quoteDiscount: 0, taxable: 0, tax: 0, total: 0 });
  });

  test("no GST rate means no tax", () => {
    expect(quoteTotals([{ quantity: 1, unitPrice: 10_000 }], null, null).total).toBe(10_000);
  });

  test("a typed amount reads as paise", () => {
    expect(paiseOf("1,250.50")).toBe(1_25_050);
    expect(paiseOf(" 99 ")).toBe(9_900);
    expect(paiseOf("")).toBe(null);
    expect(paiseOf("abc")).toBe(null);
    expect(paiseOf("-5")).toBe(null);
    expect(rupeesText(1_25_050)).toBe("1250.5");
    expect(rupeesText(null)).toBe("");
  });

  test("a line names what is missing before it saves", () => {
    expect(lineProblem({ item: " ", quantity: 1, unitPrice: 100 })).toBe("Name the item.");
    expect(lineProblem({ item: "Pump", quantity: 0, unitPrice: 100 })).toBe("Enter a quantity above 0.");
    expect(lineProblem({ item: "Pump", quantity: 1, unitPrice: null })).toBe("Enter a unit price.");
    expect(lineProblem({ item: "Pump", quantity: 1, unitPrice: 100, discountPercent: 101 })).toBe("A discount is 0 to 100%.");
    expect(lineProblem({ item: "Pump", quantity: 1, unitPrice: 0 })).toBe(null);
  });

  test("the next quote number counts within its year and skips other shapes", () => {
    expect(nextQuoteNumber([], 2026)).toBe("Q-2026-0001");
    expect(nextQuoteNumber(["Q-2026-0007", "Q-2026-0012", "Q-2025-0099", "Q-2026-12a", "quote 40", null], 2026)).toBe("Q-2026-0013");
    expect(nextQuoteNumber(["Q-2026-9999"], 2026)).toBe("Q-2026-10000");
  });

  test("an open quote past its last valid day is expired, and a decided one never is", () => {
    expect(isExpired("sent", "2026-12-01", "2026-12-12")).toBe(true);
    expect(isExpired("draft", "2026-12-12", "2026-12-12")).toBe(false);
    expect(isExpired("accepted", "2026-12-01", "2026-12-12")).toBe(false);
    expect(isExpired("sent", null, "2026-12-12")).toBe(false);
  });

  test("an unknown status reads as a draft", () => {
    expect(statusOf("lost").id).toBe("draft");
    expect(statusOf("accepted").label).toBe("Accepted");
  });

  test("dates read the same in India and in the US", () => {
    expect(dayText("2026-12-14")).toBe("14 Dec 2026");
    expect(dayText("")).toBe("");
    expect(addDays("2026-12-14", 30)).toBe("2027-01-13");
  });
}
