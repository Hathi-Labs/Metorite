/**
 * The reads of the work log (SRV-5d, task 7396): the hook alone, with a small
 * stand-in for the four React hooks that it uses. The card around it is in
 * `agentRunPanelStates.test.ts`.
 */
import type { ReactElement } from "react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

import type { WorkLogPage } from "../lib/workLog";

interface Slot {
  value?: unknown;
  deps?: unknown[];
  cleanup?: () => void;
}
const hooks = vi.hoisted(() => ({ slots: [] as Slot[], at: 0, effects: [] as (() => void)[], writes: 0 }));

vi.mock("react", async (real) => {
  const react = await real<typeof import("react")>();
  const slot = () => (hooks.slots[hooks.at++] ??= {});
  const changed = (before: unknown[] | undefined, after: unknown[]) =>
    !before || after.some((v, i) => !Object.is(v, before[i]));
  return {
    ...react,
    useState: (initial: unknown) => {
      const s = slot();
      if (!("value" in s)) s.value = initial;
      const set = (next: unknown) => {
        const value = typeof next === "function" ? (next as (v: unknown) => unknown)(s.value) : next;
        if (Object.is(value, s.value)) return;
        s.value = value;
        hooks.writes += 1;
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

const api = vi.hoisted(() => ({ log: vi.fn() }));
vi.mock("../lib/api", () => ({ agentRunsApi: api }));

import { AgentWorkLog } from "./AgentWorkLog";
import { useWorkLog as hookUnderTest, WORK_LOG_HOLD_MS, WORK_LOG_LATE_MS, WORK_LOG_RETRY_MAX_MS } from "./useWorkLog";

const POLL = 5_000;
const line = (said: string) => ({ at: "2026-12-31T10:00:00Z", said });
const page = (said: string[], over: Partial<WorkLogPage> = {}): WorkLogPage => ({
  on: true,
  rows: said.map((s, seq) => ({ start_id: "o-1", seq, lines: [line(s)] })),
  next: said.length ? `o-1:${said.length - 1}` : null,
  more: false,
  tool: "claude",
  ...over,
});
const words = (got: ReturnType<typeof hookUnderTest>) =>
  got.rows.flatMap((r) => r.lines.map((l) => ("said" in l ? l.said : "")));

/** One render, and then its effects. */
function render(runId: string | null = "run-a", open = true) {
  const once = () => {
    hooks.at = 0;
    hooks.effects = [];
    const got = hookUnderTest(runId, open, POLL, "task-1", true);
    hooks.effects.forEach((effect) => effect());
    return got;
  };
  once();
  return once();
}
const tick = (ms = 0) => vi.advanceTimersByTimeAsync(ms);
const calls = () => api.log.mock.calls.map((c) => [c[0], c[1]]);

/** A page that the test can hide and show. */
function screen() {
  let heard: (() => void) | undefined;
  const doc = {
    hidden: false,
    addEventListener: (_: string, fn: () => void) => void (heard = fn),
    removeEventListener: () => void (heard = undefined),
    show: () => {
      doc.hidden = false;
      heard?.();
    },
  };
  vi.stubGlobal("document", doc);
  return doc;
}

beforeEach(() => {
  vi.useFakeTimers({ toFake: ["setTimeout", "clearTimeout", "setInterval", "clearInterval"] });
  hooks.slots = [];
  api.log.mockReset();
});
afterEach(() => {
  hooks.slots.forEach((s) => s.cleanup?.());
  vi.useRealTimers();
  vi.unstubAllGlobals();
});

describe("another run on the same card", () => {
  // Mutation caught: the `held.runId` guard goes.
  it("reads the new run from its first line, with no line of the old run", async () => {
    api.log.mockImplementation(async (runId: string) => page(runId === "run-a" ? ["of a"] : ["of b"]));
    render("run-a");
    await tick();
    render("run-b");
    await tick();
    expect(calls()).toEqual([["run-a", undefined], ["run-b", undefined]]);
    expect(words(render("run-b"))).toEqual(["of b"]);
  });

  // Mutation caught: `if (!live) return` goes.
  it("drops an answer of the old run that comes late", async () => {
    let answer: (p: WorkLogPage) => void = () => undefined;
    api.log.mockImplementation((runId: string) =>
      runId === "run-a" ? new Promise((done) => (answer = done)) : Promise.resolve(page(["of b"])));
    render("run-a");
    render("run-b");
    await tick();
    answer(page(["of a"]));
    await tick();
    expect(words(render("run-b"))).toEqual(["of b"]);
  });
});

describe("the second read of an ended run on a hidden page", () => {
  // Mutation caught: the late read does not ask if the page shows.
  it("waits until the page shows", async () => {
    const doc = screen();
    api.log.mockResolvedValue(page(["one"]));
    render("run-a", false);
    await tick();
    doc.hidden = true;
    await tick(WORK_LOG_LATE_MS * 3);
    expect(calls()).toHaveLength(1);
    doc.show();
    await tick();
    expect(calls()).toEqual([["run-a", undefined], ["run-a", undefined]]);
  });
});

describe("the switch of the organization is off", () => {
  it("reads one time, and no more until the card opens again", async () => {
    api.log.mockResolvedValue(page([], { on: false, tool: null }));
    render();
    await tick(10 * 60_000);
    expect(calls()).toHaveLength(1);
    hooks.slots.forEach((s) => s.cleanup?.());
    hooks.slots = [];
    render();
    await tick();
    expect(calls()).toHaveLength(2);
  });
});

describe("a read that fails", () => {
  /** The seconds at which each read started. */
  const times = async (total: number) => {
    const at: number[] = [];
    let seen = 0;
    for (let s = 0; s <= total; s += 5) {
      await tick(s === 0 ? 0 : 5_000);
      if (api.log.mock.calls.length > seen) at.push(s);
      seen = api.log.mock.calls.length;
    }
    return at;
  };

  it("waits longer each time, up to two minutes", async () => {
    api.log.mockRejectedValue(new Error("502"));
    render();
    const at = await times(600);
    expect(at).toEqual([0, 10, 30, 70, 150, 270, 390, 510]);
    expect(at.at(-1)! - at.at(-2)!).toBe(WORK_LOG_RETRY_MAX_MS / 1000);
  });

  it("goes back to the poll after an answer", async () => {
    api.log.mockRejectedValueOnce(new Error("502")).mockResolvedValue(page(["one"]));
    render();
    expect(await times(25)).toEqual([0, 10, 15, 20, 25]);
  });

  it("tries the second read of an ended run again", async () => {
    api.log.mockResolvedValueOnce(page(["one"])).mockRejectedValueOnce(new Error("502")).mockResolvedValue(page(["one", "late"]));
    render("run-a", false);
    await tick(WORK_LOG_LATE_MS + 2 * POLL);
    expect(calls()).toHaveLength(3);
    expect(words(render("run-a", false))).toEqual(["one", "late"]);
    await tick(10 * 60_000);
    expect(calls()).toHaveLength(3);
  });

  // The client does not know yet if the feature is on.
  it("says nothing before the first good answer", async () => {
    api.log.mockRejectedValue(new Error("403"));
    render();
    await tick(60_000);
    expect(render().failed).toBe(false);
  });

  // Mutations caught: the hook never reports a failure, and "Try again" does nothing.
  it("says so after a good answer, and Try again reads at once", async () => {
    api.log.mockResolvedValueOnce(page([])).mockRejectedValueOnce(new Error("502")).mockResolvedValue(page(["back"]));
    render();
    await tick();
    await tick(POLL);
    const got = render();
    expect(got.failed).toBe(true);
    const before = api.log.mock.calls.length;
    press(AgentWorkLog({ rows: got.rows, failed: got.failed, onRetry: got.retry }) as ReactElement);
    render();
    await tick();
    expect(api.log.mock.calls.length).toBe(before + 1);
    expect(words(render())).toEqual(["back"]);
    expect(render().failed).toBe(false);
  });
});

/** Press the one button of the tree. */
function press(tree: ReactElement) {
  const found: (() => void)[] = [];
  const walk = (node: unknown) => {
    if (Array.isArray(node)) return node.forEach(walk);
    const props = (node as ReactElement<{ onClick?: () => void; children?: unknown }> | null)?.props;
    if (!props) return;
    if (props.onClick) found.push(props.onClick);
    walk(props.children);
  };
  walk(tree);
  expect(found).toHaveLength(1);
  found[0]();
}

describe("the first draw of the card (DESIGN_SYSTEM.md M1)", () => {
  it("waits for the first read, and not for a later one", async () => {
    api.log.mockResolvedValue(page(["one"]));
    expect(render().waiting).toBe(true);
    await tick();
    expect(render().waiting).toBe(false);
    expect(render("run-b").waiting).toBe(false);
  });

  it("does not wait longer than its limit for a slow read", async () => {
    api.log.mockImplementation(() => new Promise(() => undefined));
    expect(render().waiting).toBe(true);
    await tick(WORK_LOG_HOLD_MS);
    expect(render().waiting).toBe(false);
  });

  it("does not wait when the card has no session", () => {
    expect(render(null).waiting).toBe(false);
    api.log.mockImplementation(() => new Promise(() => undefined));
    // A session that starts later must not blank the card.
    expect(render("run-a").waiting).toBe(false);
  });
});
