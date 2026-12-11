/**
 * cardSlots — under which message the chat draws a card that parks a run.
 *
 * Task 5535 (owner, 2026-12-07): an answered question card stayed open at
 * the bottom of the chat, under the next card (an email draft). It drew
 * after the NEWEST message with every card that waits, so each new card and
 * each new message pushed it down again.
 *
 * The rule now:
 *
 * - A card that WAITS draws after the newest shown message, so the member
 *   always finds it at the foot of the chat (owner report, 2026-10-22).
 * - A card that is ANSWERED (or declined) stays under the message it was
 *   answered under (`at`). That is its place in time. A newer card and a
 *   newer message draw below it, never above it.
 * - A card whose `at` is not shown (a reload, a cut history, a card redrawn
 *   from the log with no `at`) draws after the newest shown message, as
 *   before.
 *
 * At the moment of the answer, `at` is the newest shown message, so the card
 * keeps its slot and does not remount or move under the pointer (the WD
 * guardrail, task 4087). It folds in place (`ElicitationCard`).
 *
 * `null` is the list tail: the chat shows no message yet.
 * `undefined` is "no card".
 *
 * Task 5538: an in-time answer lets the SAME reply stream on. Once the reply
 * writes text after the answer, the folded card draws inside that reply, at
 * the point of the answer (`cardInTurn`), so the new text draws below it.
 * Until then the card keeps its slot, so nothing moves at the answer.
 *
 * ASK-1b (task 5887, owner report 2026-12-10): a run can go on after the
 * answer with no new text. Its next step runs, or an approval card comes. In
 * a Studio build chat both draw inside the reply (the coding trail), so the
 * answered row stood below the approval card that came after it. So the
 * caller also says that the reply went on (`wentOn`), and the card carries
 * the step that asked (`step`), so the trail draws it right after that step.
 *
 * Pure, so the node-env vitest holds it. Fence: `src/lib/cardSlots.test.ts`
 * and `e2e/chat-card-order.spec.ts`.
 */

import type { ElicitationAnswers } from "./elicitationAnswer";
import { textCount, textSegments } from "./receiptPlace";

export interface SlotCard {
  /** The card waits on the member. */
  waits: boolean;
  /** The message it was answered under, if it was answered here. */
  at?: string;
}

/** The id of the newest shown message, or null when none shows. */
export function newestShown(shownIds: readonly string[]): string | null {
  return shownIds.length ? shownIds[shownIds.length - 1] : null;
}

/** The slot of one card: the message it draws after, null for the tail. */
export function cardSlot(card: SlotCard | null | undefined, shownIds: readonly string[]): string | null | undefined {
  if (!card) return undefined;
  const newest = newestShown(shownIds);
  if (card.waits) return newest;
  return card.at && shownIds.includes(card.at) ? card.at : newest;
}

/**
 * ASK-1b (task 5887): the order of the cards in one slot. An answered card
 * stands above a card that waits, and the cards that wait stand in the order
 * that they came. `came` is the arrival of the card in the stream.
 */
export function cardsInOrder<T extends { waits: boolean; came: number }>(cards: readonly T[]): T[] {
  return [...cards].sort((a, b) => Number(a.waits) - Number(b.waits) || a.came - b.came);
}

/**
 * Task 5535 item 5 (owner, 2026-12-07): a late answer is not an error. When
 * the run stopped waiting (it parked after `CHAT_ASK_PARK_SECONDS`), the
 * answer goes as the next message of the same thread, and the card stays
 * folded to "Answered". The member's turn then says the same thing as the
 * folded card, so the chat draws the card and not the turn.
 *
 * True for a card-answer turn whose request id is a card that this chat
 * still draws folded. After a reload the card state is gone, so the turn
 * draws again: it is the record of the answer.
 */
export function foldedCardDrawsTurn(
  turnRequestId: string | undefined,
  foldedRequestIds: readonly (string | undefined)[],
): boolean {
  return !!turnRequestId && foldedRequestIds.includes(turnRequestId);
}

/** The reply a folded card was answered inside, and its text segments then. */
export interface TurnPlace {
  replyId?: string;
  cutoff?: number;
  /** ASK-1b: the last step of that reply then, which is the step that asked. */
  step?: string;
  /** ASK-1b: when the member answered, for the order of two cards at one place. */
  answeredAt?: number;
}

/** A message, as the place of a card reads it. */
interface PlacedMessage {
  id: string;
  content: string;
  segments?: readonly { text: string }[];
  toolEvents?: readonly { id: string }[];
}

/**
 * Where a card that arrives now stands in its reply. The stream loops read it
 * from the message that they build, so a replay after a reload gives the place
 * of the first time, also when the saved reply already holds what came later.
 */
export function turnPlaceOf(reply: PlacedMessage | null | undefined): TurnPlace | undefined {
  if (!reply) return undefined;
  const step = reply.toolEvents?.[reply.toolEvents.length - 1]?.id;
  return {
    replyId: reply.id,
    cutoff: textSegments(reply.segments, reply.content).length,
    ...(step ? { step } : {}),
  };
}

/** True when the reply ran another step after the step `step`. */
export function stepsAfter(toolEvents: readonly { id: string }[] | undefined, step: string | undefined): boolean {
  if (!step || !toolEvents) return false;
  const at = toolEvents.findIndex((e) => e.id === step);
  return at >= 0 && toolEvents.slice(at + 1).some((e) => e.id !== step);
}

/** True when a line of the reply was answered after the card was. A time that is not known counts. */
export function answeredAfter(
  lines: readonly { at?: number }[] | undefined,
  card: Pick<TurnPlace, "answeredAt">,
): boolean {
  return !!lines?.some((l) => l.at === undefined || card.answeredAt === undefined || l.at >= card.answeredAt);
}

/**
 * What an answered card keeps besides its summary. A move into the reply, and
 * a new mount of the chat, make a new card, and it reads this again.
 */
export interface CardKept extends TurnPlace {
  /** The member's picks and typed text, for the opened card. */
  picks?: ElicitationAnswers;
}

/**
 * Where a folded card draws inside its reply (task 5538), or null while it
 * keeps its slot after a message: it waits, or the reply wrote no text since
 * the answer, or the reply is gone or hidden from this reader. ASK-1b:
 * `wentOn` says that something of this reply that is not text came after the
 * answer: a step, an approval card or the line of one.
 */
export function cardInTurn(
  card: (TurnPlace & { waits: boolean }) | null | undefined,
  messages: readonly {
    id: string;
    role: string;
    content: string;
    segments?: readonly { text: string }[];
    redacted?: boolean;
  }[],
  wentOn = false,
): { messageId: string; cutoff: number; step?: string; answeredAt?: number } | null {
  if (!card || card.waits || !card.replyId || card.cutoff === undefined) return null;
  const reply = messages.find((m) => m.id === card.replyId && m.role === "assistant" && !m.redacted);
  if (!reply) return null;
  if (!wentOn && textCount(textSegments(reply.segments, reply.content)) <= card.cutoff) return null;
  return {
    messageId: reply.id,
    cutoff: card.cutoff,
    ...(card.step ? { step: card.step } : {}),
    ...(card.answeredAt === undefined ? {} : { answeredAt: card.answeredAt }),
  };
}
