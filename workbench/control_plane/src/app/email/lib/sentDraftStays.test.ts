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

  it("a chat reply stops only the same text on the row id of a stuck draft (task 6779)", async () => {
    // On IMAP the save of the chat card returns the row id of the stuck draft.
    let recorded: boolean | undefined = false;
    const sent: string[] = [];
    vi.stubGlobal("fetch", vi.fn(async (url: string) => {
      if (url.endsWith("/drafts/save")) return new Response(JSON.stringify({ created: true, id: "d-4" }));
      sent.push(url);
      return new Response(JSON.stringify({ sent: true, recorded }));
    }));
    expect(await sendDraftReply("acc-1", "m-1", "First reply")).toBe("stays");
    expect(await sendDraftReply("acc-1", "m-1", "First reply")).toBe("stays");
    expect(sent).toHaveLength(1);
    recorded = undefined;
    expect(await sendDraftReply("acc-1", "m-2", "Another reply")).toBe("sent");
    expect(sent).toHaveLength(2);
  });

  it("a chat reply goes when the Email app sent the stuck draft", async () => {
    answers({ sent: true, recorded: false });
    await sendDraft("acc-1", "d-5");
    answers({ id: "d-5", created: true, sent: true });
    expect(await sendDraftReply("acc-1", "m-1", "A new reply")).toBe("sent");
  });

  it("the Email app can send a new chat reply that was only saved on that row id", async () => {
    answers({ id: "d-6", created: true, sent: true, recorded: false });
    expect(await sendDraftReply("acc-1", "m-1", "First reply")).toBe("stays");
    answers({ id: "d-6", created: true, sent: true });
    await saveDraftText("acc-1", "m-2", "Another reply");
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
