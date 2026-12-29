/**
 * A tapped example question (task 7135, `project-docs/specs/onboarding.md` §4).
 *
 * The Get started step "Ask the assistant something" is done when the member
 * asked one question. A tap on an example is such a question, but the member
 * typed no word of it, so it never carries the typed mark (`typedMark.ts`).
 * This is its own mark. It lives in `custom_events` of the member's row, as
 * the "edited" mark does, and `gateway/setup_status.py` reads it.
 *
 * What sends it: the pills of an empty chat, the first asks of My Day, the
 * start pills of the Ask field, the question chip of the hello, and the gray
 * example of an empty box that the member sends. The interview, a card answer, a choice in a reply, Continue and a brief do not.
 *
 * Fence: `exampleAsk.test.ts`.
 */
import type { ChatMessage } from "@/lib/chatStore";

/** The name of the mark in `custom_events`. The gateway writes the same name. */
export const EXAMPLE_ASK_EVENT = "example_ask";

/** The mark on the member's own bubble, so a held send and a retry keep it. */
export function exampleAskMarker(): { name: string; value: unknown } {
  return { name: EXAMPLE_ASK_EVENT, value: {} };
}

/** The request field of a turn: `{ exampleAsk: true }`, or nothing. */
export function exampleAskField(turn: Pick<ChatMessage, "customEvents">): { exampleAsk: true } | Record<string, never> {
  return (turn.customEvents ?? []).some((e) => e.name === EXAMPLE_ASK_EVENT) ? { exampleAsk: true } : {};
}

/** The one mark of a send: typed, or a tapped example, or none. Typed wins. */
export type SendMark = { typed: true } | { example: true };

export function sendMark(opts: { typed?: boolean; example?: boolean } | undefined): SendMark | undefined {
  if (opts?.typed === true) return { typed: true };
  return opts?.example === true ? { example: true } : undefined;
}

/** The options of a tap on an example: hold it while the history loads, and keep its mark. */
export const HOLD_EXAMPLE = { hold: {}, example: true };
