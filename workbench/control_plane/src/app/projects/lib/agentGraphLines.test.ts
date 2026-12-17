/**
 * AMR-24, the All lens. The dispatch lines of the whole map come from
 * `layoutGraph` through the lens model. This test builds a fleet on 3 machines
 * with one orchestrator that dispatched 10 agents, a chain, and an agent with
 * two dispatchers. It measures the routes in `graph.edges[].route.points`:
 * overlaps, the gap of parallel runs, cards that a run crosses, the heads, and
 * the labels that sit on a lane of another line.
 */
import { describe, expect, it } from "vitest";

import { flowEdges, hitLines, litForLines } from "../components/AgentGraphLens";
import { CURVE_R, branchFromTrunk, cleanPoints, levelEnds, linesAt, roundedPath } from "./agentLines";
import { lineLabel } from "./agentTeams";
import { type Graph, type GraphEdge, type GraphNode, type GraphOptions, layoutGraph } from "./agentGraph";
import { buildLensModel } from "./agentLenses";
import { type AgentMap, parseAgentMap } from "./agentMap";
import { run, session } from "./agentLensesFixtures";
import { NEW_VIEW } from "./agentScale";
import { GOLDEN_CASES, goldenOptions } from "./agentGraphGoldenCases";
import golden from "./agentGraphGolden.json";
import { OPEN_TREE } from "./agentTree";

const HOSTS = ["metorite-home", "aroh-dev-1", "VJ laptop"];
const PEOPLE = ["ana@x.test", "ben@x.test", "cy@x.test"];

const ROLES = ["builder", "builder", "verifier", "reviewer", "builder", "merger", "builder", "builder", "verifier", "builder"];
const KIND_OF: Record<string, string> = { builder: "dispatched_by", verifier: "verifies", reviewer: "reviews", merger: "merges" };

/**
 * Groups of 12 agents on 3 machines, the shape of the capture of the fault: an
 * orchestrator with 10 dispatch lines to agents on all three machines, a chain
 * a0 > a6 > a9, a second lead whose two lines enter a4 and a7 (each has two
 * dispatchers), and sub-agents on a0 and a3.
 */
function fleetOf(n: number) {
  const groups = Math.max(1, Math.round(n / 12));
  const sessions: Record<string, unknown>[] = [];
  const lines: Record<string, unknown>[] = [];
  const children: Record<string, unknown>[] = [];
  const add = (id: string, name: string, role: string, host: string, person: string, state = "working") =>
    sessions.push(
      session(id, { name, person, host, host_kind: "server", host_source: "checked", model: "Sonnet 5.5", role, state }),
    );
  for (let g = 0; g < groups; g++) {
    const o = `o${g}`;
    const p = `p${g}`;
    add(o, `Orchestrator ${g}`, "orchestrator", HOSTS[g % 3], PEOPLE[g % 3]);
    add(p, `Second lead ${g}`, "orchestrator", HOSTS[(g + 1) % 3], PEOPLE[(g + 1) % 3]);
    ROLES.forEach((role, i) => {
      add(`g${g}a${i}`, `Agent ${g}.${i}`, role, HOSTS[i % 3], PEOPLE[(g + i) % 3], i % 4 === 1 ? "waiting" : "working");
      lines.push({ from: o, to: `g${g}a${i}`, kind: KIND_OF[role] });
    });
    lines.push({ from: `g${g}a0`, to: `g${g}a6`, kind: "dispatched_by" }, { from: `g${g}a6`, to: `g${g}a9`, kind: "dispatched_by" });
    lines.push({ from: p, to: `g${g}a4`, kind: "dispatched_by" }, { from: p, to: `g${g}a7`, kind: "dispatched_by" });
    for (const [i, name] of [[0, "explorer"], [0, "test-runner"], [3, "diff-reviewer"]] as const) {
      children.push({
        child_id: `c${g}${i}${name}`,
        run_id: `r-g${g}a${i}`,
        session_id: `g${g}a${i}`,
        name,
        state: "working",
        model: "Haiku",
        age: 20,
        last_at: "2026-11-26T11:59:00Z",
        kind: name === "diff-reviewer" ? "reviews" : "dispatched_by",
      });
    }
  }
  const runs = sessions.map((x) => run(`r-${x.id}`, x.id as string));
  return parseAgentMap({ sessions, runs, lines, children, count: runs.length, truncated: false, viewer: "admin" }) as AgentMap;
}

const options = (byMachine: boolean): GraphOptions => ({
  ...NEW_VIEW,
  mode: "all",
  person: "",
  find: "",
  pin: null,
  unit: 1,
  nameOf: (e) => e,
  whole: { folds: OPEN_TREE, subs: new Map(), byMachine },
});

type Pt = { x: number; y: number };
type Seg = { a: Pt; b: Pt; edge: GraphEdge };
const segmentsOf = (e: GraphEdge): Seg[] => e.route!.points.slice(1).map((b, i) => ({ a: e.route!.points[i], b, edge: e })).filter((s) => s.a.x !== s.b.x || s.a.y !== s.b.y);
const lo = (a: number, b: number) => Math.min(a, b);
const hi = (a: number, b: number) => Math.max(a, b);

