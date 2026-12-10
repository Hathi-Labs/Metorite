/**
 * The ONE poller of `/api/chat/active-sessions` (WS-51 S1,
 * `chat_run_continuity.md` §4 S1).
 *
 * Before S1, each of five surfaces ran its own 5 s loop, so one tab sent up
 * to five identical requests every 5 s. This file holds the loop to one fetch
 * per tick for any number of subscribers, to a slower tick in a hidden tab,
 * and to no tick at all once nobody listens. It also sweeps the tree, so a
 * sixth surface cannot start a loop of its own.
 */

import { readdirSync, readFileSync, statSync } from "node:fs";
import { join, relative } from "node:path";
import { fileURLToPath } from "node:url";

import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

import {
  AGAIN_GAP_MS,
  HIDDEN_MS,
  LAST_STEP_MAX,
  VISIBLE_MS,
  _resetLiveRunsForTests,
  getLiveRuns,
  liveRunsDegradedAt,
  pollIntervalMs,
  refreshLiveRuns,
  subscribeLiveRuns,
  subscribeLiveRunsPolls,
} from "./liveRuns";
import { RUNS_PARTIAL_HEADER } from "./activeSessionsPath";
import { bindIdentity } from "./dataCache";

type FakeDoc = EventTarget & { visibilityState: "visible" | "hidden" };

let doc: FakeDoc;
let fetchMock: ReturnType<typeof vi.fn>;
let payload: unknown[] = [];

/** Let the awaited fetch and json() settle. */
async function flush(): Promise<void> {
  for (let i = 0; i < 5; i++) await Promise.resolve();
}

function setHidden(hidden: boolean): void {
  doc.visibilityState = hidden ? "hidden" : "visible";
  doc.dispatchEvent(new Event("visibilitychange"));
}

beforeEach(() => {
  vi.useFakeTimers();
  doc = Object.assign(new EventTarget(), { visibilityState: "visible" as const }) as FakeDoc;
  vi.stubGlobal("document", doc);
  payload = [];
  fetchMock = vi.fn(async () => ({ ok: true, json: async () => payload }));
  vi.stubGlobal("fetch", fetchMock);
  _resetLiveRunsForTests();
});

afterEach(() => {
  _resetLiveRunsForTests();
  vi.unstubAllGlobals();
  vi.useRealTimers();
});

