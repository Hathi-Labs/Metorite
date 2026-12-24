/**
 * What the page does with the answer to "Approve & run" or "Reject"
 * (task 6736, `project-docs/specs/waiting_on_me.md` §8, AP-BUG-4).
 *
 * An approved action that crashed is no longer in the queue. So the next read,
 * at most 15 seconds later, took the row and its warning off the screen. A
 * person could miss "It may have run" and send the same message twice. The page
 * keeps such a row, in its own place in the list, until the person closes it.
 */
import { describeFailure, detailText } from "@/lib/apiError";
import { failureWords } from "@/lib/failureWords";

/** No whole answer came. The gateway may still run the action, so the words say so. */
export const NO_ANSWER =
  "No answer came back. The action may still run. Check the result before you do it again.";

/** The action failed, and the server gave no words that a person can read. */
export const FAILED_FALLBACK =
  "This action did not finish. Check the result before you do it again.";

/** The words of `CLAIM_LOST` in `action_broker/broker.py`. */
export const NOT_TAKEN =
  "This action is already decided, or it could not be saved. This request did nothing. Refresh and look again.";

/** No code is registered for the action, so the broker ran nothing. */
export const NO_HANDLER = "Metorite cannot run this kind of action. Nothing ran.";

const REJECT_FAILED = "Could not reject this action. Try again.";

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

/** The server names the row by its id in these two answers. */
const DECIDED = /^(?:no pending action\b|action \S+ is \w+, not pending$)/i;
/** An id of a row, such as "run 0f8f… is not paused". A person cannot use it. */
const HAS_ID = /\b[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}\b/i;

function handlerWords(said: string): string {
  if (/^no handler registered\b/i.test(said)) return NO_HANDLER;
  return HAS_ID.test(said) ? FAILED_FALLBACK : failureWords(said, FAILED_FALLBACK);
}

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
  // A good answer always says `ok: true`. An answer that broke off does not.
  if (good && b.ok === true) return { kind: "done" };

  const said = (typeof b.error === "string" && b.error.trim()) || detailText(b.detail);
  if (DECIDED.test(said)) return { kind: "kept", words: NOT_TAKEN, final: false };
  if (status === 401 || status === 403) return { kind: "retry", words: describeFailure(status) };
  if (act === "reject") return { kind: "retry", words: failureWords(said, REJECT_FAILED) };
  if (good && b.ok === false) {
    return { kind: "kept", words: handlerWords(said), final: b.status === "failed" };
  }
  // A lost answer, or a server error with no words: nobody knows if it ran.
  if (status === null || good || (status >= 500 && !said)) {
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
 * What the page keeps after an answer. A second try on a row whose first answer
 * was lost says "this request did nothing". That is true for the second try
 * only, so the caution of the first one stays.
 */
export function keepAfter<R>(
  row: R,
  outcome: Extract<Outcome, { kind: "kept" }>,
  before: Kept<R> | undefined,
): Kept<R> {
  const words = outcome.words === NOT_TAKEN && before ? before.words : outcome.words;
  return { row, words, final: outcome.final };
}

/** One place in the list: a row with buttons, or a kept row with Close. */
export type Listed<R> = { row: R; kept: Kept<R> | null };

interface QueueRow {
  id: string;
  created_at?: string | null;
}

/**
 * The list that the page draws, newest first, as the server orders the queue.
 *
 * - A `running` row stays while its approve runs, although the server took it
 *   out of the queue. Without this, a slow action looks finished.
 * - A kept row takes the place that it had. At the top of a long list, nobody
 *   who pressed a button lower down would see it.
 * - A `final` row never gets its buttons back, because a read that started
 *   before the approval can still list it.
 * - A kept row that is not final and that the server still lists was not
 *   taken: it keeps its buttons, and the page shows its words there.
 */
export function listRows<R extends QueueRow>(
  rows: readonly R[],
  kept: Readonly<Record<string, Kept<R>>>,
  running: Readonly<Record<string, R>> = {},
): Listed<R>[] {
  const out: Listed<R>[] = rows
    .filter((r) => !kept[r.id]?.final)
    .map((row) => ({ row, kept: null }));
  const put = (item: Listed<R>) => {
    if (out.some((x) => x.row.id === item.row.id)) return;
    const at = item.row.created_at ?? "";
    const next = out.findIndex((x) => (x.row.created_at ?? "") < at);
    out.splice(next < 0 ? out.length : next, 0, item);
  };
  Object.values(running).forEach((row) => put({ row, kept: null }));
  Object.values(kept).forEach((k) => put({ row: k.row, kept: k }));
  return out;
}
