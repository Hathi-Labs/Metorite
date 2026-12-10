import { describe, expect, it } from "vitest";

import {
  type Graph,
  type GraphNode,
  type GraphOptions,
  COLUMN_GAP,
  CURVE_GAP,
  GRAPH_H,
  GRAPH_W,
  ROOT_ID,
  TREE_X,
  TREE_X_BY_MACHINE,
  drawnContextIds,
  layoutGraph,
} from "./agentGraph";
import { parseAgentMap } from "./agentMap";
import { CLEAR, curvePoints, nearBoxes } from "./agentLines";
import { batonBoard } from "./agentBaton";
import { type SubRow, buildLensModel } from "./agentLenses";
import { mapOf, run, session, workingFleet } from "./agentLensesFixtures";
import { type ProgramFact, factText, programStrip, scaleFacts } from "./agentProgram";
import { CARDS_MAX, NEW_VIEW } from "./agentScale";
import { DEFAULT_BY_MACHINE } from "./agentMapLayout";
import {
  FOLDED_TREE,
  NO_MACHINE_WORD,
  OPEN_TREE,
  type TreeFolds,
  branchIds,
  drawnSessionIds,
  pruneFolds,
  treeFoldIds,
  findPath,
  foldsToLevel,
  hiddenBy,
  isFolded,
  machineChip,
  machineCount,
  machineNodeId,
  machinesTip,
  namedMachines,
  noMachineHint,
  openAll,
  openToLevel,
  outlineRows,
  pathTo,
  agentRollupParts,
  rollupParts,
  rollupText,
  scaleCounts,
  sessionsOfChip,
  subsNodeId,
  toggleFold,
  treeNodeCount,
  wholeTree,
} from "./agentTree";

const ANA = "ana@x.test";
const BEN = "ben@x.test";
const subs = (total: number, working = 0) => ({ total, working, failed: 0, done: total - working, names: ["builder"] });

/**
 * Ana: `boss` on a server dispatched `lane-1` (a laptop) and `lane-2` (no
 * machine). `lone` runs on the laptop with no orchestrator. `old` is done.
 * Ben: `b-orch` in the cloud dispatched `b-1` and `b-2`. `b-2` holds 3 sub-agents.
 */
const wholeFleet = () =>
  mapOf(
    [
      session("boss", { host: "box-1", host_kind: "server", host_source: "reported", subagents: subs(0) }),
      session("lane-1", { host: "laptop", host_kind: "computer", host_source: "reported", subagents: subs(2, 1) }),
      session("lane-2", { state: "waiting_on_person", subagents: subs(0) }),
      session("lone", { host: "laptop", host_kind: "computer", host_source: "reported", state: "quiet", subagents: subs(0) }),
      session("old", { state: "done", last_at: "2026-11-20T10:00:00Z", subagents: subs(0) }),
      session("b-orch", { person: BEN, host: "web", host_kind: "cloud", host_source: "reported", subagents: subs(0) }),
      session("b-1", { person: BEN, host: "web", host_kind: "cloud", host_source: "reported", subagents: subs(0) }),
      session("b-2", { person: BEN, host: "web", host_kind: "cloud", host_source: "reported", subagents: subs(3, 2) }),
    ],
    [run("r-boss", "boss"), run("r-l1", "lane-1"), run("r-l2", "lane-2", { state: "awaiting" }), run("r-b", "b-orch")],
    [
      { from: "boss", to: "lane-1" },
      { from: "boss", to: "lane-2" },
      { from: "b-orch", to: "b-1" },
      { from: "b-orch", to: "b-2" },
    ],
  );
const model = buildLensModel(wholeFleet(), new Map(), { email: ANA });
const rows = (n: number, of: string): SubRow[] =>
  Array.from({ length: n }, (_, i) => ({ id: `${of}-c${i}`, name: `sub ${i}`, state: "working", model: null, age: 60 }));
const SUBS = new Map<string, SubRow[]>([
  ["lane-1", rows(2, "lane-1")],
  ["b-2", rows(3, "b-2")],
]);

/**
 * The options of the map with "Group by machine" ON, the default of the view
 * (AMR-20d, `DEFAULT_BY_MACHINE`). A test that gives its own `whole` with no
 * `byMachine` draws no machine level, as the switch OFF does. `flatOptions` is
 * the switch OFF.
 */
const options = (over: Partial<GraphOptions> = {}, folds: TreeFolds = OPEN_TREE): GraphOptions => ({
  ...NEW_VIEW,
  mode: "all",
  person: "",
  find: "",
  pin: null,
  unit: 1,
  nameOf: (e) => e,
  whole: { folds, subs: SUBS, byMachine: true },
  ...over,
});
const flatOptions = (folds: TreeFolds = OPEN_TREE): GraphOptions => options({ whole: { folds, subs: SUBS } });
/** The tree with "Group by machine" ON. */
const tree = wholeTree(model, { person: "", byMachine: true });
/** AMR-20: the tree with the switch OFF, with no machine level. */
const flat = wholeTree(model, { person: "" });
const ids = (g: Graph) => new Set(g.nodes.map((n) => n.id));
const node = (g: Graph, id: string) => g.nodes.find((n) => n.id === id);
const kind = <K extends GraphNode["kind"]>(g: Graph, k: K) =>
  g.nodes.filter((n): n is Extract<GraphNode, { kind: K }> => n.kind === k);
const cards = (g: Graph) => g.nodes.flatMap((n) => (n.kind === "session" || n.kind === "orch" ? [n.session.id] : []));

function expectNoOverlap(g: Graph) {
  for (const a of g.nodes) {
    for (const b of g.nodes) {
      if (a.id >= b.id) continue;
      const hit = a.x < b.x + b.w && b.x < a.x + a.w && a.y < b.y + b.h && b.y < a.y + a.h;
      expect(hit, `${a.id} and ${b.id}`).toBe(false);
    }
  }
}
function expectWholeLines(g: Graph) {
  const have = ids(g);
  for (const e of g.edges) expect([have.has(e.from), have.has(e.to)], e.id).toEqual([true, true]);
}

describe("the whole tree with Group by machine (AMR-7, AMR-20)", () => {
  it("groups each person by machine, with THE machine grouping", () => {
    const ana = tree.people.find((p) => p.person === ANA)!;
    // The kinds come in the order of "Group by machine": computer, server, then no machine.
    expect(ana.machines.map((m) => m.place.host)).toEqual(["laptop", "box-1", null]);
    // AMR-20d: every agent stands under the machine of its OWN host. boss runs on box-1,
    // and its lanes run elsewhere, so it holds none of them.
    const server = ana.machines[1];
    expect(server.sessions.map((s) => s.id)).toEqual(["boss"]);
    const unit = server.units[0];
    expect(unit.kind === "group" && unit.lanes).toEqual([]);
    // Its lanes keep the order of the map (lane-2 needs Ana, so it comes first), each under its own machine.
    expect(unit.kind === "group" && unit.apart!.map((s) => s.id)).toEqual(["lane-2", "lane-1"]);
    expect(ana.machines[0].sessions.map((s) => s.id)).toEqual(["lane-1", "lone"]);
    const lane1 = ana.machines[0].units[0];
    expect(lane1.kind === "lane" && lane1.of?.id).toBe("boss");
    // A lane with no host stands under the one "Machine not named" node of the person.
    expect(ana.machines[2].id).toBe(machineNodeId(ANA, "none"));
    expect(ana.machines[2].sessions.map((s) => s.id)).toEqual(["lane-2", "old"]);
  });
  it("names a machine with no host 'Machine not named'", () => {
    const g = layoutGraph(model, options());
    const unnamed = kind(g, "machine").find((m) => m.machineKey === "none")!;
    expect(unnamed.label).toBe(NO_MACHINE_WORD);
  });
  it("lays out the columns person > machine > orchestrator > agent > sub-agent", () => {
    const g = layoutGraph(model, options());
    expect(node(g, ROOT_ID)!.x).toBe(TREE_X_BY_MACHINE.root);
    expect(node(g, `p:${ANA}`)!.x).toBe(TREE_X_BY_MACHINE.person);
    expect(node(g, machineNodeId(BEN, "host|web"))!.x).toBe(TREE_X_BY_MACHINE.machine);
    expect(node(g, "s:b-orch")!.x).toBe(TREE_X_BY_MACHINE.orch);
    expect(node(g, "s:b-2")!.x).toBe(TREE_X_BY_MACHINE.session);
    expect(node(g, "u:b-2:b-2-c0")!.x).toBe(TREE_X_BY_MACHINE.sub);
    expectNoOverlap(g);
    expectWholeLines(g);
  });
  it("draws every level open: each agent, idle and done too, and every sub-agent row", () => {
    const g = layoutGraph(model, options());
    expect(cards(g).sort()).toEqual(["b-1", "b-2", "b-orch", "boss", "lane-1", "lane-2", "lone", "old"]);
    expect(kind(g, "sub")).toHaveLength(5);
    // An idle or done agent draws dimmed. An active one does not.
    expect(node(g, "s:old")!.fade).toBe("quiet");
    expect(node(g, "s:lone")!.fade).toBe("quiet");
    expect(node(g, "s:lane-1")!.fade).toBeUndefined();
  });
  it("folds no card past the bound of the map", () => {
    const big = buildLensModel(workingFleet(120), new Map(), { email: ANA });
    const g = layoutGraph(big, options({ whole: { folds: OPEN_TREE, subs: new Map() } }));
    expect(cards(g)).toHaveLength(120);
    expect(cards(g).length).toBeGreaterThan(CARDS_MAX);
    expect(kind(g, "bucket")).toHaveLength(0);
    expect(kind(g, "rest")).toHaveLength(0);
  });
  it("hangs a lane from its orchestrator with the dispatch line, and the machine from its person", () => {
    const g = layoutGraph(model, options());
    const pairs = g.edges.map((e) => `${e.from}>${e.to}:${e.kind}`);
    expect(pairs).toEqual(
      expect.arrayContaining([
        `${ROOT_ID}>p:${ANA}:tree`,
        `p:${ANA}>${machineNodeId(ANA, "host|box-1")}:tree`,
        `${machineNodeId(ANA, "host|box-1")}>s:boss:tree`,
        "s:boss>s:lane-1:dispatch",
        `${machineNodeId(ANA, "host|laptop")}>s:lone:tree`,
      ]),
    );
  });
  it("shows a loading row while the tree read loads, and '+N more' past the rows it sent", () => {
    const loading = layoutGraph(model, options({ whole: { folds: OPEN_TREE, subs: null } }));
    expect(kind(loading, "subnote").map((n) => n.sessionId).sort()).toEqual(["b-2", "lane-1"]);
    const cut = layoutGraph(model, options({ whole: { folds: OPEN_TREE, subs: new Map([["b-2", rows(1, "b-2")]]) } }));
    expect(kind(cut, "submore").find((n) => n.sessionId === "b-2")!.count).toBe(2);
  });
});

