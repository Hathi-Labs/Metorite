// WN-6 (task 7157): "WhatsApp for the team" on the Members tab.
import { renderToStaticMarkup } from "react-dom/server";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

import { invalidate, peek, put } from "@/lib/dataCache";
import { announceAssistantWrite } from "@/lib/assistantWrites";
import { TeamFailed, WhatsAppTeamCard } from "./WhatsAppTeam";
import { TEAM_PATH, fetchTeam, inviteTeam, stateOf, type WhatsAppTeam } from "./lib/whatsappTeam";

const row = (email: string, linked = false, invited_at: string | null = null) => ({
  email, display_name: "", linked, invited_at,
});
const HOUR_AGO = new Date(Date.now() - 3_600_000).toISOString();
const TEAM: WhatsAppTeam = {
  open: true, again_days: 7,
  members: [row("a@x.test", true), row("b@x.test", false, HOUR_AGO), row("c@x.test")],
};
const html = (team: WhatsAppTeam) =>
  renderToStaticMarkup(<WhatsAppTeamCard team={team} busy={false} done="" error="" onInvite={() => {}} />);

let status = 200;
let answer: unknown = TEAM;
let sent: unknown[] = [];
beforeEach(() => {
  [status, answer, sent] = [200, TEAM, []];
  invalidate(TEAM_PATH);
  vi.stubGlobal("fetch", async (url: string, init?: RequestInit) => {
    sent.push([url, init?.method ?? "GET", init?.body ? JSON.parse(String(init.body)) : null]);
    return Response.json(answer, { status });
  });
});
afterEach(() => vi.unstubAllGlobals());

describe("the read", () => {
  it("hides the section with the flag off and for a reader who may not invite", async () => {
    for (status of [404, 403]) expect(await fetchTeam()).toBeNull();
    status = 502;
    await expect(fetchTeam()).rejects.toThrow();
  });

  it("knows three states, and an old invite is free again", () => {
    const at = (days: number) => new Date(Date.now() - days * 86_400_000).toISOString();
    expect(stateOf(row("a", true, at(1)), 7)).toBe("linked");
    expect(stateOf(row("a", false, at(6)), 7)).toBe("invited");
    expect(stateOf(row("a", false, at(8)), 7)).toBe("free");
    expect(stateOf(row("a"), 7)).toBe("free");
  });
});

describe("the section", () => {
  it("counts the linked members and offers the rest", () => {
    expect(html(TEAM)).toContain("1 of 3 members linked a phone");
    expect(html(TEAM)).toContain("Invite the other 1");
    expect(html({ ...TEAM, members: [row("c@x.test")] })).toContain("Invite everyone");
    expect(html({ ...TEAM, members: [row("a@x.test", true)] })).not.toContain("Invite");
  });

  it("says that a read failed, and offers it again", () => {
    const page = renderToStaticMarkup(<TeamFailed onRetry={() => {}} />);
    expect(page).toContain("Could not load who linked WhatsApp.");
    expect(page).toContain("Try again");
  });

  it("names the number of one request when more members wait", () => {
    const many = Array.from({ length: 201 }, (_, n) => row(`m${n}@x.test`));
    expect(html({ ...TEAM, members: many })).toContain("Invite the next 200");
  });

  it("offers no invite while a member cannot link", () => {
    const page = html({ ...TEAM, open: false });
    expect(page).toContain("Members cannot link WhatsApp yet");
    expect(page).not.toContain("Invite the other");
  });
});

describe("the invite", () => {
  it("sends addresses only, and puts the new list in the cache", async () => {
    answer = { invited: ["c@x.test"], team: { ...TEAM, members: [] } };
    expect(await inviteTeam(["c@x.test"])).toEqual({ done: "Invited 1 member." });
    expect(sent).toEqual([[`${TEAM_PATH}/invites`, "POST", { emails: ["c@x.test"] }]]);
    expect(peek(TEAM_PATH)?.data).toMatchObject({ members: [] });
  });

  it("gives the reason of a refusal", async () => {
    [status, answer] = [409, { detail: "Members cannot link WhatsApp." }];
    expect(await inviteTeam(["c@x.test"])).toEqual({ error: "Members cannot link WhatsApp." });
  });

  it("from the chat drops the cached list, so an open page reads again", () => {
    put(TEAM_PATH, TEAM);
    announceAssistantWrite("whatsapp_team");
    expect(peek(TEAM_PATH)).toBeDefined();
    announceAssistantWrite("invite_to_whatsapp");
    expect(peek(TEAM_PATH)).toBeUndefined();
  });
});