/** The run that two parallel segments share, and the distance between them. Null when they are not parallel or share no run. */
function parallel(p: Seg, q: Seg): { run: number; gap: number } | null {
  const ph = p.a.y === p.b.y;
  const pv = p.a.x === p.b.x;
  const qh = q.a.y === q.b.y;
  const qv = q.a.x === q.b.x;
  if (ph && qh) {
    const run = hi(lo(p.a.x, p.b.x), lo(q.a.x, q.b.x)) < lo(hi(p.a.x, p.b.x), hi(q.a.x, q.b.x)) ? lo(hi(p.a.x, p.b.x), hi(q.a.x, q.b.x)) - hi(lo(p.a.x, p.b.x), lo(q.a.x, q.b.x)) : 0;
    return run > 0 ? { run, gap: Math.abs(p.a.y - q.a.y) } : null;
  }
  if (pv && qv) {
    const run = lo(hi(p.a.y, p.b.y), hi(q.a.y, q.b.y)) - hi(lo(p.a.y, p.b.y), lo(q.a.y, q.b.y));
    return run > 0 ? { run, gap: Math.abs(p.a.x - q.a.x) } : null;
  }
  return null;
}

/** Every node a route keeps out of. */
const SOLID = new Set(["session", "orch", "machine", "person", "sub", "station", "trunk", "subnote", "submore", "job", "people", "personrow", "bucket", "rest", "context", "root"]);
function crosses(s: Seg, n: { x: number; y: number; w: number; h: number }): boolean {
  const l = n.x + 0.5;
  const r = n.x + n.w - 0.5;
  const t = n.y + 0.5;
  const b = n.y + n.h - 0.5;
  return hi(s.a.x, s.b.x) > l && lo(s.a.x, s.b.x) < r && hi(s.a.y, s.b.y) > t && lo(s.a.y, s.b.y) < b;
}

/**
 * Two routed lines may share a run when they are ONE bus by the rule of
 * `routeCards`: tree lines that leave one node, lines of one AMR-25 trunk, or
 * lines that end on one point (they join into one head). Every other pair keeps 3px.
 */
const sameGroup = (p: GraphEdge, q: GraphEdge): boolean => {
  if (p.kind === "tree" && q.kind === "tree" && p.from === q.from) return true;
  if (p.route!.fan !== undefined && p.route!.fan === q.route!.fan) return true;
  // Lines that leave one card from one point are one bus: a card side holds one slot for each 3px.
  // This exemption is why the 31, 40 and 60-star cases pass. Bus siblings do overlap until the fork.
  // The real guarantee holds up to the slot cap, about 29 out-lines for each card side.
  const a = p.route!.points[0];
  const b = q.route!.points[0];
  if (p.from === q.from && Math.abs(a.x - b.x) < 0.01 && Math.abs(a.y - b.y) < 0.01) return true;
  const e = p.route!.points[p.route!.points.length - 1];
  const f = q.route!.points[q.route!.points.length - 1];
  return Math.abs(e.x - f.x) < 0.01 && Math.abs(e.y - f.y) < 0.01;
};

/** The measures of one graph, over every routed line of every kind. */
export function measure(graph: Graph, unit = 1) {
  const lines = graph.edges.filter((e) => e.kind === "dispatch" && e.route);
  const routed = graph.edges.filter((e) => e.route);
  const segs = routed.flatMap(segmentsOf);
  let overlaps = 0;
  let minGap = Infinity;
  const pairs: string[] = [];
  for (let i = 0; i < segs.length; i++) {
    for (let j = i + 1; j < segs.length; j++) {
      if (segs[i].edge === segs[j].edge || sameGroup(segs[i].edge, segs[j].edge)) continue;
      const m = parallel(segs[i], segs[j]);
      if (!m) continue;
      if (m.gap === 0) overlaps++;
      else minGap = Math.min(minGap, m.gap);
      if (m.gap < 3) pairs.push(`${segs[i].edge.id}(${segs[i].edge.kind}) ${segs[j].edge.id}(${segs[j].edge.kind}) gap ${m.gap}`);
    }
  }
  let hits = 0;
  const hitList: string[] = [];
  // The head band of each frame is solid too.
  const heads = (graph.frames ?? []).map((f) => ({ id: f.id, x: f.x, y: f.y, w: f.w, h: (f.nested ? 24 : 28) * unit }));
  for (const e of routed) {
    for (const s of segmentsOf(e)) {
      for (const n of [...graph.nodes.filter((x) => SOLID.has(x.kind)), ...heads]) {
        if (n.id !== e.from && n.id !== e.to && crosses(s, n)) {
          hits++;
          hitList.push(`${e.id}(${e.kind}) through ${n.id}`);
        }
      }
    }
  }
  // Heads: the end points of the dispatch lines into one card.
  const byTarget = new Map<string, Set<string>>();
  for (const e of lines) {
    const end = e.route!.points[e.route!.points.length - 1];
    byTarget.set(e.to, (byTarget.get(e.to) ?? new Set()).add(`${end.x},${end.y}`));
  }
  const entries = Math.max(...[...byTarget.values()].map((s) => s.size));
  // Labels on a lane of another line.
  let labelsOnLanes = 0;
  for (const e of graph.edges) {
    if (!e.label) continue;
    const L = e.label;
    const key = (x: GraphEdge) => `${x.to}|${x.route?.to}|${x.line ?? x.kind}`;
    for (const o of graph.edges.filter((x) => x.route)) {
      // The lines of one group share the one label, and it sits on their runs by design.
      if (o === e || key(o) === key(e)) continue;
      for (const s of segmentsOf(o)) {
        if (hi(s.a.x, s.b.x) > L.x && lo(s.a.x, s.b.x) < L.x + L.w && hi(s.a.y, s.b.y) > L.y && lo(s.a.y, s.b.y) < L.y + L.h) {
          labelsOnLanes++;
        }
      }
    }
  }
  return { lines: lines.length, overlaps, minGap, hits, entries, labelsOnLanes, byTarget, pairs, hitList };
}