describe("one poller for the whole app", () => {
  it("sends ONE request per tick for any number of subscribers", async () => {
    const offs = Array.from({ length: 5 }, () => subscribeLiveRuns(() => {}));
    await flush();
    expect(fetchMock).toHaveBeenCalledTimes(1);

    await vi.advanceTimersByTimeAsync(VISIBLE_MS);
    await flush();
    expect(fetchMock).toHaveBeenCalledTimes(2);

    await vi.advanceTimersByTimeAsync(VISIBLE_MS * 3);
    await flush();
    expect(fetchMock).toHaveBeenCalledTimes(5);
    offs.forEach((off) => off());
  });

  it("a late subscriber reads the last list and starts no request", async () => {
    payload = [{ threadId: "t1", agentName: "orchestrator" }];
    const a = subscribeLiveRuns(() => {});
    await flush();
    expect(fetchMock).toHaveBeenCalledTimes(1);
    const b = subscribeLiveRuns(() => {});
    const c = subscribeLiveRuns(() => {});
    await flush();
    expect(fetchMock).toHaveBeenCalledTimes(1);
    expect(getLiveRuns().map((r) => r.threadId)).toEqual(["t1"]);
    [a, b, c].forEach((off) => off());
  });

  it("starts no second request while one is in flight", async () => {
    let release: (v: unknown) => void = () => {};
    fetchMock.mockImplementationOnce(
      () => new Promise((resolve) => { release = resolve; }),
    );
    const off = subscribeLiveRuns(() => {});
    await flush();
    expect(fetchMock).toHaveBeenCalledTimes(1);
    // The tab hides and shows again while the first request hangs.
    setHidden(true);
    setHidden(false);
    await flush();
    expect(fetchMock).toHaveBeenCalledTimes(1);
    release({ ok: true, json: async () => [] });
    await flush();
    off();
  });

  it("tells every subscriber, and keeps one list reference while unchanged", async () => {
    payload = [{ threadId: "t1", agentName: "orchestrator", title: "A" }];
    const seen: number[] = [0, 0, 0];
    const offs = seen.map((_, i) => subscribeLiveRuns(() => { seen[i] += 1; }));
    await flush();
    expect(seen).toEqual([1, 1, 1]);
    const first = getLiveRuns();
    expect(first.map((r) => r.threadId)).toEqual(["t1"]);

    await vi.advanceTimersByTimeAsync(VISIBLE_MS);
    await flush();
    expect(seen).toEqual([1, 1, 1]);
    expect(getLiveRuns()).toBe(first);
    offs.forEach((off) => off());
  });

  it("stops polling when the last subscriber leaves", async () => {
    const a = subscribeLiveRuns(() => {});
    const b = subscribeLiveRuns(() => {});
    await flush();
    a();
    b();
    await vi.advanceTimersByTimeAsync(HIDDEN_MS * 2);
    await flush();
    expect(fetchMock).toHaveBeenCalledTimes(1);
  });

  it("names an agentless run 'unknown' and drops a row with no thread", async () => {
    payload = [{ threadId: "t1" }, { agentName: "x" }, null];
    const off = subscribeLiveRuns(() => {});
    await flush();
    expect(getLiveRuns()).toEqual([
      {
        threadId: "t1", agentName: "unknown", title: null, startedAt: null,
        state: "running", askKind: null, lastStep: null,
      },
    ]);
    off();
  });

  // WS-51 S5. An outage must never read as "every run ended".
  // Task 6025: a person with no organization got 403 here 340 times in 15
  // minutes. Mutation: drop the `_refused` arm of `_poll`, and this fails.
  it.each([401, 403])("stops after a %i, and the next ask starts it again", async (status) => {
    fetchMock.mockImplementation(async () => ({ ok: false, status, json: async () => ({}) }));
    const off = subscribeLiveRuns(() => {});
    await flush();
    expect(fetchMock).toHaveBeenCalledTimes(1);
    await vi.advanceTimersByTimeAsync(10 * 60_000);
    expect(fetchMock).toHaveBeenCalledTimes(1);
    // A tab that hides asks nothing. A chat that opens asks once.
    setHidden(true);
    await vi.advanceTimersByTimeAsync(10 * HIDDEN_MS);
    expect(fetchMock).toHaveBeenCalledTimes(1);
    refreshLiveRuns();
    await flush();
    expect(fetchMock).toHaveBeenCalledTimes(2);
    // The answer is good again, so the loop goes on.
    fetchMock.mockImplementation(async () => ({ ok: true, status: 200, json: async () => [] }));
    setHidden(false);
    await flush();
    await vi.advanceTimersByTimeAsync(3 * VISIBLE_MS);
    expect(fetchMock.mock.calls.length).toBeGreaterThanOrEqual(5);
    off();
  });

  it("asks again for another member after a refusal", async () => {
    fetchMock.mockImplementation(async () => ({ ok: false, status: 403, json: async () => ({}) }));
    const off = subscribeLiveRuns(() => {});
    await flush();
    expect(fetchMock).toHaveBeenCalledTimes(1);
    bindIdentity("first@example.com", "org-a");
    await flush();
    const asked = fetchMock.mock.calls.length;
    bindIdentity("second@example.com", "org-b");
    await flush();
    expect(fetchMock.mock.calls.length).toBeGreaterThan(asked);
    off();
  });

  it("keeps the last list on a partial answer, a failed answer and a throw, and records the outage", async () => {
    payload = [{ threadId: "t1", agentName: "orchestrator" }, { threadId: "t2", agentName: "orchestrator" }];
    const off = subscribeLiveRuns(() => {});
    await flush();
    expect(getLiveRuns()).toHaveLength(2);
    expect(liveRunsDegradedAt()).toBe(0);

    // The gateway or the BFF marks the list partial.
    fetchMock.mockImplementationOnce(async () => ({
      ok: true,
      headers: new Headers({ [RUNS_PARTIAL_HEADER]: "1" }),
      json: async () => [],
    }));
    await vi.advanceTimersByTimeAsync(VISIBLE_MS);
    await flush();
    expect(getLiveRuns()).toHaveLength(2);
    expect(liveRunsDegradedAt()).toBeGreaterThan(0);

    fetchMock.mockImplementationOnce(async () => ({ ok: false, json: async () => [] }));
    await vi.advanceTimersByTimeAsync(VISIBLE_MS);
    await flush();
    expect(getLiveRuns()).toHaveLength(2);

    fetchMock.mockImplementationOnce(async () => {
      throw new Error("offline");
    });
    await vi.advanceTimersByTimeAsync(VISIBLE_MS);
    await flush();
    expect(getLiveRuns()).toHaveLength(2);

    // A complete answer is published.
    payload = [{ threadId: "t1", agentName: "orchestrator" }];
    await vi.advanceTimersByTimeAsync(VISIBLE_MS);
    await flush();
    expect(getLiveRuns().map((r) => r.threadId)).toEqual(["t1"]);
    off();
  });

  // WS-51 S2. Mutation: map every row to `running`, and this fails.
  it("carries the server's needs_input and the card's kind", async () => {
    payload = [
      { threadId: "t1", agentName: "orchestrator", state: "needs_input", askKind: "confirmation" },
      { threadId: "t2", agentName: "orchestrator", state: "anything-else" },
    ];
    const off = subscribeLiveRuns(() => {});
    await flush();
    expect(getLiveRuns().map((r) => [r.threadId, r.state, r.askKind])).toEqual([
      ["t1", "needs_input", "confirmation"],
      ["t2", "running", null],
    ]);
    off();
  });

  // Mutation: drop the state from the publish key, and this fails.
  it("a run that starts to need the member is published again", async () => {
    payload = [{ threadId: "t1", agentName: "orchestrator", state: "running" }];
    let calls = 0;
    const off = subscribeLiveRuns(() => { calls += 1; });
    await flush();
    const before = calls;
    payload = [{ threadId: "t1", agentName: "orchestrator", state: "needs_input" }];
    await vi.advanceTimersByTimeAsync(VISIBLE_MS);
    await flush();
    expect(calls).toBeGreaterThan(before);
    expect(getLiveRuns()[0].state).toBe("needs_input");
    off();
  });

  // WS-51 S3. Mutation: drop the step from the publish key, and this fails.
  it("carries the run's step, capped, and publishes a new step", async () => {
    payload = [{ threadId: "t1", agentName: "orchestrator", lastStep: "Search  tasks" }];
    let calls = 0;
    const off = subscribeLiveRuns(() => { calls += 1; });
    await flush();
    expect(getLiveRuns()[0].lastStep).toBe("Search tasks");
    const before = calls;
    payload = [{ threadId: "t1", agentName: "orchestrator", lastStep: "x".repeat(200) }];
    await vi.advanceTimersByTimeAsync(VISIBLE_MS);
    await flush();
    expect(calls).toBeGreaterThan(before);
    const step = getLiveRuns()[0].lastStep ?? "";
    expect(step.length).toBe(LAST_STEP_MAX);
    expect(step.endsWith("…")).toBe(true);
    off();
  });

  it("keeps no step that is not text", async () => {
    payload = [{ threadId: "t1", agentName: "orchestrator", lastStep: { html: "<b>" } }];
    const off = subscribeLiveRuns(() => {});
    await flush();
    expect(getLiveRuns()[0].lastStep).toBeNull();
    off();
  });
});

