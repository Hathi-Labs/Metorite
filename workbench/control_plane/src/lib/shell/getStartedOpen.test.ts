/** HLP-1: Help → Get started asks once, and the card is the one writer. */
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

import { reopen, type SetupStep } from "./getStartedModel";
import { OPEN_GET_STARTED, getStartedOffered, getStartedOfferedOnServer, getStartedRowDrawn, openGetStarted, takeGetStartedAsk } from "./getStartedOpen";

const step = (id: string, status: SetupStep["status"]): SetupStep => ({ id, app: "", status, done_at: null });
const HIDDEN = { hidden_at: "2026-11-02T10:00:00Z", done_seen_at: null, skipped: { invite_team: "2026-11-02T10:05:00Z" } };

afterEach(() => {
  vi.unstubAllEnvs();
  vi.unstubAllGlobals();
});

describe("the ask", () => {
  let target: EventTarget;
  beforeEach(() => {
    const held = new Map<string, string>();
    target = Object.assign(new EventTarget(), {
      location: { pathname: "/projects" },
      sessionStorage: {
        getItem: (k: string) => held.get(k) ?? null,
        setItem: (k: string, v: string) => void held.set(k, v),
        removeItem: (k: string) => void held.delete(k),
      },
    });
    vi.stubGlobal("window", target);
  });

  it("tells a card on screen, then goes to My Day, and is taken once", () => {
    const order: string[] = [];
    target.addEventListener(OPEN_GET_STARTED, () => order.push("event"));
    openGetStarted((href) => order.push(href));
    expect(order).toEqual(["event", "/"]);
    expect(takeGetStartedAsk()).toBe(true);
    expect(takeGetStartedAsk()).toBe(false);
  });

  it("lives through a full page load, and ends after a minute", async () => {
    openGetStarted(() => {});
    vi.resetModules();
    const fresh = await import("./getStartedOpen");
    expect(fresh.takeGetStartedAsk()).toBe(true);
    vi.useFakeTimers();
    openGetStarted(() => {});
    vi.advanceTimersByTime(60_000);
    expect(takeGetStartedAsk()).toBe(false);
    vi.useRealTimers();
  });

  it("makes no move when My Day is open", () => {
    Object.assign(target, { location: { pathname: "/" } });
    const go = vi.fn();
    openGetStarted(go);
    expect(go).not.toHaveBeenCalled();
    expect(takeGetStartedAsk()).toBe(true);
  });

  it("holds the ask in the page when the browser refuses the store", () => {
    Object.defineProperty(target, "sessionStorage", { get: () => { throw new Error("denied"); } });
    const seen: string[] = [];
    openGetStarted((href) => seen.push(href));
    expect(seen).toEqual(["/"]);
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

describe("the hide toast names the row only where each frame draws it", () => {
  it.each([
    ["1", "1", true],
    ["", "1", false],
    ["1", "", false],
  ])("shell bar %j and shell nav %j give %s", (bar, nav, want) => {
    vi.stubEnv("NEXT_PUBLIC_MY_DAY", "1");
    vi.stubEnv("NEXT_PUBLIC_GET_STARTED_CARD", "1");
    vi.stubEnv("NEXT_PUBLIC_SHELL_BAR", bar);
    vi.stubEnv("NEXT_PUBLIC_SHELL_NAV", nav);
    expect(getStartedRowDrawn()).toBe(want);
  });
});

describe("reopen", () => {
  it("clears hidden_at and keeps the skipped steps", () => {
    expect(reopen([step("connect_email", "open")], HIDDEN)).toEqual({ next: { ...HIDDEN, hidden_at: null }, said: false });
  });

  it.each([
    ["every step is done", [step("connect_email", "done")], HIDDEN],
    ["the member already read it, and no step is open", [step("connect_email", "done")], { ...HIDDEN, done_seen_at: "2026-11-03T10:00:00Z" }],
    ["every open step is skipped", [step("invite_team", "open")], HIDDEN],
  ])("says You're set up when %s", (_name, steps, pref) => {
    const got = reopen(steps, pref);
    expect(got.said).toBe(true);
    expect(got.next.done_seen_at).toBe(pref.done_seen_at);
  });

  it("shows a step that opened after You're set up, and never says You're set up over it", () => {
    const seen = { ...HIDDEN, done_seen_at: "2026-11-03T10:00:00Z" };
    expect(reopen([step("connect_email", "open")], seen)).toEqual({ next: { ...HIDDEN, hidden_at: null, done_seen_at: null }, said: false });
  });
});
