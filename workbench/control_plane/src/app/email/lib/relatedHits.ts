/**
 * MIQ-5a (task 5690): the hits of an email search that only their meaning
 * found. The gateway sends them on page 1 with `related: true`, and its
 * `total` counts the keyword hits only (`related_count` counts the others).
 * So a check of "is there more to load" counts the keyword rows only. Else a
 * page of related rows makes the list stop before the last keyword hits.
 */
import type { Email } from "./types";

/** The rows of the list that are keyword hits: each row with no `related`. */
export function keywordRowCount(emails: readonly Pick<Email, "related">[]): number {
  let n = 0;
  for (const e of emails) if (!e.related) n += 1;
  return n;
}

/** True when the server holds keyword hits that the list has not loaded. */
export function moreToLoad(emails: readonly Pick<Email, "related">[], total: number): boolean {
  return keywordRowCount(emails) < total;
}
