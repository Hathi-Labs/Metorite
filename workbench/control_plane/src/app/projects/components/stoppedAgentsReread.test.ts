/**
 * FORGE-10b (task 5963): the reads and the press of `useStoppedAgents`. The
 * harness runs the real hook with a small stand-in for the React hooks that it
 * uses, as `lib/agentMachinesReread.test.ts` does, so no DOM is necessary.
 */
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

import { STOPPED_COPY, STOPPED_REREAD_MS } from "../lib/stoppedAgents";
import { useStoppedAgents } from "./StoppedAgents";

type Slot = { value?: unknown; deps?: unknown[]; cleanup?: () => void };
const hooks = vi.hoisted(() => ({
  slots: [] as Slot[],
  at: 0,
  dirty: false,
  effects: [] as (() => void)[],
}));

vi.mock("react", async (original) => {
  const slot = (): Slot => (hooks.slots[hooks.at++] ??= {});
  const changed = (a?: unknown[], b?: unknown[]) => !a || !b || b.some((v, i) => !Object.is(v, a[i]));
  return {
    ...(await original<typeof import("react")>()),
    useState: (initial: unknown) => {
      const s = slot();
      if (!("value" in s)) s.value = typeof initial === "function" ? (initial as () => unknown)() : initial;
      const set = (next: unknown) => {
        const value = typeof next === "function" ? (next as (v: unknown) => unknown)(s.value) : next;
        if (Object.is(value, s.value)) return;
        s.value = value;
        hooks.dirty = true;
      };
      return [s.value, set];
    },
    useRef: (initial: unknown) => {
      const s = slot();
      s.value ??= { current: initial };
      return s.value;
    },
    useCallback: (fn: unknown, deps: unknown[]) => {
      const s = slot();
      if (changed(s.deps, deps)) Object.assign(s, { value: fn, deps });
      return s.value;
    },
    useEffect: (run: () => void | (() => void), deps?: unknown[]) => {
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
const runHook = useStoppedAgents;
type Args = Parameters<typeof useStoppedAgents>[0];

function mount(first: Args) {
  let args = first;
  let out = {} as ReturnType<typeof useStoppedAgents>;
  const render = () => {
    do {
      hooks.at = 0;
      hooks.dirty = false;
      hooks.effects = [];
      out = runHook(args);
      hooks.effects.forEach((effect) => effect());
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
    now: () => out,
    show: async (next: Args) => {
      args = next;
      await step();
    },
  };
}

const jobs = (...ids: string[]) => () =>
  Promise.resolve(Response.json({ jobs: ids.map((id) => ({ run_id: id, task_id: `t-${id}`, title: id, task_number: 1 })) }));
const status = (code: number) => () => Promise.resolve(Response.json({ detail: "No." }, { status: code }));
const reads = vi.fn<() => Promise<Response>>();
const presses = vi.fn<() => Promise<Response>>();
const SLACK_MS = 5_000;

beforeEach(() => {
  hooks.slots = [];
  vi.useFakeTimers();
  reads.mockReset();
  presses.mockReset();
  vi.stubGlobal("fetch", (_url: string, init?: RequestInit) => (init?.method === "POST" ? presses() : reads()));
  vi.stubGlobal("window", globalThis);
  vi.stubGlobal("document", { visibilityState: "visible" });
});
afterEach(() => {
  vi.useRealTimers();
  vi.unstubAllGlobals();
});

describe("the read of the stopped agents", () => {
  // Mutation caught: the notice reads only on open, so a later stop never shows.
  it("reads again each interval, and shows an agent that stopped later", async () => {
    reads.mockImplementationOnce(jobs()).mockImplementation(jobs("a"));
    const hook = mount({ connectionId: "c" });
    await hook.step();
    expect(hook.now().read).toEqual({ kind: "ready", agents: [] });
    await hook.step(STOPPED_REREAD_MS + SLACK_MS);
    expect(reads).toHaveBeenCalledTimes(2);
    expect(hook.now().read).toMatchObject({ agents: [{ runId: "a" }] });
  });

  it("asks the host to read the machine again while an agent waits, and not before", async () => {
    const onReread = vi.fn();
    reads.mockImplementationOnce(jobs()).mockImplementation(jobs("a"));
    const hook = mount({ connectionId: "c", onReread });
    await hook.step(STOPPED_REREAD_MS + SLACK_MS);
    expect(onReread).not.toHaveBeenCalled();
    await hook.step(STOPPED_REREAD_MS);
    expect(onReread).toHaveBeenCalledTimes(1);
  });

  it.each([404, 403])("never repeats a %i", async (code) => {
    reads.mockImplementation(status(code));
    await mount({ connectionId: "c" }).step(5 * STOPPED_REREAD_MS);
    expect(reads).toHaveBeenCalledTimes(1);
  });

  it("reads nothing with no machine, and nothing again in a hidden tab", async () => {
    reads.mockImplementation(jobs("a"));
    const hook = mount({ connectionId: null });
    await hook.step(3 * STOPPED_REREAD_MS);
    expect(reads).not.toHaveBeenCalled();
    vi.stubGlobal("document", { visibilityState: "hidden" });
    await hook.show({ connectionId: "c" });
    await hook.step(3 * STOPPED_REREAD_MS);
    expect(reads).toHaveBeenCalledTimes(1);
  });

  it("keeps no agent of the task that was open before", async () => {
    reads.mockImplementationOnce(jobs("a")).mockImplementation(() => new Promise<Response>(() => {}));
    const hook = mount({ connectionId: "c", runId: "a" });
    await hook.step();
    expect(hook.now().read.kind).toBe("ready");
    await hook.show({ connectionId: "c", runId: "b" });
    expect(hook.now().read.kind).toBe("loading");
  });
});

describe("an agent that a person resumed by hand (FORGE-10c)", () => {
  const T1 = "2026-12-26T10:00:00Z";
  const T2 = "2026-12-26T10:05:00Z";

  // Mutation caught: Stop and the reply box come back only with the next minute.
  it("reads the list again at once when the agent acts, and one time only", async () => {
    reads.mockImplementationOnce(jobs("a", "b")).mockImplementation(jobs("b"));
    const hook = mount({ connectionId: "c", runId: "a", actAt: T1 });
    await hook.step();
    expect(reads).toHaveBeenCalledTimes(1);
    await hook.show({ connectionId: "c", runId: "a", actAt: T2 });
    await hook.step();
    expect(reads).toHaveBeenCalledTimes(2);
    expect(hook.now().read).toMatchObject({ agents: [{ runId: "b" }] });
  });

  it("does not repeat when the act does not free the agent", async () => {
    reads.mockImplementation(jobs("a"));
    const hook = mount({ connectionId: "c", runId: "a", actAt: T1 });
    await hook.step();
    await hook.show({ connectionId: "c", runId: "a", actAt: T2 });
    await hook.step(STOPPED_REREAD_MS / 2);
    expect(reads).toHaveBeenCalledTimes(2);
  });

  it("reads nothing more for an agent that works", async () => {
    reads.mockImplementation(jobs("b"));
    const hook = mount({ connectionId: "c", runId: "a", actAt: T1 });
    await hook.step();
    await hook.show({ connectionId: "c", runId: "a", actAt: T2 });
    await hook.step();
    expect(reads).toHaveBeenCalledTimes(1);
  });
});

describe("the press of a task card", () => {
  const open = async (after: () => Promise<Response>) => {
    reads.mockImplementationOnce(jobs("a", "b")).mockImplementation(after);
    presses.mockImplementation(() => Promise.resolve(Response.json({ starts: [], left: 1 })));
    const hook = mount({ connectionId: "c", runId: "a" });
    await hook.step();
    void hook.now().start(["a"]);
    await hook.step();
    return hook.now();
  };

  // Mutation caught: the card says "Try again" because of the other agents of the machine.
  it("says nothing of a neighbour that still waits", async () => {
    expect(await open(jobs("b"))).toMatchObject({ busy: false, said: STOPPED_COPY.noneOne });
  });

  it("says Try again when its own agent still waits", async () => {
    expect((await open(jobs("a", "b"))).said).toBe(STOPPED_COPY.noneYet);
  });

  it("gives the reason of a press that failed, and keeps the agent", async () => {
    reads.mockImplementation(jobs("a"));
    presses.mockImplementation(status(500));
    const hook = mount({ connectionId: "c", runId: "a" });
    await hook.step();
    void hook.now().start(["a"]);
    await hook.step();
    expect(hook.now()).toMatchObject({ busy: false, said: null });
    expect(hook.now().error).toBeTruthy();
    expect(hook.now().read).toMatchObject({ agents: [{ runId: "a" }] });
  });

  // Mutation caught: a press that worked with a lost answer keeps "Could not start".
  it("drops the reason of a failed press with the next read of the minute", async () => {
    reads.mockImplementationOnce(jobs("a")).mockImplementation(jobs());
    presses.mockImplementation(() => Promise.reject(new TypeError("Failed to fetch")));
    const hook = mount({ connectionId: "c", runId: "a" });
    await hook.step();
    void hook.now().start(["a"]);
    await hook.step();
    expect(hook.now().error).toBeTruthy();
    await hook.step(STOPPED_REREAD_MS + SLACK_MS);
    expect(hook.now()).toMatchObject({ said: null, error: null });
  });
});
