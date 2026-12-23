import { describe, expect, it } from "vitest";

import { keptSendersTitle } from "./keptSenders";
import type { SenderStatus } from "./types";

const sender = (name: string, status: SenderStatus = "UNHANDLED") => ({
  name, email: "news@contoso.test", status,
});

describe("keptSendersTitle", () => {
  it("names the one sender, by address when there is no name", () => {
    expect(keptSendersTitle([sender("Contoso News")])).toBe(
      "Kept Contoso News: their mail stays in your Inbox",
    );
    expect(keptSendersTitle([sender("")])).toBe(
      "Kept news@contoso.test: their mail stays in your Inbox",
    );
  });

  it("counts more than one sender", () => {
    expect(keptSendersTitle([sender("A"), sender("B", "APPROVED"), sender("C")])).toBe(
      "Kept 3 senders: their mail stays in your Inbox",
    );
  });

  // The old mail of a blocked sender is in Archive, and Keep moves none back.
  it.each(["UNSUBSCRIBED", "AUTO_ARCHIVED"] as const)(
    "never says that the mail of a sender who was %s stays in the Inbox",
    (status) => {
      expect(keptSendersTitle([sender("Contoso News", status)])).toBe(
        "Kept Contoso News: their new mail is no longer archived",
      );
      expect(keptSendersTitle([sender("A"), sender("B", status)])).toBe(
        "Kept 2 senders: their new mail is no longer archived",
      );
    },
  );
});
