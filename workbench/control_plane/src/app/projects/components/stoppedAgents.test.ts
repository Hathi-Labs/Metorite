/**
 * FORGE-10b (task 5963, `metorite_forge.md` §14.2): the agents of an own
 * machine that stopped before they finished, and the press that starts them.
 */
import { readFileSync } from "node:fs";
import { resolve } from "node:path";

import { createElement } from "react";
import { renderToStaticMarkup } from "react-dom/server";
import { afterEach, describe, expect, it, vi } from "vitest";

import { AGENT_STOPPED_KEY, agentStateChip, agentStateVisual } from "@/lib/statusAccent";

import { agentRunsApi } from "../lib/api";
import {
  type StoppedAgent,
  type StoppedRead,
  SILENT_COPY,
  STOPPED_COPY,
  STOPPED_MAX,
  STOPPED_REREAD_MS,
  afterStoppedRead,
  agentTask,
  isStopped,
  parseStartAgain,
  parseStopped,
  pressText,
  startedText,
  stoppedTitle,
} from "../lib/stoppedAgents";
import { parseAgentMachines } from "../lib/agentMachines";
import { MachinesBody } from "./MachinesPanel";
import { MACHINES_REREAD_MS } from "../lib/useAgentMachines";
import { AgentPill } from "./AgentPill";
import { StoppedAgentsView, type StoppedAgentsViewProps } from "./StoppedAgents";

const agent = (n: number, over: Partial<StoppedAgent> = {}): StoppedAgent => ({
  runId: `run-${n}`, taskId: `task-${n}`, title: `Fix pump ${n}`, taskNumber: 40 + n, ...over,
});
const ready = (n: number): StoppedRead => ({ kind: "ready", agents: Array.from({ length: n }, (_, i) => agent(i + 1)) });
const draw = (over: Partial<StoppedAgentsViewProps> = {}) =>
  renderToStaticMarkup(
    createElement(StoppedAgentsView, {
      read: ready(3), busy: false, said: null, error: null, onStart: () => {}, onReload: () => {}, ...over,
    }),
  );

afterEach(() => vi.unstubAllGlobals());

describe("the notice", () => {
  it("counts the agents, names each task and gives one button", () => {
    const html = draw();
    expect(html).toContain("3 agents stopped before they finished");
    for (const n of [1, 2, 3]) expect(html).toContain(`#${40 + n} Fix pump ${n}`);
    expect(html.match(/<button/g)).toHaveLength(1);
    expect(html).toContain("Start them again");
    expect(draw({ read: ready(1) })).toContain("Start it again");
  });

  it("draws nothing while it loads, with the flag off, and with no stopped agent", () => {
    for (const read of [{ kind: "loading" }, { kind: "off" }, ready(0)] as StoppedRead[]) expect(draw({ read })).toBe("");
  });

  it("says that a read failed, with one way to try again", () => {
    const html = draw({ read: { kind: "error" } });
    expect(html).toContain(STOPPED_COPY.readFailed);
    expect(html).toContain("Try again");
    expect(html).not.toContain("data-stopped-start");
    // The agent block of a task keeps quiet: it says how the agent does already.
    expect(draw({ read: { kind: "error" }, runId: "run-1" })).toBe("");
  });

  it("keeps the ones that are left in view after a press", () => {
    const html = draw({ read: ready(2), said: startedText({ started: 1, left: 0 }) });
    expect(html).toContain("1 agent starts again.");
    expect(html).toContain("2 agents stopped before they finished");
    expect(html).toContain("Start them again");
  });

  it("gives no false reason when a press starts none and some are left", () => {
    expect(startedText({ started: 0, left: 2 })).toBe(STOPPED_COPY.noneYet);
    expect(startedText({ started: 0, left: 0 })).toBe(STOPPED_COPY.none);
  });

  it("keeps the notice and gives the reason after a press that failed", () => {
    const html = draw({ error: "The connection dropped. Try again." });
    expect(html).toContain('role="alert"');
    expect(html).toContain("Start them again");
  });

  it("closes the button for a machine that is off, and while a press runs", () => {
    const off = draw({ machineOff: true });
    expect(off).toMatch(/<button[^>]*disabled/);
    expect(off).toContain(STOPPED_COPY.machineOff);
    expect(draw({ busy: true })).toMatch(/<button[^>]*disabled/);
  });

  it("shows the agent of the open task only", () => {
    const html = draw({ runId: "run-2" });
    // The head of the block says that it stopped, so this part is the button.
    expect(html).toContain("Start it again");
    expect(html).not.toContain("Fix pump");
    expect(draw({ runId: "run-9" })).toBe("");
  });

  /** The ids that a press on the drawn button sends. */
  const press = (read: StoppedRead, runId?: string): string[] => {
    let sent: string[] = [];
    const find = (node: unknown): (() => void) | null => {
      if (Array.isArray(node)) return node.map(find).find(Boolean) ?? null;
      const props = (node as { props?: Record<string, unknown> } | null)?.props;
      if (!props) return null;
      return "data-stopped-start" in props ? (props.onClick as () => void) : find(props.children);
    };
    find(
      StoppedAgentsView({
        read, runId, busy: false, said: null, error: null, onStart: (ids) => (sent = ids), onReload: () => {},
      }),
    )?.();
    return sent;
  };

  // Mutation caught: the press sends each agent of the machine from a task card.
  it("sends the agent of the open task only", () => {
    expect(press(ready(3), "run-2")).toEqual(["run-2"]);
  });

  // Mutation caught: the list names the first five, and the press sends 64.
  it.each([1, 6, STOPPED_MAX])("names each agent that the press sends, with %i stopped", (n) => {
    const html = draw({ read: ready(n) });
    const named = [...html.matchAll(/data-stopped-name="([^"]+)"/g)].map((m) => m[1]);
    const sent = press(ready(n));
    expect(sent).toHaveLength(n);
    expect(named).toEqual(sent);
    expect(html).toContain(stoppedTitle(sent.length));
  });
});

