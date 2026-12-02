/**
 * AMR-8 (task 4209, `agent_coordination.md` §3.12.16): teams on the Agents map.
 * The frame of each topology, the inference, the "(inferred)" chip, a rolled-up
 * team that keeps its place, the line kinds, and the topology counts and filters.
 */
import { describe, expect, it } from "vitest";

import { batonBoard } from "./agentBaton";
import {
  type Graph,
  type GraphFrame,
  type GraphNode,
  type GraphOptions,
  ROW_MAX,
  TEAM_HEAD,
  TREE_X,
  layoutGraph,
  ringSpots,
} from "./agentGraph";
import { type LensModel, buildLensModel } from "./agentLenses";
import { mapOf, run, session } from "./agentLensesFixtures";
import { parseAgentMap } from "./agentMap";
import { topologyFacts } from "./agentProgram";
import { NEW_VIEW } from "./agentScale";
import {
  INFERRED_WORD,
  inferTopology,
  lineLabel,
  teamCountWords,
  teamOf,
  teamRollupParts,
  topologyChip,
} from "./agentTeams";
import {
  OPEN_TREE,
  type TreeFolds,
  outlineRows,
  scopeTopologyCounts,
  toggleFold,
  topologyCounts,
  topologySessions,
  wholeTree,
} from "./agentTree";

const ANA = "ana@x.test";
const NOW = Date.parse("2026-11-26T12:00:00Z");

type Line = { from: string; to: string; kind?: string };

/** A model of sessions of Ana, one open run each, and the lines between them. */
function modelOf(sessions: ReturnType<typeof session>[], lines: Line[], children: unknown[] = []): LensModel {
  const runs = sessions.map((s) => run(`r-${s.id}`, s.id));
  const map = parseAgentMap({ sessions, runs, lines, children, count: runs.length, truncated: false, viewer: "admin" })!;
  return buildLensModel(map, new Map(), { email: ANA });
}

const options = (over: Partial<GraphOptions> = {}, folds: TreeFolds = OPEN_TREE): GraphOptions => ({
  ...NEW_VIEW,
  mode: "all",
  person: "",
  find: "",
  pin: null,
  unit: 1,
  nameOf: (e) => e,
  whole: { folds, subs: new Map() },
  ...over,
});

const node = (g: Graph, id: string) => g.nodes.find((n) => n.id === id)!;
const card = (g: Graph, id: string) => node(g, `s:${id}`);
const frame = (g: Graph, headId: string): GraphFrame => g.frames!.find((f) => f.id === `t:${headId}`)!;
const inside = (n: Pick<GraphNode, "x" | "y" | "w" | "h">, f: GraphFrame) =>
  n.x >= f.x && n.y >= f.y + TEAM_HEAD - 1 && n.x + n.w <= f.x + f.w && n.y + n.h <= f.y + f.h;

function expectNoCardOverlap(g: Graph) {
  for (const a of g.nodes) {
    for (const b of g.nodes) {
      if (a.id >= b.id) continue;
      const hit = a.x < b.x + b.w && b.x < a.x + a.w && a.y < b.y + b.h && b.y < a.y + a.h;
      expect(hit, `${a.id} and ${b.id}`).toBe(false);
    }
  }
}

/** The team of the first unit of Ana's first machine. */
const firstTeam = (model: LensModel) => {
  const unit = wholeTree(model, { person: "" }).people[0].machines[0].units[0];
  return unit.kind === "group" ? teamOf(unit.orch, unit.lanes) : teamOf(unit.session, []);
};

const ORCH = (id: string, over: Record<string, unknown> = {}) => session(id, { role: "orchestrator", ...over });