describe("the folds of the whole map", () => {
  it("folds one node in place: it keeps its place, and the other branches stay", () => {
    const open = layoutGraph(model, options());
    const server = machineNodeId(ANA, "host|box-1");
    const folds = toggleFold(OPEN_TREE, tree, server, false);
    expect(isFolded(folds, server)).toBe(true);
    const g = layoutGraph(model, options({}, folds));
    const m = node(g, server)!;
    expect(m.kind === "machine" && m.folded).toBe(true);
    expect(m.x).toBe(node(open, server)!.x);
    // The sessions under it draw no card. Every other branch stays.
    // AMR-20d: only boss runs on box-1. Its lanes stand under their own machines and stay.
    expect(cards(g)).not.toContain("boss");
    for (const kept of ["lane-1", "lane-2", "lone", "old", "b-orch", "b-1", "b-2"]) expect(cards(g)).toContain(kept);
    expect(ids(g).has(`p:${BEN}`)).toBe(true);
    expectWholeLines(g);
  });
  it("Shift and a click folds the whole branch, and opens it again", () => {
    const deep = toggleFold(OPEN_TREE, tree, `p:${BEN}`, true);
    for (const id of branchIds(tree, `p:${BEN}`)) expect(isFolded(deep, id), id).toBe(true);
    expect(branchIds(tree, `p:${BEN}`)).toEqual([`p:${BEN}`, machineNodeId(BEN, "host|web"), "s:b-orch", subsNodeId("b-2")]);
    // A plain click opens the person only: what is under it stays folded.
    const one = toggleFold(deep, tree, `p:${BEN}`, false);
    expect(isFolded(one, `p:${BEN}`)).toBe(false);
    expect(isFolded(one, "s:b-orch")).toBe(true);
    // Shift and a click opens the whole branch.
    const all = toggleFold(deep, tree, `p:${BEN}`, true);
    expect(all.flip.size).toBe(0);
  });
  it("folds the sub-agent rows of one agent with its own chevron", () => {
    const folds = toggleFold(OPEN_TREE, tree, subsNodeId("b-2"), false);
    const g = layoutGraph(model, options({}, folds));
    expect(kind(g, "sub").every((n) => n.sessionId !== "b-2")).toBe(true);
    const card = node(g, "s:b-2")!;
    expect(card.kind === "session" && card.subsOpen).toBe(false);
  });
  it("Collapse all folds every person and keeps the root open. Expand all opens all", () => {
    const g = layoutGraph(model, options({}, FOLDED_TREE));
    expect(isFolded(FOLDED_TREE, ROOT_ID)).toBe(false);
    expect(kind(g, "person").every((p) => p.folded)).toBe(true);
    expect(cards(g)).toEqual([]);
    expect(isFolded(OPEN_TREE, `p:${ANA}`)).toBe(false);
  });
  it("opens the map to the level of a number of the scale strip", () => {
    const toMachines = foldsToLevel(tree, "machines");
    const g = layoutGraph(model, options({}, toMachines));
    expect(kind(g, "machine").every((m) => m.folded)).toBe(true);
    expect(kind(g, "person").every((p) => !p.folded)).toBe(true);
    expect(cards(g)).toEqual([]);
    const toOrch = layoutGraph(model, options({}, foldsToLevel(tree, "orchestrators")));
    // AMR-20d: the lanes of boss stand apart from it, under their own machines, so they still draw.
    expect(cards(toOrch).sort()).toEqual(["b-orch", "boss", "lane-1", "lane-2", "lone", "old"]);
    expect(kind(toOrch, "sub")).toHaveLength(0);
    expect(foldsToLevel(tree, "subagents")).toEqual(OPEN_TREE);
  });
  it("says which sessions a fold hides, so their details close", () => {
    expect([...hiddenBy(tree, "s:b-orch")].sort()).toEqual(["b-1", "b-2"]);
    // AMR-20d: a fold of boss hides no lane: each one stands under its own machine.
    expect(hiddenBy(tree, "s:boss").size).toBe(0);
    expect([...hiddenBy(flat, "s:boss")].sort()).toEqual(["lane-1", "lane-2"]);
    expect(hiddenBy(tree, ROOT_ID).size).toBe(8);
  });
  it("opens the way to one session and keeps every other fold", () => {
    const folded = toggleFold(toggleFold(FOLDED_TREE, tree, `p:${ANA}`, false), tree, `p:${ANA}`, false);
    const way = pathTo(tree, "b-1");
    expect(way).toEqual([ROOT_ID, `p:${BEN}`, machineNodeId(BEN, "host|web"), "s:b-orch"]);
    // AMR-20d: the way to a lane apart from its orchestrator runs through its own machine.
    expect(pathTo(tree, "lane-1")).toEqual([ROOT_ID, `p:${ANA}`, machineNodeId(ANA, "host|laptop")]);
    const next = openAll(folded, way);
    for (const id of way) expect(isFolded(next, id)).toBe(false);
    expect(isFolded(next, `p:${ANA}`)).toBe(true);
  });
});

describe("a click never removes a branch", () => {
  it("keeps every node when a session is selected", () => {
    const before = layoutGraph(model, options());
    const after = layoutGraph(model, options({ pin: "b-1" }));
    expect(ids(after)).toEqual(ids(before));
  });
  it("keeps the selected session in the tree under the ended fold", () => {
    const ended = { ids: new Set(["old"]), open: false };
    expect(wholeTree(model, { person: "", ended }).sessions.map((s) => s.id)).not.toContain("old");
    expect(wholeTree(model, { person: "", ended, pin: "old" }).sessions.map((s) => s.id)).toContain("old");
  });
});

describe("the rollups and the scale counts", () => {
  it("says what a folded node holds", () => {
    const ana = tree.people.find((p) => p.person === ANA)!;
    expect(rollupText(ana.sessions)).toBe("1 needs you · 5 agents · 2 subagents · 2 working");
    expect(rollupText(ana.machines[1].sessions)).toBe("1 agent · 1 working");
  });
  it("draws the rollup on a machine and on a folded orchestrator", () => {
    const folds = toggleFold(OPEN_TREE, tree, "s:b-orch", false);
    const g = layoutGraph(model, options({}, folds));
    const orch = node(g, "s:b-orch")!;
    expect(orch.kind === "orch" && orch.folded && orch.hidden).toBe(2);
    expect(orch.kind === "orch" && orch.subsOpen).toBe(false);
  });
  it("counts the people, machines, orchestrators, agents, sub-agents and working agents", () => {
    // "Machine not named" is not a machine: it counts apart, in `unnamed`.
    expect(scaleCounts(tree)).toEqual({ people: 2, machines: 3, unnamed: 2, orchestrators: 2, agents: 8, subagents: 5, working: 5 });
    const facts = scaleFacts(scaleCounts(tree));
    expect(facts.map((f) => f.text)).toEqual([
      "2 people",
      "3 machines",
      "2 orchestrators",
      "8 agents",
      "5 subagents",
      "5 working now",
    ]);
    expect(facts.every((f) => f.filter !== null)).toBe(true);
    expect(facts.find((f) => f.key === "machines")!.title).toBe("3 machines, and agents with no machine named");
    const cut = scaleFacts({ people: 1, machines: 1, unnamed: 0, orchestrators: 0, agents: 1, subagents: 0, working: 0 }, { truncated: true, doneFolded: true });
    expect(cut.map((f) => f.text)).toEqual([
      "1+ person",
      "1+ machine",
      "0+ orchestrators",
      "1+ agent",
      "0+ subagents",
      "0+ working now",
      "Done folded: over 1,500 nodes",
    ]);
    expect(cut.at(-1)!.filter).toBeNull();
  });
  it("counts the nodes of the open tree for the bound of 1,500", () => {
    // The root, 2 people, 4 machines, 8 sessions and 5 sub-agents.
    expect(treeNodeCount(tree, SUBS)).toBe(1 + 2 + 4 + 8 + 5);
  });
  it("scopes the counts to the People choice", () => {
    expect(scaleCounts(wholeTree(model, { person: BEN })).agents).toBe(3);
  });
});

describe("find on the whole map", () => {
  it("opens the path to each match, dims the rest and removes nothing", () => {
    const folded = toggleFold(OPEN_TREE, tree, `p:${ANA}`, false);
    const plain = layoutGraph(model, options({}, folded));
    const g = layoutGraph(model, options({ find: "lane-1" }, folded));
    // The fold of Ana gives way on the path to the match.
    expect(cards(g)).toContain("lane-1");
    expect(node(g, "s:lane-1")!.fade).toBeUndefined();
    // AMR-20d: the way runs through the machine of lane-1, not through boss.
    expect(node(g, machineNodeId(ANA, "host|laptop"))!.fade).toBeUndefined();
    expect(node(g, `p:${ANA}`)!.fade).toBeUndefined();
    // Everything off the path is dimmed, and still there.
    expect(node(g, "s:b-2")!.fade).toBe("miss");
    expect(node(g, `p:${BEN}`)!.fade).toBe("miss");
    for (const id of ids(plain)) if (id !== `p:${ANA}`) expect(ids(g).has(id), id).toBe(true);
    expect(g.matches).toEqual(["s:lane-1"]);
  });
  it("opens the sub-agent rows of a session that a sub-agent name matches", () => {
    const path = findPath(tree, "builder", (e) => e)!;
    expect(path.matches.has("b-2")).toBe(true);
    expect(path.open.has(subsNodeId("b-2"))).toBe(true);
    expect(findPath(tree, "  ", (e) => e)).toBeNull();
  });
});

