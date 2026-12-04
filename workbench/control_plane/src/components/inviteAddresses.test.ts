import { describe, expect, it } from "vitest";

import { afterInvite, fromInviteFailure } from "@/app/settings/organization/lib/inviteSeat";

import { MAX_ADDRESSES, addressHint, canSend, parseAddresses, resultTone } from "./inviteAddresses";

describe("resultTone", () => {
  it("gives a clean member the success tone, never the destructive one", () => {
    expect(resultTone(afterInvite("disabled"))).toBe("success");
    expect(resultTone(afterInvite("sent"))).toBe("success");
  });
  it("gives a member whose mail failed the warning tone", () => {
    expect(resultTone(afterInvite("failed"))).toBe("warning");
  });
  it("gives a refusal the destructive tone", () => {
    expect(resultTone(fromInviteFailure("Seat limit reached."))).toBe("destructive");
  });
});

describe("parseAddresses", () => {
  it("splits on comma, semicolon, space and new line", () => {
    expect(parseAddresses("a@x.com, b@x.com;c@x.com d@x.com\ne@x.com").valid).toEqual([
      "a@x.com",
      "b@x.com",
      "c@x.com",
      "d@x.com",
      "e@x.com",
    ]);
  });
  it("drops a repeat, whatever its case, and keeps the first spelling", () => {
    expect(parseAddresses("A@x.com a@x.com b@x.com").valid).toEqual(["A@x.com", "b@x.com"]);
  });
  it("sorts a token with no usable @ into invalid", () => {
    const r = parseAddresses("a@x.com nope @x.com a@");
    expect(r.valid).toEqual(["a@x.com"]);
    expect(r.invalid).toEqual(["nope", "@x.com", "a@"]);
  });
  it("gives nothing for empty text", () => {
    expect(parseAddresses("  \n ,")).toEqual({ valid: [], invalid: [] });
  });
});

describe("canSend", () => {
  it("keeps the Settings rule for one address: the text holds an @", () => {
    expect(canSend("a@x.com", false)).toBe(true);
    expect(canSend("nope", false)).toBe(false);
  });
  it("needs one valid address and no invalid one for many", () => {
    expect(canSend("a@x.com b@x.com", true)).toBe(true);
    expect(canSend("", true)).toBe(false);
    expect(canSend("a@x.com nope", true)).toBe(false);
  });
  it("refuses more than the cap", () => {
    const many = Array.from({ length: MAX_ADDRESSES + 1 }, (_, i) => `u${i}@x.com`).join(" ");
    expect(canSend(many, true)).toBe(false);
    expect(addressHint(many)).toMatch(/at most 20/);
  });
});

describe("addressHint", () => {
  it("names each token that is not an address", () => {
    expect(addressHint("a@x.com bad")).toBe("Not an email address: bad");
  });
  it("is empty when the text can be sent", () => {
    expect(addressHint("a@x.com")).toBe("");
  });
});
