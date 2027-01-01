/**
 * One waiting chat, one place on My Day (WAIT-1a, `chat_run_continuity.md` §8).
 *
 * A chat whose question waits on the member can come from two reads: the run
 * store ("AI waiting on you", `AiWaitingCard.tsx`) and the feed (the card
 * `chat:<thread>`, `agent_asks`). The rule: A ROW STAYS UNLESS THERE IS A
 * POSITIVE REASON. A feed with no card for a chat is no reason, because the
 * feed can be old, cut, or wrong about one room. The reasons are three:
 *
 *   a. The feed holds the chat's card, outside Later. The card wins, because
 *      it holds the snooze and the dismiss (`my_day_feed.md` §4.5).
 *   b. The member just hid the card with its menu (`menuHidden`).
 *   c. The answer names the chat in `hidden_chats`: the member's own snooze or
 *      dismiss still hides its card. A new question ends that.
 *
 * The card of a question that got too old (`agent_ask_expired`, NDG-2) takes no
 * row, by no reason. A row of that chat is a NEW question, so both can show
 * until the next answer of the feed.
 *
 * A card in Later takes no row. Later is folded and counts nothing, so the row
 * keeps the question in view and gives it its one count.
 *
 * WAIT-2: the same holds for a card that "See all" hides. The column gives such
 * a card no place (`FeedCard.tsx`), so its row stays.
 *
 * Fence: `aiWaiting.test.ts` and `aiWaiting.live.test.tsx`.
 */
import type { ActivityRow } from "@/lib/runActivity";

import { type FeedAnswer, type FeedGroupId, isAskExpiredCard } from "./feed";

/** The feed's id of a chat's card (`feed.py`, `_chat`). */
const cardOf = (row: Pick<ActivityRow, "threadId">): string => `chat:${row.threadId}`;

/** The part of the page's feed (`useFeed`) that this rule reads. */
export interface FeedBeside {
  answer: Pick<FeedAnswer, "cards" | "hidden_chats"> | undefined;
  /** The last read failed, so the answer can be old. */
  error: string | null;
  /** The cards that a menu act hid (`menuHidden`). */
  hidden: ReadonlySet<string>;
}

/** Where the column draws each card: the `place` of its visit. */
export interface Placed {
  get(signalId: string): { group: FeedGroupId } | undefined;
}

/**
 * The waiting runs that My Day still draws and counts beside the feed.
 *
 * `placed` is the visit of the column. It holds the group that a card draws
 * in, which can be older than the group of the answer. A new card waits behind
 * the "N new" pill (§7 rule 4) and has no place, so its row stays until the
 * card draws. The page's counts pass no visit and read the answer.
 *
 * After a failed refresh the old answer may miss a new question of a hidden
 * chat. So reason c needs a sound answer.
 */
export function aiRowsBeside(rows: readonly ActivityRow[], feed: FeedBeside, placed?: Placed): ActivityRow[] {
  const groups = new Map((feed.answer?.cards ?? []).map((c) => [c.signal_id, c.group]));
  const old = new Set((feed.answer?.cards ?? []).filter(isAskExpiredCard).map((c) => c.signal_id));
  const hiddenChats = new Set(feed.error ? [] : (feed.answer?.hidden_chats ?? []));
  return rows.filter((row) => {
    const id = cardOf(row);
    if (old.has(id)) return true;
    if (feed.hidden.has(id) || hiddenChats.has(id)) return false;
    const group = groups.has(id) ? (placed ? placed.get(id)?.group : groups.get(id)) : undefined;
    return group === undefined || group === "later";
  });
}
