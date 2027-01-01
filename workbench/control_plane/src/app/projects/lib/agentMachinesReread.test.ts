/**
 * LIMIT-1c (task 4704): the requests of the machine read, with the limit flag
 * off and on. The harness runs the real hooks with a small stand-in for the
 * three React hooks that they use, so no DOM is necessary.
 */
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

import { type AgentRun, mergeRun, pausedLimitOf } from "./agentRuns";
import { parseAgentMachines } from "./agentMachines";
import { MACHINES_REREAD_MS, type MachinesRead, useAgentMachines } from "./useAgentMachines";

/** The first answer arms the timer a moment after the mount. */
const SLACK_MS = 5_000;

type Slot = { value?: unknown; deps?: unknown[]; cleanup?: () => void };

const hooks = vi.hoisted(() => ({
  slots: [] as Slot[],
  at: 0,
  dirty: false,
  effects: [] as (() => void)[],
}));

vi.mock("react", () => {
  const slot = (): Slot => (hooks.slots[hooks.at++] ??= {});
  const changed = (a: unknown[] | undefined, b: unknown[]) => !a || b.some((v, i) => !Object.is(v, a[i]));
  return {
    useState: (initial: unknown) => {
      const s = slot();
      if (!("value" in s)) s.value = initial;
      const set = (next: unknown) => {
        const value = typeof next === "function" ? (next as (v: unknown) => unknown)(s.value) : next;
        if (Object.is(value, s.value)) return;
        s.value = value;
        hooks.dirty = true;
      };
      return [s.value, set];
    },
    useCallback: (fn: unknown) => {
      const s = slot();
      s.value ??= fn;
      return s.value;
    },
    useEffect: (run: () => void | (() => void), deps: unknown[]) => {
      const s = slot();
      if (!changed(s.deps, deps)) return;
      s.deps = deps;
      hooks.effects.push(() => {
        s.cleanup?.();
        s.cleanup = run() || undefined;
      });
    },
  };
});

/** The hook under test, called by the stand-in and not by a React render. */
const runHook = useAgentMachines;

/** Mounts the hook. `step` renders until it is stable and moves the clock. */
function mount(limitsOn = false) {
  let enabled = true;
  let read: MachinesRead = { kind: "loading" };
  const render = () => {
    do {
      hooks.at = 0;
      hooks.dirty = false;
      hooks.effects = [];
      read = runHook(enabled, limitsOn).read;
      if (!hooks.dirty) hooks.effects.forEach((effect) => effect());
    } while (hooks.dirty);
  };
  const step = async (ms = 0) => {
    render();
    for (let left = ms; ; left -= 1000) {
      await vi.advanceTimersByTimeAsync(Math.min(1000, Math.max(0, left)));
      render();
      if (left <= 1000) break;
    }
  };
  return {
    step,
    read: () => read,
    enable: async (next: boolean) => {
      enabled = next;
      await step();
    },
  };
}

const row = (over: Record<string, unknown> = {}) => ({ connection_id: "c1", member_email: "ana@x.test", ...over });
const LIMIT = { kind: "api_credits", since: null, resets_at: null, account_masked: null, lanes: ["a"] };
const ok = (rows: unknown[]) => () => Promise.resolve(Response.json({ machines: rows }));
const fail = () => Promise.resolve(new Response("", { status: 502 }));
const fetcher = vi.fn<() => Promise<Response>>();

beforeEach(() => {
  hooks.slots = [];
  vi.useFakeTimers();
  fetcher.mockReset();
  vi.stubGlobal("fetch", fetcher);
  vi.stubGlobal("window", globalThis);
  vi.stubGlobal("document", { visibilityState: "visible" });
});
afterEach(() => {
  vi.useRealTimers();
  vi.unstubAllGlobals();
});

