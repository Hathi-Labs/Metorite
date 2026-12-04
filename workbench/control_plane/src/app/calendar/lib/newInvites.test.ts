import { describe, expect, it } from "vitest";

import { externalViews, sheetFacts } from "./externalEntries";
import { chooseInvite, newInvitesWords, readNewInvites } from "./newInvites";

const row = {
  id: "1",
  kind: "invite",
  source: "email",
  title: "Review‮txt.exe",
  status: "confirmed",
  my_rsvp: "needs_action",
  starts_at: "2026-12-10T10:00:00Z",
  ends_at: "2026-12-10T11:00:00Z",
  conference_url: "https://zoom.us/j/1",
};

describe("mailed invites (CE-16d)", () => {
  it("draws an invite light, with no hidden direction characters", () => {
    const [v] = externalViews([row]);
    expect(v).toMatchObject({ source: "email", pending: true, cancelled: false, title: "Review txt.exe" });
    expect(sheetFacts(v, "UTC")).toMatchObject({
      source: "From an invite in your mail.",
      note: "You have not accepted this yet.",
      joinUrl: "https://zoom.us/j/1",
      openUrl: null,
      answerHere: false,
    });
  });

  it("keeps a cancelled invite struck with no Join, and drops a cancelled synced event", () => {
    const [v] = externalViews([{ ...row, status: "cancelled" }]);
    expect(v).toMatchObject({ cancelled: true, pending: false });
    expect(sheetFacts(v, "UTC")).toMatchObject({ note: "The organizer cancelled this.", joinUrl: null });
    expect(externalViews([{ ...row, kind: "external", source: "google", status: "cancelled" }])).toEqual([]);
  });

  it("reads the list with the host of an https link only", () => {
    const [a, b] = readNewInvites({
      invites: [{ ...row, sender: "x@bad.test" }, { ...row, id: "2", conference_url: "javascript:alert(1)" }],
    });
    expect(a).toMatchObject({ sender: "x@bad.test", host: "zoom.us" });
    expect(b).toMatchObject({ link: null, host: null });
    expect(readNewInvites(null)).toEqual([]);
    expect(newInvitesWords(0)).toBeNull();
    expect(newInvitesWords(2)).toBe("New invites (2)");
  });

  it("posts one choice, and a failure is false", async () => {
    const calls: Array<[string, string]> = [];
    const ids = await chooseInvite("a/b", "added", async (url, init) => {
      calls.push([String(url), String(init?.body)]);
      return new Response('{"ids":["a/b","c"]}', { status: 200 });
    });
    // Each date of the series leaves the list, not only the clicked one.
    expect(ids).toEqual(["a/b", "c"]);
    expect(calls).toEqual([["/api/tasks/calendar/invites/a%2Fb/choice", '{"choice":"added"}']]);
    expect(await chooseInvite("a", "dismissed", async () => new Response("", { status: 404 }))).toBeNull();
    expect(await chooseInvite("a", "dismissed", async () => Promise.reject(new Error("net")))).toBeNull();
  });
});
