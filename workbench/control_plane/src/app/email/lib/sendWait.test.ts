// Task 7505 — each send keeps its own wait. Tested on the REAL store with a
// mocked gateway: no mail leaves this test.
//
// R7 fence named here: `email-send-own-wait`. A mail that a member sends ends
// in one of three places: the server gets it one time, the composer shows it
// again, or Drafts keeps it. A second send never changes that for the first.
import { readFileSync } from "node:fs";
import { fileURLToPath } from "node:url";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

const api = vi.hoisted(() => ({
  sendEmail: vi.fn(),
  saveDraft: vi.fn(),
}));

vi.mock("./api", async (importOriginal) => {
  const real = await importOriginal<typeof import("./api")>();
  return { ...real, ...api };
});

import { useEmailStore } from "./emailStore";
import type { SendEmailParams } from "./api";

const mail = (name: string): SendEmailParams => ({
  accountId: "box-1",
  to: [`${name}@x.test`],
  subject: `Subject ${name}`,
  bodyText: `Text ${name}`,
});
const store = () => useEmailStore.getState();
/** The subjects that the server got, in order. */
const sent = () => api.sendEmail.mock.calls.map(([p]) => p.subject);
/** The subjects that went to Drafts, in order. */
const drafted = () => api.saveDraft.mock.calls.map(([p]) => p.subject);

beforeEach(() => {
  vi.useFakeTimers();
  api.sendEmail.mockReset().mockResolvedValue({ id: "sent" });
  api.saveDraft.mockReset().mockResolvedValue({ id: "draft" });
  useEmailStore.setState({
    composeOpen: false,
    composeDraftId: null,
    composeDefaults: null,
    pendingSend: null,
    error: null,
    sentDraftNotice: null,
    fetchEmails: vi.fn(),
  });
});

afterEach(async () => {
  // A wait of one test must not fire in the next one.
  await vi.runAllTimersAsync();
  vi.useRealTimers();
});

