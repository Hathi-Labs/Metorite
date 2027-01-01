/**
 * `releaseLoading` — a loop that gives up its stream gives up the loading
 * state it took, and only that loop (WS-51 S1, `chat_run_continuity.md` §4
 * S1 item 5).
 *
 * The defect: `useAgentChat`'s reattach loop is aborted on unmount, and its
 * catch and finally write nothing once cancelled. `isLoading` stayed true with
 * a dead controller in a store that outlives the component. The nav's run
 * badge then counted a run this tab no longer watched, until a reload.
 */

import { readFileSync } from "node:fs";
import { fileURLToPath } from "node:url";

import { describe, expect, it, vi } from "vitest";

import {
  clearCardLog,
  dispatchRun,
  getActiveSessionIds,
  getCardLog,
  noteCardEvent,
  paceSession,
  REDRAW_PACE_MS,
  subscribeSession,
  getSessionAgent,
  getSessionState,
  releaseLoading,
  setSessionAgent,
  setSessionState,
} from "./chatStore";

describe("releaseLoading", () => {
  it("clears the loading state of the loop that owns it", () => {
    const ctrl = new AbortController();
    setSessionState("own", (p) => ({ ...p, isLoading: true, abortController: ctrl }));
    expect(getActiveSessionIds().has("own")).toBe(true);

    ctrl.abort();
    expect(releaseLoading("own", ctrl)).toBe(true);
    expect(getSessionState("own").isLoading).toBe(false);
    expect(getSessionState("own").abortController).toBeNull();
    expect(getActiveSessionIds().has("own")).toBe(false);
  });

  it("leaves a newer loop's loading state alone", () => {
    const old = new AbortController();
    const newer = new AbortController();
    setSessionState("newer", (p) => ({ ...p, isLoading: true, abortController: newer }));
    expect(releaseLoading("newer", old)).toBe(false);
    expect(getSessionState("newer").isLoading).toBe(true);
    expect(getSessionState("newer").abortController).toBe(newer);
  });

  it("does nothing to an idle session", () => {
    const ctrl = new AbortController();
    setSessionState("idle", (p) => ({ ...p, isLoading: false, abortController: ctrl }));
    expect(releaseLoading("idle", ctrl)).toBe(false);
    expect(releaseLoading("never-seen", ctrl)).toBe(false);
  });
});

describe("the reattach loop releases on every exit that streams nothing", () => {
  const hook = readFileSync(
    fileURLToPath(new URL("../hooks/useAgentChat.ts", import.meta.url)),
    "utf8",
  );

  it("the unmount cleanup releases after it aborts", () => {
    expect(hook).toMatch(
      /cancelled = true;\s*abortCtrl\.abort\(\);[\s\S]{0,300}?releaseLoading\(threadId, abortCtrl\);\s*\};/,
    );
  });

  it("a steered (202) or refused reconnect releases before it returns", () => {
    expect(hook).toMatch(/res\.status === 202\) \{ releaseLoading\(threadId, abortCtrl\); return; \}/);
    expect(hook).toMatch(/!res\.ok \|\| !res\.body\) \{ releaseLoading\(threadId, abortCtrl\); return; \}/);
  });
});

