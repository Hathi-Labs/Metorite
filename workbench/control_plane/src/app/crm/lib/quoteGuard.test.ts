/**
 * The way out of a quote with unsaved lines (CRX 10g-2, task 7295).
 *
 * Mutation, run by hand: drop `mayLeaveQuote` from `pushView`, and "asks before a move
 * that leaves the deal" fails.
 */
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

import { answerLeave, askToLeave, mountQuestion, onUnsaved } from "@/lib/accountQuestion";

import { pushOnPlainClick, pushView, replaceView } from "./history";
import { holdQuote, leavesQuote, mayLeaveQuote, releaseQuote } from "./quoteGuard";

const fake = () => {
  const hrefs: string[] = [];
  const add = (_: unknown, __: string, href: string) => void hrefs.push(href);
  return { hrefs, pushState: add, replaceState: add } as never as { hrefs: string[] } & Parameters<typeof pushView>[1];
};
let answer = true;
const confirm = vi.fn(() => answer);

beforeEach(() => {
  answer = true;
  confirm.mockClear();
  vi.stubGlobal("window", { confirm });
});
afterEach(() => {
  releaseQuote();
  vi.unstubAllGlobals();
});

describe("the guard of a quote", () => {
  it("asks nothing while no quote holds unsaved lines", () => {
    const history = fake();
    pushView("/crm?tab=leads", history);
    replaceView("/crm", history);
    expect(history.hrefs).toEqual(["/crm?tab=leads", "/crm"]);
    expect(confirm).not.toHaveBeenCalled();
  });

  it("asks before a move that leaves the deal, and a no changes nothing", () => {
    holdQuote("d1");
    answer = false;
    const history = fake();
    for (const href of ["/crm?tab=deals", "/crm?tab=deals&deal=d2", "/crm?tab=deals&lead=d1", "/tasks?deal=d1"]) {
      pushView(href, history);
      replaceView(href, history);
    }
    expect(history.hrefs).toEqual([]);
    expect(confirm).toHaveBeenCalledTimes(8);
  });

  it("lets the deal change its tab with no question", () => {
    holdQuote("d1");
    const history = fake();
    replaceView("/crm?tab=deals&deal=d1&record=timeline", history);
    expect(history.hrefs).toHaveLength(1);
    expect(confirm).not.toHaveBeenCalled();
  });

  it("asks once: a yes covers the move that follows", () => {
    holdQuote("d1");
    expect(mayLeaveQuote("/crm")).toBe(true);
    pushView("/crm", fake());
    expect(confirm).toHaveBeenCalledTimes(1);
  });

  it("asks nothing for a link, because useLeaveGuard asked", () => {
    holdQuote("d1");
    const history = fake();
    pushOnPlainClick(
      { button: 0, metaKey: false, ctrlKey: false, shiftKey: false, altKey: false, defaultPrevented: false, preventDefault() {} } as never,
      "/crm?tab=deals",
      history,
    );
    expect(history.hrefs).toEqual(["/crm?tab=deals"]);
    expect(confirm).not.toHaveBeenCalled();
  });

  it("releases only the deal that holds it", () => {
    holdQuote("d1");
    releaseQuote("d2");
    expect(leavesQuote("/crm")).toBe(true);
    releaseQuote("d1");
    expect(leavesQuote("/crm")).toBe(false);
  });
});

describe("the ask before a change of account", () => {
  it("stops at a no, and goes on after a throw", async () => {
    const unmount = mountQuestion();
    const stops = [onUnsaved(() => { throw new Error("broken form"); }), onUnsaved(() => true)];
    const asked = askToLeave();
    answerLeave(false);
    expect(await asked).toBe(false);
    stops[1]();
    expect(await askToLeave()).toBe(true);
    stops[0]();
    unmount();
  });
});