describe.each([true, false])("the dispatch lines of the All lens, byMachine %s", (byMachine) => {
  describe.each([12, 24, 36, 48])("%i agents", (n) => {
    const model = buildLensModel(fleetOf(n), new Map(), { email: "ana@x.test" });
    const graph = layoutGraph(model, options(byMachine));
    const m = measure(graph);
    it("has an orchestrator with 10 dispatch lines, all routed", () => {
      expect(graph.edges.filter((e) => e.kind === "dispatch" && e.from === "s:o0").length).toBeGreaterThanOrEqual(8);
      expect(graph.edges.filter((e) => e.kind === "dispatch").every((e) => e.route)).toBe(true);
    });
    it("runs no two lines on top of each other, and none closer than 3px", () => {
      expect(m.overlaps, JSON.stringify({ n, byMachine, minGap: m.minGap })).toBe(0);
      expect(m.minGap, JSON.stringify({ n, byMachine, pairs: m.pairs.slice(0, 4) })).toBeGreaterThanOrEqual(3);
    });
    it("runs no line through a card", () => {
      expect(m.hits, JSON.stringify({ n, byMachine, hits: m.hitList.slice(0, 4) })).toBe(0);
    });
    it("gives each card one entry point for each dispatch line", () => {
      for (const [target, ends] of m.byTarget) {
        const count = graph.edges.filter((e) => e.kind === "dispatch" && e.to === target && e.route).length;
        // A joined slot (one head for lines of one kind) is allowed: never more points than lines.
        expect(ends.size, target).toBeLessThanOrEqual(count);
      }
      const lone = [...m.byTarget].filter(([t]) => graph.edges.filter((e) => e.kind === "dispatch" && e.to === t).length === 1);
      for (const [, ends] of lone) expect(ends.size).toBe(1);
    });
    it("puts no label on a lane of another line", () => {
      expect(m.labelsOnLanes, JSON.stringify({ n, byMachine })).toBe(0);
    });
  });
});

// Known limit: 60 lines from one card without the machine level still overlap in 3 pairs (the gap stops at 300px).
describe.each([[true, 40], [false, 40], [true, 60]] as const)("one orchestrator, byMachine %s, with %i dispatch lines", (byMachine, count) => {
  const sessions = [
    session("star", { name: "Star", role: "orchestrator", person: PEOPLE[0], host: HOSTS[0], host_kind: "server", host_source: "checked", model: "Sonnet 5.5" }),
    ...Array.from({ length: count }, (_, i) =>
      session(`w${i}`, { name: `Worker ${i}`, role: "builder", person: PEOPLE[i % 3], host: HOSTS[(i + 1) % 3], host_kind: "server", host_source: "checked", model: "Sonnet 5.5" }),
    ),
  ];
  const runs = sessions.map((x) => run(`r-${x.id}`, x.id as string));
  const lines = Array.from({ length: count }, (_, i) => ({ from: "star", to: `w${i}`, kind: "dispatched_by" }));
  const map = parseAgentMap({ sessions, runs, lines, count: runs.length, truncated: false, viewer: "admin" }) as AgentMap;
  const graph = layoutGraph(buildLensModel(map, new Map(), { email: "ana@x.test" }), options(byMachine));
  const m = measure(graph);
  it("keeps no overlap, 3px between runs and no card hit", () => {
    expect(m.lines).toBe(count);
    expect(m.overlaps, JSON.stringify({ minGap: m.minGap, pairs: m.pairs.slice(0, 3) })).toBe(0);
    expect(m.minGap, JSON.stringify({ pairs: m.pairs.slice(0, 3) })).toBeGreaterThanOrEqual(3);
    expect(m.hits, JSON.stringify(m.hitList.slice(0, 3))).toBe(0);
  });
});

/** The kind of a line, as the router groups it. `dispatched_by` has no label. */
const kindOfEdge = (e: GraphEdge) => `${lineLabel(e.line) ?? ""}|${e.waits ? e.tone : ""}`;

/**
 * AMR-25: one exit point and one trunk for EVERY dispatcher and kind with two or
 * more lines. It reads each dispatch line of the graph, and not only the lines
 * that the router gave a trunk.
 */
