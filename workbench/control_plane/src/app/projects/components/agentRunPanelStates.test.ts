/**
 * The agent block of a task, with the REAL `AgentRunPanel`: its reads, its
 * effects and what it draws (FORGE-10d, task 6939, and FORGE-4c-2, task 6139).
 *
 * The vitest environment has no DOM. So a small stand-in for the React hooks
 * runs the effects of the panel alone, as `stoppedAgentsReread.test.ts` does.
 * Then the real React draws the tree that the panel gave. `fetch` answers as
 * the gateway does.
 */
import { type ReactElement, createElement } from "react";
import { renderToStaticMarkup } from "react-dom/server";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

import { SILENT_COPY, silentSince } from "../lib/stoppedAgents";
import { HANDOFF_MARKER } from "../lib/agentRuns";
import { AGENT_RUN_POLL_MS, AgentRunPanel } from "./AgentRunPanel";
import { AgentStarting } from "./AgentStarting";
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
vi.mock("@/components/ui/Toast", () => ({ useToast: () => ({ show: () => "" }) }));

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
  { ...connection(SEAT, "VJ PC", { projects: ["p-1"] }), scopes: ["box:runner"] },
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
  /** An agent holds the start, and it did nothing yet. */
  held: false,
  /** The session that a press makes, and the activities of each session. A number is a status. */
  next: {} as Row,
  acts: {} as Record<string, Row[] | number>,
  /** The work log of each run (SRV-5d). A number is a status: 404 is off. */
  log: 404 as Row | number,
};
const calls: string[] = [];
const sent: { url: string; body: unknown }[] = [];

function answerOf(url: string): Row | number {
  if (url.includes("agent-access/connections")) return { connections: world.connections, quick_start: world.forge };
  if (/agent-runs\/[^/]+\/log/.test(url)) return world.log;
  if (url.includes("/silent-jobs")) return typeof world.silent === "number" ? world.silent : { jobs: world.silent };
  const acts = Object.entries(world.acts).find(([id]) => url.includes(`agent-runs/${id}`))?.[1] ?? [];
  if (typeof acts === "number") return acts;
  if (url.includes(`agent-runs/${NEXT}`)) return { run: world.next, activities: acts };
  if (url.includes("/lost-jobs")) {
    const at = world.lost[url.split("agent-seats/")[1].split("/")[0]] ?? 403;
    return typeof at === "number" ? at : { jobs: at };
  }
  if (url.includes(`tasks/${TASK.id}/agent-runs`)) return { rows: [world.run] };
  if (url.includes(`agent-runs/${RUN}`)) return { run: world.run, activities: acts };
  return 404;
}

/**
 * A write, as the gateway takes it (`_MOVES` of `agent_runs.py`). A stop of a
 * session only asks: `stopping` ends with an act of the agent. A release ends it.
 */
function writeOf(url: string, body: Row): Row | number {
  const key = url.includes(`agent-runs/${NEXT}/`) ? "next" : "run";
  if (url.endsWith("/release")) {
    if (!["created", "in_progress", "awaiting", "stopping", "released"].includes(String(world[key].status))) return 409;
    // The status that the press expects, under the lock of the run.
    if (body.expected_status && (world.held || ![body.expected_status, "released"].includes(String(world[key].status)))) return 409;
    world[key] = { ...world[key], status: "released", state: "released" };
    return { run: world[key], released: true };
  }
  if (url.endsWith("/activities") && body.signal === "stop") {
    if (!["created", "in_progress", "awaiting"].includes(String(world[key].status))) return 409;
    world[key] = { ...world[key], status: "stopping", state: "stopping" };
    return { created: true, activity: { id: "stop", seq: 99, type: "prompt", content: { body: body.body }, signal: "stop" }, run: world[key] };
  }
  return url.endsWith("/restart-silent") ? world.press : 404;
}