describe("the topology of a team (AMR-8)", () => {
  it("infers each topology from the roles and the lines", () => {
    const cases: Array<[string, LensModel]> = [
      [
        "pipeline",
        modelOf([ORCH("o"), session("b", { role: "builder" }), session("v", { role: "verifier" }), session("r", { role: "reviewer" })], [
          { from: "o", to: "b" },
          { from: "o", to: "v" },
          { from: "o", to: "r" },
        ]),
      ],
      ["creator_critic", modelOf([session("c", { role: "builder" }), session("k", { role: "reviewer" })], [{ from: "c", to: "k" }])],
      [
        "fan_out",
        modelOf([ORCH("o"), session("a", { role: "builder" }), session("b", { role: "builder" }), session("m", { role: "merger" })], [
          { from: "o", to: "a" },
          { from: "o", to: "b" },
          { from: "o", to: "m" },
        ]),
      ],
      [
        "debate",
        modelOf([ORCH("j"), session("x", { role: "reviewer" }), session("y", { role: "reviewer" })], [
          { from: "j", to: "x" },
          { from: "j", to: "y" },
        ]),
      ],
      [
        "hierarchical",
        modelOf([ORCH("top"), ORCH("mid"), session("w", { role: "builder" })], [
          { from: "top", to: "mid" },
          { from: "mid", to: "w" },
        ]),
      ],
      [
        "swarm",
        modelOf([session("p1", { role: "builder" }), session("p2", { role: "builder" }), session("p3", { role: "builder" })], [
          { from: "p1", to: "p2" },
          { from: "p2", to: "p3" },
        ]),
      ],
      [
        "orchestrator_workers",
        modelOf([ORCH("o"), session("a", { role: "builder" }), session("b")], [
          { from: "o", to: "a" },
          { from: "o", to: "b" },
        ]),
      ],
    ];
    for (const [want, model] of cases) {
      const team = firstTeam(model)!;
      expect(team.topology, want).toBe(want);
      expect(team.inferred, want).toBe(true);
    }
  });

  it("makes a team of one from the kinds of its sub-agents, and no team without them", () => {
    const kids = (kind: string, n: number) =>
      Array.from({ length: n }, (_, i) => ({
        child_id: `c-${kind}-${i}`,
        run_id: "r-solo",
        session_id: "solo",
        name: kind === "verifies" ? "verifier" : "diff-reviewer",
        state: "working",
        kind,
      }));
    const pipe = firstTeam(modelOf([session("solo")], [], [...kids("verifies", 1), ...kids("reviews", 1)]))!;
    expect(pipe.topology).toBe("pipeline");
    expect(pipe.members.map((s) => s.id)).toEqual(["solo"]);
    expect(teamCountWords(pipe)).toBe("1 agent · 1 reviewer · 1 verifier");
    expect(firstTeam(modelOf([session("solo")], [], kids("reviews", 2)))!.topology).toBe("creator_critic");
    expect(firstTeam(modelOf([session("solo")], []))).toBeNull();
    expect(inferTopology({ id: "x", role: null, dispatched: [], dispatchers: [], checks: { verifies: 0, reviews: 0 }, topology: null }, [])).toBeNull();
  });

  it("takes the record first, and the chip says (inferred) only for an inference", () => {
    const recorded = firstTeam(
      modelOf([ORCH("o", { topology: "router" }), session("a", { role: "builder" }), session("b", { role: "builder" })], [
        { from: "o", to: "a" },
        { from: "o", to: "b" },
      ]),
    )!;
    expect(recorded.topology).toBe("router");
    expect(recorded.inferred).toBe(false);
    expect(topologyChip(recorded)).toBe("Router");
    expect(topologyChip({ topology: "pipeline", inferred: true })).toBe(`Pipeline (${INFERRED_WORD})`);
    // A record on a session of one makes a team with no lane.
    expect(firstTeam(modelOf([session("solo", { topology: "swarm" })], []))!.topology).toBe("swarm");
  });

  it("drops a topology or a kind that the read does not know", () => {
    const map = parseAgentMap({
      sessions: [session("o", { topology: "mesh", team: "o" }), session("a", { topology: "pipeline", team: "o" })],
      runs: [run("r-o", "o"), run("r-a", "a")],
      lines: [{ from: "o", to: "a", kind: "pokes" }, { from: "a", to: "o", kind: "reviews" }],
      count: 2,
      truncated: false,
      viewer: "admin",
    })!;
    expect(map.sessions.map((s) => [s.topology, s.team])).toEqual([
      [null, "o"],
      ["pipeline", "o"],
    ]);
    expect(map.lines).toEqual([{ from: "o", to: "a" }, { from: "a", to: "o", kind: "reviews" }]);
  });

  it("says the count, the rollup and the label of each line kind", () => {
    const team = firstTeam(
      modelOf(
        [ORCH("o"), session("b", { role: "builder" }), session("r1", { role: "reviewer" }), session("r2", { role: "reviewer" })],
        [
          { from: "o", to: "b" },
          { from: "o", to: "r1" },
          { from: "o", to: "r2" },
        ],
      ),
    )!;
    expect(teamCountWords(team)).toBe("4 agents · 2 reviewers");
    expect(teamRollupParts(team).join(" · ")).toBe("Pipeline (inferred) · 4 agents · working");
    expect(lineLabel("hands_off_to")).toBe("hands off to");
    expect(lineLabel("reviews")).toBe("reviews");
    expect(lineLabel("dispatched_by")).toBeNull();
    expect(lineLabel(undefined)).toBeNull();
  });
});