describe("the read again", () => {
  it("keeps the agents on the screen when a later read fails", () => {
    expect(afterStoppedRead(ready(2), { kind: "error" })).toEqual(ready(2));
    expect(afterStoppedRead({ kind: "loading" }, { kind: "error" })).toEqual({ kind: "error" });
    expect(afterStoppedRead(ready(2), ready(1))).toEqual(ready(1));
    expect(afterStoppedRead(ready(2), { kind: "off" })).toEqual({ kind: "off" });
  });

  it("runs as often as the read of the machines", () => {
    expect(STOPPED_REREAD_MS).toBe(MACHINES_REREAD_MS);
  });

  it("knows if one run is on the list", () => {
    expect(isStopped(ready(2), "run-2")).toBe(true);
    expect(isStopped(ready(2), "run-9")).toBe(false);
    expect(isStopped(ready(2), null)).toBe(false);
    expect(isStopped({ kind: "error" }, "run-2")).toBe(false);
  });
});

describe("the line after a press", () => {
  // Mutation caught: a task card counts the other agents of the machine.
  it("judges the run of the task card, and not its neighbours", () => {
    const others = [agent(8), agent(9)];
    expect(pressText(0, others, "run-1")).toBe(STOPPED_COPY.noneOne);
    expect(pressText(0, [agent(1), ...others], "run-1")).toBe(STOPPED_COPY.noneYet);
    expect(pressText(0, others)).toBe(STOPPED_COPY.noneYet);
    expect(pressText(0, [])).toBe(STOPPED_COPY.none);
    expect(pressText(1, others, "run-1")).toBe("1 agent starts again.");
  });

  it("gives no reason when the read after the press failed", () => {
    expect(pressText(0, null, "run-1")).toBe(STOPPED_COPY.noneYet);
  });
});

