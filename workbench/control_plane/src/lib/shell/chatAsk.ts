/**
 * What tells two waiting chats apart (WAIT-2, `chat_run_continuity.md` §8,
 * task 7254): the question that the chat card showed, and the name of the chat.
 *
 * ⚠️ A model wrote the question. So the gateway sends it in `facts` only
 * (`_ask_facts` of `feed.py`), and the title of the card stays fixed words.
 * This file is the one place that turns the fact into words of the page. It
 * puts the text in quotes, and React draws it as text, never as markup.
 *
 * Fence: `chatAsk.test.tsx`.
 */
import type { FeedCard } from "./feed";

const LIVE = "agent_asks";
const EXPIRED = "agent_ask_expired";

const words = (value: unknown): string => (typeof value === "string" ? value.replace(/\s+/g, " ").trim() : "");

/** The two facts of a chat card. Another kind gives none, whatever the wire holds. */
export function readChatAsk(c: { kind?: unknown; facts?: unknown }): Pick<FeedCard, "ask" | "chat"> {
  if (c.kind !== LIVE && c.kind !== EXPIRED) return {};
  const facts = c.facts && typeof c.facts === "object" ? (c.facts as Record<string, unknown>) : {};
  // An old question sends no text (NDG-2), and the page draws none.
  const ask = c.kind === LIVE ? words(facts.ask) : "";
  const chat = words(facts.chat);
  return { ...(ask ? { ask } : {}), ...(chat ? { chat } : {}) };
}

/** The reason that a short list draws: the name of the chat first, then the card's own line. */
export function cardReason(card: Pick<FeedCard, "why" | "chat">): string | null {
  return [card.chat, card.why?.trim()].filter(Boolean).join(" · ") || null;
}

/** The title that the page draws: the question in quotes, else the card's own words. */
export function cardTitle(card: Pick<FeedCard, "title" | "ask">): string {
  // The gateway sends no double quote. A quote here must still not end ours.
  return card.ask ? `“${card.ask.replace(/["“”]/g, "'")}”` : card.title;
}