describe("email-send-own-wait", () => {
  it("one send reaches the server one time, after the wait", async () => {
    await store().sendEmail(mail("A"));
    await vi.advanceTimersByTimeAsync(4999);
    expect(sent()).toEqual([]);
    await vi.advanceTimersByTimeAsync(1);
    expect(sent()).toEqual(["Subject A"]);
  });

  it("two sends within the wait both reach the server", async () => {
    await store().sendEmail(mail("A"));
    await vi.advanceTimersByTimeAsync(2000);
    await store().sendEmail(mail("B"));
    await vi.runAllTimersAsync();
    expect(sent()).toEqual(["Subject A", "Subject B"]);
    expect(store().pendingSend).toBeNull();
  });

  it("the second send does not make the first one wait longer", async () => {
    await store().sendEmail(mail("A"));
    await vi.advanceTimersByTimeAsync(2000);
    await store().sendEmail(mail("B"));
    await vi.advanceTimersByTimeAsync(3000);
    expect(sent()).toEqual(["Subject A"]);
    expect(store().pendingSend?.subject).toBe("Subject B");
    await vi.advanceTimersByTimeAsync(2000);
    expect(sent()).toEqual(["Subject A", "Subject B"]);
  });

  it("three sends within the wait all reach the server", async () => {
    for (const name of ["A", "B", "C"]) {
      await store().sendEmail(mail(name));
      await vi.advanceTimersByTimeAsync(1000);
    }
    await vi.runAllTimersAsync();
    expect(sent()).toEqual(["Subject A", "Subject B", "Subject C"]);
  });

  it("the same mail goes one time when Send runs again in its wait", async () => {
    await store().sendEmail(mail("A"));
    await vi.advanceTimersByTimeAsync(1000);
    await store().sendEmail(mail("A"));
    await vi.advanceTimersByTimeAsync(4000);
    expect(sent()).toEqual(["Subject A"]);
    expect(store().pendingSend).toBeNull();
    await vi.runAllTimersAsync();
    expect(sent()).toEqual(["Subject A"]);
  });

  it("the same mail can go again after its wait", async () => {
    await store().sendEmail(mail("A"));
    await vi.runAllTimersAsync();
    await store().sendEmail(mail("A"));
    await vi.runAllTimersAsync();
    expect(sent()).toEqual(["Subject A", "Subject A"]);
  });

  it("two mails that differ only in one address both go", async () => {
    await store().sendEmail(mail("A"));
    await store().sendEmail({ ...mail("A"), to: ["other@x.test"] });
    await vi.runAllTimersAsync();
    expect(sent()).toEqual(["Subject A", "Subject A"]);
  });

  it("one Undo takes back a mail whose Send ran two times", async () => {
    const cards = [vi.fn(), vi.fn()];
    await store().sendEmail(mail("A"), cards[0]);
    await store().sendEmail(mail("A"), cards[1]);
    store().undoSend();
    await vi.runAllTimersAsync();
    expect(sent()).toEqual([]);
    for (const card of cards) expect(card).toHaveBeenCalledTimes(1);
  });

  it("a failure of a mail whose Send ran two times tells both cards", async () => {
    const cards = [vi.fn(), vi.fn()];
    api.sendEmail.mockRejectedValueOnce(new Error("No for A"));
    await store().sendEmail(mail("A"), cards[0]);
    await store().sendEmail(mail("A"), cards[1]);
    await vi.runAllTimersAsync();
    for (const card of cards) expect(card).toHaveBeenCalledTimes(1);
  });

  it("Undo takes back the newest send only", async () => {
    await store().sendEmail(mail("A"));
    await store().sendEmail(mail("B"));
    store().undoSend();
    expect(store().composeDefaults?.subject).toBe("Subject B");
    await vi.runAllTimersAsync();
    expect(sent()).toEqual(["Subject A"]);
  });

  it("after the Undo of the second send, the first one can still be undone", async () => {
    await store().sendEmail(mail("A"));
    await store().sendEmail(mail("B"));
    store().undoSend();
    expect(store().pendingSend?.subject).toBe("Subject A");
    store().undoSend();
    await vi.runAllTimersAsync();
    expect(sent()).toEqual([]);
    // The composer shows B, so A goes to Drafts. No text is lost.
    expect(store().composeDefaults?.subject).toBe("Subject B");
    expect(drafted()).toEqual(["Subject A"]);
  });

  it("Undo of the first send, before a second one, leaves the second alone", async () => {
    await store().sendEmail(mail("A"));
    store().undoSend();
    await store().sendEmail(mail("B"));
    await vi.runAllTimersAsync();
    expect(sent()).toEqual(["Subject B"]);
  });

  it("Undo with another message open keeps both messages", async () => {
    await store().sendEmail(mail("A"));
    useEmailStore.setState({ composeOpen: true, composeDefaults: { to: "", subject: "Open now" } });
    store().undoSend();
    await vi.runAllTimersAsync();
    expect(sent()).toEqual([]);
    // The panel reads the defaults only when it opens, so it would not show A.
    expect(store().composeDefaults?.subject).toBe("Open now");
    expect(drafted()).toEqual(["Subject A"]);
    expect(store().error).toBe("The message is in Drafts.");
  });

  it("an Undo that Drafts refuses keeps the text, and shows it at the close", async () => {
    api.saveDraft.mockRejectedValue(new Error("down"));
    await store().sendEmail(mail("A"));
    store().openCompose({ to: "", subject: "Open now" });
    store().undoSend();
    await vi.runAllTimersAsync();
    expect(sent()).toEqual([]);
    expect(store().error).toBe("The message could not be saved.");
    expect(store().composeDefaults?.subject).toBe("Open now");

    store().closeCompose();
    // The panel sees the close first. Else it keeps the old fields.
    expect(store().composeOpen).toBe(false);
    await vi.runAllTimersAsync();
    expect(store().composeOpen).toBe(true);
    expect(store().composeDefaults).toMatchObject({
      subject: "Subject A",
      replyToBody: "Text A",
      unsavedEdit: true,
      sendError: "The message could not be saved.",
    });
    // It shows one time.
    store().closeCompose();
    await vi.runAllTimersAsync();
    expect(store().composeOpen).toBe(false);
  });

  it("says that Drafts has the message only after the save", async () => {
    let saved: (v: { id: string }) => void = () => {};
    api.saveDraft.mockReturnValue(new Promise((done) => { saved = done; }));
    await store().sendEmail(mail("A"));
    useEmailStore.setState({ composeOpen: true });
    store().undoSend();
    await vi.runAllTimersAsync();
    expect(store().error).toBeNull();
    expect(store().sentDraftNotice).toBeNull();
    saved({ id: "draft" });
    await vi.runAllTimersAsync();
    expect(store().sentDraftNotice).toBe("The message is in Drafts.");
  });

  it("two messages that Drafts refuses show one after the other", async () => {
    api.saveDraft.mockRejectedValue(new Error("down"));
    await store().sendEmail(mail("A"));
    await store().sendEmail(mail("B"));
    useEmailStore.setState({ composeOpen: true });
    store().undoSend();
    store().undoSend();
    await vi.runAllTimersAsync();
    const shown: (string | undefined)[] = [];
    for (let i = 0; i < 2; i++) {
      store().closeCompose();
      await vi.runAllTimersAsync();
      shown.push(store().composeDefaults?.subject);
    }
    expect(shown).toEqual(["Subject B", "Subject A"]);
    store().closeCompose();
    await vi.runAllTimersAsync();
    expect(store().composeOpen).toBe(false);
  });

  it("Undo with nothing in the wait changes nothing", async () => {
    await store().sendEmail(mail("A"));
    await vi.runAllTimersAsync();
    store().undoSend();
    expect(store().composeOpen).toBe(false);
    expect(drafted()).toEqual([]);
  });

  it("a failure of the first send does not stop the second", async () => {
    api.sendEmail.mockRejectedValueOnce(new Error("No for A"));
    await store().sendEmail(mail("A"));
    await vi.advanceTimersByTimeAsync(2000);
    await store().sendEmail(mail("B"));
    await vi.runAllTimersAsync();
    expect(sent()).toEqual(["Subject A", "Subject B"]);
    expect(store().composeDefaults).toMatchObject({ subject: "Subject A", sendError: "No for A" });
  });

  it("two sends that both fail are both kept, each with its own reason", async () => {
    api.sendEmail.mockImplementation(async (p: SendEmailParams) => {
      throw new Error(`No for ${p.subject}`);
    });
    await store().sendEmail(mail("A"));
    await vi.advanceTimersByTimeAsync(1000);
    await store().sendEmail(mail("B"));
    await vi.runAllTimersAsync();
    expect(store().composeDefaults).toMatchObject({
      subject: "Subject A", sendError: "No for Subject A" });
    expect(drafted()).toEqual(["Subject B"]);
    expect(store().error).toBe("No for Subject B. The message is in Drafts.");
  });

  it("after one Undo of three, the others go one time each, on their own time", async () => {
    await store().sendEmail(mail("A"));
    await vi.advanceTimersByTimeAsync(1000);
    await store().sendEmail(mail("B"));
    await vi.advanceTimersByTimeAsync(1000);
    await store().sendEmail(mail("C"));
    store().undoSend();
    await vi.advanceTimersByTimeAsync(3000);
    expect(sent()).toEqual(["Subject A"]);
    await vi.advanceTimersByTimeAsync(1000);
    expect(sent()).toEqual(["Subject A", "Subject B"]);
    await vi.runAllTimersAsync();
    expect(sent()).toEqual(["Subject A", "Subject B"]);
  });

  it("the notice of a failed send stays when a later send works", async () => {
    api.sendEmail.mockRejectedValueOnce(new Error("No for A"));
    // A read of the list clears `error`, as the real one does.
    useEmailStore.setState({ fetchEmails: vi.fn(async () => {
      useEmailStore.setState({ error: null }); }) });
    await store().sendEmail(mail("A"));
    await store().sendEmail(mail("B"));
    useEmailStore.setState({ composeOpen: true });
    await vi.runAllTimersAsync();
    expect(sent()).toEqual(["Subject A", "Subject B"]);
    expect(store().error).toBeNull();
    expect(store().sentDraftNotice).toBe("No for A. The message is in Drafts.");
    store().clearError();
    expect(store().sentDraftNotice).toBeNull();
  });

  it("a change of the mailbox in the wait does not change the sender", async () => {
    await store().sendEmail(mail("A"));
    useEmailStore.setState({ selectedAccountId: "box-2" });
    await store().sendEmail({ ...mail("B"), accountId: "box-2" });
    await vi.runAllTimersAsync();
    expect(api.sendEmail.mock.calls.map(([p]) => [p.subject, p.accountId]))
      .toEqual([["Subject A", "box-1"], ["Subject B", "box-2"]]);
  });
});