describe("the wire", () => {
  const answer = (status: number, body: unknown) => {
    const calls: { url: string; init?: RequestInit }[] = [];
    vi.stubGlobal("fetch", async (url: string, init?: RequestInit) => {
      calls.push({ url, init });
      return new Response(JSON.stringify(body), { status, headers: { "Content-Type": "application/json" } });
    });
    return calls;
  };

  it("reads the rows and leaves a row with no id out", () => {
    const rows = parseStopped({ jobs: [{ run_id: "r", task_id: "t", title: "Pay", task_number: 7 }, { title: "x" }] });
    expect(rows).toEqual([{ runId: "r", taskId: "t", title: "Pay", taskNumber: 7 }]);
    expect(parseStopped(null)).toEqual([]);
    expect(parseStartAgain({ starts: [{ run_id: "n" }], left: 2 })).toEqual({ started: 1, newRunIds: ["n"], left: 2 });
  });

  it.each([404, 403])("draws nothing on a %i", async (status) => {
    answer(status, { detail: "No." });
    await expect(agentRunsApi.stoppedAgents("c-1")).resolves.toBeNull();
  });

  it("fails on another status", async () => {
    answer(500, { detail: "No." });
    await expect(agentRunsApi.stoppedAgents("c-1")).rejects.toThrow();
  });

  it("the press carries the ids that the person saw", async () => {
    const calls = answer(200, { starts: [{ run_id: "n" }], left: 1 });
    await expect(agentRunsApi.startAgain("c-1", ["a", "b"])).resolves.toMatchObject({ started: 1, left: 1 });
    expect(calls[0].url).toContain("agent-seats/c-1/lost-jobs");
    expect(calls[0].init?.method).toBe("POST");
    expect(JSON.parse(String(calls[0].init?.body))).toEqual({ run_ids: ["a", "b"] });
  });
});

describe("the words", () => {
  const said = [
    ...Object.values({ ...STOPPED_COPY, ...SILENT_COPY }).map((v) => (typeof v === "string" ? v : (v as (x: never) => string)(2 as never))),
    stoppedTitle(1), stoppedTitle(2), stoppedTitle(64), startedText({ started: 0, left: 0 }), startedText({ started: 1, left: 0 }),
    startedText({ started: 3, left: 0 }), agentTask(agent(1)), agentTask(agent(1, { title: " ", taskNumber: null })),
  ];

  // UX-5, as `agentBlock.test.ts` holds it.
  it("never names a word of the old model", () => {
    for (const text of said) {
      for (const word of ["Forge", "Foreman", "lane", "seat", "run", "job", "runner", "order"]) {
        expect(text).not.toMatch(new RegExp(`\\b${word}s?\\b`, "i"));
      }
    }
  });

  // Silence proves nothing: the machine can be alive under a new sign-in.
  it("never says that a silent machine is off or that its agent is gone", () => {
    for (const v of Object.values(SILENT_COPY)) {
      const text = typeof v === "string" ? v : (v as (...x: string[]) => string)("VJ PC", "14:05");
      expect(text).not.toMatch(/\b(is off|crashed|dead|died|lost|gone|stopped)\b/i);
    }
  });

  it("names no cause, because a crash gives the same report as a restart", () => {
    for (const text of said) expect(text).not.toMatch(/restart|crash|reboot/i);
  });
});