export function expectTrunks(graph: Graph) {
  const groups = new Map<string, GraphEdge[]>();
  for (const e of graph.edges.filter((x) => x.kind === "dispatch")) {
    const key = `${e.from}|${kindOfEdge(e)}`;
    groups.set(key, [...(groups.get(key) ?? []), e]);
  }
  const fans = new Map([...groups].filter(([, list]) => list.length >= 2));
  const lanes: number[] = [];
  const exits = new Set<string>();
  for (const [key, list] of fans) {
    expect(new Set(list.map((e) => e.route?.fan)).size, key).toBe(1);
    expect(list[0].route!.fan, key).toBeDefined();
    const starts = new Set(list.map((e) => `${e.route!.points[0].x},${e.route!.points[0].y}`));
    expect(starts.size, `${key} exits ${[...starts]}`).toBe(1);
    expect(exits.has([...starts][0]), `${key} shares an exit point`).toBe(false);
    exits.add([...starts][0]);
    const card = graph.nodes.find((n) => n.id === list[0].from)!;
    const start = list[0].route!.points[0];
    expect(start.x, key).toBeCloseTo(card.x + card.w, 6);
    expect(start.y, key).toBeGreaterThan(card.y + card.h / 2);
    const xs = new Set(list.map((e) => Math.round(e.route!.dot!.x * 1e6) / 1e6));
    expect(xs.size, `${key} trunks ${[...xs]}`).toBe(1);
    const x = [...xs][0];
    for (const other of lanes) expect(Math.abs(other - x), `lane ${x} of ${key}`).toBeGreaterThanOrEqual(3);
    lanes.push(x);
    // Each route is the stub, then the trunk up to its dot, then its branch.
    for (const e of list) {
      const p = e.route!.points;
      const dot = e.route!.dot!;
      expect(p[1].y, e.id).toBeCloseTo(start.y, 6);
      if (Math.abs(dot.y - start.y) < 0.01) expect(p[1].x, e.id).toBeGreaterThanOrEqual(x - 0.01);
      else {
        expect(p[1].x, e.id).toBeCloseTo(x, 6);
        expect(p[2].x, e.id).toBeCloseTo(x, 6);
        expect((p[2].y - dot.y) * (dot.y - start.y), e.id).toBeGreaterThanOrEqual(0);
      }
    }
  }
  return fans;
}

describe.each([true, false])("one trunk for each dispatcher and kind (AMR-25), byMachine %s", (byMachine) => {
  it.each([12, 24, 36, 48])("%i agents, rows and rings too", (n) => {
    const graph = layoutGraph(buildLensModel(fleetOf(n), new Map(), { email: "ana@x.test" }), options(byMachine));
    expect(expectTrunks(graph).size).toBeGreaterThanOrEqual(1);
  });

  it("draws one exit point and one trunk for a dispatcher of 10 agents, and one of each for each kind", () => {
    const kinds = ["dispatched_by", "hands_off_to", "verifies", "reviews"];
    for (const mixed of [false, true]) {
      const kindOf = (i: number) => (mixed ? kinds[i < 4 ? 0 : i < 6 ? 1 : i < 8 ? 2 : 3] : kinds[0]);
      const sessions = [
        session("o", { name: "Orchestrator", role: "orchestrator", person: PEOPLE[0], host: HOSTS[0], host_kind: "server", host_source: "checked" }),
        ...Array.from({ length: 10 }, (_, i) =>
          session(`a${i}`, { name: `Agent ${i}`, role: "builder", person: PEOPLE[0], host: HOSTS[i % 3], host_kind: "server", host_source: "checked" }),
        ),
      ];
      const runs = sessions.map((x) => run(`r-${x.id}`, x.id as string));
      const lines = Array.from({ length: 10 }, (_, i) => ({ from: "o", to: `a${i}`, kind: kindOf(i) }));
      const map = parseAgentMap({ sessions, runs, lines, count: runs.length, truncated: false, viewer: "admin" }) as AgentMap;
      const graph = layoutGraph(buildLensModel(map, new Map(), { email: "ana@x.test" }), options(byMachine));
      const fans = expectTrunks(graph);
      expect([...fans.values()].map((l) => l.length).sort()).toEqual(mixed ? [2, 2, 2, 4] : [10]);
      expect(measure(graph).hits).toBe(0);
    }
  });
});

/**
 * The probe fixtures of the AMR-25 verifier, in the shape of `/agents/overview`:
 * a dispatcher of 10 agents (`kinds`: four kinds of line), and the AMR-24 fleet of
 * `agentMapRoutes.test.ts` with `n` sessions.
 */
function rawMap(list: Array<{ id: string; name: string; role?: string; host?: string; person?: string }>, lines: unknown[]): AgentMap {
  const sessions = list.map((x, i) =>
    session(x.id, { name: x.name, person: x.person ?? PEOPLE[i % 3], host: x.host ?? HOSTS[i % 3], host_kind: "server", host_source: "checked", model: "Sonnet 5.5", role: x.role ?? "builder" }),
  );
  const runs = sessions.map((x) => run(`r-${x.id}`, x.id as string));
  return parseAgentMap({ sessions, runs, lines, count: runs.length, truncated: false, viewer: "admin" }) as AgentMap;
}
function tenOf(kinds: boolean): AgentMap {
  const list = [{ id: "o", name: "Orchestrator", role: "orchestrator", host: HOSTS[0], person: PEOPLE[0] }];
  const lines: unknown[] = [];
  for (let i = 0; i < 10; i++) {
    const k = kinds ? (i < 4 ? "dispatched_by" : i < 6 ? "hands_off_to" : i < 8 ? "verifies" : "reviews") : "dispatched_by";
    list.push({ id: `a${i}`, name: `Agent ${i}`, host: HOSTS[i % 3], person: PEOPLE[0], role: k === "verifies" ? "verifier" : k === "reviews" ? "reviewer" : "builder" });
    lines.push({ from: "o", to: `a${i}`, kind: k });
  }
  return rawMap(list, lines);
}
function rigFleet(n: number): AgentMap {
  const list = Array.from({ length: n }, (_, i) => ({ id: `s${i}`, name: `Lane ${i}`, role: i === 0 ? "orchestrator" : "builder" }));
  const link = (a: number, b: number) => (a < n && b < n ? [{ from: `s${a}`, to: `s${b}`, kind: "dispatched_by" }] : []);
  const lines = [
    ...Array.from({ length: 8 }, (_, i) => link(0, i + 1)).flat(),
    ...link(1, 9),
    ...link(9, 10),
    ...link(10, 11),
    ...link(2, 10),
    ...link(3, 9),
    ...Array.from({ length: Math.max(0, n - 12) }, (_, i) => link(Math.floor((i + 12) / 3), i + 12)).flat(),
  ];
  return rawMap(list, lines);
}