describe("a notice that is still open", () => {
  /** Mail A fails while another message is open, so Drafts keeps it. */
  const failA = async () => {
    api.sendEmail.mockRejectedValueOnce(new Error("No for A"));
    await store().sendEmail(mail("A"));
    useEmailStore.setState({ composeOpen: true });
    await vi.advanceTimersByTimeAsync(5000);
    expect(store().sentDraftNotice).toBe("No for A. The message is in Drafts.");
  };

  it("tells of a second mail that fails, and both texts are safe", async () => {
    await failA();
    api.sendEmail.mockRejectedValueOnce(new Error("No for B"));
    await store().sendEmail(mail("B"));
    useEmailStore.setState({ composeOpen: true });
    await vi.advanceTimersByTimeAsync(5000);
    useEmailStore.setState({ error: null }); // a read of the list
    expect(store().sentDraftNotice).toBe(
      "No for A. The message is in Drafts. No for B. The message is in Drafts.");
    expect(drafted()).toEqual(["Subject A", "Subject B"]);
  });

  it("has one sentence for each mail, also with the same reason", async () => {
    await failA();
    api.sendEmail.mockRejectedValueOnce(new Error("No for A"));
    await store().sendEmail(mail("B"));
    useEmailStore.setState({ composeOpen: true });
    await vi.advanceTimersByTimeAsync(5000);
    expect(store().sentDraftNotice).toBe(
      "No for A. The message is in Drafts. No for A. The message is in Drafts.");
    expect(drafted()).toEqual(["Subject A", "Subject B"]);
  });

  it("does not hide that Drafts refused the next mail", async () => {
    await failA();
    api.sendEmail.mockRejectedValueOnce(new Error("No for B"));
    api.saveDraft.mockRejectedValueOnce(new Error("down"));
    await store().sendEmail(mail("B"));
    useEmailStore.setState({ composeOpen: true });
    await vi.advanceTimersByTimeAsync(5000);
    useEmailStore.setState({ error: null }); // a read of the list
    expect(store().sentDraftNotice).toContain("No for B. The message could not be saved.");
    store().clearError();
    expect(store()).toMatchObject({ error: null, sentDraftNotice: null });
    useEmailStore.setState({ composeOpen: false });
    await vi.runAllTimersAsync();
    expect(store().composeDefaults).toMatchObject({ subject: "Subject B", replyToBody: "Text B" });
  });

  it("gives the text back when the next mail fails with the composer free", async () => {
    await failA();
    useEmailStore.setState({ composeOpen: false });
    api.sendEmail.mockRejectedValueOnce(new Error("No for B"));
    await store().sendEmail(mail("B"));
    await vi.advanceTimersByTimeAsync(5000);
    expect(store().composeOpen).toBe(true);
    expect(store().composeDefaults).toMatchObject({ subject: "Subject B", sendError: "No for B" });
  });
});

