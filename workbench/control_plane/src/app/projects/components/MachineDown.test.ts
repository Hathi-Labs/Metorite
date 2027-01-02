/** MCAP-6b (task 7142): a machine that went down, on the map, the list, the phone, the card and the panel. */
import { readFileSync } from "node:fs";
import { fileURLToPath } from "node:url";

import { createElement } from "react";
import { renderToStaticMarkup } from "react-dom/server";
import { describe, expect, it } from "vitest";

import { layoutGraph } from "../lib/agentGraph";
import { activeCount, buildLensModel, cardFact, countStates } from "../lib/agentLenses";
import { isLive } from "../lib/agentProgram";
import { parseAgentMachines } from "../lib/agentMachines";
import { MACHINE_DOWN_H, parseAgentMap } from "../lib/agentMap";
import { run, session } from "../lib/agentLensesFixtures";
import { downMachines, downOf, downSessionIds, markStopped } from "../lib/machineStates";
import { NEW_VIEW } from "../lib/agentScale";
import { OPEN_TREE } from "../lib/agentTree";
import { AgentDetails, machineNodeSelection } from "./AgentDetails";
import { AgentLenses, type AgentLensesProps } from "./AgentLenses";
import { type Team, teamRollupParts } from "../lib/agentTeams";
import { batonBoard } from "../lib/agentBaton";
import { TileCounts } from "./AgentSquares";
import { SessionCard } from "./AgentSessionCard";
import { AgentsPhone } from "./AgentsPhone";
import { MachinesBody, StateRow } from "./MachinesPanel";

const NOW = Date.parse("2026-11-26T12:00:00Z");
const DOWN = { person: "ana@x.test", host: "home", host_kind: "server", state: "down", source: "report", down_since: "2026-11-26T11:30:00Z", silent_since: "2026-11-26T11:30:00Z", agents: 2, last_run_at: null, marked: false };
const REST = { ...DOWN, host: "pc", state: "resting", agents: 0, down_since: null };
const OLD = { ...DOWN, host: "old", state: "not_in_use", agents: 0, down_since: null, marked: true };
const mapWith = (machines?: unknown[], state = "quiet", viewer = "all") =>
  parseAgentMap({
    sessions: [session("a", { host: "home", host_kind: "server", state }), session("b", { host: "home", host_kind: "server", state }), session("c", { host: "pc", host_kind: "pc" })],
    runs: [run("r1", "a"), run("r2", "b"), run("r3", "c")],
    lines: [], count: 3, truncated: false, viewer, ...(machines ? { machines } : {}),
  })!;
const view = (map: ReturnType<typeof mapWith>, over: Partial<AgentLensesProps> = {}) =>
  renderToStaticMarkup(createElement(AgentLenses, { read: { kind: "ready", map }, nowMs: NOW, viewerEmail: "ana@x.test", phone: false, machinesRead: { kind: "off" }, onOpenTask: () => {}, ...over } as AgentLensesProps));

describe("the line above the map", () => {
  it.each([false, true])("says which machine is down, with See (phone %s)", (phone) => {
    const out = view(mapWith([DOWN]), { phone });
    expect(out).toContain('data-machine-down-line="1"');
    expect(out).toMatch(/home is down since .*2 agents stopped\./);
    expect(out).toContain(">See<");
  });
  it("shows nothing with the flag off or with a machine that only rests", () => {
    for (const map of [mapWith(), mapWith([REST])]) {
      const out = view(map);
      expect(out).not.toContain("data-machine-down-line=");
      expect(out).not.toContain("data-machine-down=");
    }
  });
});