describe("the list belongs to the signed-in member", () => {
  it("a change of member empties it", async () => {
    bindIdentity("a@example.com");
    payload = [{ threadId: "t1", agentName: "orchestrator" }];
    let calls = 0;
    const off = subscribeLiveRuns(() => { calls += 1; });
    await flush();
    expect(getLiveRuns()).toHaveLength(1);
    bindIdentity("b@example.com");
    expect(getLiveRuns()).toHaveLength(0);
    expect(calls).toBe(2);
    off();
  });
});

describe("a poll in flight belongs to the member who asked", () => {
  it("drops an answer that lands after a change of member", async () => {
    bindIdentity("a@example.com");
    let release: (v: unknown) => void = () => {};
    fetchMock.mockImplementationOnce(
      () => new Promise((resolve) => { release = resolve; }),
    );
    const off = subscribeLiveRuns(() => {});
    await flush();
    bindIdentity("b@example.com");
    release({ ok: true, json: async () => [{ threadId: "a-run", agentName: "orchestrator" }] });
    await flush();
    expect(getLiveRuns()).toEqual([]);
    off();
  });

  it("drops an answer whose body is read across a change of member", async () => {
    bindIdentity("a@example.com");
    let release: (v: unknown) => void = () => {};
    fetchMock.mockImplementationOnce(async () => ({
      ok: true,
      json: () => new Promise((resolve) => { release = resolve; }),
    }));
    const off = subscribeLiveRuns(() => {});
    await flush();
    bindIdentity("b@example.com");
    release([{ threadId: "a-run", agentName: "orchestrator" }]);
    await flush();
    expect(getLiveRuns()).toEqual([]);
    off();
  });
});