describe("the frame of each topology on the whole map (AMR-8)", () => {
  it("Orchestrator and workers: the head left, the lanes in one column, all inside one frame", () => {
    const model = modelOf([ORCH("o"), session("a"), session("b"), session("c")], [
      { from: "o", to: "a" },
      { from: "o", to: "b" },
      { from: "o", to: "c" },
    ]);
    const g = layoutGraph(model, options());
    const f = frame(g, "o");
    expect(f.team.topology).toBe("orchestrator_workers");
    expect(f.head).toBe("s:o");
    expect(card(g, "o").x).toBe(TREE_X.orch);
    const lanes = ["a", "b", "c"].map((id) => card(g, id));
    expect(lanes.every((n) => n.x === TREE_X.session)).toBe(true);
    expect(lanes.map((n) => n.y)).toEqual([...lanes.map((n) => n.y)].sort((x, y) => x - y));
    for (const n of [card(g, "o"), ...lanes]) expect(inside(n, f), n.id).toBe(true);
    // The chevron sits on the frame, not on the card.
    const head = card(g, "o");
    expect(head.kind === "orch" && head.canFold).toBe(false);
    expectNoCardOverlap(g);
  });

  it("Fan-out: the lanes in a column, then the merger", () => {
    const model = modelOf(
      [ORCH("o"), session("m", { role: "merger" }), session("a", { role: "builder" }), session("b", { role: "builder" })],
      [
        { from: "o", to: "m", kind: "merges" },
        { from: "o", to: "a", kind: "hands_off_to" },
        { from: "o", to: "b", kind: "hands_off_to" },
      ],
    );
    const g = layoutGraph(model, options());
    expect(frame(g, "o").team.topology).toBe("fan_out");
    const ys = ["a", "b", "m"].map((id) => card(g, id).y);
    expect(ys[2]).toBeGreaterThan(Math.max(ys[0], ys[1]));
    expect(card(g, "m").x).toBe(TREE_X.session);
    expectNoCardOverlap(g);
  });

  it("Pipeline: the head above, then builder, verifier and reviewer from left to right", () => {
    const model = modelOf(
      [ORCH("o"), session("r", { role: "reviewer" }), session("v", { role: "verifier" }), session("b", { role: "builder" })],
      [
        { from: "o", to: "r", kind: "reviews" },
        { from: "o", to: "v", kind: "verifies" },
        { from: "o", to: "b", kind: "hands_off_to" },
      ],
    );
    const g = layoutGraph(model, options());
    const f = frame(g, "o");
    expect("layout" in f.team && f.team.layout).toBe("row");
    const [b, v, r] = ["b", "v", "r"].map((id) => card(g, id));
    expect(b.y).toBe(v.y);
    expect(v.y).toBe(r.y);
    expect(b.x).toBeLessThan(v.x);
    expect(v.x).toBeLessThan(r.x);
    const head = card(g, "o");
    expect(head.y + head.h).toBeLessThan(b.y);
    for (const n of [head, b, v, r]) expect(inside(n, f), n.id).toBe(true);
    const lines = g.edges.filter((e) => e.from === "s:o" && e.kind === "dispatch");
    expect(lines.every((e) => e.down)).toBe(true);
    expect(Object.fromEntries(lines.map((e) => [e.to, e.line]))).toEqual({ "s:b": "hands_off_to", "s:v": "verifies", "s:r": "reviews" });
    expectNoCardOverlap(g);
  });

  it("Creator and critic: side by side, with a reviews line", () => {
    const model = modelOf([session("c", { role: "builder" }), session("k", { role: "reviewer" })], [{ from: "c", to: "k", kind: "reviews" }]);
    const g = layoutGraph(model, options());
    const f = frame(g, "c");
    expect(f.team.topology).toBe("creator_critic");
    const [c, k] = [card(g, "c"), card(g, "k")];
    expect(k.x).toBeGreaterThan(c.x + c.w);
    expect(k.y).toBeLessThan(c.y + c.h);
    expect(g.edges.find((e) => e.from === "s:c" && e.to === "s:k")!.line).toBe("reviews");
  });

  it("Debate: the sides in a row, with the judge above and centred", () => {
    const model = modelOf([ORCH("j"), session("x", { role: "reviewer" }), session("y", { role: "reviewer" }), session("z", { role: "reviewer" })], [
      { from: "j", to: "x", kind: "reviews" },
      { from: "j", to: "y", kind: "reviews" },
      { from: "j", to: "z", kind: "reviews" },
    ]);
    const g = layoutGraph(model, options());
    expect(frame(g, "j").team.topology).toBe("debate");
    const sides = ["x", "y", "z"].map((id) => card(g, id));
    expect(new Set(sides.map((n) => n.y)).size).toBe(1);
    const judge = card(g, "j");
    expect(judge.y + judge.h).toBeLessThan(sides[0].y);
    const middle = (sides[0].x + sides[2].x + sides[2].w) / 2;
    expect(Math.abs(judge.x + judge.w / 2 - middle)).toBeLessThanOrEqual(1);
    expectNoCardOverlap(g);
  });

  it("Swarm: the peers on a ring, with hands off to lines", () => {
    const peers = ["p1", "p2", "p3", "p4", "p5"];
    const model = modelOf(
      peers.map((id) => session(id, { role: "builder" })),
      peers.slice(1).map((id, i) => ({ from: peers[i], to: id, kind: "hands_off_to" })),
    );
    const g = layoutGraph(model, options());
    const f = frame(g, "p1");
    expect("layout" in f.team && f.team.layout).toBe("ring");
    const cards = peers.map((id) => card(g, id));
    for (const n of cards) expect(inside(n, f), n.id).toBe(true);
    // The head stands at the top of the ring.
    expect(cards[0].y).toBe(Math.min(...cards.map((n) => n.y)));
    expect(new Set(cards.map((n) => n.x)).size).toBeGreaterThan(2);
    const lines = g.edges.filter((e) => e.kind === "dispatch");
    expect(lines.map((e) => e.line)).toEqual(["hands_off_to", "hands_off_to", "hands_off_to", "hands_off_to"]);
    // A peer that another peer dispatched gets no second line from the head.
    expect(g.edges.some((e) => e.from === "s:p1" && e.to === "s:p3")).toBe(false);
    expectNoCardOverlap(g);
  });

  it("places a ring of up to 12 boxes with no overlap", () => {
    for (let n = 3; n <= 12; n++) {
      const spots = ringSpots(n, 296, 102);
      for (let i = 0; i < n; i++)
        for (let j = i + 1; j < n; j++) {
          const clear = Math.abs(spots[i].x - spots[j].x) >= 296 || Math.abs(spots[i].y - spots[j].y) >= 102;
          expect(clear, `${n}: ${i} and ${j}`).toBe(true);
        }
    }
  });

  it("Hierarchical: a nested frame for each sub-orchestrator, inside the frame of the team", () => {
    const model = modelOf(
      [ORCH("top"), ORCH("m1"), ORCH("m2"), session("w1", { role: "builder" }), session("w2", { role: "builder" }), session("w3", { role: "verifier" })],
      [
        { from: "top", to: "m1" },
        { from: "top", to: "m2" },
        { from: "m1", to: "w1", kind: "hands_off_to" },
        { from: "m1", to: "w2", kind: "hands_off_to" },
        { from: "m2", to: "w3", kind: "verifies" },
      ],
    );
    const g = layoutGraph(model, options());
    const outer = frame(g, "top");
    expect(outer.team.topology).toBe("hierarchical");
    const nested = g.frames!.filter((f) => f.nested);
    expect(nested.map((f) => f.team.head.id)).toEqual(["m1", "m2"]);
    for (const f of nested) {
      expect(f.x).toBeGreaterThanOrEqual(outer.x);
      expect(f.y + f.h).toBeLessThanOrEqual(outer.y + outer.h);
      for (const s of f.team.members) {
        const n = card(g, s.id);
        expect(n.x >= f.x && n.y >= f.y && n.x + n.w <= f.x + f.w && n.y + n.h <= f.y + f.h, `${s.id} in ${f.id}`).toBe(true);
      }
    }
    // The two nested frames do not overlap.
    expect(nested[0].y + nested[0].h).toBeLessThan(nested[1].y);
    expect(nested[1].team.topology).toBe("pipeline");
    expectNoCardOverlap(g);
  });

  it("moves the rail right of a wide row, so the row never covers it", () => {
    const lanes = ["a", "b", "c", "d"];
    const model = modelOf(
      [ORCH("o"), ...lanes.map((id, i) => session(id, { role: i === 0 ? "builder" : "verifier" }))],
      lanes.map((id) => ({ from: "o", to: id })),
    );
    const g = layoutGraph(model, options({ rail: { board: batonBoard(model.sessions, NOW), picked: null } }));
    const right = Math.max(...g.frames!.map((f) => f.x + f.w));
    const stations = g.nodes.filter((n) => n.kind === "station");
    expect(stations.length).toBeGreaterThan(0);
    for (const st of stations) expect(st.x).toBeGreaterThan(right);
  });
});