describe("the node on the map", () => {
  const graph = (machines?: unknown[]) => {
    const map = mapWith(machines, "working");
    const model = buildLensModel(map);
    const down = downMachines(map.machines);
    return layoutGraph(model, {
      ...NEW_VIEW, mode: "all", unit: 1, find: "", nameOf: (e: string) => e, person: "", whole: { folds: OPEN_TREE, subs: new Map(), byMachine: true },
      downIds: downSessionIds(down, model.sessions), downOf: (p: string, h: string | null) => downOf(down, p, h),
    } as never);
  };
  it("keeps its place, says the outage and mutes its agents only", () => {
    const on = graph([DOWN]).nodes;
    const off = graph().nodes;
    expect(on.map((n) => n.id).sort()).toEqual(off.map((n) => n.id).sort());
    const home = on.find((n) => n.kind === "machine" && n.label === "home")!;
    expect(home).toMatchObject({ down: { agents: 2 } });
    expect(home.h - off.find((n) => n.id === home.id)!.h).toBe(MACHINE_DOWN_H);
    const muted = on.filter((n) => "session" in n && n.fade === "quiet").map((n) => ("session" in n ? n.session.id : ""));
    expect(muted.sort()).toEqual(["a", "b"]);
  });
  it("stays under Active, although its agents went quiet", () => {
    const out = view(mapWith([DOWN]), { initialLayout: "list" } as never);
    expect(out).toContain('data-machine-down="report"');
  });
});

describe("an agent that stopped with its machine (MCAP-6d)", () => {
  const rows = (out: string) => [...out.matchAll(/data-agent-outline-row="(?:orch|agent)".*?<\/li>/g)].map((m) => m[0]);
  it.each([false, true])("says Stopped in the list, and the machine counts it (phone %s)", (phone) => {
    const show = (machines?: unknown[]) => view(mapWith(machines), { phone, ...(phone ? {} : { initialLayout: "list" }) } as never);
    const on = show([DOWN]);
    if (phone) {
      // Active on the phone: one count for the two, and none of them under Idle.
      expect(on).toMatch(/>2 stopped</);
      expect(on).not.toMatch(/>\d+ idle</);
      expect(show()).toMatch(/>2 idle</);
      return;
    }
    const stopped = rows(on).filter((r) => r.includes("Stopped"));
    expect(stopped).toHaveLength(2);
    stopped.forEach((r) => expect(r).not.toContain("Idle"));
    expect(on).toContain("2 stopped");
    expect(show()).not.toMatch(/stopped/i);
  });
  it("opens the list of the stopped agents on the phone", () => {
    const map = mapWith([DOWN]);
    const model = buildLensModel(map);
    const marked = markStopped(model, downSessionIds(map.machines, model.sessions));
    const at = (state: string) => renderToStaticMarkup(createElement(AgentsPhone, { model: marked, nowMs: NOW, nameOf: (e: string) => e, onOpenSession: () => {}, onOpenTask: () => {}, onOpenProject: () => {}, questionsOn: false, initialPath: [{ kind: "state", state }] } as never));
    expect(at("stopped")).toContain("2 sessions");
    expect(at("stopped").match(/data-agent-lens-state="stopped"/g)).toHaveLength(2);
    expect(at("idle")).toContain("0 sessions");
  });
  it("counts once, also an agent that waited on CI, and keeps one object for each session", () => {
    const model = buildLensModel(mapWith([DOWN], "waiting"));
    const marked = markStopped(model, new Set(["a", "b"]));
    expect(countStates(model.sessions)).toMatchObject({ waiting: 2 });
    expect(countStates(marked.sessions)).toMatchObject({ waiting: 0, stopped: 2 });
    expect(model.sessions.filter((s) => isLive(s, NOW) && s.host === "home")).toHaveLength(2);
    expect(marked.sessions.filter((s) => isLive(s, NOW) && s.host === "home")).toHaveLength(0);
    expect(marked.sessions.filter((s) => s.host === "home").map((s) => cardFact(s, NOW))).toEqual(["Stopped", "Stopped"]);
    for (const g of marked.people.flatMap((p) => p.groups)) for (const s of g.sessions) expect(s).toBe(marked.byId.get(s.id));
    expect(markStopped(model, new Set())).toBe(model);
  });
});

describe("the count of the Machines button", () => {
  const button = (states: unknown[]) =>
    view(mapWith([DOWN]), { machinesRead: { kind: "ready", data: parseAgentMachines({ machines: [], states })! } }).match(/<button[^>]*data-agent-machines-button[^>]*>/)![0];
  it("says how many machines have no work, as the strip leaves them out", () => {
    expect(button([DOWN, REST, OLD])).toContain('title="Machines (2). 1 has no work."');
    expect(button([DOWN, { ...REST, host: "pc2" }, REST])).toContain('title="Machines (3). 2 have no work."');
    expect(button([DOWN])).toContain('title="Machines (1)"');
  });
});

