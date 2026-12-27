/**
 * When the first sign-in dialog shows (`welcomeSteps.ts`), when its step 2
 * is skipped (WS-62 CF-2), and the store that says it is open now.
 *
 * Mutation, seen to fail first: drop `!a.accessLoading`, and "never while
 * access resolves" fails. Return `a.chatFirst` from `skipsAppsStep`, and
 * "a desktop keeps step 2" fails.
 */
import { afterEach, describe, expect, it } from "vitest";

import {
  __resetWelcomeForTests,
  layoutQuestionOpen,
  offersTour,
  oneWelcome,
  setWelcomeOpen,
  skipsAppsStep,
  welcomeOpen,
  welcomeTitle,
  withoutWelcome,
} from "./welcomeSteps";

const BASE = { navOn: true, asking: true, reopened: false, step: "ask" as const, accessLoading: false };

afterEach(() => __resetWelcomeForTests());

describe("the first sign-in dialog", () => {
  it("shows when the member was never asked, or asks again, on step 1 or step 2", () => {
    expect(layoutQuestionOpen(BASE)).toBe(true);
    expect(layoutQuestionOpen({ ...BASE, step: "apps" })).toBe(true);
    expect(layoutQuestionOpen({ ...BASE, asking: false, reopened: true })).toBe(true);
  });

  it("never shows while access resolves, so step 2 never lists nothing", () => {
    expect(layoutQuestionOpen({ ...BASE, accessLoading: true })).toBe(false);
    expect(layoutQuestionOpen({ ...BASE, step: "apps", accessLoading: true })).toBe(false);
  });

  it("gives way to the invite step, and stays shut with the shell nav off", () => {
    expect(layoutQuestionOpen({ ...BASE, step: "invite" })).toBe(false);
    expect(layoutQuestionOpen({ ...BASE, navOn: false })).toBe(false);
    expect(layoutQuestionOpen({ ...BASE, asking: false })).toBe(false);
  });
});

describe("step 2 on a phone (WS-62 CF-2, chat_first_surface.md §4.7)", () => {
  it("a phone with the chat-first flag on skips the apps step", () => {
    expect(skipsAppsStep({ chatFirst: true, phone: true })).toBe(true);
  });

  it("a desktop keeps step 2, and so does a phone with the flag off", () => {
    expect(skipsAppsStep({ chatFirst: true, phone: false })).toBe(false);
    expect(skipsAppsStep({ chatFirst: false, phone: true })).toBe(false);
    expect(skipsAppsStep({ chatFirst: false, phone: false })).toBe(false);
  });
});

describe("Show me around in the one dialog (GD-5b)", () => {
  it("shows on the greeting of a first visit, with the guide on, and never before the founder's own step", () => {
    const on = { tourOn: true, greets: true, founderNext: false };
    expect(offersTour(on)).toBe(true);
    expect(offersTour({ ...on, tourOn: false })).toBe(false);
    expect(offersTour({ ...on, greets: false })).toBe(false);
    expect(offersTour({ ...on, founderNext: true })).toBe(false);
  });
});

describe("one welcome dialog (OB-4)", () => {
  it("needs the shell nav, My Day and the Get started card", () => {
    const on = { navOn: true, myDay: true, card: true };
    expect(oneWelcome(on)).toBe(true);
    for (const off of ["navOn", "myDay", "card"] as const) expect(oneWelcome({ ...on, [off]: false })).toBe(false);
  });

  it("a first visit skips the apps step on each screen, and Change my layout keeps it", () => {
    for (const phone of [true, false]) {
      expect(skipsAppsStep({ chatFirst: false, phone, one: true, again: false })).toBe(true);
      expect(skipsAppsStep({ chatFirst: false, phone, one: true, again: true })).toBe(false);
    }
  });

  it("greets by the company name, and by the product with no name", () => {
    expect(welcomeTitle(" Acme ", "Metorite")).toBe("Welcome to Acme");
    for (const none of [null, undefined, " "]) expect(welcomeTitle(none, "Metorite")).toBe("Welcome to Metorite");
  });
});

describe("the founder's mark leaves the address (OB-0)", () => {
  it("drops only the welcome mark, and keeps the path, the other marks and the hash", () => {
    expect(withoutWelcome("https://app.metorite.com/?welcome=new-org")).toBe("/");
    expect(withoutWelcome("https://app.metorite.com/projects?welcome=new-org&task=7#c1")).toBe("/projects?task=7#c1");
    expect(withoutWelcome("https://app.metorite.com/settings")).toBe("/settings");
  });
});

describe("the dialog says when it is open", () => {
  it("starts shut, and reports each change", () => {
    expect(welcomeOpen()).toBe(false);
    setWelcomeOpen(true);
    expect(welcomeOpen()).toBe(true);
    setWelcomeOpen(false);
    expect(welcomeOpen()).toBe(false);
  });

  it("THEME-1: the mode question holds it too, and it shuts only when both let go", () => {
    setWelcomeOpen(true, "mode");
    expect(welcomeOpen()).toBe(true);
    setWelcomeOpen(true);
    setWelcomeOpen(false);
    expect(welcomeOpen()).toBe(true);
    setWelcomeOpen(false, "mode");
    expect(welcomeOpen()).toBe(false);
  });
});
