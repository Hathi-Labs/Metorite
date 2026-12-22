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

/** The share of one row in `total`: 0 for a related row, 1 for a keyword row.
 *  A move or a removal of a related row leaves `total` as it is. */
export function totalShare(e: Pick<Email, "related"> | null | undefined): number {
  return e?.related ? 0 : 1;
}

/** The count line of the list: "110 of 205 msgs +10 related". The keyword
 *  rows compare with `total`, and the related rows count apart. */
export function msgsLabel(emails: readonly Pick<Email, "related">[], total?: number): string {
  const shown = keywordRowCount(emails);
  const related = emails.length - shown;
  const of = total !== undefined && total > shown ? ` of ${total}` : "";
  return `${shown}${of} msgs${related ? ` +${related} related` : ""}`;
}

/** True when the list says that its rows hold at least one of the words: the
 *  server broadened the search, and the list holds a keyword row. */
export function broadenedNote(broadened: boolean, emails: readonly Pick<Email, "related">[]): boolean {
  return broadened && keywordRowCount(emails) > 0;
}
