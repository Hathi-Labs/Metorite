/**
 * AMR-12 (task 4292, `agent_coordination.md` §3.12.17): the arrows of the
 * Agents map. One head size at rest, lit and on a trunk. The sides of a line
 * by where its target stands. No route crosses a card that it does not join.
 * The ends of one side spread from 20 to 80 %. One label for the lines of
 * one kind into one card. And task 4340: every line names a handle that its
 * node declares.
 */
import { describe, expect, it } from "vitest";

import {
  flowEdges,
  flowNodeFrame,
  LINE_WIDTH,
} from "../components/AgentGraphLens";
import { batonBoard } from "./agentBaton";
import {
  type Graph,
  type GraphOptions,
  TRUNK_GAP,
  layoutGraph,
  relatedNodes,
  stationNodeId,
  trunkNodeId,
} from "./agentGraph";
import {
  type Box,
  HEAD,
  HEAD_BOX,
  ROUTE,
  arrowHead,
  bearingOf,
  crossedBoxes,
  handlePoint,
  headBox,
  nodeHandles,
  roundedPath,
  routeLine,
  sidePoint,
  sidesOf,
  spreadFractions,
} from "./agentLines";
import { type LensModel, buildLensModel } from "./agentLenses";
import { BATON_NOW, batonFleet, run, session } from "./agentLensesFixtures";
import { parseAgentMap } from "./agentMap";
import { NEW_VIEW } from "./agentScale";
import { OPEN_TREE } from "./agentTree";

type Line = { from: string; to: string; kind?: string };

function modelOf(
  sessions: ReturnType<typeof session>[],
  lines: Line[],
): LensModel {
  const runs = sessions.map((s) => run(`r-${s.id}`, s.id));
  const map = parseAgentMap({
    sessions,
    runs,
    lines,
    children: [],
    count: runs.length,
    truncated: false,
    viewer: "admin",
  })!;
  return buildLensModel(map, new Map(), { email: "ana@x.test" });
}
const whole = (over: Partial<GraphOptions> = {}): GraphOptions => ({
  ...NEW_VIEW,
  mode: "all",
  person: "",
  find: "",
  pin: null,
  unit: 1,
  nameOf: (e) => e,
  whole: { folds: OPEN_TREE, subs: new Map() },
  ...over,
});
const ORCH = (id: string) => session(id, { role: "orchestrator" });
const B = (id: string) => session(id, { role: "builder" });
const node = (g: Graph, id: string) => g.nodes.find((n) => n.id === id)!;
const overlap = (a: Box, b: Box) =>
  a.x < b.x + b.w && b.x < a.x + a.w && a.y < b.y + b.h && b.y < a.y + a.h;