describe("the phone outline (item 10)", () => {
  const kinds = (rows: ReturnType<typeof outlineRows>) => rows.map((r) => `${r.depth}:${r.kind}:${r.id}`);
  it("lists the same levels as the whole map: person > machine > orchestrator > agent > sub-agent", () => {
    const rows = outlineRows(tree, OPEN_TREE, { subs: SUBS });
    const ben = kinds(rows).filter((k) => k.includes("b-") || k.includes(BEN));
    expect(ben).toEqual([
      `0:person:p:${BEN}`,
      `1:machine:${machineNodeId(BEN, "host|web")}`,
      "2:orch:s:b-orch",
      "3:agent:s:b-1",
      "3:agent:s:b-2",
      "4:sub:u:b-2:b-2-c0",
      "4:sub:u:b-2:b-2-c1",
      "4:sub:u:b-2:b-2-c2",
    ]);
    // A lane with no orchestrator sits at the orchestrator level, under its machine.
    expect(kinds(rows)).toContain("2:agent:s:lone");
    expect(rows.find((r) => r.id === "s:old")!.fade).toBe("quiet");
  });
  it("folds with the one TreeFolds of the whole map, and Shift folds the branch", () => {
    const one = toggleFold(OPEN_TREE, tree, "s:b-orch", false);
    const rows = outlineRows(tree, one, { subs: SUBS });
    const orch = rows.find((r) => r.id === "s:b-orch")!;
    expect(orch.kind === "orch" && orch.folded).toBe(true);
    expect(rows.some((r) => r.id === "s:b-1")).toBe(false);
    // The other branches stay.
    expect(rows.some((r) => r.id === "s:lane-1")).toBe(true);
    const deep = toggleFold(OPEN_TREE, tree, `p:${BEN}`, true);
    const ben = outlineRows(tree, deep, { subs: SUBS }).filter((r) => r.id.includes(BEN) || r.id.includes("b-"));
    expect(ben.map((r) => r.id)).toEqual([`p:${BEN}`]);
    // Collapse all: one row for each person.
    expect(outlineRows(tree, FOLDED_TREE).map((r) => r.kind)).toEqual(["person", "person"]);
  });
  it("folds the sub-agent rows of one agent with its own chevron", () => {
    const folds = toggleFold(OPEN_TREE, tree, subsNodeId("b-2"), false);
    const rows = outlineRows(tree, folds, { subs: SUBS });
    const agent = rows.find((r) => r.id === "s:b-2")!;
    expect(agent.kind === "agent" && agent.folded).toBe(true);
    expect(rows.some((r) => r.kind === "sub" && r.session.id === "b-2")).toBe(false);
    const solo = rows.find((r) => r.id === "s:b-1")!;
    expect(solo.kind === "agent" && solo.folded).toBeNull();
  });
  it("shows a loading row, then '+N more' past the rows the read sent", () => {
    const loading = outlineRows(tree, OPEN_TREE, { subs: null });
    expect(loading.filter((r) => r.kind === "subrest").every((r) => r.kind === "subrest" && r.count === null)).toBe(true);
    const cut = outlineRows(tree, OPEN_TREE, { subs: new Map([["b-2", rows(1, "b-2")]]) });
    const rest = cut.find((r) => r.kind === "subrest" && r.session.id === "b-2")!;
    expect(rest.kind === "subrest" && rest.count).toBe(2);
  });
  it("find opens the path to each match and dims the rest", () => {
    const folded = toggleFold(OPEN_TREE, tree, `p:${ANA}`, false);
    const rows = outlineRows(tree, folded, { find: "lane-1", subs: SUBS });
    expect(rows.find((r) => r.id === "s:lane-1")!.fade).toBeUndefined();
    expect(rows.find((r) => r.id === `p:${ANA}`)!.fade).toBeUndefined();
    expect(rows.find((r) => r.id === "s:b-2")!.fade).toBe("miss");
    expect(rows.find((r) => r.id === `p:${BEN}`)!.fade).toBe("miss");
  });
});

describe("the review repairs (AMR-7)", () => {
  it("P1: a failed tree read ends: the canvas note and the outline say the rows did not load", () => {
    const g = layoutGraph(model, options({ whole: { folds: OPEN_TREE, subs: null, failed: true } }));
    const notes = kind(g, "subnote");
    expect(notes.length).toBe(2);
    expect(notes.every((n) => n.failed)).toBe(true);
    const rows = outlineRows(tree, OPEN_TREE, { subs: null, failed: true }).filter((r) => r.kind === "subrest");
    expect(rows.length).toBe(2);
    expect(rows.every((r) => r.kind === "subrest" && r.failed === true)).toBe(true);
  });
  it("P1: a good read that the node cap cut to no row reads '+N more', never loading", () => {
    const good = new Map([["lane-1", rows(2, "lane-1")]]);
    const g = layoutGraph(model, options({ whole: { folds: OPEN_TREE, subs: good } }));
    expect(kind(g, "subnote")).toHaveLength(0);
    expect(kind(g, "submore").find((n) => n.sessionId === "b-2")!.count).toBe(3);
    const rest = outlineRows(tree, OPEN_TREE, { subs: good }).find((r) => r.kind === "subrest" && r.session.id === "b-2")!;
    expect(rest.kind === "subrest" && rest.count).toBe(3);
  });
  it("P2: counts a host of two people once, though each person has a machine node, and never 'Machine not named'", () => {
    const two = buildLensModel(
      mapOf([
        session("a1", { subagents: subs(0) }),
        session("b1", { person: BEN, subagents: subs(0) }),
        session("a2", { host: "shared-box", host_kind: "server", host_source: "reported", subagents: subs(0) }),
        session("b2", { person: BEN, host: "shared-box", host_kind: "server", host_source: "reported", subagents: subs(0) }),
      ]),
      new Map(),
      { email: ANA },
    );
    const t = wholeTree(two, { person: "" });
    const counts = scaleCounts(t);
    const drawn = layoutGraph(two, options({ whole: { folds: OPEN_TREE, subs: new Map() } }));
    const grouped = layoutGraph(two, options({ whole: { folds: OPEN_TREE, subs: new Map(), byMachine: true } }));
    // AMR-20: the default map draws no machine node, and the count keeps its rule.
    expect(kind(drawn, "machine")).toHaveLength(0);
    const machineNodes = kind(grouped, "machine");
    expect(machineNodes).toHaveLength(4);
    // AMR-20c: two people on one shared box are two machine nodes and one machine.
    expect(machineNodes.filter((m) => m.machineKey !== "none")).toHaveLength(2);
    expect(counts.machines).toBe(1);
    expect(counts.unnamed).toBe(2);
    expect(scaleFacts(counts).find((f) => f.key === "machines")!.text).toBe("1 machine");
  });
  it("P2: '+' follows the cut: the sessions or the sub-agents, each alone", () => {
    const counts = scaleCounts(tree);
    const text = (cut: { sessions: number; subagents: number }) =>
      Object.fromEntries(scaleFacts(counts, { cut, truncated: true }).map((f) => [f.key, f.text]));
    const subsOnly = text({ sessions: 0, subagents: 9 });
    expect(subsOnly.agents).toBe("8 agents");
    expect(subsOnly.people).toBe("2 people");
    expect(subsOnly.subagents).toBe("5+ subagents");
    const sessionsOnly = text({ sessions: 2, subagents: 0 });
    expect(sessionsOnly.agents).toBe("8+ agents");
    expect(sessionsOnly.machines).toBe("3+ machines");
    expect(sessionsOnly.working).toBe("5+ working now");
    expect(sessionsOnly.subagents).toBe("5 subagents");
  });
  it("P3: Collapse all and a scale level hide sessions, so the details of a hidden one close", () => {
    expect(drawnSessionIds(tree, FOLDED_TREE).size).toBe(0);
    expect(drawnSessionIds(tree, foldsToLevel(tree, "machines")).size).toBe(0);
    const toOrch = drawnSessionIds(tree, foldsToLevel(tree, "orchestrators"));
    expect(toOrch.has("b-orch")).toBe(true);
    expect(toOrch.has("b-1")).toBe(false);
    expect(drawnSessionIds(tree, OPEN_TREE).size).toBe(8);
  });
  it("P3: the folds keep the NEWEST ids and drop the ids of nodes that are gone", () => {
    let folds = OPEN_TREE;
    for (const id of [`p:${ANA}`, `p:${BEN}`, "s:boss"]) folds = toggleFold(folds, tree, id, false);
    // A fold made again moves to the end.
    folds = toggleFold(toggleFold(folds, tree, `p:${ANA}`, false), tree, `p:${ANA}`, false);
    expect([...folds.flip]).toEqual([`p:${BEN}`, "s:boss", `p:${ANA}`]);
    expect([...pruneFolds(folds, null, 2).flip]).toEqual(["s:boss", `p:${ANA}`]);
    const gone = { ...folds, flip: new Set([...folds.flip, "s:no-such-session"]) };
    expect([...pruneFolds(gone, treeFoldIds(model), 10).flip]).toEqual([`p:${BEN}`, "s:boss", `p:${ANA}`]);
  });
  it("P3: a context card follows the one fold rule: a find opens a folded root for it too", () => {
    const withContext = buildLensModel(
      parseAgentMap({
        sessions: [
          { id: "lane", person: ANA, name: "lane", client: "C", state: "working" },
          { id: "ctx", name: "outside-orch", person: BEN, context: true, context_project: null },
        ],
        runs: [],
        lines: [{ from: "ctx", to: "lane" }],
        count: 0,
        truncated: false,
        viewer: "admin",
      })!,
      new Map(),
      { email: ANA },
    );
    const rootFolded = toggleFold(OPEN_TREE, wholeTree(withContext, { person: "" }), ROOT_ID, false);
    const plain = options({ whole: { folds: rootFolded, subs: new Map() } });
    expect(drawnContextIds(withContext, plain).size).toBe(0);
    const found = options({ find: "lane", whole: { folds: rootFolded, subs: new Map() } });
    expect([...drawnContextIds(withContext, found)]).toEqual(["ctx"]);
    expect(node(layoutGraph(withContext, found), "c:ctx")).toBeDefined();
  });
});

describe("Collapse all under a find (AMR-7 re-review)", () => {
  it("keeps the matches drawn, so their details stay open", () => {
    const path = findPath(tree, "lane-1", (e) => e);
    const drawn = drawnSessionIds(tree, FOLDED_TREE, path);
    expect(drawn.has("lane-1")).toBe(true);
    expect(drawn.has("b-1")).toBe(false);
    expect(drawnSessionIds(tree, FOLDED_TREE).has("lane-1")).toBe(false);
  });
});

describe("the batons of the whole map stay clear of the sub-agent column (AMR-7 capture)", () => {
  const NOW = Date.parse("2026-11-26T12:00:00Z");
  const ci = (id: string, subsN: number) =>
    session(id, { state: "waiting", host: "box", host_kind: "server", host_source: "reported", subagents: subs(subsN, subsN) });
  const waitRun = (id: string) =>
    run(`r-${id}`, id, { state: "waiting", waiting_on: "ci", waiting_until: "2026-11-26T12:25:00Z" });
  const m = buildLensModel(
    mapOf([ci("w1", 2), ci("w2", 1), ci("w3", 0)], [waitRun("w1"), waitRun("w2"), waitRun("w3")]),
    new Map(),
    { email: ANA },
  );
  const subsOf = new Map<string, SubRow[]>([
    ["w1", rows(2, "w1")],
    ["w2", rows(1, "w2")],
  ]);
  const g = layoutGraph(
    m,
    options({ whole: { folds: OPEN_TREE, subs: subsOf }, rail: { board: batonBoard(m.sessions, NOW), picked: null } }),
  );
  const batons = g.edges.filter((e) => e.kind === "baton");
  it("keeps one baton for each card, from the right edge of its last sub-agent row", () => {
    expect(batons.map((e) => e.from).sort()).toEqual(["s:w3", "u:w1:w1-c1", "u:w2:w2-c0"]);
  });
  it("draws no baton line that starts left of the sub-agent column of a card with rows", () => {
    for (const e of batons) {
      const from = node(g, e.from)!;
      if (e.from.startsWith("s:")) expect(["w3"]).toContain(e.from.slice(2));
      else expect(from.x).toBe(TREE_X.sub);
    }
  });
  it("puts the rail and its trunk node right of the sub-agent column", () => {
    const subRight = TREE_X.sub + 230;
    for (const t of kind(g, "trunk")) expect(t.x).toBeGreaterThan(subRight);
    for (const st of kind(g, "station")) expect(st.x).toBe(TREE_X.rail);
    expectNoOverlap(g);
  });
});