describe("an open notice and the error of another act", () => {
  /** Mail A fails while another message is open, so its notice stays open. */
  const failA = async () => {
    api.sendEmail.mockRejectedValueOnce(new Error("No for A"));
    await store().sendEmail(mail("A"));
    useEmailStore.setState({ composeOpen: true });
    await vi.advanceTimersByTimeAsync(5000);
  };

  it("a new notice keeps an error that is not its own", async () => {
    await failA();
    await store().sendEmail(mail("B"));
    useEmailStore.setState({ composeOpen: true, error: "Failed to snooze email" });
    api.sendEmail.mockRejectedValueOnce(new Error("No for B"));
    await vi.advanceTimersByTimeAsync(5000);
    expect(store().error).toBe("Failed to snooze email");
    expect(store().sentDraftNotice).toContain("No for B.");
  });

  it("the page shows both, and not one behind the other", () => {
    const page = readFileSync(
      fileURLToPath(new URL("../page.tsx", import.meta.url)), { encoding: "utf-8" });
    expect(page).toContain("new Set([sentDraftNotice, error])");
    expect(page).not.toContain("{sentDraftNotice || error}");
  });
});

describe("the card of a reply in the thread", () => {
  it("hears of its own mail only, when that mail does not go", async () => {
    const gone: string[] = [];
    api.sendEmail.mockRejectedValueOnce(new Error("No for A"));
    for (const name of ["A", "B", "C"]) {
      await store().sendEmail(mail(name), () => gone.push(name));
    }
    store().undoSend();
    expect(gone).toEqual(["C"]);
    await vi.runAllTimersAsync();
    expect(sent()).toEqual(["Subject A", "Subject B"]);
    expect(gone).toEqual(["C", "A"]);
  });

  it("goes out of the thread and out of the rows that each read puts back", () => {
    const detail = readFileSync(
      fileURLToPath(new URL("../components/EmailDetail.tsx", import.meta.url)), "utf8");
    expect(detail).toContain("}, () => dropOptimisticSent(sentCard));");
    expect(detail).toContain("    sentCard = sent;");
    const drop = detail.slice(detail.indexOf("const dropOptimisticSent"));
    expect(drop).toContain("optimisticSentRef.current.filter((o) => o.id !== card.id)");
    expect(drop).toContain("setThread((cur) => cur?.filter((m) => m.id !== card.id) ?? cur)");
  });

  it("stays when a second reply adds its own card", () => {
    const detail = readFileSync(
      fileURLToPath(new URL("../components/EmailDetail.tsx", import.meta.url)), "utf8");
    expect(detail).toContain("setThread((cur) => [...(cur ?? []), sent]);");
    expect(detail).not.toContain("mergeThread(cur");
  });
});
