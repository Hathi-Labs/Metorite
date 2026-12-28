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

import { SILENT_COPY, silentSince } from "../lib/stoppedAgents";
import { AgentRunPanel } from "./AgentRunPanel";
import { SilentAgentView, type SilentAgentViewProps } from "./SilentAgent";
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
const OTHER = "seat-2";
const RUN = "run-1";
const NEXT = "run-2";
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
const world = {
  run: theRun(),
  connections: MACHINE as Row[],
  forge: true,
  lost: {} as Record<string, Row[] | number>,
  silent: [] as Row[] | number,
  press: {} as Row | number,
};
const calls: string[] = [];
const sent: { url: string; body: unknown }[] = [];

function answerOf(url: string): Row | number {
  if (url.includes("agent-access/connections")) return { connections: world.connections, quick_start: world.forge };
  if (url.includes("/silent-jobs")) return typeof world.silent === "number" ? world.silent : { jobs: world.silent };
  if (url.includes(`agent-runs/${NEXT}`)) return { run: theRun({ id: NEXT, status: "created", connection_id: OTHER }), activities: [] };
  if (url.includes("/lost-jobs")) {
    const at = world.lost[url.split("agent-seats/")[1].split("/")[0]] ?? 403;
    return typeof at === "number" ? at : { jobs: at };
  }
  if (url.includes(`tasks/${TASK.id}/agent-runs`)) return { rows: [world.run] };
  if (url.includes(`agent-runs/${RUN}`)) return { run: world.run, activities: [] };
  return 404;
}