describe("a machine that nobody uses", () => {
  it("leaves the Active map, with no alarm and no live agent", () => {
    const out = view(mapWith([{ ...DOWN, state: "not_in_use", down_since: null, agents: 0 }], "working"), { initialLayout: "list" } as never);
    expect(out).not.toContain("data-machine-down-line=");
    expect(out).not.toContain(">home<");
    expect(out).toContain(">pc<");
  });
});

describe("a machine that nobody uses, on the phone", () => {
  it("counts none of its agents as working", () => {
    const working = view(mapWith([REST], "working"), { phone: true });
    const aside = view(mapWith([{ ...DOWN, state: "not_in_use", down_since: null, agents: 0 }], "working"), { phone: true });
    const count = (out: string) => out.match(/(\d+) working/)?.[1];
    expect(Number(count(working))).toBeGreaterThan(Number(count(aside) ?? 0));
  });
});

describe("an agent that went quiet long before the outage", () => {
  it("stays out of the Active list and of the stopped agents", () => {
    const map = mapWith([DOWN]);
    map.sessions[1].last_at = "2026-11-20T11:00:00Z";
    const out = view(map, { initialLayout: "list" } as never);
    expect(out.match(/data-agent-outline-row="(orch|lane|agent|session)"/g) ?? []).toHaveLength(view(mapWith([DOWN]), { initialLayout: "list" } as never).match(/data-agent-outline-row="(orch|lane|agent|session)"/g)!.length - 1);
  });
});

describe("the card of the machine", () => {
  const card = (over: Record<string, unknown> = {}) => {
    const map = mapWith([DOWN]);
    const model = buildLensModel(map);
    const on = model.sessions.filter((s) => s.host === "home");
    return renderToStaticMarkup(createElement(AgentDetails, { model, selection: machineNodeSelection("ana@x.test", on)!, onSelect: () => {}, onOpenTask: () => {}, nameOf: (e: string) => e, nowMs: NOW, machines: map.machines, me: "ana@x.test", ...over } as never));
  };
  it("offers its two acts to its person", () => {
    const out = card();
    expect(out).toContain("data-machine-move");
    expect(out).toContain(">Stopped agents<");
    expect(out).not.toContain("Move its work");
    expect(out).toContain('data-machine-use="aside"');
  });
  it("offers no set aside to another member", () => {
    expect(card({ me: "ben@x.test" })).not.toContain("data-machine-use");
    expect(card({ me: "ben@x.test", admin: true })).toContain("data-machine-use");
  });
});

describe("the panel", () => {
  const body = (states?: unknown[]) =>
    renderToStaticMarkup(createElement(MachinesBody, { read: { kind: "ready", data: parseAgentMachines({ machines: [], states })! }, nowMs: NOW, nameOf: (e: string) => e, me: "ana@x.test", pickedId: null, onPick: () => {}, onRetry: () => {} }));
  it("shows down first, then the rest, and closes the group Not in use", () => {
    const out = body([OLD, REST, DOWN]);
    expect(out.indexOf('data-machine-state="down"')).toBeLessThan(out.indexOf('data-machine-state="resting"'));
    expect(out).toContain("Offline for 30 minutes. No work.");
    expect(out).toContain("Not in use");
    expect(out).not.toContain('data-machine-state="not_in_use"');
  });
});

