// MEET-2: the wire of the send. A fake `fetch` answers each call.
import { describe, expect, it, vi } from "vitest";

import {
  createEntry,
  getSendOptions,
  inviteErrorLine,
  inviteStateLine,
  parseSendOptions,
  sendAgain,
  LIMIT_LINE,
  SEND_FAILED_LINE,
  UNKNOWN_CREATE_LINE,
} from "./meetingSend";

const ID = "11111111-1111-4111-8111-111111111111";
const reply = (status: number, body: unknown) =>
  vi.fn(async () => new Response(JSON.stringify(body), { status, headers: { "Content-Type": "application/json" } })) as unknown as typeof fetch;

describe("send-options", () => {
  it("reads the calls and the two flags", () => {
    expect(parseSendOptions({ provider: "outlook", status: "connected", calls: ["teams", "zoom"], needs_permission: false, no_teams: false })).toEqual({
      provider: "outlook",
      status: "connected",
      calls: ["teams"],
      needsPermission: false,
      noTeams: false,
    });
    expect(parseSendOptions({ provider: "google", calls: [], needs_permission: true })?.needsPermission).toBe(true);
    expect(parseSendOptions("nope")).toBeNull();
  });

  it("reads null on a 404: the send flag is off", async () => {
    expect(await getSendOptions(ID, reply(404, { detail: "Not Found" }))).toBeNull();
  });

  it("asks the proxy of the gateway, and throws on a failure so the cache keeps the last answer", async () => {
    const f = reply(200, { provider: "google", status: "connected", calls: ["meet"] });
    expect((await getSendOptions(ID, f))?.calls).toEqual(["meet"]);
    expect((f as unknown as ReturnType<typeof vi.fn>).mock.calls[0][0]).toBe(`/api/tasks/calendar/connections/${ID}/send-options`);
    await expect(getSendOptions(ID, reply(500, {}))).rejects.toThrow();
    expect(await getSendOptions("not-an-id", reply(200, {}))).toBeNull();
  });
});

describe("the words of a failure", () => {
  it("gives one plain line for each code, and a safe line for a code of the future", () => {
    for (const code of ["needs_permission", "no_teams", "needs_reconnect", "rate_limited", "not_connected", "server_error"]) {
      expect(inviteErrorLine(code)).not.toBe(SEND_FAILED_LINE);
    }
    expect(inviteErrorLine("something_new")).toBe(SEND_FAILED_LINE);
    expect(inviteErrorLine(null)).toBe(SEND_FAILED_LINE);
    expect(inviteErrorLine("constructor")).toBe(SEND_FAILED_LINE);
  });

  it("names each state", () => {
    expect(inviteStateLine("pending", null)).toBe("Sending invites…");
    expect(inviteStateLine("sent", null)).toBe("Invites sent");
    expect(inviteStateLine("failed", "no_teams")).toBe("This Outlook account cannot make a Teams call.");
  });
});

describe("the create", () => {
  const body = { title: "Plan", tz: "UTC", starts_at: "2026-12-14T14:30:00+00:00", ends_at: "2026-12-14T15:30:00+00:00" };

  it("sends one POST and returns the row", async () => {
    const f = reply(201, { id: "e1", invite_state: "sent" });
    const out = await createEntry(body, f);
    expect(out).toMatchObject({ kind: "ok", entry: { id: "e1" } });
    const calls = (f as unknown as ReturnType<typeof vi.fn>).mock.calls;
    expect(calls).toHaveLength(1);
    expect(calls[0][0]).toBe("/api/tasks/calendar/entries");
    expect(calls[0][1]).toMatchObject({ method: "POST" });
  });

  it("says the daily limit in one line", async () => {
    expect(await createEntry(body, reply(429, { detail: "x" }))).toEqual({ kind: "error", message: LIMIT_LINE });
  });

  it("says when the send is not on, only for a meeting", async () => {
    const out = await createEntry({ ...body, guests: [{ email: "a@b.co" }] }, reply(422, { detail: "Sending invites is not on for this organization." }));
    expect(out).toEqual({ kind: "error", message: "Sending invites is not on for your company." });
  });

  it("does not repeat a create whose result is unknown", async () => {
    const f = vi.fn(async () => {
      throw new Error("offline");
    }) as unknown as typeof fetch;
    const out = await createEntry(body, f);
    expect(out).toEqual({ kind: "error", message: UNKNOWN_CREATE_LINE, unknown: true });
    expect((f as unknown as ReturnType<typeof vi.fn>).mock.calls).toHaveLength(1);
  });
});

describe("Try again", () => {
  it("posts to the send route of the entry", async () => {
    const f = reply(200, { id: "e1", invite_state: "sent" });
    expect(await sendAgain("e1", f)).toMatchObject({ kind: "ok" });
    expect((f as unknown as ReturnType<typeof vi.fn>).mock.calls[0][0]).toBe("/api/tasks/calendar/entries/e1/send");
  });

  it("explains a refusal", async () => {
    expect(await sendAgain("e1", reply(409, {}))).toMatchObject({ kind: "error" });
    expect(await sendAgain("e1", reply(404, {}))).toMatchObject({ kind: "error" });
  });
});
