/**
 * STU-CF-R4 (task 5554). `moneyMinor` and `sumMoney` name the unit. Round 3: expense-claims added the RUPEES
 * of `moneyValue` as paise, so each total read 100 times too small.
 * Mutation: make `moneyMinor` return `moneyValue` for money -> "gives paise" turns red.
 */
import { describe, expect, it } from "vitest";

import { formatMoney, isMoney } from "./kit/format";
import { moneyValue } from "./kit/links";
import { moneyMinor, sumMoney } from "./money";

const inr = (minor: number) => ({ minor, currency: "INR" });

describe("moneyMinor", () => {
  it("gives paise for a money value, and reads a plain number as rupees", () => {
    expect(moneyMinor(inr(125000))).toBe(125000);
    expect(moneyMinor(1250)).toBe(125000);
    expect(moneyMinor("1,250.50")).toBe(125050);
    expect(moneyMinor("")).toBe(0);
    expect(moneyMinor(null)).toBe(0);
    expect(moneyMinor({ minor: "x" })).toBe(0);
  });
  it("is moneyValue times 100 for INR, the unit that round 3 lost", () => {
    expect(moneyMinor(inr(969000))).toBe(moneyValue(inr(969000)) * 100);
  });
  it("uses the digits of the currency", () => {
    expect(moneyMinor(500, "JPY")).toBe(500);
  });
});

describe("sumMoney", () => {
  it("adds minor units and keeps the currency", () => {
    const total = sumMoney([inr(100000), inr(2550), inr(9000)]);
    expect(total).toEqual({ minor: 111550, currency: "INR" });
    expect(isMoney(total)).toBe(true);
    expect(formatMoney(total, { compact: false })).toContain("1,115.50");
  });
  it("leaves out a value of another currency, and counts a missing value as 0", () => {
    expect(sumMoney([inr(100), { minor: 900, currency: "USD" }, undefined, inr(50)])).toEqual({ minor: 150, currency: "INR" });
    expect(sumMoney([])).toEqual({ minor: 0, currency: "INR" });
  });
  it("adds with no float drift", () => {
    expect(sumMoney([0.1, 0.2]).minor).toBe(30);
  });
});