const slots = () => hooks.slots;
/** The tree of the newest render, for a press. */
let tree: ReactElement | null = null;
async function openCard(): Promise<string> {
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
  sent.length = 0;
  Object.assign(world, { run: theRun(), connections: MACHINE, forge: true, lost: {}, silent: [], press: { run_id: NEXT } });
  vi.stubGlobal("window", globalThis);
  vi.stubGlobal("fetch", async (url: string, init?: RequestInit) => {
    calls.push(String(url));
    if (init?.method === "POST") sent.push({ url: String(url), body: JSON.parse(String(init.body)) });
    const said = init?.method === "POST" ? world.press : answerOf(String(url));
    if (typeof said === "number") return Response.json({ detail: "No." }, { status: said });
    return "refused" in said ? Response.json({ detail: said.refused }, { status: 409 }) : Response.json(said);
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

/* ── A silent machine with a saved answer (FORGE-4c-2, K12) ─────────────── */

/** The machine of the agent is silent, and another machine starts now. */
const TWO = [
  { ...connection(SEAT, "VJ PC", { starts: "offline", starts_text: "Not connected since 28 Dec", order: 1 }), scopes: ["box:runner"] },
  connection(AGENT, "VJ PC", { offer: false, order: 9, same_as: SEAT }),
  { ...connection(OTHER, "metorite-home"), scopes: ["box:runner"] },
  connection("editor", "Claude Code on Ingenuity", { starts: "when_open", starts_text: "Waits until you open it", order: 2 }),
  { ...connection("seat-3", "old-server", { starts: "offline", starts_text: "Not connected since 8 Dec", order: 3 }), scopes: ["box:runner"] },
];
const SEEN = new Date(new Date().setHours(14, 5, 0, 0)).toISOString();
const silentRow = (over: Row = {}): Row => ({
  run_id: RUN, task_id: TASK.id, title: "Fix pump", task_number: 41, seat_connection_id: SEAT, agent: "claude",
  last_seen_at: SEEN, answered_at: SEEN, ...over,
});

type Element = { type?: unknown; props: Record<string, unknown> };

/** The first element of the newest tree that fits, also inside the closed fold. */
function elementOf(fits: (el: Element) => boolean, node: unknown): Element | null {
  if (Array.isArray(node)) return node.map((n) => elementOf(fits, n)).find(Boolean) ?? null;
  const el = node as Element | null;
  if (!el?.props) return null;
  return fits(el) ? el : elementOf(fits, [el.props.children, el.props.foot]);
}

/** The props of the silent part in the newest tree. A press calls one of them. */
function silentPart(): SilentAgentViewProps {
  const found = elementOf((el) => el.type === SilentAgentView, tree);
  if (!found) throw new Error("the block shows no silent machine");
  return found.props as unknown as SilentAgentViewProps;
}
const plain = (html: string) => html.replace(/<[^>]+>/g, "\n");

describe("a silent machine with a saved answer (FORGE-4c-2)", () => {
  beforeEach(() => Object.assign(world, { connections: TWO, silent: [silentRow()], run: theRun({ state: "answered" }) }));

  // Mutations caught: the block looks for the row by the machine of the run,
  // which a claim moved, and the head says "works on it" above the notice.
  it("names the machine, the time and the press, for a run that the agent claimed", async () => {
    const html = await openCard();
    expect(html).toContain('data-agent-block="silent"');
    expect(html).toContain(`VJ PC is silent since ${silentSince(SEEN)}`);
    expect(html).toContain(SILENT_COPY.saved);
    expect(html).toContain(SILENT_COPY.risk("VJ PC"));
    expect(html).toContain(SILENT_COPY.once);
    expect(html).toContain("Start again");
    // The first choice is a machine that starts now, and not the silent one.
    expect(html).toContain(`data-silent-start="${OTHER}"`);
    expect(html).toContain("Starts right away");
  });

  it("shows no work, no Stop and no reply box, and keeps Release", async () => {
    const html = await openCard();
    expect(html).not.toContain("works on it");
    expect(html).not.toContain("data-agent-stop");
    expect(html).not.toContain("<textarea");
    // Release is in the Details fold, as in each other state.
    expect(elementOf((el) => "data-agent-release" in el.props, tree)?.props.disabled).toBe(false);
  });

  it("reads the same for a session that no agent claimed yet", async () => {
    world.run = theRun({ status: "created", state: "queued", connection_id: SEAT });
    const html = await openCard();
    expect(html).toContain('data-agent-block="silent"');
    expect(html).not.toContain("Starting on");
  });

  it("says The machine when no place has the id, and never guesses a name", async () => {
    world.silent = [silentRow({ seat_connection_id: "a-seat-that-was-revoked" })];
    const html = await openCard();
    expect(html).toContain("The machine is silent since");
    expect(html).toContain("The agent on that machine may still work.");
    expect(silentPart().targets.map((p) => p.id)).toEqual([OTHER]);
  });

  it("offers the silent machine alone when no other one is on, and says that the agent waits", async () => {
    world.connections = TWO.filter((c) => c.id !== OTHER);
    const html = await openCard();
    expect(html).toContain(`data-silent-start="${SEAT}"`);
    expect(html).toContain("The agent starts when VJ PC comes back.");
  });

  it("gives no button when no machine can take the agent", async () => {
    world.connections = TWO.filter((c) => c.id === "seat-3" || c.id === "editor");
    const html = await openCard();
    expect(html).toContain(SILENT_COPY.noMachine);
    expect(html).not.toContain("data-silent-start");
  });

  it("lets the person pick another machine, with no editor and no other machine that is off", async () => {
    await openCard();
    silentPart().onPicking(true);
    const html = await openCard();
    expect(html).toContain("data-agent-places");
    expect(silentPart().targets.map((p) => p.id)).toEqual([OTHER, SEAT]);
    expect(html).not.toContain("old-server");
    expect(html).not.toContain("Ingenuity");
    silentPart().onPick(SEAT);
    expect(await openCard()).toContain(`data-silent-start="${SEAT}"`);
  });

  // Mutation caught: a press with no machine, or a press that opens a dialog first.
  it("sends one press with the machine of the screen, and shows the new session", async () => {
    await openCard();
    expect(sent).toEqual([]);
    silentPart().onStart(OTHER);
    const html = await openCard();
    expect(sent).toHaveLength(1);
    expect(sent[0].url).toContain(`agent-runs/${RUN}/restart-silent`);
    expect(sent[0].body).toEqual({ connection_id: OTHER });
    expect(html).toContain('data-agent-block="starting"');
    expect(html).not.toContain("silent since");
  });

  it("gives the reason of a refusal, and keeps the press while the row is there", async () => {
    world.press = { refused: { error: "machine_silent", message: "This machine does not answer now. Pick another one." } };
    await openCard();
    silentPart().onStart(OTHER);
    const html = await openCard();
    expect(html).toContain("This machine does not answer now. Pick another one.");
    expect(html).toContain("data-silent-start");
  });

  it("keeps the reason when the row left the list", async () => {
    world.press = { refused: { error: "not_silent_job", message: "This agent cannot start again from here now." } };
    await openCard();
    const { onStart } = silentPart();
    world.silent = [];
    onStart(OTHER);
    const html = await openCard();
    expect(html).toContain("This agent cannot start again from here now.");
    expect(html).toContain("Claude Code works on it");
  });

  it("never shows the name of the program of the server", async () => {
    world.press = { refused: { error: "no_foreman", message: "No Foreman runs on this machine yet." } };
    await openCard();
    silentPart().onStart(OTHER);
    const html = plain(await openCard());
    expect(html).toContain(SILENT_COPY.cannotStart);
    expect(html).not.toMatch(/Foreman|Forge/);
  });

  it.each([["an empty list", []], ["a 404", 404], ["a 403", 403], ["a failed read", 500], ["a row of another session", [silentRow({ run_id: "x" })]]])(
    "draws nothing on %s",
    async (_what, silent) => {
      world.silent = silent as Row[] | number;
      const html = await openCard();
      expect(html).toContain("Claude Code works on it");
      expect(html).toContain("<textarea");
      expect(html).not.toContain("silent");
    },
  );

  it.each([
    ["with the flag off", { forge: false }],
    ["for the agent of another person", { run: theRun({ member_email: "ben@x.test" }) }],
    ["while the agent asks", { run: theRun({ status: "awaiting", state: "awaiting" }) }],
    ["for a member with no machine", { connections: [connection("editor", "Laptop", { starts: "when_open" })] }],
  ])("asks nothing %s", async (_when, over) => {
    Object.assign(world, over);
    expect(await openCard()).not.toContain("is silent");
    expect(calls.filter((u) => u.includes("silent-jobs"))).toEqual([]);
  });
});

describe("the time of the last call", () => {
  it("has the day when it is another one, and nothing for a bad stamp", () => {
    const now = new Date(2026, 11, 28, 15, 0);
    expect(silentSince(new Date(2026, 11, 28, 14, 5).toISOString(), now)).not.toContain("Dec");
    expect(silentSince(new Date(2026, 11, 27, 14, 5).toISOString(), now)).toMatch(/^27 Dec, /);
    expect(silentSince(null, now)).toBeNull();
  });
});
