/**
 * No part of the chat sends a refused run again and again (task 6025).
 *
 * Production, 2026-12-10. One person was a member of no organization. The
 * gateway was up, and it answered each run with a 503. The chat read that as
 * an app update, held the send, saw `/api/health` say "up", and sent the run
 * again. Each refusal began a new wait at one second. One browser sent 269
 * runs in 15 minutes, and the person saw no reason.
 *
 * These tests run the REAL `sendMessage` of `useAgentChat` against a fake
 * gateway. On the code before the fix, the first test counts 40 runs and
 * more. Each `it` names its mutation.
 */
import { createElement } from "react";
import { renderToStaticMarkup } from "react-dom/server";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

import { useAgentChat } from "@/hooks/useAgentChat";
import { registerSender, retryHeldNow, setRecoveryDeps } from "@/lib/chatRecovery";
import { getSessionState } from "@/lib/chatStore";
import {
  FOLLOW_UP_OUTAGE_TRIES,
  followUpAfterOutage,
  followUpRetryState,
  owedAfterSteer,
  settleFollowUpAnswer,
} from "@/lib/chatSteer";

/** The most runs of one send: the member's own, and three by itself. */
const MOST = 4;

let n = 0;
let thread = "";
let runs = 0;
let waits: number[] = [];
let answer: () => Response;

/** The hook's `sendMessage`, from a server render. No effect runs there. */
function senderOf(threadId: string): ReturnType<typeof useAgentChat>["sendMessage"] {
  let api: ReturnType<typeof useAgentChat> | null = null;
  function Probe() {
    api = useAgentChat({ agentName: "orchestrator", threadId, mode: "copilot" });
    return null;
  }
  renderToStaticMarkup(createElement(Probe));
  return api!.sendMessage;
}

/** Let each send, wait and probe that can go on, go on. */
async function settle(): Promise<void> {
  for (let i = 0; i < 400; i++) await new Promise((r) => setImmediate(r));
}

const refusal = (status: number, code: string, headers: Record<string, string> = {}) => () =>
  new Response(JSON.stringify({ detail: "refused", code }), { status, headers });

const errorCards = () =>
  getSessionState(thread).messages.filter((m) => m.role === "system" && m.content.startsWith("__ERROR__"));

beforeEach(() => {
  thread = `t-retry-limit-${++n}`;
  runs = 0;
  waits = [];
  vi.stubGlobal("fetch", vi.fn(async (url: string) => {
    if (String(url) === "/api/agent/chat") {
      runs += 1;
      return answer();
    }
    return new Response("{}", { status: 200 });
  }));
  // The gateway is up, as it was in production. The clock does not wait. It
  // stops after 40 waits, so a loop with no end still ends this test.
  setRecoveryDeps({
    probe: async () => true,
    sleep: (ms) => {
      waits.push(ms);
      return waits.length > 40 ? new Promise<void>(() => {}) : Promise.resolve();
    },
  });
});

afterEach(() => {
  setRecoveryDeps(null);
  vi.unstubAllGlobals();
});