describe("a rolled-up team (AMR-8)", () => {
  const model = modelOf([ORCH("o"), session("b", { role: "builder" }), session("v", { role: "verifier" }), session("after", { host: "x" })], [
    { from: "o", to: "b" },
    { from: "o", to: "v" },
  ]);
  const tree = wholeTree(model, { person: "" });

  it("rolls into its orchestrator card, which keeps the place of the frame and says its rollup", () => {
    const open = layoutGraph(model, options());
    const f = frame(open, "o");
    const rolled = layoutGraph(model, options({}, toggleFold(OPEN_TREE, tree, "s:o", false)));
    expect(rolled.frames!.some((x) => x.id === "t:o")).toBe(false);
    const o = card(rolled, "o");
    expect(o.kind).toBe("orch");
    if (o.kind !== "orch") return;
    expect(o.folded).toBe(true);
    expect(o.canFold).toBe(true);
    expect(o.y).toBe(f.y);
    expect(teamRollupParts(o.team!).join(" · ")).toBe("Pipeline (inferred) · 3 agents · working");
    expect(rolled.nodes.some((n) => n.id === "s:b" || n.id === "s:v")).toBe(false);
  });
});

describe("the topology counts and filters (AMR-8)", () => {
  const model = modelOf(
    [
      ORCH("o1"),
      session("b1", { role: "builder" }),
      session("v1", { role: "verifier" }),
      ORCH("o2", { topology: "pipeline" }),
      session("b2", { role: "builder" }),
      ORCH("o3"),
      session("x", { role: "builder" }),
      session("y", { role: "builder" }),
      session("m", { role: "merger" }),
      session("lone"),
    ],
    [
      { from: "o1", to: "b1" },
      { from: "o1", to: "v1" },
      { from: "o2", to: "b2" },
      { from: "o3", to: "x" },
      { from: "o3", to: "y" },
      { from: "o3", to: "m" },
    ],
  );
  const tree = wholeTree(model, { person: "" });

  it("counts the teams of each topology, and how many the map inferred", () => {
    expect(topologyCounts(tree)).toEqual([
      { topology: "pipeline", teams: 2, inferred: 1 },
      { topology: "fan_out", teams: 1, inferred: 1 },
    ]);
    const facts = topologyFacts(topologyCounts(tree));
    expect(facts.map((f) => f.text)).toEqual(["2 pipelines", "1 fan-out"]);
    expect(facts[0].filter).toEqual({ kind: "topology", topology: "pipeline" });
    expect(facts[0].title).toBe("1 inferred from the roles and the lines");
  });

  it("filters the map to the teams of one topology", () => {
    expect([...topologySessions(tree, "fan_out")].sort()).toEqual(["m", "o3", "x", "y"]);
    const only = topologySessions(tree, "pipeline");
    const g = layoutGraph(model, options({ only }));
    expect(g.frames!.filter((f) => !f.nested).map((f) => f.team.head.id).sort()).toEqual(["o1", "o2"]);
    expect(g.nodes.some((n) => n.id === "s:lone" || n.id === "s:o3")).toBe(false);
  });

  it("shows a team as one level with its topology chip on the phone", () => {
    const rows = outlineRows(tree, OPEN_TREE);
    const o3 = rows.find((r) => r.id === "s:o3")!;
    expect(o3.kind === "orch" && o3.team?.topology).toBe("fan_out");
    // AMR-20: with no machine row, the team stands right under its person.
    expect(o3.depth).toBe(1);
    // The lanes follow the order of the frame: the merger last.
    const lanes = rows.filter((r) => r.kind === "agent" && ["x", "y", "m"].includes(r.session.id)).map((r) => (r.kind === "agent" ? r.session.id : ""));
    expect(lanes).toEqual(["x", "y", "m"]);
    const lone = rows.find((r) => r.id === "s:lone")!;
    expect(lone.kind === "agent" && lone.team).toBeUndefined();
  });
});

