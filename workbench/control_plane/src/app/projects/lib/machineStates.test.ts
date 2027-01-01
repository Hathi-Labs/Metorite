import { describe, expect, it } from "vitest";

import { parseAgentMachines } from "./agentMachines";
import { parseAgentMap } from "./agentMap";
import {
  type MachineState,
  downLine,
  downOf,
  asideSessionIds,
  downSessionIds,
  machineDownWords,
  longAge,
  maySetAside,
  panelRows,
  parseMachineStates,
  seeTarget,
  stateWords,
  stoppedWith,
} from "./machineStates";
import { readsAgain } from "./useAgentMachines";

const NOW = new Date(2026, 11, 29, 12, 0).getTime();
const at = (h: number, m = 0) => new Date(2026, 11, 29, h, m).toISOString();
const st = (host: string | null, over: Partial<MachineState> = {}): MachineState => ({
  person: "ana@x.test", host, host_kind: "server", state: "active", source: "report",
  down_since: null, silent_since: null, agents: 0, last_run_at: null, marked: false, ...over,
});
const DOWN = st("home", { state: "down", down_since: at(11, 30), silent_since: at(11, 30), agents: 13 });
const record = (id: string, label: string | null, person = "ana@x.test") => ({ connection_id: id, member_email: person, host_label: label, reported_at: at(11, 30), offline: true });

const s = (id: string, host: string, state = "idle", person = "ana@x.test", lastAt: string | null = at(11, 29)) => ({ id, host, state, person, lastAt }) as never;

describe("the read", () => {
  it("is absent without a list, so an organization with the flag off draws nothing", () => {
    expect(parseMachineStates(undefined)).toBeUndefined();
    expect("states" in parseAgentMachines({ machines: [] })!).toBe(false);
    expect("machines" in parseAgentMap({ sessions: [], runs: [] })!).toBe(false);
  });
  it("leaves out a bad row and never a good one", () => {
    const rows = parseMachineStates([null, { person: "a" }, { person: "a", state: "odd" }, { ...DOWN }]);
    expect(rows).toEqual([DOWN]);
  });
  it("matches a machine by its person and its label, and never an unnamed one", () => {
    expect(downOf([DOWN], "ANA@x.test", " Home ")).toBe(DOWN);
    expect(downOf([DOWN], "ben@x.test", "home")).toBeNull();
    expect(downOf([st(null, { state: "down" })], "ana@x.test", null)).toBeNull();
    expect(downOf([st("home")], "ana@x.test", "home")).toBeNull();
  });
  it("mutes the agents of the machine that is down, and no other", () => {
    expect([...downSessionIds([DOWN], [s("a", "home"), s("b", "pc"), s("c", "home", "done"), s("d", "home", "idle", "ben@x.test")])]).toEqual(["a"]);
  });
  it("counts no agent that went quiet long before, that asks a person or that failed, and counts a wait on CI", () => {
    const all = [s("a", "home", "idle", "ana@x.test", at(9, 31)), s("b", "home", "idle", "ana@x.test", at(9, 29)), s("c", "home", "you"), s("d", "home", "waiting"), s("f", "home", "failed"), s("e", "home", "idle", "ana@x.test", null)];
    expect([...downSessionIds([DOWN], all)]).toEqual(["a", "d"]);
  });
  it("reads a question to another member as a question, for each viewer", () => {
    const asked = { id: "q", host: "home", state: "waiting", person: "ana@x.test", lastAt: at(11, 29), askedOf: "ana@x.test" } as never;
    expect(downSessionIds([DOWN], [asked]).size).toBe(0);
    expect(asideSessionIds([st("home", { state: "not_in_use" })], [asked]).size).toBe(0);
  });
  it("sets aside the agents of a machine that nobody uses, and keeps a question", () => {
    const aside = [st("home", { state: "not_in_use" })];
    expect([...asideSessionIds(aside, [s("a", "home", "working"), s("b", "home", "you"), s("c", "pc", "working")])]).toEqual(["a"]);
  });
});

describe("See", () => {
  const PC = { ...DOWN, host: "pc" };
  const on = [s("a", "home"), s("b", "pc")];
  it("opens the one machine, and the panel for more than one", () => {
    expect(seeTarget([DOWN], [DOWN], on)).toEqual([on[0]]);
    expect(seeTarget([DOWN, PC], [DOWN, PC], on)).toBe("panel");
  });
  it("never opens a panel that is off or that does not hold each machine", () => {
    expect(seeTarget([DOWN, PC], undefined, on)).toEqual([on[0]]);
    expect(seeTarget([PC, DOWN], [DOWN], [on[0]])).toEqual([on[0]]);
    expect(seeTarget([DOWN], undefined, [])).toBeNull();
    expect(seeTarget([DOWN], [DOWN], [])).toBe("panel");
  });
});