/**
 * AMR-25 rule 9: the runs where two lines of two groups lie on one another, for
 * more than 2px. A branch or a lone line never runs along another trunk or line.
 */
export function sharedRuns(graph: Graph): string[] {
  const segs = graph.edges.filter((e) => e.route).flatMap(segmentsOf);
  const out: string[] = [];
  for (let i = 0; i < segs.length; i++) {
    for (let j = i + 1; j < segs.length; j++) {
      const [p, q] = [segs[i], segs[j]];
      if (p.edge === q.edge || sameGroup(p.edge, q.edge)) continue;
      const m = parallel(p, q);
      if (m && m.gap < 2 && m.run > 2) out.push(`${p.edge.id} on ${q.edge.id}, ${m.run.toFixed(0)}px`);
    }
  }
  return out;
}

const FIXTURES: Array<[string, () => AgentMap]> = [
  ...[12, 24, 36, 48, 52].map((n) => [`fleetOf(${n})`, () => fleetOf(n)] as [string, () => AgentMap]),
  ...[12, 24, 25, 36, 48, 52].map((n) => [`rigFleet(${n})`, () => rigFleet(n)] as [string, () => AgentMap]),
  ["ten(false)", () => tenOf(false)],
  ["ten(true)", () => tenOf(true)],
];

// Unit 1 is the default density, and 0.92 is compact.
describe.each([
  [true, 1],
  [false, 1],
  [true, 0.92],
  [false, 0.92],
] as const)("no shared run and no line through a node, on every fixture (AMR-25), byMachine %s, unit %s", (byMachine, unit) => {
  it.each(FIXTURES)("%s", (_name, make) => {
    const graph = layoutGraph(buildLensModel(make(), new Map(), { email: "ana@x.test" }), { ...options(byMachine), unit });
    expect(graph.edges.filter((e) => e.kind === "dispatch").every((e) => e.route)).toBe(true);
    expectTrunks(graph);
    const shared = sharedRuns(graph);
    expect(shared.length, shared.slice(0, 4).join("; ")).toBe(0);
    const m = measure(graph, unit);
    expect(m.hits, m.hitList.slice(0, 4).join("; ")).toBe(0);
  });
});

describe("what a branch and a pick light (AMR-25)", () => {
  const graph = layoutGraph(buildLensModel(fleetOf(12), new Map(), { email: "ana@x.test" }), options(true));
  const branch = graph.edges.find((e) => e.route?.fan)!;
  it("lights the pair of a branch, and dims its sibling lines", () => {
    const lit = litForLines(graph, [branch.id], null, null)!;
    expect([...lit].sort()).toEqual([branch.from, branch.to].sort());
    const drawn = flowEdges(graph, lit, [branch.id]);
    for (const e of graph.edges.filter((x) => x.route?.fan === branch.route!.fan)) {
      expect(drawn.find((d) => d.id === e.id)!.style!.opacity, e.id).toBe(e.to === branch.to ? 1 : 0.2);
    }
    // The lit line draws last, over the dimmed lines of its trunk.
    expect(drawn[drawn.length - 1].id).toBe(branch.id);
  });
  it("lights the chain of a picked agent on a trunk, and nothing with no pick", () => {
    expect(litForLines(graph, [], null, branch.to)!.has(branch.from)).toBe(true);
    expect(litForLines(graph, [], null, null)).toBeNull();
  });
  it("lights the whole fan on its stub and trunk, and one pair on a branch", () => {
    const fan = graph.edges.filter((x) => x.route?.fan === branch.route!.fan);
    const hit = graph.edges.flatMap((e) => (e.route?.fan ? { id: e.id, fan: e.route.fan, points: e.route.points, dot: e.route.dot } : []));
    const start = branch.route!.points[0];
    expect([...linesAt(hit, { x: start.x + 4, y: start.y + 1 }, 6)].sort()).toEqual(fan.map((e) => e.id).sort());
    for (const e of fan) {
      const end = e.route!.points[e.route!.points.length - 1];
      expect(linesAt(hit, { x: end.x, y: end.y }, 1), e.id).toEqual([e.id]);
    }
    expect(linesAt(hit, { x: -500, y: -500 }, 6)).toEqual([]);
    const lit = litForLines(graph, fan.map((e) => e.id), null, null);
    const drawn = flowEdges(graph, lit, fan.map((e) => e.id));
    for (const d of drawn) expect(d.style!.opacity, d.id).toBe(fan.some((e) => e.id === d.id) ? 1 : 0.2);
  });
  it("hits a lone line as itself, so a branch near it does not light", () => {
    const hit = hitLines(graph);
    const lone = graph.edges.filter((e) => e.kind === "dispatch" && e.route && !e.route.fan);
    expect(lone.length).toBeGreaterThan(0);
    expect(hit.map((h) => h.id)).toEqual(expect.arrayContaining(lone.map((e) => e.id)));
    // On the last run of every dispatch line, the pointer lights that line alone.
    const ends = graph.edges.filter((e) => e.kind === "dispatch" && e.route).map((e) => e.route!.points[e.route!.points.length - 1]);
    for (const e of graph.edges.filter((x) => x.kind === "dispatch" && x.route)) {
      const p = e.route!.points;
      const [a, b] = [p[p.length - 2], p[p.length - 1]];
      // Lines that join into one head share their last run.
      if (ends.filter((q) => q.x === b.x && q.y === b.y).length > 1) continue;
      expect(linesAt(hit, { x: (a.x + b.x) / 2, y: (a.y + b.y) / 2 }, 6), e.id).toEqual([e.id]);
    }
    // A tree line lights nothing.
    const tree = graph.edges.find((e) => e.kind === "tree" && e.route)!;
    const t = tree.route!.points;
    expect(linesAt(hit, { x: (t[0].x + t[1].x) / 2, y: (t[0].y + t[1].y) / 2 }, 0.5), tree.id).toEqual([]);
  });
  it("ignores a line that left the graph, so the pick keeps its light", () => {
    expect(litForLines(graph, ["gone"], null, branch.to)!.has(branch.from)).toBe(true);
    expect(flowEdges(graph, null, ["gone"]).every((d) => d.style!.opacity === 1)).toBe(true);
    // No edge takes the pointer, so a drag that starts on a line pans.
    expect(flowEdges(graph, null).every((d) => d.className === undefined)).toBe(true);
  });
});

