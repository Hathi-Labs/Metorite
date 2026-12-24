/**
 * AMR-24. The dispatch lines of the Agents map are orthogonal routes. This test
 * measures them: no line runs through a card, and each card has one clear entry
 * point for each dispatcher. AMR-25: the lines of one dispatcher and kind share
 * one exit point and one trunk. Lines of two trunks never run on each other.
 */
import { describe, expect, it } from "vitest";

import { litLines } from "../components/AgentMapView";
import { type AgentMap, type MapEdge, type MapNode, layoutAgentMap, parseAgentMap } from "./agentMap";

const NOW = Date.parse("2026-11-21T12:00:00Z");
const HOSTS = ["metorite-home", "aroh-dev-1", "VJ laptop"];
const PEOPLE = ["ana@example.com", "bo@example.com", "cy@example.com"];

/** N sessions on 3 machines, with the dispatch shapes that the AMR-24 task names. */
function fixture(n: number): AgentMap {
  const sessions = Array.from({ length: n }, (_, i) => ({
    id: `s${i}`,
    person: PEOPLE[i % 3],
    name: `Lane ${i}`,
    client: "Claude Code",
    state: i % 4 === 3 ? "quiet" : "working",
    last_at: "2026-11-21T11:50:00Z",
    run_count: 1 + (i % 3),
    quiet_count: i % 5 === 0 ? 2 : 0,
    quiet_last_at: i % 5 === 0 ? "2026-11-21T09:00:00Z" : null,
    host: HOSTS[i % 3],
    host_kind: "server",
    host_source: "checked",
    model: "Sonnet 5.5",
  }));
  const runs = sessions.flatMap((s, i) =>
    Array.from({ length: 1 + (i % 3) }, (_, k) => ({
      run_id: `r${i}_${k}`,
      session_id: s.id,
      task_id: `t${i}_${k}`,
      task_number: i * 10 + k,
      title: `Task ${i}.${k}`,
      state: "working",
      quiet: false,
      age: 60,
      last_at: "2026-11-21T11:55:00Z",
    })),
  );
  const children = sessions
    .filter((_, i) => i % 4 === 1)
    .flatMap((s, j) =>
      Array.from({ length: 2 + (j % 3) }, (_, k) => ({
        child_id: `c${s.id}_${k}`,
        run_id: `r${s.id.slice(1)}_0`,
        session_id: s.id,
        name: "implementer",
        state: "working",
        model: "Sonnet 5.5",
        age: 300,
        last_at: "2026-11-21T11:59:00Z",
      })),
    );
  const link = (a: number, b: number) => (a < n && b < n ? [{ from: `s${a}`, to: `s${b}` }] : []);
  const lines = [
    // One orchestrator that dispatched 8 sessions.
    ...Array.from({ length: 8 }, (_, i) => link(0, i + 1)).flat(),
    // A chain, and one session with two dispatchers (s9: s1 and s3, s10: s9 and s2).
    ...link(1, 9),
    ...link(9, 10),
    ...link(10, 11),
    ...link(2, 10),
    ...link(3, 9),
    // More lines for the larger maps. Their chains pass the depth cap.
    ...Array.from({ length: Math.max(0, n - 12) }, (_, i) => link(Math.floor((i + 12) / 3), i + 12)).flat(),
  ];
  return parseAgentMap({ people: [], sessions, runs, children, lines, count: runs.length, truncated: false, viewer: "admin" }) as AgentMap;
}

type Pt = { x: number; y: number };
type Seg = { a: Pt; b: Pt; edge: string };

const segmentsOf = (edge: MapEdge): Seg[] =>
  (edge.points ?? []).slice(1).map((b, i) => ({ a: edge.points![i], b, edge: edge.id }));

const horizontal = (s: Seg) => s.a.y === s.b.y;
const vertical = (s: Seg) => s.a.x === s.b.x;

/** The length that two collinear axis-aligned segments share. */
function sharedLength(p: Seg, q: Seg): number {
  if (horizontal(p) && horizontal(q) && p.a.y === q.a.y) {
    return Math.min(Math.max(p.a.x, p.b.x), Math.max(q.a.x, q.b.x)) - Math.max(Math.min(p.a.x, p.b.x), Math.min(q.a.x, q.b.x));
  }
  if (vertical(p) && vertical(q) && p.a.x === q.a.x) {
    return Math.min(Math.max(p.a.y, p.b.y), Math.max(q.a.y, q.b.y)) - Math.max(Math.min(p.a.y, p.b.y), Math.min(q.a.y, q.b.y));
  }
  return 0;
}