describe("the rollup of each kind of folded node (AMR-7, point 5)", () => {
  const ana = tree.people.find((p) => p.person === ANA)!;
  const ben = tree.people.find((p) => p.person === BEN)!;
  it("a person: needs you, machines, agents, subagents and working", () => {
    // "Needs you" comes first, so no cut of a card ever hides it.
    // AMR-20 (metorite-78, 2026-11-30): "Machine not named" is not a machine, as on the strip (rule 3).
    expect(machineCount(ana.sessions)).toEqual({ machines: 2, unnamed: 2 });
    expect(machinesTip(machineCount(ana.sessions))).toBe("2 machines, and agents with no machine named");
    expect(machinesTip(machineCount(ben.sessions))).toBeUndefined();
    expect(rollupParts(ana.sessions, { machines: machineCount(ana.sessions).machines })).toEqual([
      "1 needs you",
      "2 machines",
      "5 agents",
      "2 subagents",
      "2 working",
    ]);
    expect(rollupText(ben.sessions, { machines: 1 })).toBe("1 machine · 3 agents · 3 subagents · 3 working");
  });
  it("a machine: what runs on it, with no part whose count is 0 but the agents", () => {
    expect(rollupText(ana.machines[1].sessions)).toBe("1 agent · 1 working");
    expect(rollupText(ana.machines[2].sessions)).toBe("1 needs you · 2 agents");
  });
  it("an orchestrator: its lanes", () => {
    const unit = ben.machines[0].units[0];
    expect(unit.kind).toBe("group");
    if (unit.kind === "group") expect(rollupText(unit.lanes)).toBe("2 agents · 3 subagents · 2 working");
  });
  it("an agent with sub-agents: its sub-agents and their states", () => {
    const b2 = model.byId.get("b-2")!;
    expect(agentRollupParts(b2)).toEqual(["3 subagents", "2 working"]);
    expect(agentRollupParts({ subs: { total: 4, working: 0, failed: 1, done: 3 } })).toEqual(["4 subagents", "1 failed"]);
  });
});

describe("the phone outline reads the rollup of the canvas (AMR-7)", () => {
  it("gives a person row its machines", () => {
    const row = outlineRows(tree, FOLDED_TREE).find((r) => r.id === `p:${ANA}`)!;
    // AMR-20: the same count as the strip. The agents with no machine are in the tip only.
    expect(row.kind === "person" && row.machines).toBe(2);
    expect(row.kind === "person" && row.unnamed).toBe(2);
    if (row.kind === "person") {
      expect(rollupText(row.sessions, { machines: row.machines })).toBe("1 needs you · 2 machines · 5 agents · 2 subagents · 2 working");
      expect(machinesTip(row)).toBe("2 machines, and agents with no machine named");
    }
  });
});

describe("AMR-20: no machine level with Group by machine off (task 4374)", () => {
  const ana = flat.people.find((p) => p.person === ANA)!;
  it("builds the tree with no machine level when the switch is off", () => {
    expect(flat.byMachine).toBe(false);
    expect(tree.byMachine).toBe(true);
    // Person > orchestrator > agent: the units keep the order of the map, with no machine between.
    expect(ana.units.map((u) => (u.kind === "group" ? `group:${u.orch.id}` : `lane:${u.session.id}`))).toEqual([
      "group:boss",
      "lane:lone",
      "lane:old",
    ]);
    expect(flat.sessions).toHaveLength(8);
    // The machines of each person stay, for the rollup and the count.
    expect(ana.machines.map((m) => m.place.host)).toEqual(["laptop", "box-1", null]);
  });
  it("draws no machine node, and hangs each orchestrator and lone lane from its person", () => {
    const g = layoutGraph(model, flatOptions());
    expect(kind(g, "machine")).toHaveLength(0);
    expect([...ids(g)].some((id) => id.startsWith("m:"))).toBe(false);
    const pairs = g.edges.map((e) => `${e.from}>${e.to}:${e.kind}`);
    expect(pairs).toEqual(
      expect.arrayContaining([
        `${ROOT_ID}>p:${ANA}:tree`,
        `p:${ANA}>s:boss:tree`,
        `p:${ANA}>s:lone:tree`,
        `p:${BEN}>s:b-orch:tree`,
        "s:boss>s:lane-1:dispatch",
        "s:boss>s:lane-2:dispatch",
      ]),
    );
    expect(cards(g).sort()).toEqual(["b-1", "b-2", "b-orch", "boss", "lane-1", "lane-2", "lone", "old"]);
    expectNoOverlap(g);
    expectWholeLines(g);
  });
  it("moves the card columns left by one level, and keeps the gaps of AMR-8 and AMR-12", () => {
    const g = layoutGraph(model, flatOptions());
    expect(TREE_X.orch).toBe(TREE_X_BY_MACHINE.machine);
    expect(node(g, `p:${ANA}`)!.x).toBe(TREE_X.person);
    expect(node(g, "s:b-orch")!.x).toBe(TREE_X.orch);
    expect(node(g, "s:b-2")!.x).toBe(TREE_X.session);
    expect(node(g, "u:b-2:b-2-c0")!.x).toBe(TREE_X.sub);
    // The person card ends before the orchestrator column.
    expect(TREE_X.person + GRAPH_W.person).toBeLessThan(TREE_X.orch);
    // The gaps stay: 94 for a line label, the column gap before the sub-agents, the trunk room before the rail.
    expect(TREE_X.session - (TREE_X.orch + GRAPH_W.orch)).toBe(94);
    // AMR-27: the gap right of a person, a machine and an agent is at least 64, for the trunk and its round turn.
    expect(TREE_X.sub - (TREE_X.session + GRAPH_W.session)).toBe(CURVE_GAP);
    expect(TREE_X.orch - (TREE_X.person + GRAPH_W.person)).toBeGreaterThanOrEqual(64);
    expect(TREE_X_BY_MACHINE.machine - (TREE_X_BY_MACHINE.person + GRAPH_W.person)).toBeGreaterThanOrEqual(64);
    expect(TREE_X_BY_MACHINE.orch - (TREE_X_BY_MACHINE.machine + GRAPH_W.machine)).toBeGreaterThanOrEqual(64);
    expect(TREE_X.rail - (TREE_X.sub + GRAPH_W.sub)).toBe(TREE_X_BY_MACHINE.rail - (TREE_X_BY_MACHINE.sub + GRAPH_W.sub));
  });
  it("hangs the lanes of an orchestrator under it when they run on another machine, each card with its own host chip", () => {
    // boss runs on box-1, lane-1 on the laptop, lane-2 on no named machine.
    const g = layoutGraph(model, flatOptions());
    const boss = node(g, "s:boss")!;
    for (const lane of ["s:lane-1", "s:lane-2"]) {
      expect(g.edges.some((e) => e.from === "s:boss" && e.to === lane)).toBe(true);
      // No line joins a lane to its person or to a machine: its orchestrator holds it.
      expect(g.edges.some((e) => e.to === lane && e.from !== "s:boss")).toBe(false);
      expect(node(g, lane)!.x).toBeGreaterThan(boss.x);
    }
    const chip = (id: string) => machineChip(model.byId.get(id)!);
    expect(chip("boss")).toMatchObject({ label: "box-1", icon: "Server", key: "host|box-1" });
    expect(chip("lane-1")).toMatchObject({ label: "laptop", icon: "Laptop", key: "host|laptop" });
    expect(chip("b-1")).toMatchObject({ label: "web", icon: "Cloud" });
  });
  it("shows 'Machine not named' on the chip of a card with no host", () => {
    const chip = machineChip(model.byId.get("lane-2")!);
    expect(chip.label).toBe(NO_MACHINE_WORD);
    expect(chip.key).toBe("none");
    expect(chip.icon).toBe("CircleHelp");
    // A kind with no host name is not a name either.
    expect(machineChip({ host: null, hostKind: "server", hostSource: "reported" }).label).toBe(NO_MACHINE_WORD);
    // MCAP-2: the machine card lists the sessions of the member of the chip on its machine.
    expect(sessionsOfChip(model.sessions, ANA, "none").map((s) => s.id).sort()).toEqual(["lane-2", "old"]);
    const laptop = machineChip(model.byId.get("lone")!).key;
    expect(sessionsOfChip(model.sessions, ANA, laptop).map((s) => s.id).sort()).toEqual(["lane-1", "lone"]);
    // Another member on the same label is another machine (B6).
    expect(sessionsOfChip(model.sessions, BEN, laptop)).toEqual([]);
  });
  it("folds, finds and counts with no machine fold id", () => {
    expect(branchIds(flat, `p:${BEN}`)).toEqual([`p:${BEN}`, "s:b-orch", subsNodeId("b-2")]);
    expect(pathTo(flat, "lane-1")).toEqual([ROOT_ID, `p:${ANA}`, "s:boss"]);
    expect(pathTo(flat, "lone")).toEqual([ROOT_ID, `p:${ANA}`]);
    expect([...findPath(flat, "lane-1", (e) => e)!.open].some((id) => id.startsWith("m:"))).toBe(false);
    // The root, 2 people, 8 sessions and 5 sub-agents: no machine node.
    expect(treeNodeCount(flat, SUBS)).toBe(1 + 2 + 8 + 5);
    expect(drawnSessionIds(flat, OPEN_TREE).size).toBe(8);
    expect([...hiddenBy(flat, `p:${ANA}`)].sort()).toEqual(["boss", "lane-1", "lane-2", "lone", "old"]);
  });
  it("counts the machines of the person rollup and of the strip by one rule (rule 3)", () => {
    expect(scaleCounts(flat)).toEqual(scaleCounts(tree));
    expect(scaleFacts(scaleCounts(flat)).find((f) => f.key === "machines")!.text).toBe("3 machines");
    const g = layoutGraph(model, flatOptions(FOLDED_TREE));
    const people = kind(g, "person");
    const person = people.find((p) => p.person === ANA)!;
    // Ana: the laptop and box-1. Her two agents with no machine are on no machine, and her tip names them.
    expect(rollupParts(person.sessions, { machines: person.machines })).toContain("2 machines");
    expect(person.unnamed).toBe(2);
    // No host is shared by two people here, so the rollups add up to the strip.
    expect(people.reduce((n, p) => n + (p.machines ?? 0), 0)).toBe(scaleCounts(flat).machines);
    expect(people.reduce((n, p) => n + (p.unnamed ?? 0), 0)).toBe(scaleCounts(flat).unnamed);
  });
  it("turns Group by machine on when the member clicks 'N machines', and opens the map to the machines", () => {
    const next = openToLevel(model, { person: "" }, "machines");
    expect(next.byMachine).toBe(true);
    expect(next.tree.byMachine).toBe(true);
    const g = layoutGraph(model, options({ whole: { folds: next.folds, subs: SUBS, byMachine: next.byMachine } }));
    expect(kind(g, "machine").length).toBeGreaterThan(0);
    expect(kind(g, "machine").every((m) => m.folded)).toBe(true);
    expect(cards(g)).toEqual([]);
    // AMR-20d: with the switch on, the default, the click keeps it on and opens to the machines.
    const on = openToLevel(model, { person: "", byMachine: DEFAULT_BY_MACHINE }, "machines");
    expect(on.byMachine).toBe(true);
    expect(on.folds).toEqual(next.folds);
    // Every other level keeps the switch as it is.
    expect(openToLevel(model, { person: "" }, "orchestrators").byMachine).toBe(false);
    expect(openToLevel(model, { person: "", byMachine: true }, "agents").byMachine).toBe(true);
  });
  it("keeps a machine fold when the member turns the switch off and on (treeFoldIds holds it)", () => {
    const server = machineNodeId(ANA, "host|box-1");
    expect(treeFoldIds(model).has(server)).toBe(true);
    const folds = toggleFold(OPEN_TREE, tree, server, false);
    expect([...pruneFolds(folds, treeFoldIds(model), 10).flip]).toEqual([server]);
  });
  it("gives the phone outline no machine row with the switch off", () => {
    const rows = outlineRows(flat, OPEN_TREE, { subs: SUBS });
    expect(rows.some((r) => r.kind === "machine")).toBe(false);
    const ben = rows.filter((r) => r.id.includes("b-") || r.id.includes(BEN)).map((r) => `${r.depth}:${r.kind}:${r.id}`);
    expect(ben).toEqual([
      `0:person:p:${BEN}`,
      "1:orch:s:b-orch",
      "2:agent:s:b-1",
      "2:agent:s:b-2",
      "3:sub:u:b-2:b-2-c0",
      "3:sub:u:b-2:b-2-c1",
      "3:sub:u:b-2:b-2-c2",
    ]);
    expect(rows.find((r) => r.id === "s:lone")!.depth).toBe(1);
    // AMR-20d: with the switch on, the default, the outline has the machine rows.
    expect(outlineRows(wholeTree(model, { person: "", byMachine: DEFAULT_BY_MACHINE }), OPEN_TREE, { subs: SUBS }).some((r) => r.kind === "machine")).toBe(true);
  });
});