describe("a hidden tab polls slower", () => {
  it("waits HIDDEN_MS between polls while hidden", async () => {
    expect(HIDDEN_MS).toBe(30_000);
    expect(VISIBLE_MS).toBe(5_000);
    const off = subscribeLiveRuns(() => {});
    await flush();
    expect(fetchMock).toHaveBeenCalledTimes(1);

    setHidden(true);
    expect(pollIntervalMs()).toBe(HIDDEN_MS);
    // Three visible intervals pass with no poll.
    await vi.advanceTimersByTimeAsync(VISIBLE_MS * 3);
    await flush();
    expect(fetchMock).toHaveBeenCalledTimes(1);

    await vi.advanceTimersByTimeAsync(HIDDEN_MS);
    await flush();
    expect(fetchMock).toHaveBeenCalledTimes(2);
    off();
  });

  it("polls at once when the tab is visible again", async () => {
    const off = subscribeLiveRuns(() => {});
    await flush();
    setHidden(true);
    await flush();
    const before = fetchMock.mock.calls.length;
    setHidden(false);
    await flush();
    expect(fetchMock.mock.calls.length).toBe(before + 1);
    expect(pollIntervalMs()).toBe(VISIBLE_MS);
    off();
  });
});

describe("the run state hears every complete poll (§4.10)", () => {
  it("passes the poll's START time, also when the list did not change", async () => {
    payload = [{ threadId: "t1", agentName: "orchestrator", state: "needs_input", live: false }];
    const heard: number[] = [];
    const off = subscribeLiveRuns(() => {});
    const offPolls = subscribeLiveRunsPolls((at) => heard.push(at));
    const before = Date.now();
    await flush();
    expect(heard).toHaveLength(1);
    expect(heard[0]).toBeGreaterThanOrEqual(before);
    expect(getLiveRuns()[0].live).toBe(false);
    expect(getLiveRuns()[0].runId).toBeUndefined();
    await vi.advanceTimersByTimeAsync(VISIBLE_MS);
    await flush();
    // Same list, so no publish, but the poll is still heard.
    expect(heard).toHaveLength(2);
    offPolls();
    off();
  });

  it("does not hear a failed or partial poll", async () => {
    const heard: number[] = [];
    fetchMock.mockImplementation(async () => ({
      ok: true, headers: { get: (h: string) => (h === RUNS_PARTIAL_HEADER ? "1" : null) }, json: async () => [],
    }));
    const off = subscribeLiveRuns(() => {});
    const offPolls = subscribeLiveRunsPolls((at) => heard.push(at));
    await flush();
    expect(heard).toHaveLength(0);
    offPolls();
    off();
  });

  it("a refresh at the start of a poll reuses it: one request on mount", async () => {
    const off = subscribeLiveRuns(() => {});
    refreshLiveRuns();
    await flush();
    await flush();
    expect(fetchMock).toHaveBeenCalledTimes(1);
    off();
  });

  it("a refresh during an older poll in flight runs one more poll after it, never back to back", async () => {
    let release: () => void = () => {};
    fetchMock.mockImplementationOnce(() => new Promise((r) => { release = () => r({ ok: true, json: async () => [] }); }));
    const off = subscribeLiveRuns(() => {});
    expect(fetchMock).toHaveBeenCalledTimes(1);
    vi.setSystemTime(Date.now() + 1_000);
    refreshLiveRuns();
    refreshLiveRuns();
    expect(fetchMock).toHaveBeenCalledTimes(1);
    release();
    await flush();
    await flush();
    // Not at once: a slow server under load meets no chain of polls.
    expect(fetchMock).toHaveBeenCalledTimes(1);
    await vi.advanceTimersByTimeAsync(AGAIN_GAP_MS);
    await flush();
    expect(fetchMock).toHaveBeenCalledTimes(2);
    off();
  });
});