describe("where it draws", () => {
  const machines = parseAgentMachines({
    machines: ["ana@x.test", "ben@x.test"].map((email, i) => ({
      connection_id: `c-${i}`, member_email: email, reported_at: "2026-12-25T10:00:00Z", offline: false,
      mem_free_mb: 1, disk_free_mb: 1, load_1m: 1, sessions: 0, quota_state: "ok", leases: {}, idle_counts: {},
    })),
  })!;
  const slots = (me?: string | null) =>
    renderToStaticMarkup(
      createElement(MachinesBody, {
        read: { kind: "ready", data: machines }, nowMs: Date.parse("2026-12-25T10:00:30Z"), nameOf: (e: string) => e,
        me, pickedId: null, onPick: () => {}, onRetry: () => {},
      }),
    ).split("<li>").slice(1).map((row) => row.includes("data-machine-stopped"));

  // Mutation caught: an admin who sees each machine gets a button on the machine of another person.
  it("only on the row of an own machine", () => {
    expect(slots("ANA@x.test")).toEqual([true, false]);
    expect(slots(null)).toEqual([false, false]);
    expect(slots()).toEqual([false, false]);
  });

  const panel = readFileSync(resolve(__dirname, "AgentRunPanel.tsx"), "utf-8");

  it("the task block asks only with the flag on, for the person of the agent", () => {
    expect(panel).toMatch(/placesState\.forgeOn && seat && seat\.starts !== "when_open" && run !== null && isRunMember\(run, me\)/);
    expect(panel).toContain("connectionId: mayStop ? seat.id : null");
  });

  // Mutation caught: the head says "works on it" with a running time above the notice.
  it("the task block of a stopped agent says so, with no time, no Stop and no reply box", () => {
    const head = /\{lost \? \(\s+\/\/[^\n]*\n\s+<AgentBlockHead([\s\S]*?)\/>\s+\) : \(\s+<AgentBlockHead/.exec(panel)?.[1] ?? "";
    expect(head).toContain("title={STOPPED_COPY.one(who)}");
    expect(head).not.toMatch(/time=|end=|elapsed|Control/);
    for (const part of [
      "const quiet = lost || silent !== null;", "canReply && !quiet ?", 'blk === "starting" && !lost && !silent',
      '!asking && !quiet && ephemeral && live.status !== "failed" ? (',
    ]) expect(panel).toContain(part);
    expect(STOPPED_COPY.one("Claude Code")).toBe("Claude Code stopped before it finished");
  });

  const pill = (over: object) =>
    renderToStaticMarkup(createElement(AgentPill, { state: "working", clientVia: "mcp:claude.ai:claude-code", note: "Running the tests", ...over }));

  // Mutation caught: the pill of the task header reads "working" above a block that says "stopped".
  it("the pill of the task header reads the fact of the run block", () => {
    expect(pill({})).toContain("Claude Code working");
    for (const state of ["working", "stale", "queued"]) {
      const html = pill({ state, stopped: true });
      expect(html).toContain("Claude Code stopped<");
      expect(html).toContain(`title="${STOPPED_COPY.one("Claude Code")}"`);
      // `data-agent-pill` keeps the state of the server, for a script.
      expect(html.replace(/ data-agent-pill="\w+"/, "")).not.toMatch(/working|idle|Queued|Running/);
    }
    expect(agentStateVisual(AGENT_STOPPED_KEY)).toMatchObject({ hue: "amber", icon: "CircleAlert" });
    // One rule: the block and the pill read the same `lost`.
    expect(panel.match(/isStopped\(/g)).toHaveLength(1);
    expect(panel).toContain("useRunReport(task.id, lost, onRunStopped)");
    expect(panel).toContain("actAt: run?.last_agent_activity_at");
    const host = readFileSync(resolve(__dirname, "TaskPanel.tsx"), "utf-8");
    expect(host).toContain("stopped={stopped.id === task.id && stopped.stopped}");
    expect(host).toContain("onRunStopped={(id, s) => setStopped({ id, stopped: s })}");
    expect(readFileSync(resolve(__dirname, "TaskBody.tsx"), "utf-8")).toContain("onRunStopped={onRunStopped}");
  });

  // Mutation caught: "Answered · agent picks up next" above a block that says that no agent read the answer.
  it("reads silent while the machine is silent, whatever the state of the server (FORGE-4c-2)", () => {
    for (const state of ["answered", "queued", "working"]) {
      const html = pill({ state, silent: true, note: "I read the code" });
      expect(html).toContain("Machine is silent<");
      expect(html).toContain(`title="${SILENT_COPY.saved}"`);
      expect(html.replace(/ data-agent-pill="\w+"/, "")).not.toMatch(/picks up|Queued|working/);
      expect(html).toContain(agentStateChip(AGENT_STOPPED_KEY));
    }
    const host = readFileSync(resolve(__dirname, "TaskPanel.tsx"), "utf-8");
    expect(host).toContain("silent={silent.id === task.id && silent.silent}");
    expect(host).toContain("onRunSilent={(id, s) => setSilent({ id, silent: s })}");
    expect(readFileSync(resolve(__dirname, "TaskBody.tsx"), "utf-8")).toContain("onRunSilent={onRunSilent}");
    // Task 7417: an agent took the start.
    expect(host).toContain("taken={taken.id === task.id && taken.taken}");
    expect(host).toContain("onRunTaken={(id, t) => setTaken({ id, taken: t })}");
    expect(readFileSync(resolve(__dirname, "TaskBody.tsx"), "utf-8")).toContain("onRunTaken={onRunTaken}");
  });
});
