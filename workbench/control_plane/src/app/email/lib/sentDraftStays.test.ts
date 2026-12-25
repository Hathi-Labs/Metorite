// Task 6754: a draft that went out, and that the server could not take out of Drafts, says so.
// The composer closes after a send, so the banner of the Email app holds the words.
// The browser half is `e2e/email-gmail-draft-notice.spec.ts`.
// Mutation: drop the `recorded === false` block of `sendDraft` in `api.ts`.
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

vi.mock("next/navigation", () => ({ useRouter: () => ({ push: vi.fn() }), usePathname: () => "/chat" }));

import { saveDraft, saveDraftText, sendDraft, SENT_DRAFT_STAYS } from "./api";
import { useEmailStore } from "./emailStore";
import { sendDraftReply } from "@/components/email/EmailToolCards";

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

  it("never stops a new mail that takes the row id of the old draft", async () => {
    // An IMAP mailbox gives each new draft the same provider id, so the row id comes back.
    answers({ sent: true, recorded: false });
    await sendDraft("acc-1", "d-3");
    answers({ id: "d-3" });
    await saveDraft({ accountId: "acc-1", to: ["lena@contoso.test"], subject: "Other", body: "Hi" });
    answers({ sent: true });
    await expect(sendDraft("acc-1", "d-3")).resolves.toMatchObject({ sent: true });
    expect(fetch).toHaveBeenCalledTimes(1);
  });

  /** An IMAP mailbox: each save returns ONE row id. `stuck` makes a send leave its draft. */
  const imap = (id: string) => {
    const box = { stuck: true, sent: 0 };
    vi.stubGlobal("fetch", vi.fn(async (url: string) => {
      if (!url.endsWith("/drafts/send")) return new Response(JSON.stringify({ created: true, id }));
      box.sent += 1;
      return new Response(JSON.stringify({ sent: true, ...(box.stuck ? { recorded: false } : {}) }));
    }));
    return box;
  };

  it("a chat reply to another mail goes on the row id of a stuck draft, with the same words too (task 6779)", async () => {
    const box = imap("d-4");
    expect(await sendDraftReply("acc-1", "m-41", "Thank you, noted.")).toBe("stays");
    box.stuck = false;
    expect(await sendDraftReply("acc-1", "m-42", "Thank you, noted.")).toBe("sent");
    expect(box.sent).toBe(2);
    // The first mail stays stopped, also after the row id served another reply.
    expect(await sendDraftReply("acc-1", "m-41", "Thank you, noted.")).toBe("stopped");
    expect(box.sent).toBe(2);
  });

  it("a second reply to the same mail is stopped, also with other words", async () => {
    // A chat that opens again shows the first text of the assistant, not the edit that went.
    const box = imap("d-5");
    expect(await sendDraftReply("acc-1", "m-51", "My edit")).toBe("stays");
    expect(await sendDraftReply("acc-1", "m-51", "My edit")).toBe("stopped");
    expect(await sendDraftReply("acc-1", "m-51", "The first text")).toBe("stopped");
    expect(box.sent).toBe(1);
  });

  it("the Email app can send a second reply to the same mail that the chat only saved", async () => {
    const box = imap("d-7");
    expect(await sendDraftReply("acc-1", "m-71", "The quote")).toBe("stays");
    await saveDraftText("acc-1", "m-71", "The price list is attached too.");
    await expect(sendDraft("acc-1", "d-7")).resolves.toMatchObject({ sent: true });
    expect(box.sent).toBe(2);
  });

  it("a stopped press saves no draft over the stuck one", async () => {
    imap("d-8");
    expect(await sendDraftReply("acc-1", "m-81", "The quote")).toBe("stays");
    const before = vi.mocked(fetch).mock.calls.length;
    expect(await sendDraftReply("acc-1", "m-81", "Other words")).toBe("stopped");
    expect(vi.mocked(fetch).mock.calls.length).toBe(before);
  });

  it("knows the mail of a draft that the Email app sent", async () => {
    const box = imap("d-6");
    await saveDraftText("acc-1", "m-61", "From the chat");
    await sendDraft("acc-1", "d-6");
    expect(await sendDraftReply("acc-1", "m-61", "From the chat")).toBe("stopped");
    await saveDraft({ accountId: "acc-1", replyToMessageId: "m-62", body: "From the composer" });
    await sendDraft("acc-1", "d-6");
    expect(await sendDraftReply("acc-1", "m-62", "Again")).toBe("stopped");
    expect(box.sent).toBe(2);
    box.stuck = false;
    await saveDraftText("acc-1", "m-63", "Another mail");
    await expect(sendDraft("acc-1", "d-6")).resolves.toMatchObject({ sent: true });
  });

  it("closes the notice first, and then shows the error behind it", () => {
    useEmailStore.setState({ error: "Snooze failed", sentDraftNotice: SENT_DRAFT_STAYS });
    useEmailStore.getState().clearError();
    expect(useEmailStore.getState()).toMatchObject({ error: "Snooze failed", sentDraftNotice: null });
    useEmailStore.getState().clearError();
    expect(useEmailStore.getState().error).toBeNull();
  });

  it("says nothing for a normal send", async () => {
    answers({ sent: true });
    await sendDraft("acc-1", "d-2");
    expect(useEmailStore.getState().sentDraftNotice).toBeNull();
  });
});