type P = { x: number; y: number };
/** A cubic of React Flow, sampled. */
const cubic = (a: P, c1: P, c2: P, b: P, n = 32): P[] =>
  Array.from({ length: n + 1 }, (_, i) => {
    const t = i / n;
    const k = 1 - t;
    return {
      x: k * k * k * a.x + 3 * k * k * t * c1.x + 3 * k * t * t * c2.x + t * t * t * b.x,
      y: k * k * k * a.y + 3 * k * k * t * c1.y + 3 * k * t * t * c2.y + t * t * t * b.y,
    };
  });
/** `calculateControlOffset` of React Flow, curvature 0.25. */
const off = (d: number) => (d >= 0 ? 0.5 * d : 0.25 * 25 * Math.sqrt(-d));

/**
 * AMR-20 review P2-2. Each tree line and each dispatch line (a context line
 * too) as the view draws it: its route, the loop of a line in one column, the
 * right-to-right curve of a line that bends back, or the right-to-left curve
 * of React Flow. A line of a row (`down`) is left out: AMR-8 places it.
 * Returns each line that crosses a node it does not join.
 */
function lineCrossings(g: Graph): string[] {
  const byId = new Map(g.nodes.map((n) => [n.id, n]));
  const out: string[] = [];
  for (const e of g.edges) {
    if ((e.kind !== "tree" && e.kind !== "dispatch") || e.down) continue;
    const s = byId.get(e.from)!;
    const t = byId.get(e.to)!;
    const sr = { x: s.x + s.w, y: s.y + s.h / 2 };
    const sl = { x: s.x, y: s.y + s.h / 2 };
    const tl = { x: t.x, y: t.y + t.h / 2 };
    const tr = { x: t.x + t.w, y: t.y + t.h / 2 };
    const points = e.route
      ? e.route.points
      : e.loop
        ? cubic(sl, { x: sl.x - 44, y: sl.y }, { x: tl.x - 44, y: tl.y }, tl)
        : e.side
          ? cubic(sr, { x: sr.x + off(tr.x - sr.x), y: sr.y }, { x: tr.x + off(sr.x - tr.x), y: tr.y }, tr)
          : curvePoints(sr, tl);
    const boxes = g.nodes.filter((n) => n.id !== s.id && n.id !== t.id).map((n) => ({ id: n.id, x: n.x, y: n.y, w: n.w, h: n.h }));
    for (const hit of nearBoxes(points, boxes, 0.01)) out.push(`${e.id} crosses ${hit}`);
  }
  return out;
}
const treeLineCrossings = lineCrossings;

describe("no tree line passes behind a card (AMR-20 review P2-2)", () => {
  // Ana: an orchestrator with two lanes, and four lanes with no orchestrator. One of them a context dispatched.
  const fleet = buildLensModel(
    parseAgentMap({
      sessions: [
        { id: "boss", person: ANA, name: "boss", client: "C", state: "working", host: "Ingenuity", host_kind: "computer", host_source: "reported" },
        { id: "l1", person: ANA, name: "l1", client: "C", state: "working", host: "metorite-home", host_kind: "server", host_source: "reported" },
        { id: "l2", person: ANA, name: "l2", client: "C", state: "working" },
        { id: "solo", person: ANA, name: "solo", client: "C", state: "working" },
        { id: "kid", person: ANA, name: "kid", client: "C", state: "working", host: "Ingenuity", host_kind: "computer", host_source: "reported" },
        { id: "lone", person: ANA, name: "lone", client: "C", state: "quiet" },
        { id: "ctx-lane", person: ANA, name: "ctx-lane", client: "C", state: "working" },
        { id: "b-orch", person: BEN, name: "b-orch", client: "C", state: "working" },
        { id: "b-1", person: BEN, name: "b-1", client: "C", state: "working" },
        { id: "b-solo", person: BEN, name: "b-solo", client: "C", state: "working" },
        { id: "ctx", name: "outside-orch", person: BEN, context: true, context_project: null },
      ],
      runs: [],
      lines: [
        { from: "boss", to: "l1" },
        { from: "boss", to: "l2" },
        { from: "b-orch", to: "b-1" },
        { from: "ctx", to: "ctx-lane" },
      ],
      count: 0,
      truncated: false,
      viewer: "admin",
    })!,
    new Map(),
    { email: ANA },
  );
  it("runs each line fence on the default of the view, the machine level (AMR-20d)", () => {
    expect(DEFAULT_BY_MACHINE).toBe(true);
  });
  for (const byMachine of [false, true]) {
    it(`draws no tree line across a node ${byMachine ? "with the machine level, the default (AMR-20d)" : "with Group by machine off"}`, () => {
      const g = layoutGraph(fleet, options({ whole: { folds: OPEN_TREE, subs: new Map(), byMachine } }));
      expect(cards(g)).toEqual(expect.arrayContaining(["boss", "solo", "kid", "lone", "ctx-lane", "b-solo"]));
      expect(node(g, "c:ctx")).toBeDefined();
      expect(treeLineCrossings(g)).toEqual([]);
      expectNoOverlap(g);
      expectWholeLines(g);
    });
  }
  it("keeps a lane with no orchestrator in the agent column, and routes the line from its person", () => {
    const g = layoutGraph(fleet, options({ whole: { folds: OPEN_TREE, subs: new Map() } }));
    expect(node(g, "s:solo")!.x).toBe(TREE_X.session);
    const grouped = layoutGraph(fleet, options({ whole: { folds: OPEN_TREE, subs: new Map(), byMachine: true } }));
    expect(node(grouped, "s:solo")!.x).toBe(TREE_X_BY_MACHINE.session);
  });
  it("draws no tree line across a node on the fixtures of the whole map, both ways", () => {
    for (const byMachine of [false, true]) {
      const g = layoutGraph(model, options({ whole: { folds: OPEN_TREE, subs: SUBS, byMachine } }));
      expect(treeLineCrossings(g), String(byMachine)).toEqual([]);
    }
  });
});

describe("no tree, dispatch or context line passes behind a card (AMR-20 review)", () => {
  const NOW = Date.parse("2026-11-26T12:00:00Z");
  const waitOn = (id: string, on: string) => run(`r-${id}`, id, { state: "waiting", waiting_on: on, waiting_until: "2026-11-26T12:25:00Z" });
  // The baton case of the review: boss and five waiting lanes, four lanes with no orchestrator,
  // a context that dispatched one of them, and a lane of Ben that boss dispatched.
  const baton = buildLensModel(
    parseAgentMap({
      sessions: [
        session("boss", { subagents: subs(0) }),
        ...["lane-ag", "lane-ci1", "lane-ci2", "lane-dp", "lane-rv"].map((id) => session(id, { state: "waiting", subagents: subs(0) })),
        session("kid", { subagents: subs(2, 2) }),
        session("solo", { subagents: subs(0) }),
        session("ctx-lane", { state: "waiting", subagents: subs(0) }),
        session("lone", { state: "waiting", subagents: subs(0) }),
        session("lane-pe", { person: BEN, state: "waiting_on_person", subagents: subs(0) }),
        { id: "ctx", name: "ctx", person: BEN, context: true, context_project: null },
      ],
      runs: [
        run("r-boss", "boss"),
        waitOn("lane-ag", "agent"),
        waitOn("lane-ci1", "ci"),
        waitOn("lane-ci2", "ci"),
        waitOn("lane-dp", "deploy"),
        waitOn("lane-rv", "review"),
        waitOn("ctx-lane", "agent"),
        run("r-pe", "lane-pe", { state: "awaiting" }),
      ],
      lines: [
        ...["lane-ag", "lane-ci1", "lane-ci2", "lane-dp", "lane-rv", "lane-pe"].map((to) => ({ from: "boss", to })),
        { from: "ctx", to: "ctx-lane" },
      ],
      count: 8,
      truncated: false,
      viewer: "admin",
    })!,
    new Map(),
    { email: ANA },
  );
  const kidRows = new Map<string, SubRow[]>([["kid", rows(2, "kid")]]);
  for (const byMachine of [false, true]) {
    it(`draws each line of the baton case clear of every node ${byMachine ? "with the machine level, the default (AMR-20d)" : "with Group by machine off"}`, () => {
      const g = layoutGraph(
        baton,
        options({ whole: { folds: OPEN_TREE, subs: kidRows, byMachine }, rail: { board: batonBoard(baton.sessions, NOW), picked: null } }),
      );
      expect(node(g, "c:ctx")).toBeDefined();
      expect(g.edges.some((e) => e.from === "c:ctx" && e.to === "s:ctx-lane")).toBe(true);
      expect(lineCrossings(g)).toEqual([]);
      expectNoOverlap(g);
      // The lines from Ana to her lanes with no orchestrator would pass behind boss: they take a route.
      expect(g.edges.filter((e) => e.from === (byMachine ? e.from : `p:${ANA}`) && e.kind === "tree" && e.route).length).toBeGreaterThan(0);
      // The context line routes too.
      expect(g.edges.find((e) => e.from === "c:ctx")!.route).toBeDefined();
      // Review P3: the line from boss to the lane of Ben keeps the clearance of AMR-12 from every other card.
      const pe = g.edges.find((e) => e.id === "s:boss>s:lane-pe")!;
      const others = g.nodes
        .filter((n) => (n.kind === "session" || n.kind === "orch") && n.id !== "s:boss" && n.id !== "s:lane-pe")
        .map((n) => ({ id: n.id, x: n.x, y: n.y, w: n.w, h: n.h }));
      expect(pe.route).toBeDefined();
      expect(nearBoxes(pe.route!.points, others, CLEAR)).toEqual([]);
    });
    it(`draws each line of the other whole-map fixtures clear of every node ${byMachine ? "with the machine level, the default (AMR-20d)" : "with Group by machine off"}`, () => {
      expect(lineCrossings(layoutGraph(model, options({ whole: { folds: OPEN_TREE, subs: SUBS, byMachine } })))).toEqual([]);
    });
  }
});

