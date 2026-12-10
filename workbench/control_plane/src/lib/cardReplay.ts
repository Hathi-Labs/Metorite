/**
 * cardReplay — how a chat that mounts again draws the cards of the run in
 * flight (`chat_run_continuity.md` §4.10, review of #1171).
 *
 * The stream loops keep the card events of the run in flight in a log
 * (`noteCardEvent` in `lib/chatStore.ts`). The log also holds what the
 * member answered (`noteCardAnswered`), and marks a question as moved when
 * the run sent any event after it (`noteRunMoved`). A run waits on its
 * question and sends nothing until it has an answer, so an event after the
 * question proves that the question is answered, in this tab or in another.
 *
 * The rule: a card redraws as WAITING only when nothing says it is settled.
 * A confirmation settles on its `confirmation_resolved` or on an answer here.
 * A question settles on an answer here, or when the run moved on. The
 * server's pending asks (`lib/pendingAsks.ts`) are the last word where they
 * are on: `AgentChat` settles a waiting card that they do not list.
 *
 * Pure. Fence (R7): `cardReplay.test.ts`.
 */

import { QUESTION_RESOLVED, questionResolvedFold } from "./typedAnswer";
import type { CardKept, TurnPlace } from "./cardSlots";

/** One entry of the log. `moved`: the run sent an event after it. */
export interface CardLogEntry {
  name: string;
  value: unknown;
  moved?: boolean;
  /** ASK-1b: where the card stands in its reply (`turnPlaceOf`). */
  place?: TurnPlace;
}

/** The log entry of an answer the member sent. */
export const CARD_ANSWERED = "card_answered";

export type CardKind = "confirmation" | "elicitation" | "user_input";

/** One card to draw again. */
export interface CardRedraw {
  kind: CardKind;
  requestId: string;
  /** The card's own event value, as the stream sent it. */
  value: unknown;
  /** WAITING: the card waits on the member. Else it draws settled. */
  waiting: boolean;
  /** The member's answer, when this tab sent one: the card shows it. */
  answer?: string;
  /** The member declined the card. */
  declined?: boolean;
  /** Task 5538: the place and the picks of the answer. */
  kept?: CardKept;
  /** ASK-1b: where the card stands in its reply. */
  place?: TurnPlace;
}

const KIND_OF: Record<string, CardKind> = {
  confirmation_requested: "confirmation",
  elicitation_requested: "elicitation",
  user_input_requested: "user_input",
};

function rid(value: unknown): string {
  if (!value || typeof value !== "object") return "";
  const v = (value as Record<string, unknown>).request_id;
  return typeof v === "string" ? v : v == null ? "" : String(v);
}

/** The cards of the log, in the order they were asked, each once. */
export function planCardRedraw(log: readonly CardLogEntry[]): CardRedraw[] {
  const out = new Map<string, CardRedraw>();
  for (const e of log) {
    const id = rid(e.value);
    if (!id) continue;
    const kind = KIND_OF[e.name];
    if (kind) {
      out.set(id, {
        kind, requestId: id, value: e.value,
        // A question the run moved past is answered, here or elsewhere.
        waiting: !(kind !== "confirmation" && e.moved),
        ...(e.place ? { place: e.place } : {}),
      });
      continue;
    }
    const card = out.get(id);
    if (!card) continue;
    if (e.name === "confirmation_resolved") card.waiting = false;
    // ASK-1: a question card that the server closed (answered here or in
    // another tab, declined, or closed by the member's message).
    if (e.name === QUESTION_RESOLVED && card.kind !== "confirmation"
      && questionResolvedFold((e.value as { answer?: unknown }).answer)) card.waiting = false;
    if (e.name === CARD_ANSWERED) {
      const v = e.value as { answer?: unknown; declined?: unknown };
      card.waiting = false;
      if (typeof v.answer === "string") card.answer = v.answer;
      if (v.declined === true) card.declined = true;
      const kept = (e.value as { kept?: CardKept }).kept;
      if (kept) card.kept = kept;
    }
  }
  return [...out.values()];
}

// ── Task 5535 item 7: the status waits, and no card shows ──────────────────

/** The event name that draws a card of each kind. */
export const EVENT_OF: Record<CardKind, string> = {
  confirmation: "confirmation_requested",
  elicitation: "elicitation_requested",
  user_input: "user_input_requested",
};

/**
 * True when the run status says that the run waits on the member, and the
 * chat draws no card that waits (owner report, 2026-12-07, a phone). The
 * status comes from the server's run list too, so a card event that the
 * live stream missed leaves the status and the chat in disagreement.
 */
export function statusWaitsWithNoCard(phase: string, cardWaits: boolean): boolean {
  return (phase === "waiting_for_you" || phase === "parked") && !cardWaits;
}

/**
 * The ids that the chat must not draw again as waiting: each card it shows
 * now, and each card the member answered or declined here (the log).
 */
export function knownCardIds(
  log: readonly CardLogEntry[],
  shown: readonly (string | null | undefined)[],
): Set<string> {
  const out = new Set<string>();
  for (const id of shown) if (id) out.add(id);
  for (const e of log) if (e.name === CARD_ANSWERED) { const id = rid(e.value); if (id) out.add(id); }
  return out;
}

/**
 * The waiting cards of the log that the chat does not show: the same cards
 * that a reload draws. A card in `known` never draws again.
 */
export function missingWaitingCards(
  log: readonly CardLogEntry[],
  known: ReadonlySet<string>,
): { name: string; value: unknown; requestId: string }[] {
  return planCardRedraw(log)
    .filter((c) => c.waiting && !known.has(c.requestId))
    .map((c) => ({ name: EVENT_OF[c.kind], value: c.value, requestId: c.requestId }));
}

// ── ASK-1b (task 5887): a question that the run moved past ─────────────────

/**
 * The chat signal of the stream loops: the run wrote model output after these
 * questions (`noteRunMoved`). Never saved on a message, and never a server
 * event.
 */
export const QUESTION_MOVED = "question_moved";

/** The same signal for an approval card. Only the replay of a run sends it. */
export const APPROVAL_MOVED = "approval_moved";

/**
 * The cards that the chat settles as answered, of those the run moved
 * past (owner report, 2026-12-10). An approval card takes the same rule
 * (ASK-1b, chat 20951cdb): only the server's list closes it, and it closes
 * with no answer sent. A card answered before ASK-1 has no
 * `question_resolved` in its stream, so an attach after a reload drew it as
 * waiting at the foot of a later turn. The server's row is the truth: a
 * question the server's REAL list does not hold no longer waits. A parked
 * card is on the list, so it stays open. An unknown list (`null`, a failed
 * read) settles nothing.
 */
export function questionsToSettle(
  moved: readonly string[],
  asks: readonly { requestId: string }[] | null,
): string[] {
  if (asks === null) return [];
  const waits = new Set(asks.map((a) => a.requestId));
  return moved.filter((id) => id && !waits.has(id));
}