describe("the words", () => {
  it("says the time and the agents", () => {
    expect(machineDownWords(DOWN, NOW)).toMatch(/^Down since 11:30.*\. 13 agents stopped\.$/);
    expect(machineDownWords({ ...DOWN, agents: 1 }, NOW)).toContain("1 agent stopped.");
  });
  it("claims less when only the agents speak for the machine", () => {
    expect(machineDownWords({ ...DOWN, source: "runs" }, NOW)).toMatch(/^Seems down since/);
    expect(downLine([{ ...DOWN, source: "runs" }], NOW)).toMatch(/^home seems down since/);
  });
  it("draws one line for each outage together", () => {
    expect(downLine([], NOW)).toBeNull();
    expect(downLine([DOWN], NOW)).toMatch(/^home is down since 11:30.*\. 13 agents stopped\.$/);
    expect(downLine([DOWN, { ...DOWN, host: "pc", agents: 2 }], NOW)).toBe("2 machines are down. 15 agents stopped.");
    expect(downLine([DOWN, { ...DOWN, host: "pc", source: "runs" }], NOW)).toMatch(/^2 machines seem down\./);
  });
  it("counts a shared server once, and the computers of two people twice", () => {
    const bo = { ...DOWN, host: " Home", person: "bo@x.test", agents: 2, down_since: at(11, 20) };
    expect(downLine([DOWN, bo], NOW)).toMatch(/^home is down since 11:20.*\. 15 agents stopped\.$/);
    expect(downLine([{ ...DOWN, host_kind: "computer" }, { ...bo, host_kind: "computer" }], NOW)).toBe("2 machines are down. 15 agents stopped.");
  });
  it("says a rest with no alarm", () => {
    expect(stateWords(st("pc", { state: "resting", silent_since: new Date(NOW - 3 * 86_400_000).toISOString() }), NOW)).toBe("Offline for 3 days. No work.");
    expect(stateWords(st("pc", { state: "resting" }), NOW)).toBe("Offline. No work.");
    expect([longAge(5), longAge(3600), longAge(50 * 3600)]).toEqual(["1 minute", "1 hour", "2 days"]);
  });
});

describe("the rows of the panel", () => {
  const records = parseAgentMachines({ machines: [record("1", "old"), record("2", "home"), record("3", "pc")] })!.machines;
  it("keeps each record as a row with the states off", () => {
    expect(panelRows(records, undefined)).toEqual({ shown: records.map((r) => ({ record: r, state: null })), notInUse: [] });
  });
  it("puts down first, and what nobody uses in its own group", () => {
    const got = panelRows(records, [st("old", { state: "not_in_use" }), DOWN, st("pc", { state: "resting" }), st("cloud", { state: "not_in_use" })]);
    expect(got.shown.map((r) => r.state?.host)).toEqual(["home", "pc"]);
    expect(got.notInUse.map((r) => r.state?.host)).toEqual(["old", "cloud"]);
  });
  it("shows a machine once, and the agents with no machine name are no row", () => {
    const old = st("old", { state: "not_in_use" });
    const two = parseAgentMachines({ machines: [record("1", "old"), record("2", "old"), record("3", null)] })!.machines;
    const got = panelRows(two, [old, st(null)]);
    expect(got.notInUse).toHaveLength(1);
    expect(got.shown.map((r) => r.record?.connection_id)).toEqual(["3"]);
  });
  it("offers the act to the person and to an admin only", () => {
    expect(maySetAside(DOWN, "Ana@x.test", false)).toBe(true);
    expect(maySetAside(DOWN, "ben@x.test", false)).toBe(false);
    expect(maySetAside(DOWN, "ben@x.test", true)).toBe(true);
    expect(maySetAside(DOWN, null, false)).toBe(false);
    expect(maySetAside(st(null), "ana@x.test", true)).toBe(false);
  });
});

describe("what the reads and the cards do with a state", () => {
  it("reads the panel again while the server speaks of states", () => {
    const ready = (states?: MachineState[]) => ({ kind: "ready", data: { machines: [], states } }) as never;
    expect(readsAgain(ready([]))).toBe(true);
    expect(readsAgain(ready())).toBe(false);
  });
  it("tells a failed read of the states from the flag off, and reads again after it", () => {
    const answer = (over: object) => parseAgentMachines({ machines: [], ...over })!;
    expect(answer({ states: null }).states).toBeNull();
    expect(answer({})).not.toHaveProperty("states");
    expect(readsAgain({ kind: "ready", data: answer({ states: null }) })).toBe(true);
    expect(readsAgain({ kind: "ready", data: answer({}) })).toBe(false);
  });
  it("counts no agent that a Claude limit paused before the outage", () => {
    const paused = { ...(s("a", "home") as object), pausedLimit: "usage_limit" } as never;
    expect(stoppedWith(DOWN, s("a", "home"))).toBe(true);
    expect(stoppedWith(DOWN, paused)).toBe(false);
  });
  it("counts an agent at the exact edge of the live window, as the server does", () => {
    expect(stoppedWith(DOWN, s("a", "home", "idle", "ana@x.test", at(9, 30)))).toBe(true);
    expect(stoppedWith(DOWN, s("a", "home", "idle", "ana@x.test", at(9, 29)))).toBe(false);
  });
});