describe("the run id (re-review of #1171)", () => {
  it("parses runId, and a changed id is a changed list", async () => {
    payload = [{ threadId: "t1", agentName: "orchestrator", runId: "run-1" }];
    let heard = 0;
    const off = subscribeLiveRuns(() => { heard += 1; });
    await flush();
    expect(getLiveRuns()[0].runId).toBe("run-1");
    payload = [{ threadId: "t1", agentName: "orchestrator", runId: "run-2" }];
    await vi.advanceTimersByTimeAsync(VISIBLE_MS);
    await flush();
    expect(getLiveRuns()[0].runId).toBe("run-2");
    expect(heard).toBe(2);
    off();
  });
});

describe("the parked run id (RESUME-3b)", () => {
  const parked = { threadId: "t1", agentName: "orchestrator", state: "needs_input", live: false };

  it("parses parkedRunId, keeps no empty or non-text one, and a changed id is a changed list", async () => {
    payload = [{ ...parked, parkedRunId: "run-1" }];
    let heard = 0;
    const off = subscribeLiveRuns(() => { heard += 1; });
    await flush();
    expect(getLiveRuns()[0].parkedRunId).toBe("run-1");
    payload = [{ ...parked, parkedRunId: "run-2" }];
    await vi.advanceTimersByTimeAsync(VISIBLE_MS);
    await flush();
    expect(getLiveRuns()[0].parkedRunId).toBe("run-2");
    expect(heard).toBe(2);
    for (const bad of ["", 7, null]) {
      payload = [{ ...parked, parkedRunId: bad }];
      await vi.advanceTimersByTimeAsync(VISIBLE_MS);
      await flush();
      expect("parkedRunId" in getLiveRuns()[0]).toBe(false);
    }
    off();
  });

  it("a row with no parkedRunId keeps no such key", async () => {
    payload = [parked];
    const off = subscribeLiveRuns(() => {});
    await flush();
    expect("parkedRunId" in getLiveRuns()[0]).toBe(false);
    off();
  });
});

describe("the reply row of a continuation (RESUME-3d)", () => {
  const cont = { threadId: "t1", agentName: "orchestrator", state: "running", live: true, runId: "run-1" };

  it("parses messageId, keeps no empty or non-text one, and a changed id is a changed list", async () => {
    payload = [{ ...cont, messageId: "reply-1" }];
    let heard = 0;
    const off = subscribeLiveRuns(() => { heard += 1; });
    await flush();
    expect(getLiveRuns()[0].messageId).toBe("reply-1");
    payload = [{ ...cont, messageId: "reply-2" }];
    await vi.advanceTimersByTimeAsync(VISIBLE_MS);
    await flush();
    expect(getLiveRuns()[0].messageId).toBe("reply-2");
    expect(heard).toBe(2);
    for (const bad of ["", 7, null]) {
      payload = [{ ...cont, messageId: bad }];
      await vi.advanceTimersByTimeAsync(VISIBLE_MS);
      await flush();
      expect("messageId" in getLiveRuns()[0]).toBe(false);
    }
    off();
  });

  it("a row with no messageId keeps no such key", async () => {
    payload = [cont];
    const off = subscribeLiveRuns(() => {});
    await flush();
    expect("messageId" in getLiveRuns()[0]).toBe(false);
    off();
  });
});

describe("no surface polls the run list on its own", () => {
  // The structural half: a new loop anywhere in the app fails here.
  const SRC = fileURLToPath(new URL("..", import.meta.url));
  const ALLOWED = new Set([
    "lib/liveRuns.ts",
  ]);

  function walk(dir: string): string[] {
    return readdirSync(dir).flatMap((name) => {
      const full = join(dir, name);
      if (statSync(full).isDirectory()) return walk(full);
      return /\.(ts|tsx)$/.test(name) && !/\.test\.tsx?$/.test(name) ? [full] : [];
    });
  }

  it("only lib/liveRuns.ts fetches /api/chat/active-sessions repeatedly", () => {
    const offenders = walk(SRC)
      .map((f) => relative(SRC, f).replace(/\\/g, "/"))
      .filter((rel) => !rel.startsWith("app/api/"))
      // Any quote: "…", '…' or a template string.
      .filter((rel) => /["'`]\/api\/chat\/active-sessions/.test(readFileSync(join(SRC, rel), "utf8")))
      .filter((rel) => !ALLOWED.has(rel));
    expect(offenders).toEqual([]);
  });
});