/** One line, or two lines of one trunk. */
function sameTrunk(lines: MapEdge[], p: string, q: string): boolean {
  const fan = (id: string) => lines.find((e) => e.id === id)!.fan;
  return p === q || (fan(p) !== undefined && fan(p) === fan(q));
}

/** AMR-25: one exit point and one lane for each trunk, and one trunk for each dispatcher. */
function expectTrunks(layout: { nodes: MapNode[]; edges: MapEdge[] }) {
  const fans = new Map<string, MapEdge[]>();
  for (const e of layout.edges.filter((x) => x.kind === "line")) fans.set(e.fan!, [...(fans.get(e.fan!) ?? []), e]);
  const lanes = new Set<number>();
  const exits = new Set<string>();
  const dispatchers = new Set<string>();
  for (const [fan, list] of fans) {
    expect(new Set(list.map((e) => e.from)).size, fan).toBe(1);
    const starts = new Set(list.map((e) => `${e.points![0].x},${e.points![0].y}`));
    expect(starts.size, fan).toBe(1);
    expect(exits.has([...starts][0]), `${fan} shares an exit point`).toBe(false);
    exits.add([...starts][0]);
    const card = layout.nodes.find((n) => n.id === list[0].from)!;
    expect(list[0].points![0].y, fan).toBeGreaterThan(card.y + card.h / 2);
    const xs = new Set(list.map((e) => e.points![1].x));
    expect(xs.size, fan).toBe(1);
    expect(lanes.has([...xs][0]), `${fan} shares a lane`).toBe(false);
    lanes.add([...xs][0]);
    for (const e of list) expect(e.dot, e.id).toEqual(list.length > 1 ? e.points![2] : undefined);
    dispatchers.add(list[0].from);
  }
  // The fixtures hold one kind, so one dispatcher has one trunk.
  expect(fans.size).toBe(dispatchers.size);
}

/** True when the segment crosses the inside of the card, which is shrunk by half a pixel. */
function hits(s: Seg, n: MapNode): boolean {
  const left = n.x + 0.5;
  const right = n.x + n.w - 0.5;
  const top = n.y + 0.5;
  const bottom = n.y + n.h - 0.5;
  const x0 = Math.min(s.a.x, s.b.x);
  const x1 = Math.max(s.a.x, s.b.x);
  const y0 = Math.min(s.a.y, s.b.y);
  const y1 = Math.max(s.a.y, s.b.y);
  return x1 > left && x0 < right && y1 > top && y0 < bottom;
}

describe.each([false, true])("dispatch line routes, grouped by machine: %s", (grouped) => {
  describe.each([10, 25, 52])("%i sessions", (n) => {
    const layout = layoutAgentMap(fixture(n), NOW, {
      groupByMachine: grouped,
      expanded: new Set(Array.from({ length: n }, (_, i) => `s${i}`)),
    });
    const lines = layout.edges.filter((e) => e.kind === "line");
    const nodeOf = (id: string) => layout.nodes.find((x) => x.id === id)!;
    const ends = (e: MapEdge) => ({ a: nodeOf(e.from), b: nodeOf(e.to) });

    it("has the lines of the fixture, each with a route", () => {
      expect(lines.length).toBeGreaterThanOrEqual(n >= 12 ? 12 : 9);
      for (const e of lines) expect(e.points, e.id).toBeDefined();
    });

    it("draws only axis-aligned segments, from the dispatcher edge to the target edge", () => {
      for (const e of lines) {
        const pts = e.points!;
        expect(pts.length, e.id).toBeGreaterThanOrEqual(2);
        for (const s of segmentsOf(e)) expect(horizontal(s) || vertical(s), e.id).toBe(true);
        const { a, b } = ends(e);
        const first = pts[0];
        const last = pts[pts.length - 1];
        expect([a.x, a.x + a.w], e.id).toContain(first.x);
        expect(first.y, e.id).toBeGreaterThan(a.y);
        expect(first.y, e.id).toBeLessThan(a.y + a.h);
        expect(last.x, e.id).toBe(b.x);
        expect(last.y, e.id).toBeGreaterThan(b.y);
        expect(last.y, e.id).toBeLessThan(b.y + b.h);
      }
    });

    it("gives each dispatcher and kind one exit point and one trunk, and no two share a lane", () => expectTrunks(layout));

    it("never runs two lines of two trunks on top of each other", () => {
      const segs = lines.flatMap(segmentsOf);
      for (let i = 0; i < segs.length; i++) {
        for (let j = i + 1; j < segs.length; j++) {
          if (sameTrunk(lines, segs[i].edge, segs[j].edge)) continue;
          expect(sharedLength(segs[i], segs[j]), `${segs[i].edge} with ${segs[j].edge}`).toBeLessThanOrEqual(0);
        }
      }
    });

    it("never runs a line through a card, not even its own", () => {
      for (const e of lines) {
        for (const s of segmentsOf(e)) {
          for (const node of layout.nodes) expect(hits(s, node), `${e.id} through ${node.id}`).toBe(false);
        }
      }
    });

    it("gives each dispatcher its own entry point, and a lone dispatcher exactly one", () => {
      const byTarget = new Map<string, MapEdge[]>();
      for (const e of lines) byTarget.set(e.to, [...(byTarget.get(e.to) ?? []), e]);
      expect([...byTarget.values()].some((list) => list.length === 1)).toBe(true);
      expect([...byTarget.values()].some((list) => list.length >= 2)).toBe(true);
      for (const [to, list] of byTarget) {
        const entries = new Set(list.map((e) => e.points![e.points!.length - 1].y));
        expect(entries.size, to).toBe(list.length);
      }
    });
  });
});

