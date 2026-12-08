/**
 * Task 5535: an answered question card folds and stays at its place in time.
 * It never stays under a newer card or a newer message. Rule: `lib/cardSlots.ts`.
 */
import { describe, expect, it } from "vitest";

import { readFileSync } from "node:fs";
import { resolve } from "node:path";

import { planCardRedraw } from "@/lib/cardReplay";
import { getCardLog, noteCardAnswered, noteCardEvent } from "@/lib/chatStore";
import { resendPlan } from "@/lib/cardAnswer";
import { cardSlot, foldedCardDrawsTurn, newestShown, cardInTurn } from "@/lib/cardSlots";

describe("cardSlot (task 5535)", () => {
  it("no card has no slot", () => {
    expect(cardSlot(null, ["m1"])).toBeUndefined();
    expect(cardSlot(undefined, ["m1"])).toBeUndefined();
  });

  it("a card that waits draws after the newest message, or at the tail before any", () => {
    expect(cardSlot({ waits: true }, ["m1", "m2"])).toBe("m2");
    expect(cardSlot({ waits: true }, [])).toBeNull();
    expect(newestShown([])).toBeNull();
  });

  it("answered, then a newer message: the card stays under the message it was answered under", () => {
    const ids = ["u1", "a1"];
    // It waits under a1. The member answers under a1, so it keeps its slot:
    // no move and no remount at the click.
    const waiting = cardSlot({ waits: true }, ids);
    const answered = cardSlot({ waits: false, at: "a1" }, ids);
    expect(answered).toBe(waiting);
    // The run goes on in a new message, with a draft card that waits.
    const later = [...ids, "a2"];
    expect(cardSlot({ waits: false, at: "a1" }, later)).toBe("a1");
    expect(cardSlot({ waits: true }, later)).toBe("a2");
  });

  it("an answered card whose message is not shown draws after the newest one", () => {
    expect(cardSlot({ waits: false, at: "gone" }, ["m1", "m2"])).toBe("m2");
    expect(cardSlot({ waits: false }, ["m1", "m2"])).toBe("m2");
    expect(cardSlot({ waits: false, at: "gone" }, [])).toBeNull();
  });
});

describe("a late answer (task 5535 item 5)", () => {
  it("draws no banner: the resend plan carries no notice", () => {
    expect(resendPlan("sent").notice).toBeNull();
    expect(resendPlan("steered").notice).toBeNull();
  });

  it("keeps the card folded: a resent answer does not clear the question card", () => {
    const chat = readFileSync(resolve(__dirname, "../components/AgentChat.tsx"), "utf8");
    const keeps = chat.match(/if \(outcome === "ok" \|\| outcome === "resent"\) return;/g) ?? [];
    expect(keeps.length).toBe(2);
  });

  it("continues the thread: the folded card stands for its answer turn, and the turn draws after a reload", () => {
    expect(foldedCardDrawsTurn("r1", ["r1", undefined])).toBe(true);
    expect(foldedCardDrawsTurn("r2", ["r1", undefined])).toBe(false);
    expect(foldedCardDrawsTurn(undefined, ["r1"])).toBe(false);
    expect(foldedCardDrawsTurn("r1", [])).toBe(false);
  });
});

describe("cardInTurn (task 5538)", () => {
  const reply = (segments: string[], extra: Record<string, unknown> = {}) => [
    { id: "u1", role: "user", content: "go" },
    { id: "a1", role: "assistant", content: segments.join(""), segments: segments.map((text) => ({ text })), ...extra },
  ];
  const card = { waits: false, replyId: "a1", cutoff: 1 };

  it("keeps the slot until the reply writes text after the answer, so nothing moves", () => {
    expect(cardInTurn(card, reply(["Before."]))).toBeNull();
    expect(cardInTurn(card, reply(["Before.", ""]))).toBeNull();
  });
  it("draws inside the reply once text follows the answer", () => {
    expect(cardInTurn(card, reply(["Before.", "After."]))).toEqual({ messageId: "a1", cutoff: 1 });
  });
  it("draws first when the question came before any text", () => {
    expect(cardInTurn({ ...card, cutoff: 0 }, reply(["After."]))).toEqual({ messageId: "a1", cutoff: 0 });
  });
  it("keeps the slot for a waiting card, a gone or hidden reply, and an unknown place", () => {
    const grown = reply(["Before.", "After."]);
    expect(cardInTurn({ ...card, waits: true }, grown)).toBeNull();
    expect(cardInTurn({ ...card, replyId: "gone" }, grown)).toBeNull();
    expect(cardInTurn({ waits: false, replyId: "a1" }, grown)).toBeNull();
    expect(cardInTurn(card, reply(["Before.", "After."], { redacted: true }))).toBeNull();
    expect(cardInTurn(null, grown)).toBeNull();
  });
});

describe("the card log keeps the place and the picks of an answer (task 5538)", () => {
  it("hands them back to the redraw of a new mount", () => {
    const kept = { replyId: "a1", cutoff: 1, picks: { Question: { selected: ["staging"] } } };
    noteCardEvent("t-5538", "user_input_requested", { request_id: "r1" });
    noteCardAnswered("t-5538", "r1", "staging", false, kept);
    expect(planCardRedraw(getCardLog("t-5538"))[0]).toMatchObject({ waiting: false, answer: "staging", kept });
  });
});