describe("the bounded map of Active keeps no frame (AMR-8)", () => {
  it("draws no frame and no line label when the map is not whole", () => {
    const model = mapOf([ORCH("o"), session("a", { role: "reviewer" })], [run("r-o", "o"), run("r-a", "a")], [{ from: "o", to: "a", kind: "reviews" }]);
    const g = layoutGraph(buildLensModel(model, new Map(), { email: ANA }), options({ whole: null, mode: "active" }));
    expect(g.frames ?? []).toEqual([]);
  });
});

/* ── Review fixes of 2037bbb23e ─────────────────────────────────────────── */

type Box = { x: number; y: number; w: number; h: number };
const overlap = (a: Box, b: Box) =>
  a.x < b.x + b.w && b.x < a.x + a.w && a.y < b.y + b.h && b.y < a.y + a.h;

describe("the label of each line stands in a free spot (AMR-8 review, P1)", () => {
  const fixtures: Array<[string, LensModel]> = [
    [
      "creator_critic",
      modelOf([session("c", { role: "builder" }), session("k", { role: "reviewer" })], [{ from: "c", to: "k", kind: "reviews" }]),
    ],
    [
      "fan_out",
      modelOf([ORCH("o"), session("a", { role: "builder" }), session("b", { role: "builder" }), session("m", { role: "merger" })], [
        { from: "o", to: "a", kind: "hands_off_to" },
        { from: "o", to: "b", kind: "hands_off_to" },
        { from: "o", to: "m", kind: "merges" },
      ]),
    ],
    [
      "pipeline",
      modelOf([ORCH("o"), session("b", { role: "builder" }), session("v", { role: "verifier" }), session("r", { role: "reviewer" })], [
        { from: "o", to: "b", kind: "hands_off_to" },
        { from: "o", to: "v", kind: "verifies" },
        { from: "o", to: "r", kind: "reviews" },
      ]),
    ],
    [
      "debate",
      modelOf([ORCH("j"), session("x", { role: "reviewer" }), session("y", { role: "reviewer" })], [
        { from: "j", to: "x", kind: "reviews" },
        { from: "j", to: "y", kind: "reviews" },
      ]),
    ],
    [
      "swarm",
      modelOf(["p1", "p2", "p3", "p4"].map((id) => session(id, { role: "builder" })), [
        { from: "p1", to: "p2", kind: "hands_off_to" },
        { from: "p2", to: "p3", kind: "hands_off_to" },
        { from: "p3", to: "p4", kind: "hands_off_to" },
      ]),
    ],
    [
      "hierarchical",
      modelOf([ORCH("top"), ORCH("mid"), session("w1", { role: "builder" }), session("w2", { role: "verifier" })], [
        { from: "top", to: "mid" },
        { from: "mid", to: "w1", kind: "hands_off_to" },
        { from: "mid", to: "w2", kind: "verifies" },
      ]),
    ],
  ];

  for (const [topology, model] of fixtures) {
    it(`${topology}: each label is inside no card, no row and no other label`, () => {
      const g = layoutGraph(model, options());
      expect(g.frames!.find((f) => !f.nested)!.team.topology).toBe(topology);
      const labelled = g.edges.filter((e) => e.label);
      const kinds = g.edges.filter((e) => e.line && e.line !== "dispatched_by");
      // Every line of a kind finds a free spot for its label in these teams.
      expect(labelled.map((e) => e.id).sort()).toEqual(kinds.map((e) => e.id).sort());
      for (const e of labelled) {
        for (const n of g.nodes) expect(overlap(e.label!, n), `${e.id} on ${n.id}`).toBe(false);
        for (const f of labelled) if (f !== e) expect(overlap(e.label!, f.label!), `${e.id} on ${f.id}`).toBe(false);
      }
    });
  }

  it("Creator and critic: the reviews label stands whole in the gap between the two cards", () => {
    const g = layoutGraph(fixtures[0][1], options());
    const line = g.edges.find((e) => e.line === "reviews")!;
    const [c, k] = [card(g, "c"), card(g, "k")];
    expect(line.label!.x).toBeGreaterThanOrEqual(c.x + c.w);
    expect(line.label!.x + line.label!.w).toBeLessThanOrEqual(k.x);
    expect(line.label!.text).toBe("reviews");
  });

  it("Pipeline: each label stands just above its own card, and each line leaves the head from its own point", () => {
    const g = layoutGraph(fixtures[2][1], options());
    const lines = g.edges.filter((e) => e.from === "s:o" && e.down).sort((a, b) => card(g, a.to.slice(2)).x - card(g, b.to.slice(2)).x);
    expect(lines.map((e) => e.slot)).toEqual([...new Set(lines.map((e) => e.slot))].sort((a, b) => a! - b!));
    for (const e of lines) {
      const end = node(g, e.to);
      expect(e.label!.y + e.label!.h).toBeLessThanOrEqual(end.y);
      expect(Math.abs(e.label!.x + e.label!.w / 2 - (end.x + end.w / 2))).toBeLessThanOrEqual(1);
    }
  });

  it("a line between two cards of one column runs through the gap at their left, with its label there", () => {
    const g = layoutGraph(fixtures[5][1], options());
    const line = g.edges.find((e) => e.from === "s:mid" && e.to === "s:w1")!;
    // AMR-12: the route leaves the left edge and enters the left edge, through the gap.
    expect(line.route).toMatchObject({ from: "left", to: "left" });
    expect(Math.max(...line.route!.points.map((p) => p.x))).toBeLessThanOrEqual(TREE_X.session);
    expect(line.label!.x + line.label!.w).toBeLessThanOrEqual(TREE_X.session);
  });
});

