/**
 * The open items in the empty state of a new chat (NDG-1,
 * `proactive_reach.md` §19.2).
 *
 * It reads My Day's one feed (`feed.ts`) and keeps no store of its own. A row
 * is a card of the "Needs you" group. A chat question opens its chat, at the
 * question. Each other item opens its source, until NDG-4. In this list a chat
 * question comes before each other card, because a run waits on it. My Day
 * keeps its own order. A question that got too old keeps its place, because no
 * run waits on it, and its row has the act "Ask again" (NDG-2).
 *
 * Fence: `newChatItems.test.tsx`.
 */
import type { ChatSession } from "@/lib/sessions";

import { cardReason, cardTitle } from "./chatAsk";
import { drawnActs, type FeedAct, type FeedAnswer, type FeedApp, type FeedCard, isAskAgainAct, isAskExpiredCard } from "./feed";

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
  /** NDG-2: the act "Ask again" of a question that got too old, with its card. */
  askAgain?: { card: FeedCard; act: FeedAct };
  /** NDG-4: the server can open the one chat of this item. */
  openChat?: true;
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

/**
 * Whether the chat list says that a chat is a room: another member owns it, or
 * more than one member is in it. The dock reads no room (`useRoom` is off
 * there), so it asks this. It costs no request. A chat that the list does not
 * hold yet is the member's own new chat.
 */
export function listedAsRoom(chats: readonly Pick<ChatSession, "id" | "isOwner" | "participantCount" | "visibility">[], id: string): boolean {
  const chat = chats.find((c) => c.id === id);
  return !!chat && (chat.isOwner === false || (chat.participantCount ?? 0) > 1 || chat.visibility === "org");
}

const isQuestion = (card: Pick<FeedCard, "kind">): boolean => card.kind === "agent_asks";

/** The chat of a chat question, read from the card's own link. */
function chatOf(card: FeedCard, href: string): string | null {
  if ((!isQuestion(card) && !isAskExpiredCard(card)) || !href) return null;
  return new URL(href, "http://app.invalid").searchParams.get("fill.session");
}

function itemOf(card: FeedCard): NewChatItem {
  // The door to the source. A card with no door of its own opens its link act.
  const href = card.href || card.acts.find((a) => a.way === "open")?.href || "";
  const act = drawnActs(card).find(isAskAgainAct);
  return {
    signalId: card.signal_id, app: card.app, title: cardTitle(card), why: cardReason(card), href, sessionId: chatOf(card, href),
    ...(act ? { askAgain: { card, act } } : {}),
    ...(card.openChat ? { openChat: true as const } : {}),
  };
}

/** What a tap on a row does: open a chat in place, follow a link, or nothing. */
export type NewChatRowAct = { open: string } | { item: string } | { href: string } | null;

/**
 * With the one assistant, a chat question opens where the member is, as the
 * "Open" of a finished run does (`RunSignals.tsx`). With the item chat on
 * (NDG-4), each other item opens its own chat there. Else a row is the card's
 * own link, which opens the chat or the source.
 */
export function newChatRowAct(item: Pick<NewChatItem, "href" | "sessionId" | "signalId" | "openChat">, oneAssistant: boolean): NewChatRowAct {
  if (item.sessionId && oneAssistant) return { open: item.sessionId };
  if (item.openChat && oneAssistant) return { item: item.signalId };
  return item.href ? { href: item.href } : null;
}

/**
 * True while nobody knows yet whether the list draws. The pills wait for that,
 * so nothing takes their place under a pointer. A failed read is an answer.
 */
export function newChatItemsPending(chat: {
  wanted: boolean;
  /** The state of the "Get to know me" offer (`offerState`). */
  offer: "shows" | "none" | "pending";
  feed: { data: unknown; error: string | null };
}): boolean {
  if (!chat.wanted || chat.offer === "shows") return false;
  return chat.offer === "pending" || (chat.feed.data === undefined && !chat.feed.error);
}

/** The list, or null: no answer yet, a failed read, or no open item. */
export function newChatItems(answer: Pick<FeedAnswer, "cards"> | undefined): NewChatItems | null {
  const open = answer?.cards.filter((c) => c.group === "needs_you") ?? [];
  if (open.length === 0) return null;
  // A stable split: inside each part, the order of the feed stays.
  const ordered = [...open.filter(isQuestion), ...open.filter((c) => !isQuestion(c))];
  return { count: open.length, rows: ordered.slice(0, NEW_CHAT_ITEMS_SHOWN).map(itemOf) };
}
