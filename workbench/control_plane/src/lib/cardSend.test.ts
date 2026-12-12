/**
 * Task 5642: a Send on a parked email card sends on the first press, and its
 * line says what happened in plain words (`email_app_master_plan.md` §18.9.2).
 *
 * What this file fences. Each test names the mutation that turns it red.
 *
 * 1. The 200 `card` and the 409 `card_act` parse, and nothing else does.
 * 2. A 409 `card_act` is `answered`: the browser never sends the answer again
 *    as a chat message, because a resend could send the mail.
 * 3. The line of an email card never reads "Approved". It reads "Sending…",
 *    then "Sent 14:05" in the member's clock, or one refusal and one step.
 */

import { describe, expect, it } from "vitest";

import {
  cardActOf,
  cardActText,
  cardDoneOf,
  clockOf,
  mailActOf,
  pressedText,
} from "./cardSend";
import {
  EMPTY_CONFIRMATIONS,
  confirmationReducer,
  receiptText,
  settleAnswer,
  type ConfirmationQueueState,
  type PendingConfirmation,
} from "./confirmationQueue";
import { resendsAnswer, respondFailure, sendRespondInputResult } from "./respondInput";

const AT = "2026-12-08T09:41:00+00:00";
const SEND = 'APPROVE {"reply":{"kind":"new","action":"send","subject":"Rates","body":"Hi","to":["kim@contoso.test"],"cc":[],"bcc":[]}}';
const SAVE = SEND.replace('"action":"send"', '"action":"save"');
const LABEL = "New email to kim@contoso.test";
const REFUSED = (outcome: string, extra: Record<string, string> = {}) =>
  JSON.stringify({ detail: { error: "card_act", outcome, message: "This card expired, so nothing was sent. Ask the assistant to draft it again.", ...extra } });

function hhmm(iso: string): string {
  const d = new Date(iso);
  return `${String(d.getHours()).padStart(2, "0")}:${String(d.getMinutes()).padStart(2, "0")}`;
}

describe("the answers of the gateway", () => {
  it("reads Send and Save draft of an email card form, and nothing else", () => {
    expect(mailActOf(SEND)).toBe("send");
    expect(mailActOf(SAVE)).toBe("save");
    expect(mailActOf("APPROVE")).toBeNull();
    expect(mailActOf('APPROVE {"rows":["a"]}')).toBeNull();
    expect(mailActOf("APPROVE {not json")).toBeNull();
  });

  // Mutation: read any 200 body as a send.
  it("reads the 200 card of a send or a save, and no other body", () => {
    expect(cardDoneOf(JSON.stringify({ ok: true, card: { action: "send", at: AT } }))).toEqual({ outcome: "sent", at: AT });
    expect(cardDoneOf(JSON.stringify({ ok: true, card: { action: "save", at: AT } }))).toEqual({ outcome: "saved", at: AT });
    expect(cardDoneOf(JSON.stringify({ ok: true }))).toBeNull();
    expect(cardDoneOf(JSON.stringify({ ok: true, card: { action: "delete" } }))).toBeNull();
    expect(cardDoneOf("not json")).toBeNull();
  });

  // Mutation: accept an outcome that the gateway never sends.
  it("reads the 409 card_act, and no other 409", () => {
    expect(cardActOf(REFUSED("expired"))).toEqual({ outcome: "expired", message: "This card expired, so nothing was sent. Ask the assistant to draft it again." });
    expect(cardActOf(REFUSED("already_sent", { at: AT }))?.at).toBe(AT);
    expect(cardActOf(REFUSED("made_up"))).toBeNull();
    expect(cardActOf(JSON.stringify({ detail: { error: "answered_once" } }))).toBeNull();
    expect(cardActOf(JSON.stringify({ detail: "No pending question" }))).toBeNull();
  });

  // Mutation: drop the card_act branch of `respondFailure`. The 409 is then a
  // `drop`, and the chat sends the answer again as a message.
  it("never sends the answer again after a refused card act", () => {
    expect(respondFailure(409, REFUSED("expired"))).toBe("answered");
    expect(resendsAnswer(respondFailure(409, REFUSED("already_sent", { at: AT })))).toBe(false);
  });

  it("gives the card result to the caller on a 200 and on a 409", async () => {
    const reply = (status: number, body: string) => async () => new Response(body, { status });
    const body = { request_id: "a".repeat(32), answer: SEND, was_freeform: false, thread_id: "t1" };
    const ok = await sendRespondInputResult(body, reply(200, JSON.stringify({ ok: true, card: { action: "send", at: AT } })) as typeof fetch);
    expect(ok).toMatchObject({ outcome: "ok", resend: null, card: { outcome: "sent", at: AT } });
    const no = await sendRespondInputResult(body, reply(409, REFUSED("already_sent", { at: AT })) as typeof fetch);
    expect(no).toMatchObject({ outcome: "answered", resend: null, card: { outcome: "already_sent", at: AT } });
  });
});

