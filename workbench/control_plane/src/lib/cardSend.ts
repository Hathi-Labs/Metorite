/**
 * What the line of an email card says after Send or Save draft (task 5642).
 *
 * `email_app_master_plan.md` §18.9.2. A Send on a parked email card used to
 * read "Approved", start a new run and draw a NEW card, and nothing went on
 * the first press. Now the gateway acts on the old card once
 * (`gateway/routes/email/automation/late_card.py`) and says what happened:
 *
 * - 200 `{ ok, card: { action, at } }`: the mail went, or the draft saved.
 *   The line reads "Sent 14:05" in the member's own clock.
 * - 409 `{ detail: { error: "card_act", outcome, at?, message } }`: nothing
 *   was sent by this press. The line says why in one sentence and one next
 *   step. `respondInput.ts` reads it as `answered`, so the browser never
 *   sends the answer again as a chat message.
 *
 * A live card has no such answer: the run takes the answer, and the reply
 * says whether the mail went. So its line says that the member pressed Send,
 * and never "Approved" (`pressedText`).
 *
 * Pure, so `vitest` runs it in node. Fence: `src/lib/cardSend.test.ts`.
 */

/** What the member pressed on an email card form. */
export type MailAct = "send" | "save";

/** The outcomes of a late card act (`late_card.py`). */
export type CardActOutcome =
  | "sent"
  | "saved"
  | "already_sent"
  | "already_saved"
  | "sending"
  | "not_sent"
  | "expired"
  | "unknown"
  | "answered"
  /** The member already sent or scheduled this mail another way (`late_card.NEWER_SENT`). */
  | "newer_sent"
  /** The member approved a newer card, so this one closed (`late_card.NEWER_ANSWERED`). */
  | "newer_answered";

const OUTCOMES: ReadonlySet<string> = new Set<CardActOutcome>([
  "sent", "saved", "already_sent", "already_saved", "sending", "not_sent", "expired", "unknown", "answered",
  "newer_sent", "newer_answered",
]);

/** The end of one press, as the line of the card draws it. */
export interface CardActResult {
  outcome: CardActOutcome;
  /** The server time of the send or the save, ISO with an offset. */
  at?: string;
  /** The gateway's sentence, for an outcome whose words come from the act. */
  message?: string;
}

/** `send` or `save` for an answer of an email card form, else null. */
export function mailActOf(answer: string): MailAct | null {
  const prefix = "APPROVE ";
  if (!answer.startsWith(prefix)) return null;
  try {
    const reply = (JSON.parse(answer.slice(prefix.length)) as { reply?: { action?: unknown } })?.reply;
    const action = reply && typeof reply === "object" ? reply.action : undefined;
    return action === "send" || action === "save" ? action : null;
  } catch {
    return null;
  }
}

function isoOrUndefined(v: unknown): string | undefined {
  return typeof v === "string" && v.length <= 40 && !Number.isNaN(Date.parse(v)) ? v : undefined;
}

/** The send or the save of a 200 body, or null for any other body. */
export function cardDoneOf(body: string): CardActResult | null {
  try {
    const card = (JSON.parse(body) as { card?: { action?: unknown; at?: unknown } })?.card;
    if (!card || (card.action !== "send" && card.action !== "save")) return null;
    const at = isoOrUndefined(card.at);
    return { outcome: card.action === "send" ? "sent" : "saved", ...(at ? { at } : {}) };
  } catch {
    return null;
  }
}

/** The refusal of a 409 `card_act` body, or null for any other body. */
export function cardActOf(body: string): CardActResult | null {
  try {
    const d = (JSON.parse(body) as { detail?: { error?: unknown; outcome?: unknown; at?: unknown; message?: unknown } })?.detail;
    if (!d || typeof d !== "object" || d.error !== "card_act") return null;
    if (typeof d.outcome !== "string" || !OUTCOMES.has(d.outcome)) return null;
    const at = isoOrUndefined(d.at);
    const message = typeof d.message === "string" && d.message.trim() && d.message.length <= 300
      ? d.message.trim() : undefined;
    return { outcome: d.outcome as CardActOutcome, ...(at ? { at } : {}), ...(message ? { message } : {}) };
  } catch {
    return null;
  }
}

/** `HH:MM` of an ISO time, in the member's own clock, or "" for no time. */
export function clockOf(at: string | undefined): string {
  if (!at) return "";
  const when = new Date(at);
  if (Number.isNaN(when.getTime())) return "";
  return `${String(when.getHours()).padStart(2, "0")}:${String(when.getMinutes()).padStart(2, "0")}`;
}

/** The line of a live card after the press (no late act): the reply says
 *  whether the mail went, so the line claims no send and no approval. */
export function pressedText(act: MailAct, label: string): string {
  return act === "send"
    ? `You pressed Send · ${label}. The reply below says if it went.`
    : `You pressed Save draft · ${label}. The reply below says if it saved.`;
}

/** The line of a card after a late card act. One sentence of what happened,
 *  and one next step where the member has one. */
export function cardActText(r: CardActResult, label: string): string {
  const hhmm = clockOf(r.at);
  switch (r.outcome) {
    case "sent":
      return hhmm ? `Sent ${hhmm} · ${label}` : `Sent · ${label}`;
    case "saved":
      return hhmm ? `Saved to Drafts ${hhmm} · ${label}` : `Saved to Drafts · ${label}`;
    case "already_sent":
      return hhmm ? `Already sent at ${hhmm} · ${label}` : `Already sent · ${label}`;
    case "already_saved":
      return hhmm ? `Already saved at ${hhmm} · ${label}` : `Already saved · ${label}`;
    case "sending":
      return `Sending · ${label}. Another press is already sending it. Check Sent in a moment.`;
    case "expired":
      return `Not sent · ${label}. This card expired. Ask the assistant to draft it again.`;
    case "unknown":
      return `Not confirmed · ${label}. The mail server did not confirm the send. Check Sent before you draft it again.`;
    case "answered":
      return `Not sent · ${label}. Someone already answered this card. Check Sent before you ask again.`;
    // Task 6226: the evidence is an attempt or a schedule, never a delivered
    // mail, and any newer approved card closes this one. The words say so.
    case "newer_sent":
      return `Not sent · ${label}. You already sent or scheduled this mail from another card or from Email. Check Sent.`;
    case "newer_answered":
      return `Not sent · ${label}. You approved a newer card, so this card closed. Check Sent before you send again.`;
    case "not_sent":
      return `Not sent · ${label}. ${r.message ?? "Nothing was sent. Ask the assistant to draft it again."}`;
  }
}
