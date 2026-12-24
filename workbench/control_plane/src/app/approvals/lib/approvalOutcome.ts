/**
 * What the page does with the answer to "Approve & run" or "Reject"
 * (task 6736, `project-docs/specs/waiting_on_me.md` §8, AP-BUG-4).
 *
 * An approved action that crashed is no longer in the queue. So the next read,
 * at most 15 seconds later, took the row and its warning off the screen. A
 * person could miss "It may have run" and send the same message twice. The page
 * keeps such a row until the person closes it.
 */
import { detailText } from "@/lib/apiError";
import { failureWords } from "@/lib/failureWords";

/** No answer came. The gateway may still run the action, so the words say so. */
export const NO_ANSWER =
  "No answer came back in time. The action may still run. Check the result before you do it again.";

/** The action failed, and the server gave no words that a person can read. */
export const FAILED_FALLBACK =
  "This action did not finish. Check the result before you do it again.";

/** Another person or another tab decided the row first. */
export const ALREADY_DECIDED = "This action is already decided. This request did nothing.";

export type Outcome =
  /** It worked. The row leaves the page. */
  | { kind: "done" }
  /** The server refused, and nothing ran. The row keeps its buttons. */
  | { kind: "retry"; words: string }
  /**
   * The words stay until the person closes them. `final` is true when the
   * server said that the action ended. Then no read brings the buttons back.
   */
  | { kind: "kept"; words: string; final: boolean };

/** The server names the row by its id in these two answers. A person reads neither. */
const DECIDED = /^(?:no pending action\b|action \S+ is \w+, not pending$)/i;

/**
 * @param status The HTTP status, or null when the request did not arrive.
 * @param body   The answer as JSON, or null.
 */
export function outcomeOf(
  act: "approve" | "reject",
  status: number | null,
  body: unknown,
): Outcome {
  const b = (body && typeof body === "object" ? body : {}) as Record<string, unknown>;
  const good = status !== null && status >= 200 && status < 300;
  if (good && b.ok !== false) return { kind: "done" };

  const said = (typeof b.error === "string" && b.error.trim()) || detailText(b.detail);
  if (DECIDED.test(said)) return { kind: "kept", words: ALREADY_DECIDED, final: false };
  if (act === "reject") {
    return { kind: "retry", words: failureWords(said, "Could not reject this action. Try again.") };
  }
  if (good) {
    return { kind: "kept", words: failureWords(said, FAILED_FALLBACK), final: b.status === "failed" };
  }
  // No answer, or a server error with no words: nobody knows if it ran.
  if (status === null || (status >= 500 && !said)) {
    return { kind: "kept", words: NO_ANSWER, final: false };
  }
  return { kind: "retry", words: failureWords(said, "Could not approve this action. Try again.") };
}

/** One row that stays on the page after its answer. */
export interface Kept<R> {
  row: R;
  words: string;
  final: boolean;
}

/**
 * The rows with buttons, and the kept rows with a Close button.
 *
 * A read that started before the approval can still list a row that ended. So
 * a `final` row never gets its buttons back. When the server still lists a row
 * that is not final, nothing took it: it keeps its buttons, and the page
 * shows its words there.
 */
export function splitRows<R extends { id: string }>(
  rows: readonly R[],
  kept: Readonly<Record<string, Kept<R>>>,
): { open: R[]; closed: Kept<R>[] } {
  const open = rows.filter((r) => !kept[r.id]?.final);
  const ids = new Set(open.map((r) => r.id));
  return { open, closed: Object.values(kept).filter((k) => !ids.has(k.row.id)) };
}
