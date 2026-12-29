/** MCAP-6b (task 7142): a machine that went down, on the map, the list, the phone, the card and the panel. */
import { readFileSync } from "node:fs";
import { fileURLToPath } from "node:url";

import { createElement } from "react";
import { renderToStaticMarkup } from "react-dom/server";
import { describe, expect, it } from "vitest";

import { layoutGraph } from "../lib/agentGraph";
import { buildLensModel } from "../lib/agentLenses";
import { parseAgentMachines } from "../lib/agentMachines";
import { MACHINE_DOWN_H, parseAgentMap } from "../lib/agentMap";
import { run, session } from "../lib/agentLensesFixtures";
import { downMachines, downOf, downSessionIds } from "../lib/machineStates";
import { NEW_VIEW } from "../lib/agentScale";
import { OPEN_TREE } from "../lib/agentTree";
import { AgentDetails, machineNodeSelection } from "./AgentDetails";
import { AgentLenses, type AgentLensesProps } from "./AgentLenses";
import { MachinesBody } from "./MachinesPanel";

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
  it("stays out of the Active list and of Move its work", () => {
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
    expect(out).toContain("Offline since 30 minutes. No work.");
    expect(out).toContain("Not in use");
    expect(out).not.toContain('data-machine-state="not_in_use"');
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