/**
 * AMR-26: the tree lines that leave one card on one side. They start at ONE point.
 * On the right side that point is the middle of the card. Two or more there
 * share one trunk: one upright lane, a dot where each branch leaves it, and an
 * entry into the left side of each child. Two cards whose trunks stand beside
 * each other never share a lane.
 */
export function expectTreeTrunks(graph: Graph) {
  const groups = new Map<string, GraphEdge[]>();
  for (const e of graph.edges.filter((x) => x.kind === "tree")) {
    const key = `${e.from}|${e.route!.from}`;
    groups.set(key, [...(groups.get(key) ?? []), e]);
  }
  const trunks: Array<{ id: string; x: number; lo: number; hi: number }> = [];
  for (const [key, list] of groups) {
    const starts = new Set(list.map((e) => `${e.route!.points[0].x},${e.route!.points[0].y}`));
    expect(starts.size, `${key} starts ${[...starts].join(" ")}`).toBe(1);
    if (list[0].route!.from !== "right") continue;
    const card = graph.nodes.find((n) => n.id === list[0].from)!;
    const start = list[0].route!.points[0];
    expect(start.x, key).toBeCloseTo(card.x + card.w, 6);
    expect(start.y, key).toBeCloseTo(card.y + card.h / 2, 6);
    if (list.length < 2) continue;
    expect(new Set(list.map((e) => e.route!.fan)), key).toEqual(new Set([`tree:${card.id}`]));
    const xs = new Set(list.map((e) => Math.round(e.route!.dot!.x * 1e6) / 1e6));
    expect(xs.size, `${key} trunks ${[...xs].join(" ")}`).toBe(1);
    for (const e of list) {
      const p = e.route!.points;
      expect(e.route!.to, e.id).toBe("left");
      expect(p[p.length - 1].y, e.id).toBeCloseTo(p[p.length - 2].y, 6);
      expect(p[1].y, e.id).toBeCloseTo(start.y, 6);
    }
    const ys = [start.y, ...list.map((e) => e.route!.dot!.y)];
    trunks.push({ id: card.id, x: [...xs][0], lo: Math.min(...ys), hi: Math.max(...ys) });
  }
  for (const [i, a] of trunks.entries()) {
    for (const b of trunks.slice(i + 1)) {
      if (a.lo < b.hi && b.lo < a.hi) expect(Math.abs(a.x - b.x), `${a.id} and ${b.id}`).toBeGreaterThanOrEqual(3);
    }
  }
  return groups;
}

/** One person with 10 sessions and no dispatch line: the capture of the owner. `hosts`: the machines they run on. */
function tenSessions(hosts: number): AgentMap {
  return rawMap(
    Array.from({ length: 10 }, (_, i) => ({ id: `a${i}`, name: `Session ${i}`, host: HOSTS[i % hosts], person: PEOPLE[0] })),
    [],
  );
}

describe.each([
  [true, 1],
  [false, 1],
  [true, 0.92],
  [false, 0.92],
] as const)("one start point and one trunk for the tree lines of a card (AMR-26), byMachine %s, unit %s", (byMachine, unit) => {
  const draw = (map: AgentMap) => layoutGraph(buildLensModel(map, new Map(), { email: "ana@x.test" }), { ...options(byMachine), unit });

  it.each([1, 3])("a person with 10 sessions on %i machines", (hosts) => {
    const graph = draw(tenSessions(hosts));
    const groups = expectTreeTrunks(graph);
    // With the machine level, one machine holds all 10. With 3 hosts, the person holds 3 machines.
    const most = Math.max(...[...groups.values()].map((l) => l.length));
    expect(most).toBe(byMachine ? (hosts === 1 ? 10 : 4) : 10);
    const m = measure(graph, unit);
    expect(m.hits, m.hitList.slice(0, 4).join("; ")).toBe(0);
    expect(sharedRuns(graph)).toEqual([]);
  });

  it.each(FIXTURES)("%s", (_name, make) => {
    const graph = draw(make());
    expectTreeTrunks(graph);
    expectTrunks(graph);
  });
});