/** The teams of the step 1 captures, and one of each other topology. */
const FIXTURES: Array<[string, LensModel]> = [
  [
    "swarm of 4 in a loop (case 4)",
    modelOf(["p1", "p2", "p3", "p4"].map(B), [
      { from: "p1", to: "p2", kind: "hands_off_to" },
      { from: "p2", to: "p3", kind: "hands_off_to" },
      { from: "p3", to: "p4", kind: "hands_off_to" },
      { from: "p4", to: "p1", kind: "hands_off_to" },
    ]),
  ],
  [
    "six into one (case 5)",
    modelOf(
      [
        ...["b1", "b2", "b3", "b4", "b5", "b6"].map(B),
        session("rev", { role: "reviewer" }),
      ],
      ["b1", "b2", "b3", "b4", "b5", "b6"].map((id) => ({
        from: id,
        to: "rev",
        kind: "reviews",
      })),
    ),
  ],
  [
    "pipeline",
    modelOf(
      [
        ORCH("o"),
        B("b"),
        session("v", { role: "verifier" }),
        session("r", { role: "reviewer" }),
      ],
      [
        { from: "o", to: "b", kind: "hands_off_to" },
        { from: "o", to: "v", kind: "verifies" },
        { from: "o", to: "r", kind: "reviews" },
      ],
    ),
  ],
  [
    "pipeline of 5 that wraps",
    modelOf(
      [
        ORCH("o"),
        B("a"),
        B("b"),
        B("c"),
        session("v", { role: "verifier" }),
        session("r", { role: "reviewer" }),
      ],
      [
        { from: "o", to: "a", kind: "hands_off_to" },
        { from: "o", to: "b", kind: "hands_off_to" },
        { from: "o", to: "c", kind: "hands_off_to" },
        { from: "o", to: "v", kind: "verifies" },
        { from: "o", to: "r", kind: "reviews" },
      ],
    ),
  ],
  [
    "creator and critic",
    modelOf(
      [B("c"), session("k", { role: "reviewer" })],
      [{ from: "c", to: "k", kind: "reviews" }],
    ),
  ],
  [
    "debate",
    modelOf(
      [
        ORCH("j"),
        session("x", { role: "reviewer" }),
        session("y", { role: "reviewer" }),
      ],
      [
        { from: "j", to: "x", kind: "reviews" },
        { from: "j", to: "y", kind: "reviews" },
      ],
    ),
  ],
  [
    "hierarchical",
    modelOf(
      [ORCH("top"), ORCH("mid"), B("w1"), session("w2", { role: "verifier" })],
      [
        { from: "top", to: "mid" },
        { from: "mid", to: "w1", kind: "hands_off_to" },
        { from: "mid", to: "w2", kind: "verifies" },
      ],
    ),
  ],
  [
    "fan-out",
    modelOf(
      [ORCH("o"), B("a"), B("b"), session("m", { role: "merger" })],
      [
        { from: "o", to: "a", kind: "hands_off_to" },
        { from: "o", to: "b", kind: "hands_off_to" },
        { from: "o", to: "m", kind: "merges" },
      ],
    ),
  ],
  [
    "swarm of 5 in a chain",
    modelOf(["q1", "q2", "q3", "q4", "q5"].map(B), [
      { from: "q1", to: "q2", kind: "hands_off_to" },
      { from: "q2", to: "q3", kind: "hands_off_to" },
      { from: "q3", to: "q4", kind: "hands_off_to" },
      { from: "q4", to: "q5", kind: "hands_off_to" },
    ]),
  ],
];

describe("one head size (AMR-12 a)", () => {
  it("draws the head in flow units, about 14 units across, in the colour it gets", () => {
    const head = arrowHead("var(--x)");
    expect(head).toMatchObject({
      type: "arrowclosed",
      markerUnits: "userSpaceOnUse",
      width: HEAD_BOX,
      height: HEAD_BOX,
      color: "var(--x)",
    });
    expect(HEAD.across).toBeGreaterThanOrEqual(13);
    expect(HEAD.across).toBeLessThanOrEqual(15);
    // About 7 px on screen at the fit zoom of 0.5.
    expect(HEAD.across * 0.5).toBeCloseTo(7.2, 1);
  });

  it("gives the same head at rest, lit and on a trunk; lit changes only the stroke", () => {
    const model = buildLensModel(batonFleet());
    const g = layoutGraph(model, {
      ...whole({ mode: "active", whole: null }),
      rail: { board: batonBoard(model.sessions, BATON_NOW), picked: null },
    });
    const trunk = trunkNodeId(stationNodeId("ci"));
    const rest = flowEdges(g, null);
    const litTrunk = flowEdges(g, relatedNodes(g, trunk));
    const dispatch = g.edges.find((e) => e.kind === "dispatch" && !e.waits)!;
    const litLine = flowEdges(g, relatedNodes(g, dispatch.to));
    const pick = (list: typeof rest, id: string) =>
      list.find((e) => e.id === id)!;
    const trunkId = `${trunk}>${stationNodeId("ci")}`;
    const cases = [
      pick(rest, dispatch.id),
      pick(litLine, dispatch.id),
      pick(rest, trunkId),
      pick(litTrunk, trunkId),
    ];
    expect(cases.map((e) => e.style!.strokeWidth)).toEqual([
      LINE_WIDTH.rest,
      LINE_WIDTH.lit,
      LINE_WIDTH.rest + LINE_WIDTH.trunk,
      LINE_WIDTH.lit + LINE_WIDTH.trunk,
    ]);
    for (const e of cases) {
      const m = e.markerEnd as ReturnType<typeof arrowHead>;
      // The head is the one head, and its fill is the stroke of its line.
      expect({ ...m, color: null }).toEqual({ ...arrowHead(""), color: null });
      expect(m.color).toBe(e.style!.stroke);
    }
  });

  it("draws no head on a baton into a trunk, and one on the trunk line, with a gap to the count chip", () => {
    const model = buildLensModel(batonFleet());
    const g = layoutGraph(model, {
      ...whole({ mode: "active", whole: null }),
      rail: { board: batonBoard(model.sessions, BATON_NOW), picked: null },
    });
    const trunk = node(g, trunkNodeId(stationNodeId("ci")));
    const edges = flowEdges(g, null);
    for (const e of edges.filter((x) => x.target === trunk.id))
      expect(e.markerEnd).toBeUndefined();
    const line = edges.find((e) => e.source === trunk.id)!;
    expect(line.markerEnd).toBeDefined();
    // Where React Flow ends the line: the target handle of the station.
    const station = node(g, stationNodeId("ci"));
    const into = nodeHandles(station.w, station.h).find(
      (h) => h.id === line.targetHandle,
    )!;
    const out = nodeHandles(trunk.w, trunk.h).find(
      (h) => h.id === line.sourceHandle,
    )!;
    const tip = handlePoint(into, station);
    const tail = handlePoint(out, trunk);
    const back = tip.x - HEAD.along;
    expect(back - (trunk.x + trunk.w)).toBeGreaterThanOrEqual(4);
    expect(back).toBeGreaterThan(tail.x);
    expect(TRUNK_GAP).toBeGreaterThanOrEqual(HEAD.along + HANDLE_ROOM);
  });
});
const HANDLE_ROOM = 6 + 4;