describe("a filter never changes a team or hides a topology count (AMR-8 review, P2)", () => {
  const model = modelOf(
    [
      ORCH("o1"),
      session("b1", { role: "builder", state: "working" }),
      session("v1", { role: "verifier", state: "quiet" }),
      ORCH("o3"),
      session("x", { role: "builder" }),
      session("y", { role: "builder" }),
      session("m", { role: "merger" }),
    ],
    [
      { from: "o1", to: "b1" },
      { from: "o1", to: "v1" },
      { from: "o3", to: "x" },
      { from: "o3", to: "y" },
      { from: "o3", to: "m" },
    ],
  );

  it("infers the team from the whole group, so a filter that drops the verifier keeps the Pipeline", () => {
    const only = new Set(["o1", "b1", "o3", "x", "y", "m"]);
    const tree = wholeTree(model, { person: "", only });
    const g = layoutGraph(model, options({ only }));
    expect(frame(g, "o1").team.topology).toBe("pipeline");
    expect(frame(g, "o1").team.members.map((s) => s.id)).toEqual(["o1", "b1"]);
    expect(topologyCounts(tree).map((c) => c.topology)).toEqual(["pipeline", "fan_out"]);
  });

  it("counts the topologies before the filters, so every count stays while one is on", () => {
    const pipelines = topologySessions(wholeTree(model, { person: "" }), "pipeline");
    const narrowed = wholeTree(model, { person: "", only: pipelines });
    expect(topologyCounts(narrowed).map((c) => c.topology)).toEqual(["pipeline"]);
    expect(scopeTopologyCounts(model, { person: "" }).map((c) => c.topology)).toEqual(["pipeline", "fan_out"]);
  });
});

describe("a long row wraps (AMR-8 review, P2)", () => {
  it("puts at most ROW_MAX cards on a line, and keeps the rail in its column", () => {
    const lanes = ["a", "b", "c", "d", "e", "f", "g"];
    const model = modelOf(
      [ORCH("o"), ...lanes.map((id, i) => session(id, { role: i === 0 ? "builder" : "verifier" }))],
      lanes.map((id) => ({ from: "o", to: id, kind: "verifies" })),
    );
    const g = layoutGraph(model, options({ rail: { board: batonBoard(model.sessions, NOW), picked: null } }));
    const cards = lanes.map((id) => card(g, id));
    expect(new Set(cards.map((n) => n.x)).size).toBe(ROW_MAX);
    expect(new Set(cards.map((n) => n.y)).size).toBe(Math.ceil(lanes.length / ROW_MAX));
    // AMR-24: the gap of the dispatch lanes grows with the lines, so the rail stands at TREE_X.rail or right of it, in one column.
    const stations = g.nodes.filter((n) => n.kind === "station");
    expect(new Set(stations.map((st) => st.x)).size).toBe(1);
    for (const st of stations) expect(st.x).toBeGreaterThanOrEqual(TREE_X.rail);
    expectNoCardOverlap(g);
  });
});
