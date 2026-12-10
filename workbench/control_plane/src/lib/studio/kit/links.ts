/**
 * Data helpers for a screen (STU-CF-R3, task 5554): the value shapes of the data store, read the
 * one right way. A link (relation) is `{ id }`, never a bare string. Money is `{ minor, currency }`,
 * never a number. `Number(money)` is 0 and `row.part === part.id` is false, and both drew a wrong
 * screen in the reference apps. Pure: no React import.
 */
import { minorDigits } from "@/lib/studio/fieldCheck";

import { isMoney } from "./format";

/**
 * The id of a link field. The value is `"id"`, `{ id }`, `[{ id }]` (the first one) or null.
 * Returns the id as a string, or null for no link.
 *
 *     linkId(row.part)            // "p1"
 *     rows.filter((m) => linkId(m.part) === part.id)
 */
export function linkId(value: unknown): string | null {
  if (value === null || value === undefined) return null;
  if (typeof value === "string") return value === "" ? null : value;
  if (typeof value === "number") return String(value);
  if (Array.isArray(value)) return value.length > 0 ? linkId(value[0]) : null;
  if (typeof value === "object") return linkId((value as { id?: unknown }).id);
  return null;
}

/** Every id of a link field: `"a"`, `{ id }`, `[{ id }, "b"]` or null. Returns a string array, empty for none. */
export function linkIds(value: unknown): string[] {
  if (Array.isArray(value)) return value.map(linkId).filter((v): v is string => v !== null);
  const one = linkId(value);
  return one === null ? [] : [one];
}

/**
 * True when two link values name the same record. Each side is anything `linkId` takes.
 * Two empty links are NOT the same.
 *
 *     sameLink(checklistItem.visit, visit)      // { id } against a whole row: false, pass visit.id
 *     sameLink(checklistItem.visit, visit.id)   // true
 */
export function sameLink(a: unknown, b: unknown): boolean {
  const x = linkId(a);
  return x !== null && x === linkId(b);
}

/**
 * The amount of a money value in MAJOR units (rupees, not paise). The value is `{ minor, currency }`
 * (minor / 100 for INR), a number (already major) or a numeric text such as "1,250.50".
 * Anything else is 0. `formatMoney` takes the same inputs.
 *
 *     moneyValue({ minor: 125000, currency: "INR" })   // 1250
 */
export function moneyValue(value: unknown): number {
  if (isMoney(value)) return value.minor / 10 ** minorDigits(value.currency);
  if (typeof value === "number") return Number.isFinite(value) ? value : 0;
  if (typeof value === "string" && value.trim() !== "") {
    const n = Number(value.replace(/,/g, ""));
    return Number.isFinite(n) ? n : 0;
  }
  return 0;
}