describe("dispatch line routes without lines", () => {
  it("leaves every x as the columns say, and gives no route", () => {
    const map = fixture(10);
    const plain = layoutAgentMap({ ...map, lines: [] }, NOW, { groupByMachine: true });
    expect(plain.edges.some((e) => e.kind === "line")).toBe(false);
    const sessions = plain.nodes.filter((x) => x.kind === "session");
    expect(new Set(sessions.map((x) => x.x))).toEqual(new Set([280]));
    expect(new Set(plain.nodes.filter((x) => x.kind === "task").map((x) => x.x))).toEqual(new Set([620]));
  });
});

/* ── Review round: many dispatches from one card, and sub-agent columns ─────────── */

/** The smallest gap between two parallel segments of two lines, where the two share some run. */
function smallestGap(lines: MapEdge[]): number {
  const segs = lines.flatMap(segmentsOf);
  let gap = Infinity;
  for (let i = 0; i < segs.length; i++) {
    for (let j = i + 1; j < segs.length; j++) {
      const p = segs[i];
      const q = segs[j];
      if (sameTrunk(lines, p.edge, q.edge)) continue;
      if (horizontal(p) && horizontal(q)) {
        const run = Math.min(Math.max(p.a.x, p.b.x), Math.max(q.a.x, q.b.x)) - Math.max(Math.min(p.a.x, p.b.x), Math.min(q.a.x, q.b.x));
        if (run > 0) gap = Math.min(gap, Math.abs(p.a.y - q.a.y));
      } else if (vertical(p) && vertical(q)) {
        const run = Math.min(Math.max(p.a.y, p.b.y), Math.max(q.a.y, q.b.y)) - Math.max(Math.min(p.a.y, p.b.y), Math.min(q.a.y, q.b.y));
        if (run > 0) gap = Math.min(gap, Math.abs(p.a.x - q.a.x));
      }
    }
  }
  return gap;
}

function expectClean(layout: { nodes: MapNode[]; edges: MapEdge[] }) {
  const lines = layout.edges.filter((e) => e.kind === "line");
  const segs = lines.flatMap(segmentsOf);
  for (let i = 0; i < segs.length; i++) {
    for (let j = i + 1; j < segs.length; j++) {
      if (!sameTrunk(lines, segs[i].edge, segs[j].edge)) expect(sharedLength(segs[i], segs[j])).toBeLessThanOrEqual(0);
    }
  }
  for (const s of segs) for (const node of layout.nodes) expect(hits(s, node), `${s.edge} through ${node.id}`).toBe(false);
}

const plainSession = (id: string, i: number) => ({
  id,
  person: PEOPLE[i % 3],
  name: `Lane ${id}`,
  client: "Claude Code",
  state: "working",
  last_at: "2026-11-21T11:50:00Z",
  run_count: 1,
  quiet_count: 0,
  quiet_last_at: null,
  host: HOSTS[i % 3],
});
const plainRun = (id: string) => ({
  run_id: `r_${id}`,
  session_id: id,
  task_id: `t_${id}`,
  task_number: 1,
  title: `Task ${id}`,
  state: "working",
  quiet: false,
  age: 60,
  last_at: "2026-11-21T11:55:00Z",
});
const build = (sessions: unknown[], runs: unknown[], lines: unknown[], children: unknown[] = []) =>
  parseAgentMap({ people: [], sessions, runs, children, lines, count: runs.length, truncated: false, viewer: "admin" }) as AgentMap;

