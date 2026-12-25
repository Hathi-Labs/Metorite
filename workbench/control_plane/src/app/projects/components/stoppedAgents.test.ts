/**
 * FORGE-10b (task 5963, `metorite_forge.md` §14.2): the agents of an own
 * machine that stopped before they finished, and the press that starts them.
 */
import { readFileSync } from "node:fs";
import { resolve } from "node:path";

import { createElement } from "react";
import { renderToStaticMarkup } from "react-dom/server";
import { afterEach, describe, expect, it, vi } from "vitest";

import { agentRunsApi } from "../lib/api";
import {
  type StoppedAgent,
  type StoppedRead,
  STOPPED_COPY,
  agentTask,
  parseStartAgain,
  parseStopped,
  startedText,
  stoppedTitle,
} from "../lib/stoppedAgents";
import { parseAgentMachines } from "../lib/agentMachines";
import { MachinesBody } from "./MachinesPanel";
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

  it("names five tasks and counts the rest", () => {
    const html = draw({ read: ready(8) });
    expect(html.match(/<li[ >]/g)).toHaveLength(6);
    expect(html).toContain("and 3 more");
  });

  it("shows the agent of the open task only", () => {
    const html = draw({ runId: "run-2" });
    expect(html).toContain(STOPPED_COPY.one);
    expect(html).not.toContain("Fix pump");
    expect(draw({ runId: "run-9" })).toBe("");
  });

  // Mutation caught: the press sends each agent of the machine from a task card.
  it("sends the ids of the agents on the screen", () => {
    const sent: string[][] = [];
    const press = (runId?: string) => {
      const tree = StoppedAgentsView({
        read: ready(3), runId, busy: false, said: null, error: null, onStart: (ids) => sent.push(ids), onReload: () => {},
      });
      const find = (node: unknown): (() => void) | null => {
        if (Array.isArray(node)) return node.map(find).find(Boolean) ?? null;
        const props = (node as { props?: Record<string, unknown> } | null)?.props;
        if (!props) return null;
        return "data-stopped-start" in props ? (props.onClick as () => void) : find(props.children);
      };
      find(tree)?.();
    };
    press();
    press("run-2");
    expect(sent).toEqual([["run-1", "run-2", "run-3"], ["run-2"]]);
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
    ...Object.values(STOPPED_COPY).map((v) => (typeof v === "string" ? v : v(2))),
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

  it("the task block asks only with the flag on, for the person of the agent", () => {
    const panel = readFileSync(resolve(__dirname, "AgentRunPanel.tsx"), "utf-8");
    expect(panel).toMatch(/placesState\.forgeOn && place && place\.starts !== "when_open" && isRunMember\(live, me\)/);
  });
});