describe("AMR-20c: the machine count is the distinct named hosts (task 4418)", () => {
  /** The long machine name of AMR-20. */
  const LONG = "build-farm-eu-west-2-node-17.internal.example.company.com";
  const on = (host: string, kind = "server", source = "reported") => ({ host, host_kind: kind, host_source: source, subagents: subs(0) });
  const lane = (to: string) => ({ from: "boss", to });
  /** The capture of the fault: one orchestrator, and its lanes on three other hosts. */
  const spread = () =>
    buildLensModel(
      mapOf(
        [
          session("boss", on(LONG)),
          session("lane-1", on("Ingenuity", "computer")),
          session("lane-2", on("metorite-home")),
          session("lane-3", on("aroh-dev-1", "cloud")),
          // The same host as lane-2, in capitals: one machine.
          session("lane-4", on("Metorite-Home")),
        ],
        [run("r-boss", "boss")],
        ["lane-1", "lane-2", "lane-3", "lane-4"].map(lane),
      ),
      new Map(),
      { email: ANA },
    );
  const strip = (m: ReturnType<typeof spread>, t: ReturnType<typeof wholeTree>, person = "") => {
    const inScope = person ? m.sessions.filter((s) => s.person === person) : m.sessions;
    const nowMs = Date.parse("2026-11-26T12:00:00Z");
    const groups = programStrip(inScope, batonBoard(inScope, nowMs), { nowMs, mapSessions: t.sessions });
    return groups.find((g) => g.key === "health")!.facts;
  };
  /** The names that the Health line shows. The agents with no machine are no named fact. */
  const named = (facts: readonly ProgramFact[]) => facts.filter((f) => f.key.startsWith("machine:"));
  const more = (facts: readonly ProgramFact[]) => facts.find((f) => f.key === "machines:more");
  /** The number of named machines that the Health line counts: each name, and the "+N". */
  const listed = (facts: readonly ProgramFact[]) => named(facts).length + Number.parseInt(more(facts)?.label.slice(1) ?? "0", 10);
  /** The machine facts of the line, as text. */
  const machineLine = (facts: readonly ProgramFact[]) => facts.filter((f) => f.key.startsWith("machine")).map(factText);
  const machinesFact = (t: ReturnType<typeof wholeTree>) => scaleFacts(scaleCounts(t)).find((f) => f.key === "machines")!;

  it("counts each named host of the lanes of an orchestrator once: the strip, the rollup and the outline row", () => {
    const m = spread();
    for (const byMachine of [false, true]) {
      const t = wholeTree(m, { person: "", byMachine });
      expect(machinesFact(t).text).toBe("4 machines");
      expect(machinesFact(t).title).toBeUndefined();
      const g = layoutGraph(m, options({ whole: { folds: FOLDED_TREE, subs: new Map(), byMachine } }));
      expect(kind(g, "person")[0].machines).toBe(4);
      const row = outlineRows(t, FOLDED_TREE).find((r) => r.kind === "person")!;
      expect(row.kind === "person" && row.machines).toBe(4);
    }
    // AMR-20d: "Group by machine" draws one node for each host: each lane stands under its own machine.
    const grouped = layoutGraph(m, options({ whole: { folds: OPEN_TREE, subs: new Map(), byMachine: true } }));
    expect(kind(grouped, "machine")).toHaveLength(4);
  });

  it("lists in the Health line as many named machines as the strip counts, with the long name", () => {
    const m = spread();
    const t = wholeTree(m, { person: "" });
    const facts = strip(m, t);
    expect(listed(facts)).toBe(scaleCounts(t).machines);
    expect(named(facts)).toHaveLength(4);
    expect(more(facts)).toBeUndefined();
    expect(facts.find((f) => f.key === `machine:${LONG}`)!.title).toBe(LONG);
    expect(facts.find((f) => f.key === "machine:metorite-home")!.value).toBe("2 live");
  });

  /** Two people, six hosts on the map, one quiet host, two agents with no host and one ended session. */
  const mixed = () =>
    buildLensModel(
      mapOf(
        [
          session("a1", on("box-1")),
          session("a2", on("box-2")),
          session("a3", on("box-3")),
          session("a4", on("box-4")),
          session("a5", { ...on("box-5"), state: "quiet" }),
          session("a6", on("shared")),
          session("a7", { subagents: subs(0) }),
          // A kind with no host name is on no machine.
          session("a8", { host_kind: "server", host_source: "reported", subagents: subs(0) }),
          session("old", { ...on("old-box"), state: "done", last_at: "2026-11-20T10:00:00Z" }),
          session("b1", { ...on("shared"), person: BEN }),
        ],
        [],
      ),
      new Map(),
      { email: ANA },
    );
  const ended = (m: ReturnType<typeof spread>, open: boolean) => ({ ids: new Set(m.sessions.filter((s) => s.id === "old").map((s) => s.id)), open });

  it("agrees past 4 machines, and '+N' covers the quiet one and the ones past 4, with their names in its tip", () => {
    const m = mixed();
    const folded = wholeTree(m, { person: "", ended: ended(m, false) });
    expect(scaleCounts(folded).machines).toBe(6);
    const facts = strip(m, folded);
    expect(listed(facts)).toBe(6);
    // The live machines, the busiest first, then by name. The agents with no machine come after "+N".
    expect(machineLine(facts)).toEqual(["shared 2 live", "box-1 1 live", "box-2 1 live", "box-3 1 live", "+2", "Machine not named 2 live"]);
    expect(more(facts)!.title).toBe("box-4, box-5");
    expect(facts.some((f) => f.value === "0 live")).toBe(false);
    // The open pill shows the ended session, so its host counts in both.
    const open = wholeTree(m, { person: "", ended: ended(m, true) });
    expect(scaleCounts(open).machines).toBe(7);
    expect(listed(strip(m, open))).toBe(7);
    expect(more(strip(m, open))!.title).toBe("box-4, box-5, old-box");
    // The People choice.
    const ben = wholeTree(m, { person: BEN });
    expect(scaleCounts(ben).machines).toBe(1);
    expect(machineLine(strip(m, ben, BEN))).toEqual(["shared 1 live"]);
  });

  it("reads '+N quiet' when no machine of the map is live", () => {
    const m = mixed();
    // A station filter narrows the tree, and the Health line with it.
    const one = wholeTree(m, { person: "", only: new Set(["a5"]) });
    expect(machineLine(strip(m, one))).toEqual(["+1 quiet"]);
    const quiet = wholeTree(m, { person: "", only: new Set(["a5", "old", "a7"]), ended: ended(m, true) });
    const facts = strip(m, quiet);
    expect(machineLine(facts)).toEqual(["+2 quiet", "Machine not named 1 live"]);
    expect(more(facts)!.title).toBe("box-5, old-box");
    expect(listed(facts)).toBe(scaleCounts(quiet).machines);
  });

  it("reads under Active as AMR-10: live machines only, the agents with no machine among them", () => {
    const m = mixed();
    const nowMs = Date.parse("2026-11-26T12:00:00Z");
    const facts = programStrip(m.sessions, batonBoard(m.sessions, nowMs), { nowMs }).find((g) => g.key === "health")!.facts;
    // 2 live each: the unnamed group keeps the place that AMR-10 gave "Not reported", before "shared".
    expect(machineLine(facts)).toEqual(["Machine not named 2 live", "shared 2 live", "box-1 1 live", "box-2 1 live", "+2"]);
    expect(more(facts)!.title).toBe("box-3, box-4");
    expect(facts.some((f) => f.label === "Not reported")).toBe(false);
  });

  it("counts a host of two people once in the strip, and once in each rollup", () => {
    const m = buildLensModel(
      mapOf([session("a1", on("shared")), session("a2", on("shared")), session("b1", { ...on("shared"), person: BEN })]),
      new Map(),
      { email: ANA },
    );
    const t = wholeTree(m, { person: "" });
    expect(machinesFact(t).text).toBe("1 machine");
    const people = outlineRows(t, FOLDED_TREE).flatMap((r) => (r.kind === "person" ? [r.machines] : []));
    // So the strip is less than the sum of the rollups.
    expect(people).toEqual([1, 1]);
    expect(listed(strip(m, t))).toBe(1);
  });

  /** One host name, with the kind sent by one agent only, and with two sources. */
  const twins: Record<string, Record<string, unknown>[]> = {
    kinds: [{ host: "metorite-home", host_kind: "server", host_source: "reported" }, { host: "metorite-home" }, { host: " Metorite-Home " }],
    sources: [
      { host: "metorite-home", host_kind: "server", host_source: "checked" },
      { host: "metorite-home", host_kind: "computer", host_source: "reported" },
      { host: "Metorite-Home", host_source: "reported" },
    ],
  };
  for (const [name, places] of Object.entries(twins)) {
    it(`reads one host name with two ${name} as one machine, under All and under Active`, () => {
      // The orchestrator sends the least about its machine: the lanes still tell its kind.
      const rows = [...places].reverse().map((p, i) => session(`t${i}`, { ...p, subagents: subs(0) }));
      const m = buildLensModel(mapOf(rows, [], [{ from: "t0", to: "t1" }, { from: "t0", to: "t2" }]), new Map(), { email: ANA });
      const t = wholeTree(m, { person: "", byMachine: true });
      expect(machinesFact(t).text).toBe("1 machine");
      expect(machineLine(strip(m, t)).map((x) => x.toLowerCase())).toEqual(["metorite-home 3 live"]);
      const nowMs = Date.parse("2026-11-26T12:00:00Z");
      const active = programStrip(m.sessions, batonBoard(m.sessions, nowMs), { nowMs }).find((g) => g.key === "health")!.facts;
      expect(machineLine(active).map((x) => x.toLowerCase())).toEqual(["metorite-home 3 live"]);
      // "Group by machine" draws one node, with the known kind, and one card lists all three.
      const nodes = kind(layoutGraph(m, options({ whole: { folds: OPEN_TREE, subs: new Map(), byMachine: true } })), "machine");
      expect(nodes).toHaveLength(1);
      // One agent of the name only reports it, so the machine is never "checked".
      expect(nodes[0].place).toMatchObject({ kind: "server", source: "reported" });
      const keys = new Set(m.sessions.map((s) => machineChip(s).key));
      expect([...keys]).toEqual(["host|metorite-home"]);
      expect(sessionsOfChip(m.sessions, ANA, [...keys][0])).toHaveLength(3);
      expect(namedMachines(m.sessions).named.map((x) => x.place.kind)).toEqual(["server"]);
    });
  }

  it("keeps lanes with no orchestrator on one node for each name, and all with no name on one node", () => {
    const m = buildLensModel(
      mapOf([
        session("a1", on("box")),
        session("a2", on("BOX", "computer", "checked")),
        session("a3", { subagents: subs(0) }),
        session("a4", { host_kind: "cloud", host_source: "reported", subagents: subs(0) }),
        // A host that is named "none" is a named host.
        session("a5", on("none")),
      ]),
      new Map(),
      { email: ANA },
    );
    const nodes = kind(layoutGraph(m, options({ whole: { folds: OPEN_TREE, subs: new Map(), byMachine: true } })), "machine");
    expect(nodes.map((n) => n.label.toLowerCase()).sort()).toEqual(["box", NO_MACHINE_WORD.toLowerCase(), "none"]);
    expect(scaleCounts(wholeTree(m, { person: "" }))).toMatchObject({ machines: 2, unnamed: 2 });
  });

  it("counts the agents with no machine apart, and says so in the tip", () => {
    const m = mixed();
    const t = wholeTree(m, { person: "", ended: ended(m, false) });
    expect(scaleCounts(t)).toMatchObject({ machines: 6, unnamed: 2 });
    expect(machinesFact(t).title).toBe("6 machines, and agents with no machine named");
    const cut = scaleFacts(scaleCounts(t), { truncated: true }).find((f) => f.key === "machines")!;
    expect([cut.text, cut.title]).toEqual(["6+ machines", "6+ machines, and agents with no machine named"]);
  });

  it("has the right tip with zero named hosts", () => {
    const m = buildLensModel(
      mapOf([session("a1", { subagents: subs(0) }), session("a2", { host_kind: "cloud", host_source: "reported", subagents: subs(0) })]),
      new Map(),
      { email: ANA },
    );
    const t = wholeTree(m, { person: "" });
    expect(machinesFact(t).text).toBe("0 machines");
    expect(machinesFact(t).title).toBe("0 machines, and agents with no machine named");
    const row = outlineRows(t, FOLDED_TREE).find((r) => r.kind === "person")!;
    if (row.kind !== "person") throw new Error("no person row");
    expect(machinesTip(row)).toBe("0 machines, and agents with no machine named");
    // The rollup leaves out a machine count of 0.
    expect(rollupText(row.sessions, { machines: row.machines })).toBe("2 agents · 2 working");
    expect(machineLine(strip(m, t))).toEqual(["Machine not named 2 live"]);
    // With no session there is nothing to name, so there is no tip.
    expect(machinesTip(machineCount([]))).toBeUndefined();
  });
});

