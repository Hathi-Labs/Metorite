import { describe, expect, it } from "vitest";

import { keptSendersTitle } from "./keptSenders";

describe("keptSendersTitle", () => {
  it("names the one sender", () => {
    expect(keptSendersTitle(["Contoso News"])).toBe(
      "Kept Contoso News: their mail stays in your Inbox",
    );
  });

  it("counts more than one sender", () => {
    expect(keptSendersTitle(["A", "B", "C"])).toBe(
      "Kept 3 senders: their mail stays in your Inbox",
    );
  });
});
