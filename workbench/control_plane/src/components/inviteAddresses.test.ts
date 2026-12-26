import { describe, expect, it } from "vitest";

import { afterInvite, fromInviteFailure } from "@/app/settings/organization/lib/inviteSeat";

import { MAX_ADDRESSES, NO_FILL, addressHint, canSend, inviteFill, parseAddresses, resultTone, visibleName } from "./inviteAddresses";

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

describe("visibleName", () => {
  it("takes out what draws nothing, and keeps the joiners and the rest", () => {
    expect(visibleName("  Web\u200bsite\u202e re\u3164launch ")).toBe("Website relaunch");
    expect(visibleName("Launch 🚀\ufe0f")).toBe("Launch 🚀\ufe0f");
    expect(visibleName("\u0928\u094d\u200d\u092f")).toBe("\u0928\u094d\u200d\u092f");
  });
  it("keeps the space of a line break, and never cuts a character in half", () => {
    expect(visibleName("Web\nsite\t relaunch")).toBe("Web site relaunch");
    expect(visibleName("a".repeat(199) + "🚀🚀")).toBe("a".repeat(199) + "🚀");
  });
  it("is empty for a name that a person cannot see", () => {
    for (const none of [undefined, "", "  ", "\u3164", "\u200d", "\u2800\ufe0f"]) expect(visibleName(none)).toBe("");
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

describe("inviteFill (OB-5)", () => {
  it("one address keeps the form for one, with its name", () => {
    expect(inviteFill(" ann+1@acme.test ", " Ann ")).toEqual({ text: "ann+1@acme.test", name: "Ann", many: false });
  });
  it("each address of many shows on its own line, whatever stood between them", () => {
    const got = inviteFill("ann@acme.test\n\n\n\n\n\neve@evil.test", "Ann");
    expect(got).toEqual({ text: "ann@acme.test\neve@evil.test", name: "", many: true });
  });
  it.each(["ann@acme.test, bo", "Ann <ann@acme.test>", "bo"])("%s takes the form for many, which refuses to send", (raw) => {
    const got = inviteFill(raw, "");
    expect(got.many).toBe(true);
    expect(canSend(got.text, true)).toBe(false);
  });
  it("a trailing comma leaves one clean address", () => {
    expect(inviteFill("ann@acme.test,", "")).toEqual({ text: "ann@acme.test", name: "", many: false });
  });
  it("a hidden character empties the fill", () => {
    expect(inviteFill("ann\u200b@acme.test", "Ann")).toEqual(NO_FILL);
    expect(inviteFill("ann@acme.test", "A\u202enn")).toEqual(NO_FILL);
  });
  it("nothing gives an empty form", () => {
    expect(inviteFill(undefined, undefined)).toEqual(NO_FILL);
  });
});

describe("inviteFill and characters that draw nothing", () => {
  it("takes no display name that a person cannot see", () => {
    expect(inviteFill("ann@acme.test", "\u3164")).toEqual({ text: "ann@acme.test", name: "", many: false });
  });
  it.each(["a@acme\u3164.test", "a@acme\ufe0f.test", "a@acme\u2800.test"])("empties the fill for %j", (raw) => {
    expect(inviteFill(raw, undefined)).toEqual(NO_FILL);
  });
});