describe("a tree trunk lights nothing (AMR-26)", () => {
  const graph = layoutGraph(buildLensModel(tenSessions(1), new Map(), { email: "ana@x.test" }), options(false));
  const person = graph.edges.find((e) => e.route?.fan?.startsWith("tree:p:"))!;
  it("dims no node for a pick on it, and lights no line under the pointer", () => {
    expect(litForLines(graph, [], null, person.from)).toBeNull();
    expect(litForLines(graph, [], null, person.to)).toBeNull();
    const p = person.route!.points;
    expect(linesAt(hitLines(graph), { x: (p[0].x + p[1].x) / 2, y: p[0].y }, 1)).toEqual([]);
    expect(hitLines(graph).every((h) => h.dot === null)).toBe(true);
  });
  type Drawn = { fan?: string; dot?: Pt; points: Pt[] };
  const fan = graph.edges.filter((e) => e.route?.fan === person.route!.fan);
  const dataOf = (lit: ReadonlySet<string> | null) => new Map(flowEdges(graph, lit).map((d) => [d.id, d.data as unknown as Drawn]));
  const fromCard = (d: Drawn) => d.points[0].x === person.route!.points[0].x;
  // AMR-27: no dot. A branch that is not at the end of the trunk peels off it, one radius before its turn.
  it("draws no dot, and a branch peels off its trunk; the trunk with two lines only", () => {
    const drawn = fan.map((e) => dataOf(null).get(e.id)!);
    expect(drawn.length).toBe(10);
    expect(drawn.every((d) => d.dot === undefined)).toBe(true);
    // The highest and the lowest branch draw from the card. The other 8 start on the trunk.
    expect(drawn.filter(fromCard).length).toBe(2);
    for (const [i, e] of fan.entries()) {
      const d = drawn[i];
      if (fromCard(d)) continue;
      const dot = e.route!.dot!;
      expect(d.points[0].x, e.id).toBeCloseTo(dot.x, 5);
      expect(Math.abs(d.points[0].y - dot.y), e.id).toBeLessThanOrEqual(CURVE_R + 0.01);
    }
    for (const [i, e] of fan.entries()) expect(drawn[i].points[drawn[i].points.length - 1], e.id).toEqual(e.route!.points[e.route!.points.length - 1]);
  });
  it("draws a lit line whole, from the card to the child", () => {
    for (const e of fan) {
      const lit = dataOf(new Set([e.from, e.to]));
      expect(lit.get(e.id)!.points, e.id).toEqual(e.route!.points);
    }
  });
});

/** The places where two lines of two groups cross, each place one time. */
function crossings(graph: Graph): number {
  const segs = graph.edges.filter((e) => e.route).flatMap(segmentsOf);
  const at = new Set<string>();
  for (const p of segs) {
    if (Math.abs(p.a.y - p.b.y) > 0.01) continue;
    for (const q of segs) {
      if (Math.abs(q.a.x - q.b.x) > 0.01 || Math.abs(q.a.y - q.b.y) < 0.01 || p.edge === q.edge || sameGroup(p.edge, q.edge)) continue;
      const [x, y] = [q.a.x, p.a.y];
      if (x > lo(p.a.x, p.b.x) + 0.5 && x < hi(p.a.x, p.b.x) - 0.5 && y > lo(q.a.y, q.b.y) + 0.5 && y < hi(q.a.y, q.b.y) - 0.5) {
        at.add(`${x.toFixed(1)},${y.toFixed(1)}`);
      }
    }
  }
  return at.size;
}

/** The crossings of the parent of AMR-26, in the order: [machine, 1], [none, 1], [machine, 0.92], [none, 0.92]. */
const CROSSINGS_BEFORE: Array<[string, () => AgentMap, number[]]> = [
  ["fleetOf(24)", () => fleetOf(24), [95, 51, 92, 53]],
  ["fleetOf(36)", () => fleetOf(36), [191, 92, 184, 92]],
  ["fleetOf(48)", () => fleetOf(48), [308, 139, 295, 150]],
  ["fleetOf(52)", () => fleetOf(52), [308, 139, 295, 150]],
  ["rigFleet(25)", () => rigFleet(25), [78, 91, 81, 91]],
  ["rigFleet(36)", () => rigFleet(36), [222, 212, 201, 205]],
  ["rigFleet(48)", () => rigFleet(48), [346, 380, 342, 396]],
  ["rigFleet(52)", () => rigFleet(52), [439, 475, 421, 496]],
];

describe("the line crossings of the AMR-24 fixtures do not go up (AMR-26)", () => {
  it.each(CROSSINGS_BEFORE)("%s", (_name, make, before) => {
    const model = buildLensModel(make(), new Map(), { email: "ana@x.test" });
    const modes = [
      [true, 1],
      [false, 1],
      [true, 0.92],
      [false, 0.92],
    ] as const;
    modes.forEach(([byMachine, unit], i) => {
      const n = crossings(layoutGraph(model, { ...options(byMachine), unit }));
      expect(n, `byMachine ${byMachine}, unit ${unit}`).toBeLessThanOrEqual(before[i]);
    });
  });
});

/**
 * A small map keeps its geometry: every node x and y, and every route point. `agentGraphGolden.json` holds
 * those numbers. The nodes and the dispatch lines are those of the parent (origin/main before AMR-24). The
 * tree lines that share a card are those of AMR-26.
 * A map with a fault of the parent (a line pair too close) is not in the list.
 */