describe("the Machines panel rules (MCAP-3)", () => {
  it("matches a host to a machine label after a trim and a case fold, and never on an empty side", async () => {
    const { hostLabelMatches } = await import("./agentTree");
    expect(hostLabelMatches(" VJ PC ", "vj pc")).toBe(true);
    expect(hostLabelMatches("vj", "vj pc")).toBe(false);
    expect(hostLabelMatches(null, "")).toBe(false);
  });
  it("warns at 70 percent and is critical at 90 percent, and a missing figure draws no tone", async () => {
    const { machineTone } = await import("./agentTree");
    expect([0, 69, 70, 89, 90, 100].map(machineTone)).toEqual(["ok", "ok", "warning", "warning", "critical", "critical"]);
    expect(machineTone(null)).toBe("ok");
  });
});

/**
 * AMR-20d (task 4597, owner, 2026-11-30). The fleets of the verify rig of
 * AMR-20d: an orchestrator on one host with lanes on other hosts, a lane with
 * no host under a named orchestrator, teams across hosts, and a big fleet.
 */
const RIG_KIND: Record<string, string> = {
  Ingenuity: "computer",
  "metorite-home": "server",
  "aroh-dev-1": "cloud",
  "vijay-pc": "computer",
  "ben-laptop": "computer",
  "ci-box": "server",
};
type RigOver = { host?: string | null; person?: string; state?: string; role?: string; topology?: string; subs?: number; wait?: string };
function rig() {
  const sessions: unknown[] = [];
  const runs: unknown[] = [];
  const lines: { from: string; to: string; kind: string }[] = [];
  const add = (id: string, o: RigOver = {}) => {
    const { host = "metorite-home", person = ANA, state = "working", role, topology, subs: n = 0, wait } = o;
    sessions.push(
      session(id, {
        person,
        state,
        host: host || null,
        host_kind: host ? (RIG_KIND[host] ?? "server") : null,
        host_source: host ? "reported" : null,
        subagents: subs(n, n ? 1 : 0),
        ...(role ? { role } : {}),
        ...(topology ? { topology } : {}),
      }),
    );
    runs.push(run(`r-${id}`, id, { state: state === "waiting_on_person" ? "awaiting" : state === "waiting" ? "waiting" : "working", waiting_on: wait ?? null }));
  };
  const line = (from: string, to: string, kind = "dispatched_by") => lines.push({ from, to, kind });
  const build = () => buildLensModel(mapOf(sessions, runs, lines), new Map(), { email: ANA });
  return { add, line, build };
}
const RIG: Record<string, () => ReturnType<typeof buildLensModel>> = {
  crosshost: () => {
    const f = rig();
    f.add("o78", { host: "Ingenuity", role: "orchestrator" });
    for (let i = 1; i <= 4; i++) {
      f.add(`h${i}`, { host: "metorite-home" });
      f.line("o78", `h${i}`);
    }
    f.add("aroh", { host: "aroh-dev-1" });
    f.line("o78", "aroh");
    f.add("loc", { host: "Ingenuity" });
    f.line("o78", "loc");
    f.add("lone", { host: "vijay-pc" });
    // The unnamed lane under a named orchestrator.
    f.add("silent", { host: null });
    f.line("o78", "silent");
    return f.build();
  },
  unnamed: () => {
    const f = rig();
    f.add("uo", { host: null, role: "orchestrator" });
    for (const id of ["u1", "u2"]) {
      f.add(id, { host: null });
      f.line("uo", id);
    }
    f.add("ulone", { host: null });
    f.add("no", { host: "Ingenuity", role: "orchestrator" });
    f.add("n1", { host: "Ingenuity" });
    f.line("no", "n1");
    f.add("n2", { host: null });
    f.line("no", "n2");
    f.add("bu", { person: BEN, host: null });
    return f.build();
  },
  baton: () => {
    const f = rig();
    f.add("bo", { host: "Ingenuity", role: "orchestrator" });
    const waits: [string, string, string][] = [
      ["wr", "review", "Ingenuity"],
      ["wc", "ci", "metorite-home"],
      ["wd", "deploy", "aroh-dev-1"],
      ["wm", "member", "metorite-home"],
      ["wa", "agent", "Ingenuity"],
    ];
    for (const [id, on, host] of waits) {
      f.add(id, { host, state: on === "member" ? "waiting_on_person" : "waiting", wait: on });
      f.line("bo", id);
    }
    f.add("bo2", { host: "metorite-home", role: "orchestrator" });
    f.add("bw1", { state: "waiting", wait: "review" });
    f.line("bo2", "bw1");
    f.add("bw2", { host: null, state: "waiting", wait: "ci", subs: 2 });
    f.line("bo2", "bw2");
    f.add("lonew", { host: "vijay-pc", state: "waiting", wait: "review", subs: 2 });
    f.add("ben-ask", { person: BEN, host: "ben-laptop", state: "waiting_on_person", wait: "member" });
    return f.build();
  },
  teams: () => {
    const f = rig();
    const team = (head: string, topology: string, hh: string | null, members: [string, string | null, string, string?, string?][]) => {
      f.add(head, { host: hh, role: "orchestrator", topology });
      for (const [id, host, role, from, kind] of members) {
        f.add(id, { host, role });
        f.line(from ?? head, id, kind ?? "dispatched_by");
      }
    };
    team("pipe", "pipeline", "Ingenuity", [
      ["p-build", "metorite-home", "builder"],
      ["p-verify", "aroh-dev-1", "verifier", "p-build", "verifies"],
      ["p-merge", "metorite-home", "merger", "p-verify", "hands_off_to"],
    ]);
    team("fan", "fan_out", "metorite-home", [
      ["f1", "metorite-home", "builder"],
      ["f2", "vijay-pc", "builder"],
      ["f3", null, "builder"],
      ["f-merge", "metorite-home", "merger"],
    ]);
    team("cc", "creator_critic", "Ingenuity", [
      ["creator", "Ingenuity", "builder"],
      ["critic", "metorite-home", "reviewer", "creator", "reviews"],
    ]);
    team("hier", "hierarchical", "aroh-dev-1", [
      ["lead", "aroh-dev-1", "orchestrator"],
      ["h-a", "metorite-home", "builder", "lead"],
      ["h-b", "ci-box", "builder", "lead"],
      ["h-c", "aroh-dev-1", "builder"],
    ]);
    team("sw", "swarm", null, [
      ["s1", null, "builder"],
      ["s2", "ci-box", "builder"],
      ["s3", "ci-box", "builder"],
    ]);
    team("deb", "debate", "metorite-home", [
      ["d1", "metorite-home", "builder"],
      ["d2", "Ingenuity", "reviewer"],
    ]);
    // Two teams on one host each: they keep their frames.
    team("one", "orchestrator_workers", "ci-box", [
      ["one-1", "ci-box", "builder"],
      ["one-2", "ci-box", "builder"],
    ]);
    team("ring", "swarm", "vijay-pc", [
      ["r1", "vijay-pc", "builder"],
      ["r2", "vijay-pc", "builder"],
    ]);
    f.add("solo-team", { host: "vijay-pc", subs: 3, topology: "creator_critic" });
    return f.build();
  },
  lone: () => {
    const f = rig();
    const hosts = ["Ingenuity", "metorite-home", "aroh-dev-1", "vijay-pc", null];
    for (let i = 0; i < 9; i++) f.add(`ln${i}`, { host: hosts[i % 5], subs: i % 4 === 0 ? 3 : 0 });
    for (let i = 0; i < 4; i++) f.add(`bn${i}`, { person: BEN, host: i % 2 ? "ben-laptop" : "metorite-home" });
    return f.build();
  },
  shared: () => {
    const f = rig();
    f.add("ao", { host: "Ingenuity", role: "orchestrator" });
    f.add("al", { host: "metorite-home" });
    f.line("ao", "al");
    f.add("bl", { person: BEN, host: "metorite-home" });
    f.line("ao", "bl");
    f.add("bo", { person: BEN, host: "metorite-home", role: "orchestrator" });
    f.add("bl2", { person: BEN, host: "Ingenuity" });
    f.line("bo", "bl2");
    f.add("al2", { host: "aroh-dev-1" });
    f.line("bo", "al2");
    return f.build();
  },
  big: () => {
    const f = rig();
    const hosts = ["Ingenuity", "metorite-home", "aroh-dev-1", "vijay-pc", "ci-box", "ben-laptop"];
    const people = [ANA, BEN, "cara@x.test", "dev@x.test"];
    let n = 0;
    people.forEach((p, pi) => {
      for (let o = 0; o < (pi === 0 ? 4 : 2); o++) {
        const oid = `o${pi}_${o}`;
        f.add(oid, { person: p, host: hosts[(pi + o) % hosts.length], role: "orchestrator" });
        for (let l = 0; l < (pi === 0 ? 5 : 3); l++) {
          const id = `${oid}l${l}`;
          f.add(id, { person: p, host: l === 4 ? null : hosts[(pi + o + (l > 1 ? 1 : 0)) % hosts.length], subs: n++ % 7 === 0 ? 2 : 0 });
          f.line(oid, id);
        }
      }
      f.add(`solo${pi}`, { person: p, host: hosts[(pi + 3) % hosts.length] });
    });
    return f.build();
  },
};