describe("the line of an email card", () => {
  it("says the time in the member's own clock", () => {
    expect(clockOf(AT)).toBe(hhmm(AT));
    expect(clockOf(undefined)).toBe("");
    expect(clockOf("not a time")).toBe("");
  });

  it("says one plain sentence for each end", () => {
    expect(cardActText({ outcome: "sent", at: AT }, LABEL)).toBe(`Sent ${hhmm(AT)} · ${LABEL}`);
    expect(cardActText({ outcome: "already_sent", at: AT }, LABEL)).toBe(`Already sent at ${hhmm(AT)} · ${LABEL}`);
    expect(cardActText({ outcome: "expired" }, LABEL)).toBe(`Not sent · ${LABEL}. This card expired. Ask the assistant to draft it again.`);
    expect(cardActText({ outcome: "unknown" }, LABEL)).toContain("Check Sent before you draft it again.");
    expect(pressedText("send", LABEL)).toBe(`You pressed Send · ${LABEL}. The reply below says if it went.`);
  });

  const card: PendingConfirmation = {
    key: "c".repeat(32), requestId: "c".repeat(32), title: "Send this email?", detail: LABEL,
    reply: { kind: "new" } as unknown as PendingConfirmation["reply"],
  };
  const pressed = (): ConfirmationQueueState => confirmationReducer(EMPTY_CONFIRMATIONS, {
    type: "answering", key: card.key, label: LABEL, intent: "approved", mail: "send",
  });
  const line = (s: ConfirmationQueueState) => receiptText(s.receipts[0]);

  // Review of 5b2c1cff19. Mutation: drop an outcome from OUTCOMES, and the
  // member reads the line of a plain 409 ("Nothing waits on this answer now").
  it("reads the 409 of a newer card that sent the mail or answered it", () => {
    const sent = cardActOf(REFUSED("newer_sent", { at: AT }));
    expect(sent).toMatchObject({ outcome: "newer_sent", at: AT });
    expect(cardActText(sent!, LABEL)).toBe(`Not sent · ${LABEL}. You already sent or scheduled this mail from another card or from Email. Check Sent.`);
    const twin = cardActOf(REFUSED("newer_answered"));
    expect(twin?.outcome).toBe("newer_answered");
    expect(cardActText(twin!, LABEL)).toBe(`Not sent · ${LABEL}. You approved a newer card, so this card closed. Check Sent before you send again.`);
    expect(respondFailure(409, REFUSED("newer_sent", { at: AT }))).toBe("answered");
    const line = confirmationReducer(pressed(), settleAnswer(card, "answered", "x", sent!));
    expect(line.receipts[0].kind).toBe("refused");
    expect(receiptText(line.receipts[0])).not.toContain("Nothing waits on this answer");
  });

  // Mutation: draw the mail line as "Applying…" and then "Approved".
  it("reads Sending, then You pressed Send on a live card, never Approved", () => {
    const sending = pressed();
    expect(line(sending)).toBe(`Sending… ${LABEL}`);
    const live = confirmationReducer(sending, settleAnswer(card, "ok"));
    expect(line(live)).toBe(pressedText("send", LABEL));
    expect(line(live)).not.toContain("Approved");
  });

  // Mutation: drop the `cardActed` action from `settleAnswer`.
  it("reads Sent 14:05 when the gateway sent the parked card", () => {
    const sent = confirmationReducer(pressed(), settleAnswer(card, "ok", undefined, { outcome: "sent", at: AT }));
    expect(line(sent)).toBe(`Sent ${hhmm(AT)} · ${LABEL}`);
    expect(sent.resolved.has(card.key)).toBe(true);
    expect(sent.answering.has(card.key)).toBe(false);
  });

  it("reads Already sent for a second press, and the card stays spent", () => {
    const again = confirmationReducer(pressed(), settleAnswer(card, "answered", "x", { outcome: "already_sent", at: AT }));
    expect(line(again)).toBe(`Already sent at ${hhmm(AT)} · ${LABEL}`);
    expect(again.resolved.has(card.key)).toBe(true);
  });

  it("reads Not sent with one step when the card expired, as an alert", () => {
    const gone = confirmationReducer(pressed(), settleAnswer(card, "answered", "x", { outcome: "expired" }));
    expect(line(gone)).toBe(`Not sent · ${LABEL}. This card expired. Ask the assistant to draft it again.`);
    // Mutation: keep the kind of the press, and the refusal draws a green check.
    expect(gone.receipts[0].kind).toBe("refused");
    const sent = confirmationReducer(pressed(), settleAnswer(card, "ok", undefined, { outcome: "sent", at: AT }));
    expect(sent.receipts[0].kind).toBe("approved");
    const unknown = confirmationReducer(pressed(), settleAnswer(card, "answered", "x", { outcome: "unknown" }));
    expect(unknown.receipts[0].kind).toBe("notDone");
    // Review P2-b. Mutation: give "sending" the spinner of "applying", which
    // never ends, because this tab gets no end of the other press.
    const other = confirmationReducer(pressed(), settleAnswer(card, "answered", "x", { outcome: "sending" }));
    expect(other.receipts[0].kind).toBe("closed");
    expect(line(other)).toBe(`Sending · ${LABEL}. Another press is already sending it. Check Sent in a moment.`);
  });

  // Mutation: drop `!shown.reply` from `approvedElsewhere`.
  it("draws no Approved line when another tab answered a mail card", () => {
    const shown = confirmationReducer(EMPTY_CONFIRMATIONS, { type: "requested", value: {
      title: card.title, detail: LABEL, request_id: card.requestId,
      reply: { kind: "new", message_id: "", mailbox: "Work", subject: "Rates", body: "Hi",
               recipients: { reply: { to: ["kim@contoso.test"], cc: [] }, reply_all: { to: ["kim@contoso.test"], cc: [] } },
               reply_all: true, original: { from: "", subject: "", received: "", excerpt: "" } },
    } });
    expect(shown.cards).toHaveLength(1);
    const closed = confirmationReducer(shown, {
      type: "resolved", requestId: card.key, answer: SEND, elsewhere: true,
    });
    expect(closed.cards).toHaveLength(0);
    expect(closed.receipts.map(receiptText).join(" ")).not.toContain("Approved");
  });

  it("keeps the line of each other card as before", () => {
    const plain = confirmationReducer(EMPTY_CONFIRMATIONS, {
      type: "answering", key: "p", label: "Archive Apollo", intent: "approved",
    });
    expect(receiptText(confirmationReducer(plain, settleAnswer({ ...card, key: "p", reply: undefined }, "ok")).receipts[0]))
      .toBe("Approved · Archive Apollo");
  });
});