describe.each([false, true])("one session that dispatches 12 sessions, grouped: %s", (grouped) => {
  const ids = Array.from({ length: 13 }, (_, i) => `d${i}`);
  const map = build(
    ids.map(plainSession),
    ids.map(plainRun),
    ids.slice(1).map((to) => ({ from: "d0", to })),
  );
  const layout = layoutAgentMap(map, NOW, { groupByMachine: grouped });
  const lines = layout.edges.filter((e) => e.kind === "line");
  it("keeps every parallel pair of segments 3px apart, exit stubs and lanes", () => {
    expect(lines).toHaveLength(12);
    expect(smallestGap(lines)).toBeGreaterThanOrEqual(3);
  });
  it("has no overlap and no card hit", () => expectClean(layout));
});

describe.each([false, true])("20 sub-agents open, a chain, and 4 dispatches from its end, grouped: %s", (grouped) => {
  const ids = Array.from({ length: 8 }, (_, i) => `s${i}`);
  const kids = Array.from({ length: 20 }, (_, k) => ({
    child_id: `k${k}`,
    run_id: "r_s0",
    session_id: "s0",
    name: "implementer",
    state: "working",
    model: null,
    age: 300,
    last_at: "2026-11-21T11:59:00Z",
  }));
  // The names sort s3 first, then s0 with its sub-agents, then the four targets. The lanes of s3 run past the sub-agents.
  const named = ids.map((id, i) => ({ ...plainSession(id, i), name: id === "s3" ? "A" : id === "s0" ? "B" : `C${id}` }));
  const map = build(
    named,
    ids.map(plainRun),
    [
      { from: "s0", to: "s1" },
      { from: "s1", to: "s2" },
      { from: "s2", to: "s3" },
      ...[4, 5, 6, 7].map((i) => ({ from: "s3", to: `s${i}` })),
    ],
    kids,
  );
  const layout = layoutAgentMap(map, NOW, { groupByMachine: grouped, expanded: new Set(["s0"]) });
  it("draws the sub-agents and the lines apart", () => {
    expect(layout.nodes.filter((n) => n.kind === "child")).toHaveLength(20);
    expectClean(layout);
    expect(smallestGap(layout.edges.filter((e) => e.kind === "line"))).toBeGreaterThanOrEqual(3);
  });
});

describe.each([false, true])("a dispatcher of 10 agents with four kinds, grouped: %s", (grouped) => {
  const ids = Array.from({ length: 11 }, (_, i) => `m${i}`);
  const kinds = ["dispatched_by", "hands_off_to", "verifies", "reviews"];
  const map = build(
    ids.map(plainSession),
    ids.map(plainRun),
    ids.slice(1).map((to, i) => ({ from: "m0", to, kind: kinds[i < 4 ? 0 : i < 6 ? 1 : i < 8 ? 2 : 3] })),
  );
  const layout = layoutAgentMap(map, NOW, { groupByMachine: grouped });
  const lines = layout.edges.filter((e) => e.kind === "line");
  it("draws one exit point, one trunk and one lane for each kind", () => {
    const of = (pick: (e: MapEdge) => string) => new Set(lines.map(pick)).size;
    expect(lines).toHaveLength(10);
    expect(of((e) => e.fan!)).toBe(4);
    expect(of((e) => `${e.points![0].x},${e.points![0].y}`)).toBe(4);
    expect(of((e) => String(e.points![1].x))).toBe(4);
    expectClean(layout);
    expect(smallestGap(lines)).toBeGreaterThanOrEqual(3);
  });
});

describe("what a hover or a pick lights (AMR-25)", () => {
  const edges = [
    { id: "a~b", from: "a", to: "b", kind: "line" },
    { id: "a~c", from: "a", to: "c", kind: "line" },
    { id: "p>a", from: "p", to: "a", kind: "tree" },
  ];
  const map = { nodes: [{ id: "p" }, { id: "a" }, { id: "b" }, { id: "c" }], edges };
  const of = (ids: string[], node: string | null, pick: string | null = null) => litLines(map, ids, node, pick);
  it("lights the lines under the pointer, else the agent, else the pick", () => {
    expect([...of(["a~c"], "b")!.edges]).toEqual(["a~c"]);
    expect([...of(["a~b", "a~c"], null)!.edges]).toEqual(["a~b", "a~c"]);
    expect([...of([], "b")!.edges]).toEqual(["a~b"]);
    expect([...of([], "b")!.nodes]).toEqual(["a", "b"]);
    expect([...of([], "a")!.edges]).toEqual(["a~b", "a~c"]);
    expect(of([], "p")).toBeNull();
    expect(of([], null)).toBeNull();
  });
  it("ignores a line or a card that left the map, so the pick keeps its light", () => {
    expect([...of(["a~gone"], "gone", "c")!.edges]).toEqual(["a~c"]);
  });
});
