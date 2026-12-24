// Task 6754: a draft that went out, and that the server could not take out of Drafts, says so.
// The composer closes after a send, so the banner of the Email app holds the words.
// The browser half is `e2e/email-gmail-draft-notice.spec.ts`.
// Mutation: drop the `recorded === false` block of `sendDraft` in `api.ts`.
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

import { sendDraft, SENT_DRAFT_STAYS } from "./api";
import { useEmailStore } from "./emailStore";

const answers = (body: unknown) =>
  vi.stubGlobal("fetch", vi.fn(async () => new Response(JSON.stringify(body), { status: 200 })));

describe("a sent draft that stays in Drafts", () => {
  beforeEach(() => useEmailStore.setState({ error: null, sentDraftNotice: null }));
  afterEach(() => vi.unstubAllGlobals());

  it("shows the words, and the send itself is no failure", async () => {
    answers({ sent: true, recorded: false });
    await expect(sendDraft("acc-1", "d-1")).resolves.toMatchObject({ sent: true });
    expect(useEmailStore.getState().sentDraftNotice).toBe(SENT_DRAFT_STAYS);
    // A next press of its Send button sends no request.
    await expect(sendDraft("acc-1", "d-1")).rejects.toThrow(SENT_DRAFT_STAYS);
    expect(fetch).toHaveBeenCalledTimes(1);
  });

  it("says nothing for a normal send", async () => {
    answers({ sent: true });
    await sendDraft("acc-1", "d-2");
    expect(useEmailStore.getState().sentDraftNotice).toBeNull();
  });
});
