/** The words, the discount and the calls of the quotes of a deal (CRX 10g-2, task 7295). */
import { readFileSync } from "node:fs";
import { join } from "node:path";

import { describe, expect, it, vi } from "vitest";

import { INDIA_STATE_CODES, INDIA_STATES } from "./places";
import { dayText, discountBp, discountText, newPress, quoteCurrency, rowLine, STATE_OPTIONS, sumText } from "./quotes";

describe("the discount", () => {
  it.each([
    ["", 0], ["0", 0], ["7.5", 750], ["7.35", 735], ["7.05", 705], [" 12 % ", 1200], ["100", 10_000], ["100.00", 10_000],
  ])("reads %j as %i basis points", (typed, bp) => expect(discountBp(typed)).toBe(bp));

  it.each(["100.01", "-5", "7.555", "7,5", "1e1", "abc", "."])("refuses %j", (typed) => expect(discountBp(typed)).toBeNull());

  it("gives each stored discount back as it was", () => {
    for (let bp = 0; bp <= 10_000; bp++) expect(discountBp(discountText(bp))).toBe(bp);
    expect([discountText(750), discountText(705), discountText(1200)]).toEqual(["7.5", "7.05", "12"]);
  });
});

describe("a press of Make a quote", () => {
  it("has a new key, the local day, and no valid-until key", () => {
    const late = new Date(2027, 2, 10, 23, 59);
    const [a, b] = [newPress("INR", late), newPress("INR", late)];
    expect(a.idem_key).not.toBe(b.idem_key);
    expect(a.quote_date).toBe("2027-03-10");
    expect(newPress("INR", new Date(2027, 2, 11, 0, 1)).quote_date).toBe("2027-03-11");
    expect(Object.keys(a).sort()).toEqual(["currency", "idem_key", "quote_date"]);
  });

  // The runner can be in UTC, where the local day and the UTC day never differ. So the test sets the zone.
  it.each([["Asia/Kolkata", new Date(Date.UTC(2027, 2, 10, 18, 31)), "2027-03-11"], ["America/Los_Angeles", new Date(Date.UTC(2027, 2, 11, 7, 59)), "2027-03-10"]])(
    "takes the day of the member and not the UTC day, in %s",
    (zone, now, day) => {
      vi.stubEnv("TZ", zone);
      try {
        expect(now.toISOString().slice(0, 10)).not.toBe(day);
        expect(newPress("INR", now).quote_date).toBe(day);
      } finally {
        vi.unstubAllEnvs();
      }
    },
  );

  it("takes the currency of the deal, or INR", () => {
    expect(quoteCurrency({ currency: " usd " })).toBe("USD");
    expect([quoteCurrency({ currency: null }), quoteCurrency({}), quoteCurrency(null)]).toEqual(["INR", "INR", "INR"]);
  });
});

it("draws a day with no move of the time zone, and a sum with its paise", () => {
  expect(dayText("2027-03-10")).toBe("10 Mar 2027");
  expect(rowLine({ quote_date: "2027-03-10", valid_until: null })).toBe("10 Mar 2027");
  expect(rowLine({ quote_date: "2027-03-10", valid_until: "2027-04-09" })).toBe("10 Mar 2027 · Valid until 9 Apr 2027");
  expect(sumText("3470.14", "INR")).toContain("3,470.14");
  expect(sumText(null, "INR")).toBe("");
});

it("offers each state by its code", () => {
  expect(INDIA_STATE_CODES).toHaveLength(INDIA_STATES.length);
  expect(STATE_OPTIONS.find((o) => o.value === "MH")?.label).toBe("Maharashtra");
});

/**
 * The money rule: the browser never works out a sum. So no file of the quotes reads a price, an
 * amount or a subtotal into arithmetic. `Number(` of a sum stands in `sumText` only.
 */
it("never works out a sum", () => {
  const dir = join(__dirname, "..");
  for (const file of ["lib/quotes.ts", "lib/quoteStore.ts", "lib/useDealQuotes.ts", "components/RecordQuotes.tsx", "components/QuoteEditor.tsx"]) {
    const src = readFileSync(join(dir, file), "utf-8").replace(/\/\*[^]*?\*\/|\/\/.*$/gm, "");
    expect(src, file).not.toMatch(/\.reduce\(|parseFloat|toFixed|Math\.round|(?:amount|subtotal|price|qty)\s*[*+/]|[*+/]\s*\w*\.?(?:amount|subtotal|price|qty)\b/);
    expect([...src.matchAll(/Number\(([^)]*)\)/g)].map((m) => m[1]).filter((x) => /amount|price|subtotal|qty/.test(x)), file).toEqual(
      file === "lib/quotes.ts" ? ["amount"] : [],
    );
  }
});
