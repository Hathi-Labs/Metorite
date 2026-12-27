/**
 * WS-OB OB-10 (`onboarding.md` §12.2): the three first asks of a new member.
 * `e2e/first-asks.spec.ts` sees them in a browser.
 */
import { describe, expect, it } from "vitest";

import { NO_ACCESS, type Access } from "@/lib/access";
import { starterPills, type StarterCard } from "@/lib/starterPills";

import { FIRST_ASKS, GENERAL_ASKS, asksShowOnMyDay, asksState, firstAskPills, firstAsksFor } from "./firstAsksModel";
import { PRESET_IDS } from "./presets";

const holds = (...features: string[]): Access => ({ ...NO_ACCESS, authenticated: true, is_active: true, features });
const ALL = holds("projects", "tasks", "people", "approvals", "crm", "email", "chat");
const words = (s: string) => s.trim().split(/\s+/).length;
const EVERY = [...Object.values(FIRST_ASKS).flat(), ...GENERAL_ASKS];

describe("the table of first asks (OB-10)", () => {
  it.each(PRESET_IDS)("%s shows its own three asks, each a different one", (id) => {
    const asks = firstAsksFor(id, ALL);
    expect(asks).toEqual(FIRST_ASKS[id]);
    expect(asks).toHaveLength(3);
    expect(new Set(asks.map((a) => a.label)).size).toBe(3);
  });

  it.each(PRESET_IDS)("%s still shows three asks to a member who holds only the chat", (id) => {
    const asks = firstAsksFor(id, holds("chat"));
    expect(asks).toHaveLength(3);
    expect(new Set(asks.map((a) => a.label)).size).toBe(3);
    expect(asks.filter((a) => a.app)).toEqual([]);
  });

  it("takes out only the ask whose app the member cannot open", () => {
    const labels = firstAsksFor("sales-manager", holds("chat", "projects")).map((a) => a.label);
    expect(labels).toEqual(["Plan my customer calls", "Write a follow-up to a customer", GENERAL_ASKS[0].label]);
  });

  it("keeps each ask short, and never asks for something a new company must connect first", () => {
    for (const a of EVERY) {
      expect(words(a.label), a.label).toBeLessThanOrEqual(8);
      expect(a.label, a.label).not.toMatch(/…|\.\.\./);
      expect(`${a.label} ${a.message}`, a.label).not.toMatch(/\b(e-?mails?|mailbox|inbox|calendar|meetings?|whatsapp|slack)\b/i);
    }
  });

  it("an ask that reads work says what to do when there is none", () => {
    for (const a of EVERY.filter((x) => /deals|behind|due for me|work on first|open tasks/.test(x.message))) {
      expect(a.message, a.label).toMatch(/If (I|we) have n/);
    }
  });
});

describe("who may see the asks (OB-10)", () => {
  const IN = { on: true, accessLoading: false, shellLoading: false, shellEnabled: true, answered: "answered" as const };

  it("a member who answered, or who skipped", () => {
    expect(asksState(IN)).toBe("ready");
    expect(asksState({ ...IN, answered: "skipped" })).toBe("ready");
  });

  it("never a member who was not asked, and never with the flag off or no layout", () => {
    expect(asksState({ ...IN, answered: null })).toBe("off");
    expect(asksState({ ...IN, answered: undefined })).toBe("off");
    expect(asksState({ ...IN, shellEnabled: false })).toBe("off");
    expect(asksState({ ...IN, on: false, shellLoading: true })).toBe("off");
  });

  it("waits for each read, so no list changes under the cursor", () => {
    expect(asksState({ ...IN, shellLoading: true, answered: undefined })).toBe("waiting");
    expect(asksState({ ...IN, accessLoading: true })).toBe("waiting");
  });
});

const CARD: StarterCard = { app: "tasks", kind: "due_today", group: "now", title: "Send the contract" };

describe("the empty chat (OB-10)", () => {
  const fallback = firstAskPills("founder", ALL);

  it("shows the asks when the feed gives no pill, and a click sends the longer message", () => {
    const pills = starterPills({ chatFirst: true, cards: [], fallback });
    expect(pills.map((p) => p.label)).toEqual(FIRST_ASKS.founder.map((a) => a.label));
    expect(pills.map((p) => p.message)).toEqual(FIRST_ASKS.founder.map((a) => a.message));
  });

  it("gives way to the pills of the feed", () => {
    const pills = starterPills({ chatFirst: true, cards: [CARD], fallback });
    expect(pills.map((p) => p.label)).toEqual(["Finish “Send the contract” today"]);
  });
});

describe("the asks on My Day (OB-10)", () => {
  const NEW = { ready: true, firstMessageAt: null, retiredHere: false, hasChats: false, welcomeOpen: false, assistantOpen: false, cards: null };

  it("show to a member who never wrote, with the feed off, empty, or with nothing to act on", () => {
    expect(asksShowOnMyDay(NEW)).toBe(true);
    expect(asksShowOnMyDay({ ...NEW, cards: [] })).toBe(true);
    expect(asksShowOnMyDay({ ...NEW, cards: [{ ...CARD, group: "fyi" }] })).toBe(true);
  });

  it.each([
    ["the asks are not ready", { ready: false }],
    ["the layout has not answered", { firstMessageAt: undefined }],
    ["the member wrote before", { firstMessageAt: "2026-12-24T10:00:00Z" }],
    ["this page knows that the member wrote", { retiredHere: true }],
    ["the chat list has not answered", { hasChats: null }],
    ["an older chat holds a message", { hasChats: true }],
    ["the welcome dialog is open", { welcomeOpen: true }],
    ["the chat is open, with the same asks", { assistantOpen: true }],
    ["the feed has not answered", { cards: undefined }],
    ["a feed card needs an act", { cards: [CARD] }],
  ])("stay away when %s", (_why, over) => {
    expect(asksShowOnMyDay({ ...NEW, ...over })).toBe(false);
  });
});
