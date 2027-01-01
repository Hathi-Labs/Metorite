// WS-59 WN-3 (`proactive_reach.md` §20.4). Mutations, each red here: read
// `available: false` as on, send more than the changed key, keep the old cache
// after a chat write, or let one switch of a row move the other.
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { readFileSync } from "node:fs";
import { resolve } from "node:path";

import { announceAssistantWrite } from "./assistantWrites";
import { bindIdentity, clearAll, peek, put, read } from "./dataCache";
import {
  GROUPS,
  LINK_PATH,
  MAX_LIMIT,
  SETTINGS_PATH,
  asSettings,
  fetchSettings,
  quietOk,
  removeLink,
  saveNudges,
  saveSettings,
  urgentOnlyIsDue,
  urgentOnlyPatch,
  withSwitch,
  type Channel,
  type GroupId,
  type NotificationSettings,
} from "./notificationSettings";

const BODY = {
  available: true,
  whatsapp: { linked: true, nudges: false },
  chosen: { channels: null, cap: null, quiet: null, brief: null, brief_at: null, hide: null },
  effective: {
    channels: Object.fromEntries(GROUPS.map((g) => [g.id, "both"])),
    cap: 3,
    quiet: { from: "18:00", to: "09:00" },
    brief: true,
    brief_at: "09:00",
    hide: false,
  },
};

const sent: { url: string; method: string; body: unknown }[] = [];
let status = 200;
let answer: unknown = BODY;

beforeEach(() => {
  clearAll();
  bindIdentity("ana@wn3.test", "org");
  sent.length = 0;
  status = 200;
  answer = BODY;
  vi.stubGlobal("fetch", async (url: string, init?: RequestInit) => {
    sent.push({ url, method: init?.method ?? "GET", body: init?.body ? JSON.parse(String(init.body)) : null });
    return new Response(status === 204 ? null : JSON.stringify(answer), { status });
  });
});
afterEach(() => vi.unstubAllGlobals());

