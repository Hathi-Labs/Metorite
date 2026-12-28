// The start date of a customer (OPC-8): the money pages count from there, and
// one click counts the older records too.
//
// ⚠️ Pure functions only. `countsFrom.test.ts` is the fence.

import { formatDay } from "./format";
import { presetHref, rangeKeep, todayIst, type UsageRange } from "./range";

export type CountsFromLine = { text: string; link: string; href: string };

/** The line beside the period, or null when no older record is out of it.
 *
 * ⚠️ A period that begins on or after the start date hides nothing, so a line
 * there would promise records that do not exist. */
export function countsFromLine(
  orgs: { counts_from?: string | null }[],
  path: string,
  range: UsageRange,
  now: Date,
  /** Other parameters of the address to keep, such as the tab. */
  keep: Record<string, string> = {},
): CountsFromLine | null {
  const first =
    range.from ?? todayIst(new Date(now.getTime() - (range.days - 1) * 86_400_000));
  const cut = orgs
    .map((o) => o.counts_from)
    .filter((c): c is string => Boolean(c) && !Number.isNaN(Date.parse(c as string)))
    .filter((c) => todayIst(new Date(c)) > first);
  if (cut.length === 0) return null;
  const { older: _older, ...period } = rangeKeep(range);
  const rest = { ...keep, ...period };
  if (range.older) {
    return { text: "Older records counted", link: "Hide older", href: presetHref(path, range.key, rest) };
  }
  const days = new Set(cut.map((c) => formatDay(c, now)));
  return {
    text: days.size === 1 ? `Counts from ${[...days][0]}` : "Counts from each start date",
    link: "Show older",
    href: presetHref(path, range.key, { ...rest, older: "1" }),
  };
}
