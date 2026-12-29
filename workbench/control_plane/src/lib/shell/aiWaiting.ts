/**
 * One waiting chat, one place on My Day (WAIT-1a, `chat_run_continuity.md` §8).
 *
 * A chat whose question waits on the member can come from two reads: the run
 * store ("AI waiting on you", `AiWaitingCard.tsx`) and the feed (the card
 * `chat:<thread>`, `agent_asks`). The CARD wins, and the row steps aside. The
 * card is the feed's one item for the chat (`my_day_feed.md` §4.5), it holds
 * the snooze and the dismiss, and the list of a new chat reads it too.
 *
 * A row stays while the feed cannot speak for its chat. So a question never
 * leaves the page because a read failed, was cut or is still behind.
 *
 * Fence: `aiWaiting.test.ts`.
 */
import type { ActivityRow } from "@/lib/runActivity";

import { FEED_LIMIT, type FeedAnswer } from "./feed";

/** The feed's id of a chat's card (`feed.py`, `_chat`). */
const cardOf = (row: Pick<ActivityRow, "threadId">): string => `chat:${row.threadId}`;

/** The part of the page's feed (`useFeed`) that this rule reads. */
export interface FeedBeside {
  answer: Pick<FeedAnswer, "cards" | "sources" | "capped"> | undefined;
  /** The last read failed, so the answer can be old. */
  error: string | null;
  /** The cards that a menu act hid (`menuHidden`). */
  hidden: ReadonlySet<string>;
}

/** The feed names every chat that waits: the source answered, and no cap cut it. */
function namesEveryChat({ answer, error }: FeedBeside): boolean {
  if (!answer || error) return false;
  return answer.sources.chat === "ok" && !answer.capped.includes("chat") && answer.cards.length < FEED_LIMIT;
}

/**
 * The waiting runs that My Day still draws and counts beside the feed.
 *
 *   - The feed holds the chat's card, or the member just hid it: the row goes.
 *   - `placed` names the cards that the column draws. A new card waits behind
 *     the "N new" pill (§7 rule 4), so its row stays until the card draws.
 *   - No card, and the run ended (a parked row has no start time): the row goes
 *     only when the feed names every chat. The member then snoozed or dismissed
 *     the card. A row here would bring it back at once.
 *   - No card, and the run is live: the row stays, because the run waits now.
 */
export function aiRowsBeside(
  rows: readonly ActivityRow[],
  feed: FeedBeside,
  placed?: { has(signalId: string): boolean },
): ActivityRow[] {
  if (!feed.answer) return [...rows];
  const cards = new Set(feed.answer.cards.map((c) => c.signal_id));
  const whole = namesEveryChat(feed);
  return rows.filter((row) => {
    const id = cardOf(row);
    if (feed.hidden.has(id)) return false;
    if (cards.has(id)) return placed ? !placed.has(id) : false;
    return !(whole && row.startedAt === null);
  });
}