describe("AMR-20d: every agent stands under the machine of its own host (task 4597)", () => {
  const open = (m: ReturnType<typeof buildLensModel>) => layoutGraph(m, options({ whole: { folds: OPEN_TREE, subs: new Map(), byMachine: true } }));
  const sorted = (list: readonly { id: string }[]) => list.map((s) => s.id).sort();

  for (const [name, make] of Object.entries(RIG)) {
    it(`the ${name} fleet: each machine node holds the agents of its host, as the machine card and the strip count them`, () => {
      const m = make();
      const t = wholeTree(m, { person: "", byMachine: true });
      const g = open(m);
      const machines = kind(g, "machine");
      // Each session stands under exactly one machine node: the one of its own host.
      expect(machines.flatMap((n) => n.sessions.map((s) => s.id)).sort()).toEqual(sorted(t.sessions));
      for (const n of machines) {
        for (const s of n.sessions) expect([s.id, machineChip(s).key]).toEqual([s.id, n.machineKey]);
        // The truth check: the machine card of that name for that person counts the same agents.
        const card = sessionsOfChip(t.sessions, n.person, n.machineKey);
        expect(sorted(n.sessions), n.id).toEqual(sorted(card));
      }
      // One "Machine not named" node for each person at most.
      for (const p of t.people) expect(machines.filter((n) => n.person === p.person && n.machineKey === "none").length).toBeLessThanOrEqual(1);
      // The sum over the people agrees with the strip and with the Health line (`namedMachines`).
      const byKey = new Map<string, number>();
      for (const n of machines) byKey.set(n.machineKey, (byKey.get(n.machineKey) ?? 0) + n.sessions.length);
      const { named, unnamed } = namedMachines(t.sessions);
      expect(Object.fromEntries([...byKey].filter(([k]) => k !== "none"))).toEqual(Object.fromEntries(named.map((x) => [x.key, x.sessions.length])));
      expect(byKey.get("none") ?? 0).toBe(unnamed.length);
      expect(scaleCounts(t)).toMatchObject({ machines: named.length, unnamed: unnamed.length, agents: t.sessions.length });
      // The person rollup counts the same machines.
      for (const p of kind(g, "person")) expect(p.machines).toBe(new Set(machines.filter((n) => n.person === p.person && n.machineKey !== "none").map((n) => n.machineKey)).size);
    });
    it(`the ${name} fleet: no line crosses a card, and no card overlaps another, with the machine level on`, () => {
      const g = open(make());
      expect(lineCrossings(g)).toEqual([]);
      expectNoOverlap(g);
      expectWholeLines(g);
    });
    it(`the ${name} fleet: a team frame encloses the cards of one machine only, and every member it claims`, () => {
      const g = open(make());
      const machineOf = new Map(kind(g, "machine").flatMap((n) => n.sessions.map((s) => [s.id, n.id] as const)));
      for (const f of (g.frames ?? []).filter((x) => !x.nested)) {
        const inside = g.nodes.filter(
          (n): n is Extract<GraphNode, { kind: "session" | "orch" }> =>
            (n.kind === "session" || n.kind === "orch") && n.x < f.x + f.w && f.x < n.x + n.w && n.y < f.y + f.h && f.y < n.y + n.h,
        );
        expect(new Set(inside.map((n) => machineOf.get(n.session.id))).size, f.id).toBe(1);
        expect(inside.map((n) => n.session.id).sort(), f.id).toEqual(sorted(f.team.members));
      }
    });
  }

  it("crosshost: the orchestrator holds its lanes on its host, and each other lane keeps its line to it", () => {
    const m = RIG.crosshost();
    const t = wholeTree(m, { person: "", byMachine: true });
    const ana = t.people[0];
    const at = (host: string) => ana.machines.find((x) => x.place.host === host)!;
    expect(sorted(at("Ingenuity").sessions)).toEqual(["loc", "o78"]);
    expect(sorted(at("metorite-home").sessions)).toEqual(["h1", "h2", "h3", "h4"]);
    expect(sorted(at("aroh-dev-1").sessions)).toEqual(["aroh"]);
    expect(sorted(at("vijay-pc").sessions)).toEqual(["lone"]);
    // The unnamed lane under a named orchestrator stands under "Machine not named".
    expect(sorted(ana.machines.find((x) => x.key === "none")!.sessions)).toEqual(["silent"]);
    const g = open(m);
    for (const lane of ["h1", "h2", "h3", "h4", "aroh", "silent"]) {
      expect(g.edges.some((e) => e.from === "s:o78" && e.to === `s:${lane}` && e.kind === "dispatch"), lane).toBe(true);
      // Its own machine holds it.
      expect(g.edges.some((e) => e.from.startsWith("m:") && e.to === `s:${lane}` && e.kind === "tree"), lane).toBe(true);
    }
    expect(g.edges.some((e) => e.from === "s:o78" && e.to === "s:loc")).toBe(true);
    // The outline: each lane under its own machine, and a lane apart says whose it is.
    const rows = outlineRows(t, OPEN_TREE, { subs: new Map() });
    const row = (id: string) => rows.find((r) => r.id === `s:${id}`)!;
    const ofId = (id: string) => {
      const r = row(id);
      return r.kind === "agent" ? (r.of?.id ?? null) : "not an agent row";
    };
    expect(ofId("h1")).toBe("o78");
    expect(ofId("silent")).toBe("o78");
    expect(ofId("loc")).toBeNull();
    const parentOf = (id: string) => {
      const i = rows.findIndex((r) => r.id === `s:${id}`);
      const m = rows.slice(0, i).reverse().find((r) => r.kind === "machine");
      return m?.kind === "machine" ? m.label : null;
    };
    expect(parentOf("h1")).toBe("metorite-home");
    expect(parentOf("silent")).toBe(NO_MACHINE_WORD);
    // The Health line and the machine node agree: metorite-home 4, Ingenuity 2.
    const nowMs = Date.parse("2026-11-26T12:00:00Z");
    const health = programStrip(m.sessions, batonBoard(m.sessions, nowMs), { nowMs, mapSessions: t.sessions }).find((x) => x.key === "health")!.facts;
    expect(health.find((x) => x.key === "machine:metorite-home")!.value).toBe("4 live");
    expect(health.find((x) => x.key === "machine:Ingenuity")!.value).toBe("2 live");
    const node4 = kind(g, "machine").find((n) => n.label === "metorite-home")!;
    expect(node4.sessions).toHaveLength(4);
  });

  /**
   * D2 and D6 of the verify round: a dispatch line joins two drawn agent cards
   * only. A folded machine, person or root draws no line for what it hides.
   */
  const foldCases = (m: ReturnType<typeof buildLensModel>): [string, TreeFolds][] => {
    const t = wholeTree(m, { person: "", byMachine: true });
    const ids = t.people.flatMap((p) => p.machines.map((x) => x.id));
    return [
      ...ids.map((id): [string, TreeFolds] => [`fold ${id}`, toggleFold(OPEN_TREE, t, id, false)]),
      ...ids.map((id): [string, TreeFolds] => [`Shift-fold ${id}`, toggleFold(OPEN_TREE, t, id, true)]),
      ["open to machines", foldsToLevel(t, "machines")],
      ["Collapse all", FOLDED_TREE],
    ];
  };
  for (const name of ["crosshost", "teams", "baton", "shared", "big"]) {
    it(`the ${name} fleet: every machine fold, "open to machines" and Collapse draw no line through a card, and none from a machine`, () => {
      const m = RIG[name]();
      for (const [label, folds] of foldCases(m)) {
        const g = layoutGraph(m, options({ whole: { folds, subs: new Map(), byMachine: true } }));
        expect(lineCrossings(g), label).toEqual([]);
        const kindOf = new Map(g.nodes.map((n) => [n.id, n.kind]));
        const card = (id: string) => kindOf.get(id) === "session" || kindOf.get(id) === "orch";
        for (const e of g.edges.filter((x) => x.kind === "dispatch")) {
          expect([label, e.id, card(e.from) || kindOf.get(e.from) === "context", card(e.to)]).toEqual([label, e.id, true, true]);
        }
        expectNoOverlap(g);
        expectWholeLines(g);
      }
    });
  }

  it("teams: a team across machines draws no frame, keeps its lines and its chip, and a team on one machine keeps its frame", () => {
    const g = open(RIG.teams());
    const heads = new Set((g.frames ?? []).filter((f) => !f.nested).map((f) => f.team.head.id));
    for (const split of ["pipe", "fan", "cc", "hier", "sw", "deb"]) expect(heads.has(split), split).toBe(false);
    for (const whole of ["one", "ring", "solo-team"]) expect(heads.has(whole), whole).toBe(true);
    // A ring or a row starts in the agent column, so the gap left of it stays free for the lines between machines.
    const ringCards = g.nodes.filter((n) => ["s:ring", "s:r1", "s:r2"].includes(n.id));
    for (const n of ringCards) expect(n.x, n.id).toBeGreaterThanOrEqual(TREE_X_BY_MACHINE.session);
    // The chip of the topology stays on the head card, and it counts the whole team.
    const pipe = node(g, "s:pipe")!;
    expect(pipe.kind === "orch" && pipe.team?.members.map((s) => s.id).sort()).toEqual(["p-build", "p-merge", "p-verify", "pipe"]);
    // The topology lines stay: the verifier and the hand-off.
    expect(g.edges.some((e) => e.from === "s:p-build" && e.to === "s:p-verify")).toBe(true);
    expect(g.edges.some((e) => e.from === "s:p-verify" && e.to === "s:p-merge")).toBe(true);
  });

  it("Group by machine OFF keeps the AMR-20 tree: lanes under their orchestrator, wherever they run", () => {
    const m = RIG.crosshost();
    const flatTree = wholeTree(m, { person: "" });
    expect(flatTree.people[0].units.map((u) => (u.kind === "group" ? `group:${u.orch.id}:${u.lanes.length}` : `lane:${u.session.id}`))).toEqual([
      "group:o78:7",
      "lane:lone",
    ]);
    expect(flatTree.people[0].units.some((u) => u.kind === "group" && u.apart)).toBe(false);
    const g = layoutGraph(m, options({ whole: { folds: OPEN_TREE, subs: new Map() } }));
    expect(kind(g, "machine")).toHaveLength(0);
    for (const lane of ["h1", "aroh", "silent", "loc"]) expect(g.edges.filter((e) => e.to === `s:${lane}`).map((e) => e.from)).toEqual(["s:o78"]);
  });

  it("sizes each machine node so its name wraps to two lines, and says the hint for one agent", () => {
    const g = open(RIG.crosshost());
    expect(GRAPH_H.machine).toBe(84);
    for (const n of kind(g, "machine")) expect(n.h, n.label).toBe(GRAPH_H.machine);
    expect(noMachineHint(1)).toMatch(/^This agent sent no machine name\./);
    expect(noMachineHint(3)).toMatch(/^These agents sent no machine name\./);
  });
});