describe("no view keeps the last state of an agent that stopped (MCAP-6d)", () => {
  const marked = (state: string, wait = {}) => {
    const map = parseAgentMap({
      sessions: [session("a", { host: "home", host_kind: "server", state }), session("b", { host: "home", host_kind: "server", state })],
      runs: [run("r1", "a", { state, ...wait }), run("r2", "b", { state, ...wait })],
      lines: [{ from: "a", to: "b" }], count: 2, truncated: false, viewer: "all", machines: [DOWN],
    })!;
    const plain = buildLensModel(map);
    return { map, plain, model: markStopped(plain, downSessionIds(map.machines, plain.sessions)) };
  };
  it.each(["working", "waiting"])("says Stopped alone on each card (%s before)", (state) => {
    const { map, model } = marked(state);
    const out = model.sessions.map((s) => renderToStaticMarkup(createElement(SessionCard, { session: s, nowMs: NOW, onOpen: () => {}, onMap: true }))).join("");
    expect(out).toContain("Stopped");
    expect(out).not.toMatch(/Working|Waiting|data-agent-edge="(working|wait)/);
    const list = view(map, { initialLayout: "list" } as never);
    expect(list).toContain("2 stopped");
    expect(list).not.toMatch(/[1-9]\d* working/i);
    expect(list).not.toMatch(/Working<[^>]*>[^<]*[1-9]/);
  });
  it("counts none as active, and no station holds one that waited on CI", () => {
    const { plain, model } = marked("waiting", { waiting_on: "ci", waiting_until: "2026-11-26T12:25:00Z" });
    const ci = (m: typeof plain) => batonBoard(m.sessions, NOW).stations.find((s) => s.key === "ci")!.count;
    expect([ci(plain), ci(model)]).toEqual([2, 0]);
    expect([activeCount(plain.sessions), activeCount(model.sessions)]).toEqual([2, 0]);
  });
  it("says stopped on a folded team, after a live state and before Idle", () => {
    const [stopped] = marked("working").model.sessions;
    const idle = { ...stopped, id: "i", stopped: undefined };
    const last = (members: unknown[]) => teamRollupParts({ members, topology: "pipeline", inferred: false } as unknown as Team).at(-1);
    expect(last([stopped, idle])).toBe("stopped");
    expect(last([stopped, { ...idle, state: "working" }])).toBe("working");
    expect(last([idle])).toBe("idle");
  });
  it("says the stopped ones in the counts of a phone row", () => {
    const out = renderToStaticMarkup(createElement(TileCounts, { counts: countStates(marked("working").model.sessions) }));
    expect(out).toContain(">2 stopped<");
    expect(out).not.toContain("idle or done");
  });
});

describe("the card of a machine whose agents waited on CI (MCAP-6d)", () => {
  it("calls none of them live", () => {
    const map = mapWith([DOWN], "waiting");
    const plain = buildLensModel(map);
    const model = markStopped(plain, downSessionIds(map.machines, plain.sessions));
    const on = model.sessions.filter((s) => s.host === "home");
    const out = renderToStaticMarkup(createElement(AgentDetails, { model, selection: machineNodeSelection("ana@x.test", on)!, onSelect: () => {}, onOpenTask: () => {}, nameOf: (e: string) => e, nowMs: NOW, machines: map.machines, me: "ana@x.test" } as never));
    expect(out).toContain("2 · 0 live");
    expect(out.match(/aria-label="Stopped"/g)).toHaveLength(2);
  });
});

describe("a row of the group Not in use", () => {
  const row = (marked: boolean, mayChange: boolean, state = "not_in_use") =>
    renderToStaticMarkup(createElement(StateRow, { state: { ...OLD, marked, state }, nowMs: NOW, ownerName: "Ana", mayChange, onChanged: () => {} } as never));
  it("has a button, or says why it has none", () => {
    expect(row(true, true)).toContain('data-machine-use="again"');
    expect(row(true, true)).not.toContain("Comes back when it works again.");
    for (const out of [row(false, true), row(true, false)]) {
      expect(out).not.toContain("data-machine-use");
      expect(out).toContain("Comes back when it works again.");
    }
    expect(row(false, false, "resting")).not.toContain("Comes back");
  });
});

describe("the right to change the machine of another person", () => {
  it("is the capability that the route asks for, and never the wider right to read", () => {
    const source = readFileSync(fileURLToPath(new URL("./AgentLenses.tsx", import.meta.url)), "utf-8");
    expect(source).toContain("managesMachines = hasCapability(access, ORG_WRITE_CAPABILITY)");
    // The card and the two forms of the panel.
    expect(source.match(/admin=\{managesMachines\}/g)).toHaveLength(3);
  });
});
