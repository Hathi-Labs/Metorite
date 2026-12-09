/**
 * Money totals for a custom screen (STU-CF-R4, task 5554). The unit is the one fault of round 3: a screen
 * took `moneyValue(v)` (RUPEES, the major unit) and added it as paise, so every total read 100 times too small.
 * These two helpers name the unit in the name.
 *
 *     moneyMinor({ minor: 125000, currency: "INR" })   // 125000  (paise)
 *     moneyMinor(1250)                                  // 125000  (a plain number is major units, as `moneyValue` reads it)
 *     sumMoney(claims.map((c) => c.amount))             // { minor: 969000, currency: "INR" }
 *     formatMoney(sumMoney(values))                     // "₹9,690.00"
 *
 * Pure of React, and a file of the kit folder (a new file, so no edit of another kit file). The kit exports them from `@cc/ui/blocks`, next to `moneyValue` and `formatMoney`.
 */
import { minorDigits } from "../fieldCheck";
import { isMoney, type MoneyValue } from "./format";

const DEFAULT_CURRENCY = "INR";

/** Whole minor units of a plain amount in MAJOR units, rounded to the nearest minor unit. */
function minorOf(major: number, currency: string): number {
  return Math.round(major * 10 ** minorDigits(currency));
}

function majorOfText(text: string): number | null {
  if (text.trim() === "") return null;
  const n = Number(text.replace(/,/g, ""));
  return Number.isFinite(n) ? n : null;
}

/**
 * The amount of a money value in MINOR units (paise for INR, a whole number). The value is `{ minor, currency }`
 * (its `minor` as it is), a number or a numeric text such as "1,250.50" (both in MAJOR units, so 1250 is 125000
 * paise). Anything else is 0. Never mix it with `moneyValue`, which gives MAJOR units (rupees).
 */
export function moneyMinor(value: unknown, currency: string = DEFAULT_CURRENCY): number {
  if (isMoney(value)) return Math.round(value.minor);
  if (typeof value === "number") return Number.isFinite(value) ? minorOf(value, currency) : 0;
  if (typeof value === "string") {
    const n = majorOfText(value);
    return n === null ? 0 : minorOf(n, currency);
  }
  return 0;
}

/**
 * The total of money values: `{ minor, currency }`, with `minor` a whole number of MINOR units (paise for INR).
 * The currency is the first money value that carries one, else `currency` (default INR). A money value of another
 * currency is left out of the total, never added as if it were the same. A value that is no money counts 0.
 * `formatMoney` takes the answer. To read the total in rupees, call `moneyValue` on it.
 */
export function sumMoney(values: Iterable<unknown>, currency: string = DEFAULT_CURRENCY): MoneyValue {
  const list = Array.from(values ?? []);
  const first = list.find(isMoney);
  const unit = first ? first.currency : currency;
  let minor = 0;
  for (const v of list) {
    if (isMoney(v) && v.currency !== unit) continue;
    minor += moneyMinor(v, unit);
  }
  return { minor, currency: unit };
}
