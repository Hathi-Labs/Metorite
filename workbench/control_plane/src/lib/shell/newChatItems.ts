/**
 * The open items in the empty state of a new chat (NDG-1,
 * `proactive_reach.md` §19.2).
 *
 * It reads My Day's one feed (`feed.ts`) and keeps no store of its own. A row
 * is a card of the "Needs you" group. A chat question opens its chat, at the
 * question. Each other item opens its source, until NDG-4.
 *
 * Fence: `newChatItems.test.tsx`.
 */
import type { FeedAnswer, FeedApp, FeedCard } from "./feed";

/** The rows that the list draws, at most. The count says the rest. */
export const NEW_CHAT_ITEMS_SHOWN = 3;

export interface NewChatItem {
  signalId: string;
  app: FeedApp;
  title: string;
  why: string | null;
  /** The card's own link, a path of this app, or "" for none. */
  href: string;
  /** The chat of a chat question, else null. */
  sessionId: string | null;
}

export interface NewChatItems {
  /** Every open item of the group, not only the rows. */
  count: number;
  rows: NewChatItem[];
}

/**
 * Whether this chat may show the list, and so may read the feed for it. Only
 * the one assistant, only while the server says the flag is on, and only in a
 * chat with no message. A room is a shared chat, so it shows none.
 */
export function newChatItemsWanted(chat: {
  flagOn: boolean;
  isOrchestrator: boolean;
  isRoom: boolean;
  loadingHistory: boolean;
  messageCount: number;
}): boolean {
  return chat.flagOn && chat.isOrchestrator && !chat.isRoom && !chat.loadingHistory && chat.messageCount === 0;
}

/** The chat of a chat question, read from the card's own link. */
function chatOf(card: FeedCard, href: string): string | null {
  if (card.kind !== "agent_asks" || !href) return null;
  return new URL(href, "http://app.invalid").searchParams.get("fill.session");
}

function itemOf(card: FeedCard): NewChatItem {
  // The door to the source. A card with no door of its own opens its link act.
  const href = card.href || card.acts.find((a) => a.way === "open")?.href || "";
  return { signalId: card.signal_id, app: card.app, title: card.title, why: card.why, href, sessionId: chatOf(card, href) };
}

/** The list, or null: no answer yet, a failed read, or no open item. */
export function newChatItems(answer: Pick<FeedAnswer, "cards"> | undefined): NewChatItems | null {
  const open = answer?.cards.filter((c) => c.group === "needs_you") ?? [];
  if (open.length === 0) return null;
  return { count: open.length, rows: open.slice(0, NEW_CHAT_ITEMS_SHOWN).map(itemOf) };
}
