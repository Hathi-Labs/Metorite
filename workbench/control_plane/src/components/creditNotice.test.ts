import { describe, expect, it } from "vitest";

import { creditNoticeFor } from "./CreditNotice";

describe("the credit notice of an admin (task 7139)", () => {
  it("says nothing without a word from the Console, whatever the balance", () => {
    expect(creditNoticeFor(null)).toBeNull();
    expect(creditNoticeFor({ credits: { balanceCredits: 0 } })).toBeNull();
    expect(creditNoticeFor({ creditNotice: null, credits: { balanceCredits: 9000 } })).toBeNull();
  });

  it("names the credits that are left, and who to write to", () => {
    expect(
      creditNoticeFor({
        creditNotice: "low",
        creditContact: "credits@example.com",
        credits: { balanceCredits: 320 },
      }),
    ).toEqual({
      tone: "info",
      text: "Your AI credits are low: 320 left. AI stops when they are used up.",
      cta: { label: "Email credits@example.com", href: "mailto:credits@example.com" },
    });
  });

  it("goes to the billing page only when no contact is set", () => {
    const out = creditNoticeFor({ creditNotice: "out", credits: { balanceCredits: -3 } });
    expect(out?.tone).toBe("warn");
    expect(out?.text).not.toContain("-3");
    expect(out?.cta.href).toBe("/settings/billing");
  });
});
