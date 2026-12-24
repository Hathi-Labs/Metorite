/** HLP-1: Help → Get started asks once, and the card is the one writer. */
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

import { reopen, type SetupStep } from "./getStartedModel";
import { OPEN_GET_STARTED, getStartedOffered, getStartedOfferedOnServer, openGetStarted, takeGetStartedAsk } from "./getStartedOpen";

const step = (id: string, status: SetupStep["status"]): SetupStep => ({ id, app: "", status, done_at: null });
const HIDDEN = { hidden_at: "2026-11-02T10:00:00Z", done_seen_at: null, skipped: { invite_team: "2026-11-02T10:05:00Z" } };

afterEach(() => {
  vi.unstubAllEnvs();
  vi.unstubAllGlobals();
});

describe("the ask", () => {
  let target: EventTarget;
  beforeEach(() => {
    target = new EventTarget();
    vi.stubGlobal("window", target);
    takeGetStartedAsk();
  });

  it("tells a card on screen, then goes to My Day, and is taken once", () => {
    const order: string[] = [];
    target.addEventListener(OPEN_GET_STARTED, () => order.push("event"));
    openGetStarted((href) => order.push(href));
    expect(order).toEqual(["event", "/"]);
    expect(takeGetStartedAsk()).toBe(true);
    expect(takeGetStartedAsk()).toBe(false);
  });

  it("is already set when the event fires, so a card on screen can take it", () => {
    let taken = false;
    target.addEventListener(OPEN_GET_STARTED, () => (taken = takeGetStartedAsk()));
    openGetStarted(() => {});
    expect(taken).toBe(true);
  });
});

describe("the switch of the row", () => {
  it.each([
    ["1", "1", true],
    ["1", "", false],
    ["", "1", false],
    ["", "", false],
  ])("My Day %j and the card %j give %s", (myDay, card, want) => {
    vi.stubEnv("NEXT_PUBLIC_MY_DAY", myDay);
    vi.stubEnv("NEXT_PUBLIC_GET_STARTED_CARD", card);
    expect(getStartedOffered()).toBe(want);
    expect(getStartedOfferedOnServer()).toBe(want);
  });
});

describe("reopen", () => {
  it("clears hidden_at and keeps the skipped steps", () => {
    expect(reopen([step("connect_email", "open")], HIDDEN)).toEqual({ next: { ...HIDDEN, hidden_at: null }, said: false });
  });

  it.each([
    ["every step is done", [step("connect_email", "done")], HIDDEN],
    ["the member already read You're set up", [step("connect_email", "open")], { ...HIDDEN, done_seen_at: "2026-11-03T10:00:00Z" }],
    ["every open step is skipped", [step("invite_team", "open")], HIDDEN],
  ])("says You're set up when %s", (_name, steps, pref) => {
    expect(reopen(steps, pref).said).toBe(true);
  });
});