describe("the sides of a line by where its target stands (AMR-12 b)", () => {
  const s: Box = { x: 0, y: 100, w: 200, h: 80 };
  const at = (x: number, y: number): Box => ({ x, y, w: 200, h: 80 });

  it("picks right to left, left to left, bottom to top and top to bottom", () => {
    expect(sidesOf(bearingOf(s, at(260, 140)))).toEqual({
      from: "right",
      to: "left",
    });
    expect(sidesOf(bearingOf(s, at(-260, 140)))).toEqual({
      from: "left",
      to: "left",
    });
    expect(sidesOf(bearingOf(s, at(40, 260)))).toEqual({
      from: "bottom",
      to: "top",
    });
    expect(sidesOf(bearingOf(s, at(-40, -100)))).toEqual({
      from: "top",
      to: "bottom",
    });
  });

  it("routes each with right angles, from the side it leaves to the side it enters", () => {
    const route = (t: Box, below = false) => {
      const { from, to } = sidesOf(bearingOf(s, t));
      return routeLine(
        { at: sidePoint(s, from), side: from },
        { at: sidePoint(t, to), side: to },
        { source: s, target: t },
        [],
        { below },
      );
    };
    const right = route(at(260, 140));
    expect(right[0]).toEqual({ x: 200, y: 140 });
    expect(right[right.length - 1]).toEqual({ x: 260, y: 180 });
    const down = route(at(40, 260));
    expect(down[0]).toEqual({ x: 100, y: 180 });
    expect(down[down.length - 1]).toEqual({ x: 140, y: 260 });
    const up = route(at(-40, -100));
    expect(up[0]).toEqual({ x: 100, y: 100 });
    expect(up[up.length - 1]).toEqual({ x: 60, y: -20 });
    // To the left: out of the left edge, under both cards, into the left edge.
    const left = route(at(-260, 100), true);
    expect(left[0]).toEqual({ x: 0, y: 140 });
    expect(left[1].x).toBeLessThan(0);
    expect(Math.max(...left.map((p) => p.y))).toBeGreaterThan(180);
    expect(left[left.length - 1]).toEqual({ x: -260, y: 140 });
    expect(left[left.length - 2].x).toBeLessThan(-260);
    for (const pts of [right, down, up, left])
      for (let i = 1; i < pts.length; i++)
        expect(pts[i].x === pts[i - 1].x || pts[i].y === pts[i - 1].y).toBe(
          true,
        );
  });

  it("goes around a card that stands between the two ends", () => {
    const t = at(520, 100);
    const wall: Box = { x: 260, y: 60, w: 200, h: 160 };
    const pts = routeLine(
      { at: sidePoint(s, "right"), side: "right" },
      { at: sidePoint(t, "left"), side: "left" },
      { source: s, target: t },
      [{ ...wall, weight: 10 }],
    );
    expect(crossedBoxes(pts, [{ ...wall, id: "wall" }])).toEqual([]);
  });

  it("draws round turns of radius 8 and ends on the last point", () => {
    const d = roundedPath([
      { x: 0, y: 0 },
      { x: 40, y: 0 },
      { x: 40, y: 60 },
      { x: 80, y: 60 },
    ]);
    expect(d).toBe("M 0,0 L 32,0 Q 40,0 40,8 L 40,52 Q 40,60 48,60 L 80,60");
    expect(ROUTE.radius).toBe(8);
  });

  for (const [name, model] of FIXTURES) {
    it(`${name}: no line crosses a card that it does not join, and no two heads overlap`, () => {
      const g = layoutGraph(model, whole());
      const routed = g.edges.filter((e) => e.route);
      expect(routed.length).toBeGreaterThan(0);
      const boxes = g.nodes.map((n) => ({
        id: n.id,
        x: n.x,
        y: n.y,
        w: n.w,
        h: n.h,
      }));
      for (const e of routed) {
        const others = boxes.filter((b) => b.id !== e.from && b.id !== e.to);
        expect(crossedBoxes(e.route!.points, others), e.id).toEqual([]);
        // Nor its own two cards: it leaves and enters at their edges.
        expect(
          crossedBoxes(
            e.route!.points,
            boxes.filter((b) => b.id === e.from || b.id === e.to),
          ),
          e.id,
        ).toEqual([]);
      }
      const heads = routed
        .filter((e) => e.kind !== "tree")
        .map((e) => ({
          id: e.id,
          end: e.route!.points[e.route!.points.length - 1],
          box: headBox(
            e.route!.points[e.route!.points.length - 1],
            e.route!.to,
          ),
        }));
      for (const a of heads)
        for (const b of heads) {
          if (a.id >= b.id) continue;
          // Lines that join share one end, and so draw one head.
          const same =
            Math.abs(a.end.x - b.end.x) < 0.01 &&
            Math.abs(a.end.y - b.end.y) < 0.01;
          if (!same)
            expect(overlap(a.box, b.box), `${a.id} and ${b.id}`).toBe(false);
        }
      // No label covers a head, a card or another label.
      const labels = g.edges.filter((e) => e.label).map((e) => e.label!);
      for (const l of labels) {
        for (const h of heads) expect(overlap(l, h.box)).toBe(false);
        for (const n of g.nodes) expect(overlap(l, n), n.id).toBe(false);
      }
    });
  }

  it("case 4: no line of the loop enters the right edge of its target", () => {
    const g = layoutGraph(FIXTURES[0][1], whole());
    for (const e of g.edges.filter((x) => x.route))
      expect(e.route!.to).not.toBe("right");
  });

  it("keeps the down lines of a row on their own slot of the head", () => {
    const g = layoutGraph(FIXTURES[2][1], whole());
    const head = node(g, "s:o");
    for (const e of g.edges.filter((x) => x.from === "s:o" && x.down)) {
      const start = e.route!.points[0];
      expect(start.y).toBe(head.y + head.h);
      expect(start.x).toBeCloseTo(head.x + ((e.slot! + 0.5) / 6) * head.w, 5);
      expect(e.route!.to).toBe("top");
    }
  });
});

