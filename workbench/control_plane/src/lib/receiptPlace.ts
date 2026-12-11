/**
 * receiptPlace — where a receipt of a turn draws (task 5553, owner 2026-12-07).
 *
 * The owner saw three lines under a finished answer: a notice and two
 * "Approved" lines for approvals that came BEFORE the answer. "Only the chat
 * card should be at the bottom whenever an answer or something needs to be
 * asked." So (spec `projects_ai_chat.md` §24.12):
 *
 * - A receipt draws where its card was answered: between the text segments of
 *   that turn (`ConfirmationReceipt.cutoff`).
 * - The final text is the last item of a finished turn.
 * - A line whose message is gone goes back to the turn of its time, never to
 *   the foot of the chat.
 *
 * Pure, so the node-env vitest holds it. Fence: `src/lib/receiptPlace.test.ts`.
 */

/**
 * Before which segment a record draws. `segments` is how many text segments
 * the turn holds now, and `live` is true while it streams.
 *
 * A live turn draws the record where it happened. A finished turn never draws
 * it after the last segment, so with no text after the answer it moves above
 * that segment.
 */
export function recordCutoff(cutoff: number | undefined, segments: number, live: boolean): number {
  const at = Math.min(Math.max(cutoff ?? segments, 0), segments);
  if (!live && segments > 0 && at === segments) return segments - 1;
  return at;
}

/** How many segments reach the last one that holds words. */
export function textCount(segments: readonly { text: string }[]): number {
  let n = segments.length;
  while (n > 0 && !segments[n - 1].text.trim()) n--;
  return n;
}

/** The text segments of a turn that a record is placed among. A turn with
 *  text and no segment (an older row, a cached copy) is one segment. */
export function textSegments(
  segments: readonly { text: string }[] | undefined,
  content: string,
): readonly { text: string }[] {
  if (segments?.length) return segments;
  return content.trim() ? [{ text: content }] : [];
}

/** One record of a turn: an answered question card, or the approval lines of one place. */
export type TurnRecord<L, C> = { at: number; card: C; lines?: undefined } | { at: number; lines: L[]; card?: undefined };

/**
 * The answered question cards and the approval lines of a turn (ASK-1b, task
 * 5887). At one place, the one that the member answered first stands first.
 * With a time that is not known, the question stands first, because a run
 * mostly asks before it wants an approval.
 */
export function turnRecords<L extends { at?: number }, C extends { answeredAt?: number }>(
  cards: readonly { at: number; card: C }[],
  lines: readonly { at: number; line: L }[],
): TurnRecord<L, C>[] {
  const sorted = [...cards].sort((a, b) => (a.card.answeredAt ?? 0) - (b.card.answeredAt ?? 0));
  const out: TurnRecord<L, C>[] = [];
  for (const at of [...new Set([...sorted, ...lines].map((x) => x.at))]) {
    let left = lines.filter((l) => l.at === at).map((l) => l.line);
    for (const { card } of sorted.filter((c) => c.at === at)) {
      const before = left.filter((l) => l.at !== undefined && card.answeredAt !== undefined && l.at < card.answeredAt);
      if (before.length) out.push({ at, lines: before });
      left = left.filter((l) => !before.includes(l));
      out.push({ at, card });
    }
    if (left.length) out.push({ at, lines: left });
  }
  return out;
}

export interface HomeMessage {
  id: string;
  role: string;
  timestamp: number;
}

/**
 * The message that a receipt line belongs to, or null for a chat with no
 * message. `afterId` wins while its message exists. When it is gone (a reload
 * or a checkpoint gave the turn a new id), the line goes to the newest reply
 * that started before the answer, else to the newest reply.
 */
export function receiptHome(
  receipt: { afterId?: string | null; at?: number },
  messages: readonly HomeMessage[],
): string | null {
  if (receipt.afterId && messages.some((m) => m.id === receipt.afterId)) return receipt.afterId;
  const replies = messages.filter((m) => m.role === "assistant");
  const at = receipt.at;
  const before = at === undefined ? [] : replies.filter((m) => m.timestamp <= at);
  const home = before[before.length - 1] ?? replies[replies.length - 1] ?? messages[messages.length - 1];
  return home?.id ?? null;
}
