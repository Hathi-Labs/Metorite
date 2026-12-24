// WS-CAL CE-19: the answer buttons of the sheet. The runner has no DOM, so the
// body renders to a string, and the confirm of Decline is a source fence.
import { readFileSync } from "node:fs";
import { createElement } from "react";
import { renderToStaticMarkup } from "react-dom/server";
import { describe, expect, it } from "vitest";

import { answerMeeting, FAILED_LINE, MAIL_UNKNOWN_LINE, replyToInvite, UNKNOWN_LINE } from "../lib/answerMeeting";
import { readExternal, sheetFacts } from "../lib/externalEntries";
import { SheetBody } from "./ExternalSheet";

const row = {
  id: "e1",
  kind: "external",
  source: "outlook",
  title: "Standup",
  all_day: false,
  starts_at: "2026-11-12T09:00:00Z",
  ends_at: "2026-11-12T10:00:00Z",
  status: "confirmed",
  busy: true,
  my_rsvp: "needs_action",
  external_url: "https://outlook.office.com/calendar/item/1",
};

function draw(over: Record<string, unknown>, current: "accepted" | null = null, busy = false): string {
  const view = readExternal({ ...row, ...over });
  if (!view) throw new Error("no view");
  return renderToStaticMarkup(
    createElement(SheetBody, { facts: sheetFacts(view, "UTC"), current, busy, error: null, onAnswer: () => undefined }),
  );
}

describe("the answer of a synced meeting", () => {
  it("draws no button with the flag off, because the read names no place", () => {
    const html = draw({});
    expect(html).not.toContain("Accept");
    expect(html).not.toContain("Decline");
    expect(html).toContain("Open in Outlook");
  });

  it("draws Accept, Maybe and Decline for an Outlook meeting, with my answer pressed", () => {
    const html = draw({ answer: "here", my_rsvp: "accepted" }, "accepted");
    for (const word of ["Accept", "Maybe", "Decline", "this date only"]) expect(html).toContain(word);
    expect(html.match(/aria-pressed="true"/g)).toHaveLength(1);
    expect(draw({ answer: "here" }, null, true).match(/disabled=""/g)).toHaveLength(3);
  });

  it("sends a Google meeting to Google Calendar, with no button", () => {
    const html = draw({ source: "google", answer: "provider" });
    expect(html).toContain("Answer in Google Calendar");
    expect(html).not.toContain("Decline");
  });

  it("takes no button from a place that does not fit the source", () => {
    expect(draw({ source: "google", answer: "here" })).not.toContain("Decline");
  });

  it("asks before a Decline, in the shared dialog", () => {
    const src = readFileSync(new URL("./ExternalSheet.tsx", import.meta.url), "utf8");
    expect(src).toContain('a === "declined") setConfirming(a)');
    expect(src).toContain("<ConfirmDialog");
  });
});

describe("answerMeeting", () => {
  const say = async (status: number, body: unknown) =>
    answerMeeting("e1", "accepted", (async () => new Response(JSON.stringify(body), { status })) as typeof fetch);

  it("posts the answer once to the route of the entry", async () => {
    const seen: Array<[string, unknown]> = [];
    const out = await answerMeeting("e1", "tentative", (async (url: string, init: RequestInit) => {
      seen.push([url, init.body]);
      return new Response("{}", { status: 200 });
    }) as unknown as typeof fetch);
    expect(out).toEqual({ kind: "ok" });
    expect(seen).toEqual([["/api/tasks/calendar/entries/e1/rsvp", '{"answer":"tentative"}']]);
  });

  it("says to check Outlook when the result is not known", async () => {
    expect(await say(502, { detail: "unknown" })).toEqual({ kind: "error", message: UNKNOWN_LINE });
    expect(await say(504, null)).toEqual({ kind: "error", message: UNKNOWN_LINE });
    const dead = (async () => {
      throw new Error("net");
    }) as typeof fetch;
    expect(await answerMeeting("e1", "declined", dead)).toEqual({ kind: "error", message: UNKNOWN_LINE });
  });

  it("names a refusal, and says to try again for the rest", async () => {
    expect(await say(409, { detail: "organizer" })).toMatchObject({ message: expect.stringContaining("You organize") });
    expect(await say(502, { detail: "refused" })).toEqual({ kind: "error", message: FAILED_LINE });
    expect(await say(404, { detail: "Meeting not found." })).toEqual({ kind: "error", message: FAILED_LINE });
  });
});

describe("the answer of a mailed invite (CE-19b)", () => {
  const mail = { kind: "invite", source: "email", answer: "mail", reply_to: "host@example.test" };

  it("draws the buttons only when the read offers the answer and an address", () => {
    const html = draw(mail);
    for (const word of ["Accept", "Maybe", "Decline", "goes by mail to host@example.test"]) {
      expect(html).toContain(word);
    }
    expect(draw({ ...mail, answer: null })).not.toContain("Accept<");
    expect(draw({ ...mail, reply_to: null })).not.toContain("Decline<");
    expect(draw({ ...mail, status: "cancelled" })).not.toContain("Decline<");
  });

  it("asks before each answer, and sends nothing without it", () => {
    const src = readFileSync(new URL("./ExternalSheet.tsx", import.meta.url), "utf8");
    expect(src).toContain('if (f.replyTo || a === "declined") setConfirming(a);');
    expect(src).toContain('defaultFocus={f.replyTo ? "cancel" : undefined}');
    expect(src).toContain('icon={f.replyTo ? "Send" : undefined}');
    // A long address wraps, so the member can read the whole domain.
    expect(draw(mail)).toContain("[overflow-wrap:anywhere]");
  });

  it("sends the answer and the shown address once, and says when it does not know", async () => {
    const calls: Array<[string, unknown]> = [];
    const out = await replyToInvite("e1", "accepted", "host@example.test", (async (url: string, init: RequestInit) => {
      calls.push([url, JSON.parse(String(init.body))]);
      return new Response("{}", { status: 200 });
    }) as typeof fetch);
    expect(out).toEqual({ kind: "ok" });
    expect(calls).toEqual([
      ["/api/tasks/calendar/invites/e1/reply", { answer: "accepted", to: "host@example.test" }],
    ]);
    const dead = (async () => {
      throw new Error("net");
    }) as typeof fetch;
    expect(await replyToInvite("e1", "declined", "h@x.test", dead)).toEqual({
      kind: "error",
      message: MAIL_UNKNOWN_LINE,
    });
  });
});
