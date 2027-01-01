// Task 7505 — each send keeps its own wait. Tested on the REAL store with a
// mocked gateway: no mail leaves this test.
//
// R7 fence named here: `email-send-own-wait`. A mail that a member sends ends
// in one of three places: the server gets it one time, the composer shows it
// again, or Drafts keeps it. A second send never changes that for the first.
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

  it("two sends of the same mail object are two mails", async () => {
    const same = mail("A");
    await store().sendEmail(same);
    await store().sendEmail(same);
    await vi.runAllTimersAsync();
    expect(sent()).toEqual(["Subject A", "Subject A"]);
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
    useEmailStore.setState({ composeOpen: true, composeDefaults: { subject: "Open now" } });
    store().undoSend();
    await vi.runAllTimersAsync();
    expect(sent()).toEqual([]);
    // The panel reads the defaults only when it opens, so it would not show A.
    expect(store().composeDefaults?.subject).toBe("Open now");
    expect(drafted()).toEqual(["Subject A"]);
    expect(store().error).toBe("The message is in Drafts.");
  });

  it("an Undo that Drafts refuses says so", async () => {
    api.saveDraft.mockRejectedValue(new Error("down"));
    await store().sendEmail(mail("A"));
    useEmailStore.setState({ composeOpen: true });
    store().undoSend();
    await vi.runAllTimersAsync();
    expect(sent()).toEqual([]);
    expect(store().error).toBe("The message could not be saved.");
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
});