const slots = () => hooks.slots;
/** What the task panel hears of a silent machine. */
let onRunSilent: ((taskId: string, silent: boolean) => void) | undefined;
/** The tree of the newest render, for a press. */
let tree: ReactElement | null = null;
async function openCard(
  wait: () => Promise<unknown> = () => new Promise((done) => setTimeout(done, 0)),
): Promise<string> {
  for (let turn = 0; turn < 12; turn += 1) {
    do {
      Object.assign(hooks, { on: true, at: 0, dirty: false, effects: [] });
      try {
        tree = AgentRunPanel({ task: TASK as never, onRunSilent }) as ReactElement | null;
      } finally {
        hooks.on = false;
      }
      hooks.effects.forEach((effect) => effect());
    } while (hooks.dirty);
    await wait();
  }
  return tree === null ? "" : renderToStaticMarkup(tree);
}

beforeEach(() => {
  forgetPlaces();
  onRunSilent = undefined;
  hooks.slots = [];
  calls.length = 0;
  sent.length = 0;
  Object.assign(world, { run: theRun(), connections: MACHINE, forge: true, lost: {}, silent: [], held: false, press: { run_id: NEXT }, acts: {}, log: 404,
    next: theRun({ id: NEXT, status: "created", connection_id: OTHER, created_at: new Date().toISOString() }) });
  vi.stubGlobal("window", globalThis);
  vi.stubGlobal("fetch", async (url: string, init?: RequestInit) => {
    calls.push(String(url));
    if (init?.method === "POST") sent.push({ url: String(url), body: JSON.parse(String(init.body)) });
    const said = init?.method === "POST" ? writeOf(String(url), sent.at(-1)!.body as Row) : answerOf(String(url));
    if (typeof said === "number") return Response.json({ detail: "No." }, { status: said });
    return "refused" in said ? Response.json({ detail: said.refused }, { status: 409 }) : Response.json(said);
  });
});
afterEach(() => {
  slots().forEach((s) => s.cleanup?.());
  vi.useRealTimers();
  vi.restoreAllMocks();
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

  // Mutation caught: the head says "works on it" before the read of the silent machines answers.
  it.each(["silent-jobs", "agent-access/connections"])("claims nothing about the agent while it still reads %s", async (read) => {
    const ask = globalThis.fetch;
    let answer = () => undefined as void;
    const held = new Promise<void>((done) => { answer = done; });
    vi.stubGlobal("fetch", async (url: string, init?: RequestInit) => {
      if (String(url).includes(read)) await held;
      return ask(url, init);
    });
    const html = await openCard();
    expect(html).toContain("Claude Code");
    expect(html).not.toMatch(/works on it|To see it live/);
    answer();
    const known = await openCard();
    expect(known).toContain("Claude Code works on it");
    expect(known).toContain("To see it live, open Claude Code on VJ PC.");
  });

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
  { ...connection(SEAT, "VJ PC", { starts: "offline", starts_text: "Not connected since 28 Dec", order: 1, projects: ["p-1"] }), scopes: ["box:runner"] },
  connection(AGENT, "VJ PC", { offer: false, order: 9, same_as: SEAT }),
  { ...connection(OTHER, "metorite-home", { projects: ["p-1"] }), scopes: ["box:runner"] },
  connection("editor", "Claude Code on Ingenuity", { starts: "when_open", starts_text: "Waits until you open it", order: 2 }),
  { ...connection("seat-3", "old-server", { starts: "offline", starts_text: "Not connected since 8 Dec", order: 3, projects: ["p-1"] }), scopes: ["box:runner"] },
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
  return fits(el) ? el : elementOf(fits, [el.props.children, el.props.foot, el.props.details]);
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

  // Mutations caught: the pill of the header says "agent picks up next" above this block, or stays after it.
  it("tells the task panel that the machine is silent, and when it is not", async () => {
    const told: unknown[][] = [];
    onRunSilent = (...said) => void told.push(said);
    await openCard();
    expect(told).toEqual([[TASK.id, true]]);
    slots().forEach((s) => s.cleanup?.());
    expect(told.at(-1)).toEqual([TASK.id, false]);
  });

  // Mutation caught: the panel reports a silent machine always, or while it still reads.
  it("tells the task panel nothing while the agent works", async () => {
    world.silent = [];
    const told: unknown[][] = [];
    onRunSilent = (...said) => void told.push(said);
    expect(await openCard()).not.toContain('data-agent-block="silent"');
    expect(told.filter(([, silent]) => silent)).toEqual([]);
  });

  // Mutation caught: two buttons with the name "Change" in one block.
  it("gives each Change button its own name", async () => {
    world.run = theRun({ state: "answered", answer: { id: "a2", seq: 2, changeable: true } });
    world.acts = { [RUN]: ANSWERED };
    const html = await openCard();
    const names = [...html.matchAll(/<button([^>]*)>(.*?)<\/button>/g)]
      .map(([, attrs, inside]) => [plain(inside).trim(), attrs.match(/aria-label="([^"]*)"/)?.[1]])
      .filter(([text]) => text?.startsWith("Change"));
    expect(names.sort()).toEqual([["Change answer", undefined], ["Change", "Change machine"]]);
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

/** The question and the saved answer of the session that was given up. */
const ANSWERED = [
  { id: "a1", seq: 1, type: "prompt", content: { body: "Fix the seal of the pump" } },
  { id: "a2", seq: 2, type: "elicitation", content: { body: "Which seal?" }, signal_metadata: { options: [{ id: "o1", label: "Rubber" }] }, actor_via: "mcp:x" },
  { id: "a3", seq: 3, type: "prompt", content: { selected: ["o1"], body: "Buy two" }, in_reply_to: "a2" },
];
const SERVER_PROMPT = [{ id: "b1", seq: 1, type: "prompt", content: { body: `${HANDOFF_MARKER} ${RUN}`, system: true } }];

describe("the new agent waits for the silent machine (FORGE-4c-2)", () => {
  /** The timers of the card that wait for a limit. A test fires them, with the clock that it sets. */
  let limits: { due: number; fn: () => void }[] = [];
  const HOUR = 3_600_000;

  beforeEach(() => {
    vi.useFakeTimers({ toFake: ["Date"], now: Date.parse("2026-12-28T09:00:00Z") });
    limits = [];
    const real = globalThis.setTimeout;
    vi.spyOn(globalThis, "setTimeout").mockImplementation(((fn: () => void, ms?: number) => {
      if ((ms ?? 0) < 1000) return real(fn, ms);
      limits.push({ due: Date.now() + (ms ?? 0), fn });
      return 0;
    }) as never);
    Object.assign(world, {
      connections: TWO, silent: [silentRow()], run: theRun({ state: "answered" }), acts: { [RUN]: ANSWERED, [NEXT]: SERVER_PROMPT },
      next: theRun({ id: NEXT, status: "created", state: "queued", connection_id: SEAT, created_at: new Date().toISOString(), last_agent_activity_at: null }),
    });
  });

  async function pressSilentSeat(): Promise<string> {
    await openCard();
    silentPart().onStart(SEAT);
    return openCard();
  }
  /** The card stays open, and only its own timers tell it the time. */
  async function after(ms: number): Promise<string> {
    vi.setSystemTime(Date.parse("2026-12-28T09:00:00Z") + ms);
    // A timer fires one time only, as the real one does.
    const ripe = limits.filter((t) => t.due <= Date.now());
    limits = limits.filter((t) => !ripe.includes(t));
    ripe.forEach((t) => t.fn());
    return openCard();
  }
  const starting = () => elementOf((el) => el.type === AgentStarting, tree)!.props as Record<"onTryAgain" | "onChange" | "onCancel", () => void>;

  // Mutations caught: the 90 seconds hold for a machine that is off, and no timer ends the 24 hours.
  it("waits with no error for 24 hours, and then offers Try again", async () => {
    for (const html of [await pressSilentSeat(), await after(91_000), await after(24 * HOUR - 1000)]) {
      expect(html).toContain('data-agent-block="offline"');
      expect(html).toContain("The agent starts when VJ PC comes back. If that takes more than 24 hours, the agent does not start.");
      expect(html).not.toMatch(/did not start it|Try again|animate-spin/);
    }
    const html = await after(24 * HOUR + 1000);
    expect(html).toContain("VJ PC did not start it");
    expect(html).toContain("Try again");
  });

  // Mutations caught: the box shows the text of the server, or it opens empty and the answer is lost.
  it.each([["Try again", 25 * HOUR, "onTryAgain"], ["Change", 91_000, "onChange"]] as const)(
    "%s puts the saved answer in the box, and never the text of the server",
    async (_name, ms, press) => {
      await pressSilentSeat();
      await after(ms);
      starting()[press]();
      const html = await openCard();
      expect(html).toContain("My answer: Rubber\nBuy two\nQuestion: Which seal?\n\nFix the seal of the pump</textarea>");
      expect(html).not.toContain("HAND-OFF");
      expect(world.next.status).toBe("released");
    },
  );

  // Mutation caught: Cancel asks for a stop, and no agent is there to stop.
  it("Cancel ends the wait at once and shows the Ask line", async () => {
    await pressSilentSeat();
    starting().onCancel();
    const html = await openCard();
    expect(html).toContain('data-agent-block="ask"');
    expect(html).not.toContain("Stopping");
    expect(world.next.status).toBe("released");
  });

  // Mutation caught: a press on an old screen ends an agent that started a moment ago.
  it.each(["onCancel", "onTryAgain"] as const)("%s ends no agent that took the task in that moment", async (press) => {
    const polls: (() => void)[] = [];
    vi.stubGlobal("document", { hidden: false });
    vi.spyOn(globalThis, "setInterval").mockImplementation(((fn: () => void, ms?: number) => polls.push(ms === AGENT_RUN_POLL_MS ? fn : () => undefined)) as never);
    await pressSilentSeat();
    await after(25 * HOUR);
    world.next = { ...world.next, status: "in_progress", state: "working" };
    sent.length = 0;
    starting()[press]();
    expect(await openCard()).toContain("Claude Code works on it");
    // The server tests the status under its lock, so no claim fits between a read and the release.
    expect(sent.map((s) => s.body)).toEqual([{ expected_status: "created" }]);
    expect(world.next.status).toBe("in_progress");
    // Mutation caught: the words of the refused press open the box when that agent ends.
    world.next = { ...world.next, status: "released", state: "released" };
    polls.forEach((poll) => poll());
    const later = await openCard();
    expect(later).toContain('data-agent-block="ask"');
    expect(later).not.toContain("My answer: Rubber");
  });

  // Mutation caught: a member who sees the task gets a Cancel that the server refuses.
  it("shows no button to a person who may not end the start", async () => {
    Object.assign(world, { silent: [], run: theRun({ status: "created", state: "queued", member_email: "ben@x.test", created_at: new Date().toISOString() }) });
    const html = await openCard();
    expect(html).toContain('data-agent-block="starting"');
    expect(html).not.toMatch(/>Cancel<|>Try again<|>Change</);
    // The server knows more: a lead of the project may end it.
    world.run = { ...world.run, may_end: true };
    hooks.slots = [];
    expect(await openCard()).toMatch(/>Cancel</);
  });

  // Mutation caught: a refusal that says nothing, or a box that opens over an agent.
  it.each(["onCancel", "onTryAgain"] as const)("%s says why when an agent holds the start and did nothing yet", async (press) => {
    await pressSilentSeat();
    await after(25 * HOUR);
    world.held = true;
    starting()[press]();
    const html = await openCard();
    expect(html).toContain('role="alert"');
    // The way out that the words of the server name is on the card.
    expect(elementOf((el) => "data-agent-release" in el.props, tree)?.props.disabled).toBe(false);
    expect(html).toContain("did not start it");
    expect(html).not.toContain("<textarea");
  });

  // Mutation caught: the words of the person are lost when the start ended in another way.
  it("Try again keeps the words when the start ended in another way", async () => {
    await pressSilentSeat();
    await after(25 * HOUR);
    world.next = { ...world.next, status: "abandoned", state: "abandoned" };
    starting().onTryAgain();
    expect(await openCard()).toContain("My answer: Rubber\nBuy two");
  });

  // Mutation caught: "did not start it" at the moment that the person did the step of the card.
  it.each([[600_000, true], [25 * HOUR, false]])("counts the 90 seconds from the moment that the step is done, for 24 hours: %i", async (ms, starts) => {
    const seat = (left?: string) => [
      { ...connection(SEAT, "VJ PC", { projects: ["p-1"], ...(left ? { agent_left: left } : {}) }), scopes: ["box:runner"] }];
    let reread = () => undefined as void;
    vi.spyOn(globalThis, "setInterval").mockImplementation(((fn: () => void, ms?: number) => {
      if (ms === 60_000) reread = fn;
      return 0;
    }) as never);
    Object.assign(world, { silent: [], connections: seat("signed_out"),
      run: theRun({ status: "created", state: "queued", connection_id: SEAT, created_at: new Date().toISOString(), last_agent_activity_at: null }) });
    expect(await openCard()).toContain("One step is left: sign in to Claude Code on it.");
    expect(await after(ms)).toContain("Try again");
    world.connections = seat();
    vi.stubGlobal("document", { hidden: true });
    reread();
    expect(await openCard()).not.toContain("Starting on VJ PC");
    vi.stubGlobal("document", { hidden: false });
    reread();
    // Mutation caught: a start that the server dropped reads "Starting" again.
    expect((await openCard()).includes("Starting on VJ PC")).toBe(starts);
    expect(await after(ms + 91_000)).toContain("VJ PC did not start it");
  });

  it("stops nothing when the saved answer cannot be read", async () => {
    await pressSilentSeat();
    await after(25 * HOUR);
    world.acts[RUN] = 500;
    sent.length = 0;
    starting().onTryAgain();
    expect(await openCard()).toContain("Could not read your saved answer, so nothing changed. Try again.");
    expect(sent).toEqual([]);
  });
});

describe("a request that waits until the member opens the program", () => {
  const waiting = (over: Row = {}) => {
    hooks.slots = [];
    Object.assign(world, { connections: TWO, silent: [], run: theRun({
      status: "created", state: "queued", connection_id: "editor", last_agent_activity_at: null, may_end: true, ...over,
    }) });
    return openCard();
  };

  // Mutation caught: the card loses the prompt that starts the request.
  it("shows the prompt to copy to the member of the run only", async () => {
    const html = await waiting({ agent_has_it: false });
    expect(html).toContain("Not started yet. Open Claude Code on Ingenuity to start it.");
    expect(html).toContain("data-agent-copy-prompt");
    expect(html).toMatch(/>Cancel</);
    expect(await waiting({ member_email: "ben@x.test" })).not.toContain("data-agent-copy-prompt");
  });

  // Mutations caught: the card says "Not started yet" and offers a Cancel that the server refuses.
  it("says that an agent has it, with Release as the way out", async () => {
    const html = await waiting({ agent_has_it: true });
    expect(html).toContain('data-agent-block="taken"');
    expect(html).toContain("An agent has this task. Its first message is not here yet. To end it, open Details and press Release.");
    expect(html).not.toMatch(/Not started yet|data-agent-copy-prompt|>Cancel<|>Try again<|>Change</);
    expect(elementOf((el) => "data-agent-release" in el.props, tree)?.props.disabled).toBe(false);
    // Mutation caught: a person reads about a Release that the card does not give them.
    expect(await waiting({ agent_has_it: true, may_end: false })).not.toMatch(/press Release/);
  });
});

describe("the machine that the card offers first (FORGE-4c-2)", () => {
  const facts = (id: string, name: string, place: Row): Row => ({ ...connection(id, name, place), scopes: ["box:runner"] });
  const READY = { projects: ["P-1"], order: 5 };
  beforeEach(() => Object.assign(world, { silent: [silentRow()], run: theRun({ state: "answered" }) }));

  // Mutation caught: the first machine of the server wins, and the press gets a refusal.
  it.each([["no folder", { projects: [] }], ["no sign-in", { projects: ["p-1"], agent_left: "signed_out" }]])(
    "is a ready one, and not one with %s",
    async (_what, place) => {
      world.connections = [TWO[0], facts("bad", "old-box", place), facts("good", "new-box", READY)];
      const html = await openCard();
      expect(html).toContain('data-silent-start="good"');
      expect(html).toContain("Starts right away");
      expect(html).not.toContain("is not ready");
    },
  );

  it.each([
    [{ projects: [] }, "choose a folder on it"],
    [{ projects: ["p-1"], agent_left: "signed_out" }, "sign in to Claude Code on it"],
    [{ projects: ["p-1"], agent_left: "agent_missing" }, "install Claude Code on it and sign in"],
  ])("says what is missing when no machine is ready: %j", async (place, step) => {
    world.connections = [TWO[0], facts("bad", "old-box", place)];
    const html = await openCard();
    expect(html).toContain('data-silent-start="bad"');
    expect(html).toContain(`old-box is not ready. One step is left: ${step}.`);
    // One text: the row of the machine does not say the opposite.
    expect(html).not.toContain("Starts right away");
  });

  // Mutation caught: a press that the server is certain to refuse. A step of the CLI stays a good press.
  it.each([
    [{ projects: [] }, true],
    [{ projects: ["p-1"], agent_left: "signed_out" }, false],
    [{ projects: ["p-1"], agent_left: "agent_missing" }, false],
  ])("holds Start again only while the machine has no folder: %j", async (place, held) => {
    world.connections = [TWO[0], facts("bad", "old-box", place)];
    const html = await openCard();
    const button = html.match(/<button[^>]*data-silent-start="bad"[^>]*>/)?.[0] ?? "";
    expect(/ disabled=""/.test(button)).toBe(held);
    expect(html.includes(SILENT_COPY.folderFirst)).toBe(held);
    // The command shows in this state only. A step of the CLI has the limit of 24 hours.
    expect(html.includes("run-agents-command")).toBe(held);
    expect(html.includes(SILENT_COPY.folderNote)).toBe(held);
    expect(html.includes(SILENT_COPY.afterStep)).toBe(!held);
  });

  // Mutations caught: the command has no project, or the card offers another machine when there is none.
  it("gives the command of the project, and another machine only when there is one", async () => {
    const id = "0A1B2C3D-0000-4000-8000-000000000001";
    world.connections = [TWO[0], NO_FOLDER];
    await openCard();
    const props = silentPart();
    const draw = (over: Partial<SilentAgentViewProps>) =>
      renderToStaticMarkup(createElement(SilentAgentView, { ...props, projectId: id, ...over }));
    expect(props.projectId).toBe(TASK.project_id);
    expect(draw({}).replace(/<\/?span[^>]*>/g, "")).toContain(`--project ${id.toLowerCase()} --label`);
    expect(draw({})).toContain('<span class="whitespace-nowrap">--label</span>');
    // After `foreman watch --off` the machine reports no folder, and it has one.
    expect(draw({})).toContain("foreman watch --on");
    expect(draw({})).toContain('aria-label="Copy the folder command"');
    expect(draw({})).toContain(SILENT_COPY.orOther);
    // The two reads of the card can take a little more than one minute, so the text promises no limit.
    expect(draw({})).toContain("you can start again here in about a minute.");
    expect(draw({ targets: [props.target!] })).not.toContain(SILENT_COPY.orOther);
    world.connections = TWO;
    forgetPlaces();
    hooks.slots = [];
    expect(await openCard()).not.toContain("run-agents-command");
  });

  // Mutations caught: the list says "Starts right away", or it draws the row in green.
  it("says the same in the list of machines", async () => {
    world.connections = [TWO[0], UNKNOWN, NO_FOLDER, SIGNED_OUT];
    await openCard();
    silentPart().onPicking(true);
    const list = (await openCard()).split("data-agent-places")[1];
    expect(list.match(/>Not ready</g)).toHaveLength(2);
    expect(list).toContain(">Might not start<");
    expect(list).not.toContain("Starts right away");
    expect(list).not.toContain("text-success");
  });

  /** A machine whose program never called. The server sends no `projects` for it. */
  const UNKNOWN = connection("unknown", "plain-box", { order: 0 });
  const SIGNED_OUT = facts("cli", "cli-box", { projects: ["p-1"], agent_left: "signed_out", order: 2 });
  const NO_FOLDER = facts("dir", "dir-box", { projects: [], order: 1 });

  // Mutations caught: an unknown machine counts as ready, and a machine that the server refuses goes first.
  it.each([
    ["good", [UNKNOWN, NO_FOLDER, SIGNED_OUT, facts("good", "new-box", READY)]],
    ["cli", [UNKNOWN, NO_FOLDER, SIGNED_OUT]],
    ["dir", [UNKNOWN, NO_FOLDER]],
    // The silent machine is fourth: the server takes that press, and the agent waits.
    [SEAT, [UNKNOWN]],
  ])("is %s", async (first, others) => {
    world.connections = [TWO[0], ...others];
    expect(await openCard()).toContain(`data-silent-start="${first}"`);
  });

  it("offers no unknown machine beside a ready one, and does not promise a start on an unknown one", async () => {
    world.connections = [TWO[0], UNKNOWN, NO_FOLDER, facts("good", "new-box", READY)];
    await openCard();
    expect(silentPart().targets.map((p) => p.id).sort()).toEqual(["dir", "good", SEAT]);
    // The silent machine is gone from the list, so the unknown one is all that is left.
    world.connections = [UNKNOWN];
    forgetPlaces();
    hooks.slots = [];
    const html = await openCard();
    expect(html).toContain('data-silent-start="unknown"');
    expect(html).toContain("Might not start");
    expect(html).not.toContain("is not ready");
    expect(html).not.toContain("Starts right away");
  });

  // Mutation caught: the places of the first read stay, so the silent machine "Starts right away".
  it("reads the machines again when the silent row first shows, and one time only", async () => {
    world.connections = [facts(SEAT, "VJ PC", {})];
    const said = world.connections;
    vi.stubGlobal("fetch", ((next) => async (url: string, init?: RequestInit) => {
      const answer = await next(url, init);
      if (String(url).includes("agent-access/connections")) world.connections = [TWO[0]];
      return answer;
    })(globalThis.fetch as (u: string, i?: RequestInit) => Promise<Response>));
    const html = await openCard();
    expect(said).not.toBe(world.connections);
    expect(calls.filter((u) => u.includes("agent-access/connections"))).toHaveLength(2);
    expect(html).not.toContain("Starts right away");
    expect(html).toContain("The agent starts when VJ PC comes back.");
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

/* ── The work log of the session (SRV-5d, task 7396) ────────────────────── */

describe("the work log on the card (SRV-5d)", () => {
  const line = (said: string) => ({ at: "2026-12-28T08:10:00Z", said });
  const answer = (rows: Row[], over: Row = {}): Row => ({
    on: true, rows, next: rows.length ? `o-1:${rows.at(-1)!.seq}` : null, more: false, ...over,
  });
  const batch = (seq: number, said: string): Row => ({ start_id: "o-1", seq, lines: [line(said)] });
  const reads = () => calls.filter((u) => /agent-runs\/[^/]+\/log/.test(u));
  /** Timers that a test moves by hand. `openCard` then waits on them too. */
  const clock = () => vi.useFakeTimers({ toFake: ["setTimeout", "clearTimeout", "setInterval", "clearInterval"] });
  const tick = (ms = 0) => () => vi.advanceTimersByTimeAsync(ms);

  it("draws the lines of an open run", async () => {
    world.log = answer([batch(0, "I read the runner first.")]);
    const html = await openCard();
    expect(html).toContain("Work log");
    expect(html).toContain("I read the runner first.");
  });

  it("says that a coding tool sends no steps, with no line in the log", async () => {
    world.log = answer([], { tool: "codex" });
    expect(await openCard()).toContain("This coding tool sends no steps.");
  });

  it.each([null, "claude"])("does not say it for the tool %s", async (tool) => {
    world.log = answer([batch(0, "one")], { tool });
    const html = await openCard();
    expect(html).toContain("one");
    expect(html).not.toContain("sends no steps");
  });

  // Mutation caught: the card draws first, and the log pushes it down later.
  it("draws the card with the log, and never without it first", async () => {
    let answerLog: () => void = () => undefined;
    const held = new Promise<void>((done) => (answerLog = done));
    world.log = answer([batch(0, "the log line")]);
    const ask = globalThis.fetch;
    vi.stubGlobal("fetch", async (url: string, init?: RequestInit) => {
      if (/\/log(\?|$)/.test(String(url))) await held;
      return ask(url, init);
    });
    const early = await openCard();
    expect(early).toContain("data-ask-agent-placeholder");
    expect(early).not.toContain("Claude Code works on it");
    answerLog();
    const html = await openCard();
    expect(html).toContain("Claude Code works on it");
    expect(html).toContain("the log line");
  });

  it.each([
    ["the flag off", 404],
    ["the log of the organization off", { on: false, rows: [{ start_id: "o-1", seq: 0, lines: [{ at: "2026-12-28T08:10:00Z", said: "held back" }] }], next: null, more: false }],
    ["an empty log", { on: true, rows: [], next: null, more: false }],
  ])("shows no block and no error with %s", async (_name, log) => {
    world.log = log;
    const html = await openCard();
    expect(reads().length).toBeGreaterThan(0);
    expect(html).toContain("Claude Code works on it");
    expect(html).not.toContain("data-work-log");
    expect(html).not.toContain("did not load");
  });

  it("stops the reads after a 404", async () => {
    clock();
    await openCard(tick());
    await vi.advanceTimersByTimeAsync(AGENT_RUN_POLL_MS * 4);
    expect(reads()).toHaveLength(1);
  });

  it("reads all pages, then polls after the last place, and stops when the card closes", async () => {
    clock();
    world.log = answer([batch(0, "one")], { more: true });
    const ask = globalThis.fetch;
    vi.stubGlobal("fetch", async (url: string, init?: RequestInit) => {
      if (String(url).includes("/log?after=")) world.log = answer([batch(1, "two")]);
      return ask(url, init);
    });
    const html = await openCard(tick());
    expect(html).toContain("one");
    expect(html).toContain("two");
    expect(reads()).toEqual([`/api/projects/agent-runs/${RUN}/log`, `/api/projects/agent-runs/${RUN}/log?after=o-1%3A0`]);
    await vi.advanceTimersByTimeAsync(AGENT_RUN_POLL_MS);
    expect(reads().at(-1)).toBe(`/api/projects/agent-runs/${RUN}/log?after=o-1%3A1`);
    const seen = reads().length;
    slots().forEach((s) => s.cleanup?.());
    await vi.advanceTimersByTimeAsync(120_000);
    expect(reads()).toHaveLength(seen);
  });

  it("reads nothing on a poll while the page is hidden", async () => {
    clock();
    const page = { hidden: false, addEventListener: () => undefined, removeEventListener: () => undefined };
    vi.stubGlobal("document", page);
    world.log = answer([batch(0, "one")]);
    await openCard(tick());
    page.hidden = true;
    const seen = reads().length;
    await vi.advanceTimersByTimeAsync(AGENT_RUN_POLL_MS * 3);
    expect(reads()).toHaveLength(seen);
  });

  // Mutations caught: no second read, or a second read that starts at `next`.
  it("reads the whole log again 60 seconds after the end of the run", async () => {
    clock();
    world.run = theRun({ status: "completed", state: null, ended_at: "2026-12-28T08:40:00Z" });
    world.log = answer([batch(0, "first part"), batch(2, "last part")]);
    const early = await openCard(tick());
    expect(early).toContain("Some lines are missing.");
    await vi.advanceTimersByTimeAsync(59_000);
    const seen = reads().length;
    // The late batch sits below the place of `next`, so only a whole read gets it.
    world.log = answer([batch(0, "first part"), batch(1, "late part"), batch(2, "last part")]);
    await vi.advanceTimersByTimeAsync(1_000);
    expect(reads()).toHaveLength(seen + 1);
    expect(reads().at(-1)).toBe(`/api/projects/agent-runs/${RUN}/log`);
    const html = await openCard(tick());
    expect(html).toContain("late part");
    expect(html).not.toContain("Some lines are missing.");
    await vi.advanceTimersByTimeAsync(AGENT_RUN_POLL_MS * 4);
    expect(reads()).toHaveLength(seen + 1);
  });
});
