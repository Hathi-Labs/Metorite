/**
 * The agent block of a task, with the REAL `AgentRunPanel`: its reads, its
 * effects and what it draws (FORGE-10d, task 6939, and FORGE-4c-2, task 6139).
 *
 * The vitest environment has no DOM. So a small stand-in for the React hooks
 * runs the effects of the panel alone, as `stoppedAgentsReread.test.ts` does.
 * Then the real React draws the tree that the panel gave. `fetch` answers as
 * the gateway does.
 */
import type { ReactElement } from "react";
import { renderToStaticMarkup } from "react-dom/server";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

import { AgentRunPanel } from "./AgentRunPanel";
import { forgetPlaces } from "./useAgentPlaces";

type Slot = { value?: unknown; deps?: unknown[]; cleanup?: () => void };
const hooks = vi.hoisted(() => ({
  /** True while the panel itself runs. Its children use the real hooks. */
  on: false,
  slots: [] as Slot[],
  at: 0,
  dirty: false,
  effects: [] as (() => void)[],
}));

vi.mock("react", async (original) => {
  const real = await original<typeof import("react")>();
  const slot = (): Slot => (hooks.slots[hooks.at++] ??= {});
  const changed = (a?: unknown[], b?: unknown[]) => !a || !b || b.some((v, i) => !Object.is(v, a[i]));
  type Fn = (...args: unknown[]) => unknown;
  const either = (standIn: Fn, name: keyof typeof real) => (...args: unknown[]) =>
    hooks.on ? standIn(...args) : (real[name] as unknown as Fn)(...args);
  return {
    ...real,
    useState: either((initial) => {
      const s = slot();
      if (!("value" in s)) s.value = typeof initial === "function" ? (initial as () => unknown)() : initial;
      const set = (next: unknown) => {
        const value = typeof next === "function" ? (next as (v: unknown) => unknown)(s.value) : next;
        if (Object.is(value, s.value)) return;
        s.value = value;
        hooks.dirty = true;
      };
      return [s.value, set];
    }, "useState"),
    useRef: either((initial) => {
      const s = slot();
      s.value ??= { current: initial };
      return s.value;
    }, "useRef"),
    useCallback: either((fn, deps) => {
      const s = slot();
      if (changed(s.deps, deps as unknown[])) Object.assign(s, { value: fn, deps });
      return s.value;
    }, "useCallback"),
    useEffect: either((run, deps) => {
      const s = slot();
      if (!changed(s.deps, deps as unknown[] | undefined)) return;
      s.deps = deps as unknown[];
      hooks.effects.push(() => {
        s.cleanup?.();
        s.cleanup = (run as () => void | (() => void))() || undefined;
      });
    }, "useEffect"),
  };
});
vi.mock("@/components/AccessProvider", () => ({ useAccess: () => ({ access: { email: ME, capabilities: [], organization: { id: "o" } } }) }));
vi.mock("@/hooks/usePhone", () => ({ usePhone: () => false }));

const ME = "ana@x.test";
const SEAT = "seat-1";
const AGENT = "agent-token-1";
const RUN = "run-1";
const TASK = { id: "task-1", title: "Fix pump", task_number: 41, project_id: "p-1", assignees: [] };

type Row = Record<string, unknown>;

/** One connection of the member, as `GET /agent-access/connections` gives it. */
const connection = (id: string, name: string, place: Row = {}): Row => ({
  id, client_name: name, created_at: "2026-12-01T08:00:00Z", scopes: ["projects:read", "projects:write"],
  place: { name, detail: "Server", starts: "now", starts_text: "Starts right away", offer: true, order: 0, ...place },
});
/** A machine with a Foreman: the seat shows, and its agent token is hidden behind it. */
const MACHINE = [
  { ...connection(SEAT, "VJ PC"), scopes: ["box:runner"] },
  connection(AGENT, "VJ PC", { offer: false, order: 9, same_as: SEAT }),
];
const theRun = (over: Row = {}): Row => ({
  id: RUN, task_id: TASK.id, member_email: ME, status: "in_progress", state: "working",
  client_via: "mcp:claude.ai:claude-code", client_name: "Claude Code", connection_id: AGENT,
  created_at: "2026-12-28T08:00:00Z", started_at: "2026-12-28T08:00:00Z", last_agent_activity_at: "2026-12-28T08:30:00Z",
  ...over,
});

/** What the gateway answers. A number is a status. */
const world = { run: theRun(), connections: MACHINE as Row[], forge: true, lost: {} as Record<string, Row[] | number> };
const calls: string[] = [];

function answerOf(url: string): Row | number {
  if (url.includes("agent-access/connections")) return { connections: world.connections, quick_start: world.forge };
  if (url.includes("/lost-jobs")) {
    const at = world.lost[url.split("agent-seats/")[1].split("/")[0]] ?? 403;
    return typeof at === "number" ? at : { jobs: at };
  }
  if (url.includes(`tasks/${TASK.id}/agent-runs`)) return { rows: [world.run] };
  if (url.includes(`agent-runs/${RUN}`)) return { run: world.run, activities: [] };
  return 404;
}

const slots = () => hooks.slots;
async function openCard(): Promise<string> {
  let tree: ReactElement | null = null;
  for (let turn = 0; turn < 12; turn += 1) {
    do {
      Object.assign(hooks, { on: true, at: 0, dirty: false, effects: [] });
      try {
        tree = AgentRunPanel({ task: TASK as never }) as ReactElement | null;
      } finally {
        hooks.on = false;
      }
      hooks.effects.forEach((effect) => effect());
    } while (hooks.dirty);
    await new Promise((done) => setTimeout(done, 0));
  }
  return tree === null ? "" : renderToStaticMarkup(tree);
}

beforeEach(() => {
  forgetPlaces();
  hooks.slots = [];
  calls.length = 0;
  Object.assign(world, { run: theRun(), connections: MACHINE, forge: true, lost: {} });
  vi.stubGlobal("window", globalThis);
  vi.stubGlobal("fetch", async (url: string) => {
    calls.push(String(url));
    const said = answerOf(String(url));
    return typeof said === "number" ? Response.json({ detail: "No." }, { status: said }) : Response.json(said);
  });
});
afterEach(() => {
  slots().forEach((s) => s.cleanup?.());
  vi.unstubAllGlobals();
});

const LOST = [{ run_id: RUN, task_id: TASK.id, title: "Fix pump", task_number: 41 }];

describe("an agent that stopped, on its task (FORGE-10d)", () => {
  // Mutation caught: the card finds the machine by the id of the seat only.
  it.each([["before the claim, on the seat", SEAT], ["after the claim, on the agent token", AGENT]])(
    "shows the card %s",
    async (_when, connection_id) => {
      Object.assign(world, { run: theRun({ connection_id }), lost: { [SEAT]: LOST } });
      const html = await openCard();
      expect(calls.filter((u) => u.includes("lost-jobs"))[0]).toContain(`agent-seats/${SEAT}/lost-jobs`);
      expect(html).toContain('data-agent-block="stopped"');
      expect(html).toContain("Claude Code stopped before it finished");
      expect(html).toContain("Start it again");
    },
  );

  it("shows an agent that works as before", async () => {
    world.lost = { [SEAT]: [] };
    const html = await openCard();
    expect(html).toContain("Claude Code works on it");
    expect(html).not.toContain("Start it again");
  });

  it("asks nothing with the flag off", async () => {
    world.forge = false;
    expect(await openCard()).toContain("Claude Code works on it");
    expect(calls.filter((u) => u.includes("agent-seats"))).toEqual([]);
  });
});