describe("the cards of the run in flight (CI regression of #1171)", () => {
  it("keeps only card events, in order, and a clear forgets them", () => {
    noteCardEvent("t-cards", "confirmation_requested", { request_id: "r1" });
    noteCardEvent("t-cards", "frontend_tool", { name: "x" });
    noteCardEvent("t-cards", "artifact_created", { path: "a" });
    noteCardEvent("t-cards", "confirmation_resolved", { request_id: "r1", answer: "APPROVE" });
    expect(getCardLog("t-cards").map((e) => e.name)).toEqual(["confirmation_requested", "confirmation_resolved"]);
    expect(getCardLog("other")).toEqual([]);
    clearCardLog("t-cards");
    expect(getCardLog("t-cards")).toEqual([]);
  });

  it("the stream loops note each card, and a send, a done and a Stop clear the log", () => {
    const hook = readFileSync(fileURLToPath(new URL("../hooks/useAgentChat.ts", import.meta.url)), "utf8");
    expect(hook.match(/noteCardEvent\(threadId, evtName, evt\.value \?\? evt\.data, place\)/g)?.length).toBe(2);
    expect(hook.match(/clearCardLog\(threadId\)/g)?.length).toBeGreaterThanOrEqual(4);
    const chat = readFileSync(fileURLToPath(new URL("../components/AgentChat.tsx", import.meta.url)), "utf8");
    expect(chat).toContain("for (const c of planCardRedraw(getCardLog(sessionId))) {");
    // A refused answer of a redrawn card never steers the run (review of #1171).
    expect(chat.match(/!redrawnRef\.current\.all\.has\(/g)?.length).toBe(2);
    expect(chat.match(/noteCardAnswered\(sessionId,/g)?.length).toBe(5);
  });
});

describe("the agent of a session", () => {
  it("records the agent a hook streams", () => {
    setSessionAgent("s1", "task-manager");
    expect(getSessionAgent("s1")).toBe("task-manager");
    setSessionAgent("s1", "");
    expect(getSessionAgent("s1")).toBe("task-manager");
    expect(getSessionAgent("s2")).toBeUndefined();
  });
});

describe("a stream draws the chat at a pace (tasks 6032 and 7386)", () => {
  const heard = (id: string) => {
    let n = 0;
    const stop = subscribeSession(id, () => { n += 1; });
    return { count: () => n, stop };
  };
  const write = (id: string, times: number) => {
    for (let i = 0; i < times; i += 1) setSessionState(id, (p) => ({ ...p, lastEventId: `e${i}` }));
  };

  it("many writes give one redraw in each pace, and the store is always up to date", () => {
    vi.useFakeTimers();
    try {
      const h = heard("pace-1");
      const release = paceSession("pace-1");
      write("pace-1", 2000);
      expect(h.count()).toBe(0);
      expect(getSessionState("pace-1").lastEventId).toBe("e1999");
      vi.advanceTimersByTime(REDRAW_PACE_MS);
      expect(h.count()).toBe(1);
      write("pace-1", 2000);
      vi.advanceTimersByTime(REDRAW_PACE_MS);
      expect(h.count()).toBe(2);
      release();
      h.stop();
    } finally { vi.useRealTimers(); }
  });

  it("a new phase of the run and each other field draw at once, and they take the waiting redraw with them", () => {
    vi.useFakeTimers();
    try {
      const h = heard("pace-5");
      dispatchRun("pace-5", { type: "remount", at: 1, streamOpen: false });
      const release = paceSession("pace-5");
      const before = h.count();
      write("pace-5", 3);
      expect(h.count()).toBe(before);
      const phase = getSessionState("pace-5").run?.phase;
      dispatchRun("pace-5", { type: "send", at: 2, messageId: "m" });
      expect(getSessionState("pace-5").run?.phase).not.toBe(phase);
      expect(h.count()).toBe(before + 1);
      setSessionState("pace-5", (p) => ({ ...p, error: "no" }));
      expect(h.count()).toBe(before + 2);
      vi.advanceTimersByTime(REDRAW_PACE_MS * 2);
      expect(h.count()).toBe(before + 2);
      release();
      expect(h.count()).toBe(before + 2);
      h.stop();
    } finally { vi.useRealTimers(); }
  });

  it("the release draws what waits at once, and each later write draws at once", () => {
    vi.useFakeTimers();
    try {
      const h = heard("pace-2");
      const release = paceSession("pace-2");
      write("pace-2", 3);
      release();
      expect(h.count()).toBe(1);
      write("pace-2", 3);
      expect(h.count()).toBe(4);
      vi.advanceTimersByTime(REDRAW_PACE_MS * 2);
      expect(h.count()).toBe(4);
      h.stop();
    } finally { vi.useRealTimers(); }
  });

  it("two loops on one chat: the pace ends with the last one, and another chat has none", () => {
    vi.useFakeTimers();
    try {
      const h = heard("pace-3");
      const other = heard("pace-4");
      const first = paceSession("pace-3");
      const second = paceSession("pace-3");
      first();
      first();
      write("pace-3", 5);
      write("pace-4", 5);
      expect(h.count()).toBe(0);
      expect(other.count()).toBe(5);
      second();
      expect(h.count()).toBe(1);
      h.stop();
      other.stop();
    } finally { vi.useRealTimers(); }
  });

  it("the text keeps coming while the pieces never pause", () => {
    // A timer that starts again at each piece would hide the text until the end.
    vi.useFakeTimers();
    try {
      const drawn: number[] = [];
      const off = subscribeSession("pace-7", () => drawn.push(Date.now()));
      const release = paceSession("pace-7");
      for (let i = 0; i < 100; i += 1) {
        setSessionState("pace-7", (prev) => ({ ...prev, messages: [...prev.messages] }));
        vi.advanceTimersByTime(10);
      }
      const gaps = drawn.slice(1).map((at, i) => at - drawn[i]);
      expect(drawn.length).toBeGreaterThanOrEqual(10);
      expect(drawn.length).toBeLessThanOrEqual(25);
      expect(Math.max(...gaps)).toBeLessThanOrEqual(100);
      release();
      off();
    } finally {
      vi.useRealTimers();
    }
  });

  it("the one reader of both stream loops holds the pace, and gives it back on each exit", () => {
    const src = readFileSync(fileURLToPath(new URL("../hooks/useAgentChat.ts", import.meta.url)), "utf8");
    const from = src.indexOf("async function* readSSEEvents(");
    const reader = src.slice(from, src.indexOf("\n}\n", from));
    expect(reader).toMatch(/const releasePace = paceSession\(threadId\);\s+try \{\s+while \(true\)/);
    expect(reader).toMatch(/\} finally \{\s+releasePace\(\);\s+\}$/);
    expect(src.match(/for await \(const evt of readSSEEvents\(/g)).toHaveLength(2);
    expect(src.match(/paceSession\(/g)).toHaveLength(1);
    expect(src.match(/releasePace\(\)/g)).toHaveLength(1);
  });
});