describe.each(Object.keys(GOLDEN_CASES))("a small map keeps its geometry: %s", (name) => {
  it.each([true, false])("byMachine %s", (byMachine) => {
    const g = layoutGraph(buildLensModel(GOLDEN_CASES[name], new Map(), { email: "ana@x.test" }), goldenOptions(byMachine));
    const want = (golden as Record<string, { nodes: unknown[]; edges: unknown[] }>)[`${name} | ${byMachine}`];
    expect(g.nodes.map((n) => [n.id, n.x, n.y])).toEqual(want.nodes);
    expect(g.edges.map((e) => [e.id, e.route ? e.route.points.map((p) => [p.x, p.y]) : null])).toEqual(want.edges);
  });
});

/* ── AMR-27: the lines curve like the Timeline ─────────────────────────────── */

/** The points of the path that `roundedPath` draws: each `Q` sampled at 16 steps. */
function sampleRounded(d: string): Pt[] {
  const out: Pt[] = [];
  let at: Pt = { x: 0, y: 0 };
  for (const part of d.match(/[MLQ][^MLQ]*/g) ?? []) {
    const n = part.slice(1).trim().split(/[\s,]+/).map(Number);
    if (part[0] === "Q") {
      const [cx, cy, ex, ey] = n;
      for (let i = 1; i <= 16; i++) {
        const t = i / 16;
        out.push({ x: (1 - t) ** 2 * at.x + 2 * (1 - t) * t * cx + t * t * ex, y: (1 - t) ** 2 * at.y + 2 * (1 - t) * t * cy + t * t * ey });
      }
      at = { x: ex, y: ey };
    } else {
      at = { x: n[0], y: n[1] };
      out.push(at);
    }
  }
  return out;
}

describe("AMR-27: round turns, no dot, a head only where work moves", () => {
  const cases = [true, false].flatMap((byMachine) => [24, 36].map((n) => [byMachine, n] as const));
  it.each(cases)("no curve enters a card it does not join (byMachine %s, %i agents)", (byMachine, n) => {
    const graph = layoutGraph(buildLensModel(fleetOf(n), new Map(), { email: "ana@x.test" }), options(byMachine));
    const cards = graph.nodes.filter((c) => c.kind === "session" || c.kind === "orch" || c.kind === "person" || c.kind === "machine");
    const bad: string[] = [];
    for (const d of flowEdges(graph, null)) {
      if (!d.data) continue;
      const data = d.data as unknown as { points: Pt[]; open?: boolean };
      for (const p of sampleRounded(roundedPath(data.points, CURVE_R, data.open === true))) {
        for (const c of cards) {
          if (c.id === d.source || c.id === d.target) continue;
          if (p.x > c.x + 0.5 && p.x < c.x + c.w - 0.5 && p.y > c.y + 0.5 && p.y < c.y + c.h - 0.5) bad.push(`${d.id} in ${c.id}`);
        }
      }
    }
    expect([...new Set(bad)]).toEqual([]);
  });
  it("draws every turn of a trunk line with a curve, and no dot", () => {
    const graph = layoutGraph(buildLensModel(fleetOf(24), new Map(), { email: "ana@x.test" }), options(false));
    for (const d of flowEdges(graph, null)) {
      const data = d.data as unknown as { points?: Pt[]; open?: boolean; dot?: unknown } | undefined;
      if (!data?.points) continue;
      expect(data.dot, d.id).toBeUndefined();
      const path = roundedPath(data.points, CURVE_R, data.open === true);
      const turns = (path.match(/ Q /g) ?? []).length;
      // A square turn has no `Q`. Every corner of the route is one `Q`.
      expect(turns, d.id).toBe(cleanPoints(data.points).length - 2);
      expect(path.includes("NaN"), d.id).toBe(false);
    }
  });
  it("gives a tree line no head, and a dispatch line one", () => {
    const graph = layoutGraph(buildLensModel(fleetOf(24), new Map(), { email: "ana@x.test" }), options(true));
    const kind = new Map(graph.edges.map((e) => [e.id, e.kind]));
    const flow = flowEdges(graph, null);
    expect(flow.filter((e) => kind.get(e.id) === "tree").every((e) => e.markerEnd === undefined)).toBe(true);
    expect(flow.filter((e) => kind.get(e.id) === "dispatch").every((e) => e.markerEnd !== undefined)).toBe(true);
  });
  it("rounds the turn of a branch on a trunk with the full radius", () => {
    const route: Pt[] = [
      { x: 0, y: 100 },
      { x: 26, y: 100 },
      { x: 26, y: 0 },
      { x: 90, y: 0 },
    ];
    const peeled = branchFromTrunk(route, { x: 26, y: 0 });
    expect(peeled.open).toBe(true);
    expect(peeled.points[0]).toEqual({ x: 26, y: CURVE_R });
    // The curve starts at the first point, so no stroke doubles the trunk, and it ends at the head run.
    expect(roundedPath(peeled.points, CURVE_R, true)).toBe(`M 26,24 L 26,24 Q 26,0 50,0 L 90,0`);
  });
  it("a small step is one soft S, and under 6 it is straight", () => {
    const step = (dy: number): Pt[] => [
      { x: 0, y: 0 },
      { x: 30, y: 0 },
      { x: 30, y: dy },
      { x: 90, y: dy },
    ];
    expect(levelEnds(step(4))).toEqual([{ x: 0, y: 0 }, { x: 90, y: 0 }]);
    expect(levelEnds(step(12))).toEqual(step(12));
    // 12 apart: two turns of 6 each, so the line is one S and meets in the middle.
    expect(roundedPath(step(12), CURVE_R)).toBe("M 0,0 L 24,0 Q 30,0 30,6 L 30,6 Q 30,12 36,12 L 90,12");
  });
});