describe("a run that the gateway refuses with a 503, while it is up", () => {
  // Mutation: let `mayHold` return true, and this counts 40 runs and more.
  it("goes out by itself three times at the most, and then shows its card", async () => {
    answer = refusal(503, "db_busy", { "Retry-After": "3" });
    const send = senderOf(thread);
    registerSender(thread, send);
    await send("hello");
    await settle();
    expect(runs).toBe(MOST);
    // Nothing waits any more, and the member sees why, with Retry.
    expect(getSessionState(thread).outage).toBe(false);
    expect(getSessionState(thread).pendingSends).toEqual([]);
    expect(errorCards()).toHaveLength(1);
    // The member's own words stay in the thread, once.
    expect(getSessionState(thread).messages.filter((m) => m.role === "user").map((m) => m.content)).toEqual(["hello"]);
  });

  // Mutation: make each entry of `RESEND_WAITS_MS` 0, and the waits are equal.
  it("waits longer before each one", async () => {
    answer = refusal(503, "db_busy");
    const send = senderOf(thread);
    registerSender(thread, send);
    await send("hello");
    await settle();
    // Each round waits, then probes `/api/health` after one second.
    expect(waits).toEqual([1_000, 5_000, 1_000, 15_000, 1_000]);
  });

  // Mutation: drop `noteSend`, and the second message goes out once.
  it("gives a NEW message of the member its own tries", async () => {
    answer = refusal(503, "db_busy");
    const send = senderOf(thread);
    registerSender(thread, send);
    await send("hello");
    await settle();
    await send("are you there");
    await settle();
    expect(runs).toBe(2 * MOST);
  });

  it("stops at once when a later answer is final", async () => {
    let calls = 0;
    answer = () => (++calls === 1 ? refusal(503, "db_busy")() : refusal(403, "no_membership")());
    const send = senderOf(thread);
    registerSender(thread, send);
    await send("hello");
    await settle();
    expect(runs).toBe(2);
    await retryHeldNow(thread);
    expect(runs).toBe(2);
  });
});

describe("a run that the gateway refuses for good", () => {
  // Mutation: add 401 or 403 to `OUTAGE_STATUSES`, and this fails.
  it.each([
    [401, "unauthenticated"],
    [403, "no_membership"],
  ])("a %i never goes out by itself", async (status, code) => {
    answer = refusal(status, code);
    const send = senderOf(thread);
    registerSender(thread, send);
    await send("hello");
    await settle();
    expect(runs).toBe(1);
    expect(waits).toEqual([]);
    expect(getSessionState(thread).outage).toBe(false);
    expect(errorCards()).toHaveLength(1);
  });

  it("a 403 with a Retry-After never goes out by itself", async () => {
    answer = refusal(403, "no_membership", { "Retry-After": "1", "X-Refusal": "room_check" });
    const send = senderOf(thread);
    registerSender(thread, send);
    await send("hello");
    await settle();
    expect(runs).toBe(1);
  });
});

describe("the follow-up of a steer", () => {
  beforeEach(() => vi.useFakeTimers());
  afterEach(() => vi.useRealTimers());

  // Mutation: set `steerOwed` again at once, as before, and no wait is found.
  it("asks an app that is down three times, each after a longer wait", () => {
    owedAfterSteer(thread, getSessionState(thread).stopEpoch ?? 0);
    const seen: number[] = [];
    for (let i = 0; i < FOLLOW_UP_OUTAGE_TRIES; i++) {
      getSessionState(thread).steerOwed = false;
      expect(followUpAfterOutage(thread)).toBe("scheduled");
      expect(followUpRetryState(thread)?.waiting).toBe(true);
      const from = Date.now();
      vi.advanceTimersToNextTimer();
      seen.push(Date.now() - from);
      expect(getSessionState(thread).steerOwed).toBe(true);
    }
    expect(seen).toEqual([2_000, 4_000, 8_000]);
    expect(followUpAfterOutage(thread)).toBe("exhausted");
    expect(getSessionState(thread).steerOwed).toBe(false);
    expect(vi.getTimerCount()).toBe(0);
  });

  // A run that goes on for a while is no outage. Mutation: count an outage in
  // `tries`, and the first one here ends the follow-up.
  it("does not count the waits for a run that still goes on", () => {
    owedAfterSteer(thread, getSessionState(thread).stopEpoch ?? 0);
    for (let i = 0; i < 5; i++) settleFollowUpAnswer(thread, "run_in_flight");
    expect(followUpRetryState(thread)).toEqual({ tries: 5, waiting: true });
    for (let i = 0; i < FOLLOW_UP_OUTAGE_TRIES; i++) expect(followUpAfterOutage(thread)).toBe("scheduled");
    // The outages did not spend the tries of the run.
    expect(followUpRetryState(thread)).toEqual({ tries: 5, waiting: true });
    // An answer of the app starts the count of outages again.
    settleFollowUpAnswer(thread, "run_in_flight");
    expect(followUpAfterOutage(thread)).toBe("scheduled");
  });
});
