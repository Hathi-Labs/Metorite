import type { ActionItem } from "./types";

/**
 * Task 4862: a regenerate can hold an email item (task 4829). No click sends
 * a held item. The route marks it with `held`. The page shows its note as
 * plain information, hides the send control and keeps Reject.
 */
export function isHeldAction(a: Pick<ActionItem, "held">): boolean {
  return a.held === true;
}
