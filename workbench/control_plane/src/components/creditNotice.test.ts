import { describe, expect, it } from "vitest";

import { amountBlocked, asksText, limitOn, requestText } from "@/lib/creditAsk";

import { creditNoticeFor } from "./CreditNotice";

describe("the credit notice of an admin (task 7139)", () => {
  it("says nothing without a word from the Console, whatever the balance", () => {
    expect(creditNoticeFor(null)).toBeNull();
    expect(creditNoticeFor({ credits: { balanceCredits: 0 } })).toBeNull();
    expect(creditNoticeFor({ creditNotice: null, credits: { balanceCredits: 9000 } })).toBeNull();
  });

  it("warns at 80% used, and names no address", () => {
    expect(
      creditNoticeFor({ creditNotice: "low", creditContact: "credits@example.com", credits: { balanceCredits: 1000 } }),
    ).toEqual({
      tone: "info",
      text: "Your AI credits are low: 1,000 left. AI stops when they are used up.",
    });
  });

  it("says used up with no minus number, and how many people asked", () => {
    const out = creditNoticeFor({ creditNotice: "out", creditAsks: 2, credits: { balanceCredits: -3 } });
    expect(out).toEqual({
      tone: "warn",
      text: "Your AI credits are used up. Add credits to use AI again. 2 people asked for more AI credits.",
    });
    expect(creditNoticeFor({ creditNotice: "out" }, false)?.text).toBe(
      "Your AI credits are used up. Ask an admin to add credits.",
    );
  });
});

describe("the request for credits", () => {
  it("takes a whole number only", () => {
    expect(["", "x", "0", "-5", "1.5", "1000001"].map((a) => amountBlocked(a) === null)).toEqual(Array(6).fill(false));
    expect(amountBlocked("5000")).toBeNull();
  });

  it("shows only while the Console sends the notice field", () => {
    expect([limitOn(null), limitOn({}), limitOn({ creditNotice: null })]).toEqual([false, false, true]);
  });

  it("says the day in India, and one person or more", () => {
    expect(requestText({ credits: 5000, at: "2026-12-29T19:00:00Z" })).toBe("Request sent on 30 Dec: 5,000 credits.");
    expect([asksText(0), asksText(1)]).toEqual([null, "1 person asked for more AI credits."]);
  });
});
