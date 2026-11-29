import { describe, expect, it } from "vitest";

import { bannerDate, reconnectSentence } from "./reconnectBanner";

// Midday UTC, so the day is the same in each time zone of the test runner.
const NOW = new Date("2026-11-28T12:00:00Z");
const WEEK_AGO = "2026-11-07T12:00:00Z";

describe("the reconnect banner after a failed sign-in (task 4211)", () => {
  it("names Google, the mailbox and the day for Gmail", () => {
    const got = reconnectSentence(
      { provider: "gmail", emailAddress: "you@x.com", lastSyncedAt: WEEK_AGO },
      { canReconnect: true, now: NOW },
    );
    expect(got).toBe(
      "Google stopped Metorite's access to you@x.com, so no new mail has come in since 7 Nov. " +
        "Reconnect to sign in again.",
    );
  });

  it("names Microsoft for Outlook", () => {
    const got = reconnectSentence(
      { provider: "microsoft", emailAddress: "me@corp.test", lastSyncedAt: WEEK_AGO },
      { canReconnect: true, now: NOW },
    );
    expect(got).toMatch(/^Microsoft stopped Metorite's access to me@corp\.test, /);
  });

  it("leaves out the date when the mailbox never synced", () => {
    const got = reconnectSentence(
      { provider: "microsoft", emailAddress: "me@corp.test" },
      { canReconnect: true, now: NOW },
    );
    expect(got).toBe(
      "Microsoft stopped Metorite's access to me@corp.test, so no new mail comes in. " +
        "Reconnect to sign in again.",
    );
  });

  it("leaves out the step when the banner draws no button", () => {
    const got = reconnectSentence(
      { provider: "imap", emailAddress: "box@host.test", lastSyncedAt: WEEK_AGO },
      { canReconnect: false, now: NOW },
    );
    expect(got).toBe(
      "The mail server stopped Metorite's access to box@host.test, so no new mail has come in since 7 Nov.",
    );
  });

  it("never shows the raw sync error", () => {
    const got = reconnectSentence(
      { provider: "gmail", emailAddress: "you@x.com", lastSyncedAt: WEEK_AGO },
      { canReconnect: true, now: NOW },
    );
    expect(got).not.toMatch(/authentication failed/i);
  });

  it("adds the year for an earlier year, and refuses a bad date", () => {
    expect(bannerDate("2025-12-30T12:00:00Z", NOW)).toBe("30 Dec 2025");
    expect(bannerDate("not a date", NOW)).toBeNull();
    expect(bannerDate(undefined, NOW)).toBeNull();
  });
});