describe("the requests of the machine read (LIMIT-1c)", () => {
  it("reads once with the flag off: no row has the limits key", async () => {
    fetcher.mockImplementation(ok([row(), row({ connection_id: "c2" })]));
    const hook = mount();
    await hook.step(10 * MACHINES_REREAD_MS);
    expect(fetcher).toHaveBeenCalledTimes(1);
    expect(hook.read().kind).toBe("ready");
  });

  it.each([
    ["a list", [LIMIT]],
    ["an empty list", []],
    ["null", null],
  ])("reads each interval when a row has the limits key with %s", async (_name, limits) => {
    fetcher.mockImplementation(ok([row(), row({ connection_id: "c2", limits })]));
    const hook = mount();
    await hook.step(3 * MACHINES_REREAD_MS + SLACK_MS);
    expect(fetcher).toHaveBeenCalledTimes(4);
  });

  it.each([
    ["a failed first read", fail],
    ["a good first read with no machine row", ok([])],
  ])("reads again on the map sign after %s", async (_name, first) => {
    fetcher.mockImplementationOnce(first).mockImplementation(ok([row({ limits: [LIMIT] })]));
    const hook = mount(true);
    await hook.step(MACHINES_REREAD_MS + SLACK_MS);
    expect(fetcher).toHaveBeenCalledTimes(2);
    expect(hook.read().kind).toBe("ready");
  });

  it("goes on after a failed read of the states, and shows the states that come back", async () => {
    fetcher
      .mockImplementationOnce(() => Promise.resolve(Response.json({ machines: [row()], states: null })))
      .mockImplementation(() => Promise.resolve(Response.json({ machines: [row()], states: [] })));
    const hook = mount();
    await hook.step(MACHINES_REREAD_MS + SLACK_MS);
    expect(fetcher).toHaveBeenCalledTimes(2);
    expect(hook.read()).toMatchObject({ data: { states: [] } });
  });

  it("never repeats a 404, also with the map sign", async () => {
    fetcher.mockImplementation(() => Promise.resolve(new Response("", { status: 404 })));
    const hook = mount(true);
    await hook.step(5 * MACHINES_REREAD_MS);
    expect(fetcher).toHaveBeenCalledTimes(1);
  });

  it("keeps trying after a failed reread, and shows no old limit", async () => {
    fetcher.mockImplementationOnce(ok([row({ limits: [LIMIT] })])).mockImplementation(fail);
    const hook = mount();
    await hook.step(3 * MACHINES_REREAD_MS + SLACK_MS);
    expect(fetcher).toHaveBeenCalledTimes(4);
    const read = hook.read();
    expect(read.kind === "ready" && read.data.machines[0].limits).toBeNull();
  });

  it.each([
    ["a failure", fail],
    ["a 404", () => Promise.resolve(new Response("", { status: 404 }))],
    ["no machine", ok([])],
  ])("reads once when the first read gives %s", async (_name, answer) => {
    fetcher.mockImplementation(answer);
    await mount().step(5 * MACHINES_REREAD_MS);
    expect(fetcher).toHaveBeenCalledTimes(1);
  });

  it("drops the records when it is disabled, and shows none before the new answer", async () => {
    fetcher.mockImplementation(ok([row({ limits: [LIMIT] })]));
    const hook = mount();
    await hook.step();
    expect(hook.read().kind).toBe("ready");
    await hook.enable(false);
    expect(hook.read()).toEqual({ kind: "loading" });
    await hook.step(3 * MACHINES_REREAD_MS);
    expect(fetcher).toHaveBeenCalledTimes(1);
    fetcher.mockImplementation(() => new Promise<Response>(() => {}));
    await hook.enable(true);
    expect(hook.read()).toEqual({ kind: "loading" });
    expect(fetcher).toHaveBeenCalledTimes(2);
  });

  it("keeps an absent limits key distinct from null", () => {
    const [off, on] = parseAgentMachines({ machines: [row(), row({ limits: null })] })!.machines;
    expect("limits" in off).toBe(false);
    expect("limits" in on && on.limits).toBeNull();
  });
});

describe("the run of the panel after a fresh detail (LIMIT-1c)", () => {
  const run = (over: Partial<AgentRun>) => ({ id: "r1", ...over }) as AgentRun;

  it("drops the old chip when the detail has no paused_limit", () => {
    const next = mergeRun(run({ paused_limit: "usage_limit", agent_label: "a" }), run({}));
    expect("paused_limit" in next).toBe(false);
    expect(pausedLimitOf(next.paused_limit)).toBeNull();
    expect(next.agent_label).toBe("a");
  });
  it("drops the two answers of a start when the detail has none", () => {
    const next = mergeRun(run({ may_end: true, agent_has_it: true, start_refused: true }), run({}));
    expect("may_end" in next || "agent_has_it" in next || "start_refused" in next).toBe(false);
  });
  it("takes the word of the detail, and its null", () => {
    expect(mergeRun(run({}), run({ paused_limit: "credits_out" })).paused_limit).toBe("credits_out");
    expect(mergeRun(run({ paused_limit: "usage_limit" }), run({ paused_limit: null })).paused_limit).toBeNull();
  });
});