describe("the ends of the lines into one card (AMR-12 c)", () => {
  it("spreads n ends from 20 to 80 %, and one end in the middle", () => {
    expect(spreadFractions(1, 82)).toEqual([0.5]);
    expect(spreadFractions(3, 82)).toEqual(
      [0.2, 0.5, 0.8].map((f) => expect.closeTo(f, 5)),
    );
    expect(spreadFractions(4, 82).map((f) => Math.round(f * 100))).toEqual([
      20, 40, 60, 80,
    ]);
  });

  it("spreads the ends of three lines on one side, sorted by the y of their sources", () => {
    const model = modelOf(["s1", "s2", "s3", "t"].map(B), [
      { from: "s1", to: "t", kind: "hands_off_to" },
      { from: "s2", to: "t", kind: "verifies" },
      { from: "s3", to: "t", kind: "reviews" },
    ]);
    const g = layoutGraph(model, whole());
    const t = node(g, "s:t");
    const into = g.edges.filter((e) => e.to === "s:t" && e.route);
    expect(into).toHaveLength(3);
    const bySide = new Map<string, typeof into>();
    for (const e of into)
      bySide.set(e.route!.to, [...(bySide.get(e.route!.to) ?? []), e]);
    for (const [side, list] of bySide) {
      const across = side === "left" || side === "right";
      const sourceAt = (id: string) => {
        const n = node(g, id);
        return across ? n.y + n.h / 2 : n.x + n.w / 2;
      };
      const endAt = (e: (typeof into)[number]) => {
        const p = e.route!.points[e.route!.points.length - 1];
        return across ? (p.y - t.y) / t.h : (p.x - t.x) / t.w;
      };
      const sorted = [...list].sort(
        (a, b) => sourceAt(a.from) - sourceAt(b.from),
      );
      const fractions = sorted.map(endAt);
      expect(fractions).toEqual([...fractions].sort((a, b) => a - b));
      for (const f of fractions) {
        expect(f).toBeGreaterThanOrEqual(0.2 - 1e-9);
        expect(f).toBeLessThanOrEqual(0.8 + 1e-9);
      }
      expect(fractions).toEqual(
        spreadFractions(list.length, across ? t.h : t.w).map((f) =>
          expect.closeTo(f, 5),
        ),
      );
    }
  });

  it("case 5: six reviews lines into one card draw ONE label, 'reviews ×6', and one head", () => {
    const g = layoutGraph(FIXTURES[1][1], whole());
    const into = g.edges.filter((e) => e.to === "s:rev");
    expect(into).toHaveLength(6);
    const labels = into.filter((e) => e.label).map((e) => e.label!.text);
    expect(labels).toEqual(["reviews ×6"]);
    // Six heads do not fit from 20 to 80 % of one card, so the six lines join and share one end.
    const bySide = new Map<string, Set<string>>();
    for (const e of into) {
      const p = e.route!.points[e.route!.points.length - 1];
      bySide.set(
        e.route!.to,
        (bySide.get(e.route!.to) ?? new Set()).add(`${p.x},${p.y}`),
      );
    }
    for (const ends of bySide.values()) expect(ends.size).toBe(1);
  });

  it("keeps one label for each kind, and the plain kind for a single line", () => {
    const g = layoutGraph(FIXTURES[4][1], whole());
    expect(g.edges.filter((e) => e.label).map((e) => e.label!.text)).toEqual([
      "reviews",
    ]);
  });
});

describe("every line names a handle its node declares (task 4340)", () => {
  for (const [name, model] of FIXTURES) {
    it(name, () => {
      const g = layoutGraph(model, whole());
      const byId = new Map(g.nodes.map((n) => [n.id, flowNodeFrame(n)]));
      for (const e of flowEdges(g, null)) {
        const s = byId.get(e.source)!;
        const t = byId.get(e.target)!;
        expect(
          s.handles.some((h) => h.id === e.sourceHandle && h.type === "source"),
          `${e.id} ${e.sourceHandle}`,
        ).toBe(true);
        expect(
          t.handles.some((h) => h.id === e.targetHandle && h.type === "target"),
          `${e.id} ${e.targetHandle}`,
        ).toBe(true);
      }
      for (const n of g.nodes)
        expect(byId.get(n.id)!.measured).toEqual({ width: n.w, height: n.h });
    });
  }
});