describe("the read", () => {
  it("knows on, off and a shape that is not ours", async () => {
    expect(asSettings(BODY)?.available).toBe(true);
    expect(asSettings({ available: false })).toEqual({ available: false });
    expect(asSettings({ available: true })).toBeNull();
    status = 502;
    await expect(fetchSettings()).rejects.toThrow();
  });

  it("names the groups and the limit of the gateway", () => {
    const py = readFileSync(resolve(__dirname, "../../../../apps/services/gateway/gateway/reach/settings.py"), "utf-8");
    const block = py.slice(py.indexOf("\nGROUPS: dict"), py.indexOf("UNGROUPED = "));
    expect([...block.matchAll(/^ {4}"(\w+)": \(/gm)].map((m) => m[1])).toEqual(GROUPS.map((g) => g.id));
    expect(py).toMatch(new RegExp(`^MAX_CAP = ${MAX_LIMIT}$`, "m"));
  });
});

describe("one switch of a row", () => {
  it("moves its own side only", () => {
    expect(withSwitch("both", "whatsapp", false)).toBe("app");
    expect(withSwitch("app", "app", false)).toBe("none");
    expect(withSwitch("none", "whatsapp", true)).toBe("whatsapp");
    expect(withSwitch("whatsapp", "app", true)).toBe("both");
  });
});

describe("the offer to keep WhatsApp for urgent items only (WN-11)", () => {
  const state = (nudges: boolean, ready: boolean | undefined, picked: Partial<Record<GroupId, Channel>>) => ({
    ...BODY,
    app_ready: ready,
    whatsapp: { linked: true, nudges },
    effective: { ...BODY.effective, channels: { ...BODY.effective.channels, ...picked } },
  }) as unknown as NotificationSettings;
  const moved = urgentOnlyPatch(state(true, true, {})).channels!;

  it("saves the channel of each group, and no other key", () => {
    expect(urgentOnlyPatch(state(true, true, { approvals: "whatsapp", email: "whatsapp" }))).toEqual({
      channels: {
        email: "app", tasks: "app", calendar: "app", approvals: "both", crm: "app", knowledge: "app", connections: "app",
      },
    });
  });

  it("keeps each group that the member took off WhatsApp", () => {
    const own = state(true, true, { crm: "none", calendar: "app", approvals: "app", agents: "none" });
    expect(Object.keys(urgentOnlyPatch(own).channels!)).toEqual(["email", "tasks", "knowledge", "connections"]);
  });

  it("is due only with a yes, a ready app and a group that is not urgent on WhatsApp", () => {
    expect(urgentOnlyIsDue(state(true, true, {}))).toBe(true);
    expect(urgentOnlyIsDue(state(true, true, { ...moved, crm: "whatsapp" }))).toBe(true);
    expect(urgentOnlyIsDue(state(false, true, {}))).toBe(false);
    expect(urgentOnlyIsDue(state(true, false, {}))).toBe(false);
    expect(urgentOnlyIsDue(state(true, undefined, {}))).toBe(false);
    expect(urgentOnlyIsDue(state(true, true, moved))).toBe(false);
    expect(urgentOnlyIsDue(state(true, true, { ...moved, approvals: "whatsapp" }))).toBe(false);
    // With no urgent group on WhatsApp, nothing is left to keep there.
    expect(urgentOnlyIsDue(state(true, true, { approvals: "app", agents: "none" }))).toBe(false);
    expect(urgentOnlyIsDue(state(true, true, { approvals: "app" }))).toBe(true);
  });
});

describe("the save", () => {
  it("sends the one key, and puts the answer in the cache", async () => {
    expect(await saveSettings({ brief_at: "08:00" })).toBeNull();
    expect(sent).toEqual([{ url: SETTINGS_PATH, method: "PUT", body: { brief_at: "08:00" } }]);
    expect(peek(SETTINGS_PATH)?.data).toEqual(BODY);
  });

  it("wins over a read that left before it and lands after it", async () => {
    let land: (answer: unknown) => void = () => {};
    const late = read(SETTINGS_PATH, () => new Promise((done) => { land = done; }));
    await saveSettings({ cap: 1 });
    const saved = peek(SETTINGS_PATH)?.data;
    land({ old: true });
    await late;
    expect(saved).toBeDefined();
    expect(peek(SETTINGS_PATH)?.data).toEqual(saved);
  });

  it("gives the reason of a refusal, and keeps the cache", async () => {
    put(SETTINGS_PATH, BODY);
    status = 409;
    answer = { detail: "Link your phone first." };
    expect(await saveNudges(true)).toBe("Link your phone first.");
    status = 422;
    answer = { detail: [{ msg: "x" }] };
    expect(await saveSettings({ cap: 9 })).toBe("Not saved. Try again.");
    expect(peek(SETTINGS_PATH)?.data).toEqual(BODY);
  });

  it("removes one phone, and reads both again", async () => {
    put(SETTINGS_PATH, BODY);
    put(LINK_PATH, { status: 200, body: null });
    status = 204;
    expect(await removeLink("a/b")).toBeNull();
    expect(sent[0]).toMatchObject({ url: `${LINK_PATH}/a%2Fb`, method: "DELETE" });
    expect([peek(SETTINGS_PATH), peek(LINK_PATH)]).toEqual([undefined, undefined]);
  });

  it("refuses quiet hours with one time", () => {
    expect(quietOk({ from: "21:00", to: "21:00" })).toBe(false);
    expect(quietOk({ from: "", to: "08:00" })).toBe(false);
    expect(quietOk({ from: "21:00", to: "08:00" })).toBe(true);
  });
});

describe("a change from the chat", () => {
  it("drops the cached settings and links, so an open page reads again", () => {
    put(SETTINGS_PATH, BODY);
    put(LINK_PATH, { status: 200, body: null });
    announceAssistantWrite("reach_get_preferences");
    expect(peek(SETTINGS_PATH)).toBeDefined();
    announceAssistantWrite("reach_set_preferences");
    expect([peek(SETTINGS_PATH), peek(LINK_PATH)]).toEqual([undefined, undefined]);
  });
});
