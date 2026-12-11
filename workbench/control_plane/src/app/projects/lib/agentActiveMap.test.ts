/**
 * AMR-23 (task 4782, `agent_coordination.md` §3.12.8 and §3.12.17): Active is
 * the whole map of All, drawn with the live agents only, and ONE routing draws
 * every line of it. The fleet has 20 agents on 3 machines under 3 orchestrators
 * and 2 people. Each fence runs under Active and under All, with "Group by
 * machine" on and off.
 *
 * - Every line is routed, and every route ends on the left side of its card.
 * - A line that ends alone ends on the middle of that side. Lines that share a
 *   card spread between 20 and 80 % of the side, never at a corner.
 * - No two heads are closer than one head, and no head stands under a card.
 * - No route runs through a card. AMR-5d (task 4651): this holds with open
 *   heads too. A head that waits on a release, with a role chip and 21
 *   sub-agents, and a head that needs a person, with 3, show their rows.
 * - A line from the root starts on the root card.
 * - A line into the stage column enters from the left, level.
 * - Each line comes from the right parent: the person, the machine of its own
 *   host, or the orchestrator.
 */
import { describe, expect, it } from "vitest";

import { flowEdges } from "../components/AgentGraphLens";
import { batonBoard } from "./agentBaton";
import { type Graph, type GraphEdge, type GraphNode, layoutGraph } from "./agentGraph";
import { type Box, HEAD, crossedBoxes, curvePoints, headBox } from "./agentLines";
import { type LensModel, type LensSession, type SubRow, buildLensModel } from "./agentLenses";
import { BATON_NOW, mapOf, run, session } from "./agentLensesFixtures";
import { NEW_VIEW, isActive } from "./agentScale";
import { OPEN_TREE } from "./agentTree";

const H1 = "aroh-dev-1";
const H2 = "metorite-home";
const H3 = "vijay-laptop";
const ANA = "ana@x.test";
const BEN = "ben@x.test";

const wait = (on: string, minutes: number) => ({
  state: "waiting",
  waiting_on: on,
  last_at: new Date(BATON_NOW - minutes * 60_000).toISOString(),
  waiting_until: new Date(BATON_NOW + 30 * 60_000).toISOString(),
});

/** The sub-agent counts of a session on the wire. */
const subCount = (total: number, working: number) => ({ total, working, failed: 0, done: total - working, names: [] });

/**
 * Two people, three machines, three orchestrators with lanes on every machine, lone lanes, idle and done agents.
 * AMR-5d: with `openHeads`, `oa` waits on a release with 21 sub-agents and `ob` needs a person with 3.
 */
function fleet(openHeads = false): LensModel {
  type Row = [id: string, person: string, host: string, state: string, over?: Record<string, unknown>, runOver?: Record<string, unknown>];
  const rows: Row[] = [
    openHeads
      ? ["oa", ANA, H1, "waiting", { role: "orchestrator", subagents: subCount(21, 3) }, { state: "waiting", waiting_on: "deploy" }]
      : ["oa", ANA, H1, "working", { role: "orchestrator" }],
    ["a1", ANA, H1, "working"],
    ["a2", ANA, H2, "waiting", {}, wait("ci", 20)],
    ["a3", ANA, H3, "waiting", {}, wait("review", 12)],
    ["a4", ANA, H1, "waiting_on_person", {}, { state: "awaiting" }],
    ["a5", ANA, H2, "working", { subagents: { total: 2, working: 2, failed: 0, done: 0, names: [] } }],
    ["a6", ANA, H3, "failed"],
    openHeads
      ? ["ob", ANA, H2, "waiting_on_person", { role: "orchestrator", subagents: subCount(3, 3) }, { state: "awaiting" }]
      : ["ob", ANA, H2, "waiting", { role: "orchestrator" }, wait("review", 5)],
    ["b1", ANA, H2, "working"],
    ["b2", ANA, H3, "working"],
    ["b3", ANA, H1, "waiting", {}, wait("deploy", 3)],
    ["l1", ANA, H3, "working"],
    ["l2", ANA, H1, "working"],
    ["q1", ANA, H1, "quiet"],
    ["q2", ANA, H2, "quiet"],
    ["d1", ANA, H3, "done"],
    ["d2", ANA, H1, "done"],
    ["oc", BEN, H2, "working", { role: "orchestrator" }],
    ["c1", BEN, H2, "working"],
    ["c2", BEN, H3, "working"],
    ["c3", BEN, H1, "waiting", {}, wait("ci", 9)],
  ];
  const sessions = rows.map(([id, person, host, state, over]) =>
    session(id, { person, host, host_kind: "server", host_source: "reported", state, ...over }),
  );
  const runs = rows.map(([id, , , state, , runOver]) => run(`r-${id}`, id, { state: state === "quiet" ? "stale" : state === "done" ? "completed" : state === "failed" ? "failed" : "working", ...runOver }));
  const lines = [
    ...["a1", "a2", "a3", "a4", "a5", "a6"].map((to) => ({ from: "oa", to })),
    ...["b1", "b2", "b3"].map((to) => ({ from: "ob", to })),
    ...["c1", "c2", "c3"].map((to) => ({ from: "oc", to })),
  ];
  return buildLensModel(mapOf(sessions, runs, lines), new Map(), { email: ANA });
}

const MODEL = fleet();
/** AMR-5d (task 4651): the same fleet with two open heads, and the sub-agent rows of the tree read. */
const OPEN_MODEL = fleet(true);
const subRowsOf = (id: string, n: number): SubRow[] =>
  Array.from({ length: n }, (_, i) => ({ id: `${id}-c${i}`, name: `builder ${i + 1}`, state: i < 3 ? "working" : "done", model: "sonnet", age: 120 }));
const OPEN_ROWS = new Map<string, SubRow[]>([
  ["oa", subRowsOf("oa", 21)],
  ["ob", subRowsOf("ob", 3)],
  ["a5", subRowsOf("a5", 2)],
]);
const live = (s: LensSession) => isActive(s);

/** The graph of Active or All, as the canvas asks for it. */
function graphOf(mode: "active" | "all", byMachine: boolean, model = MODEL, subs: ReadonlyMap<string, SubRow[]> = new Map()): Graph {
  const only = mode === "active" ? new Set(model.sessions.filter(live).map((s) => s.id)) : null;
  return layoutGraph(model, {
    ...NEW_VIEW,
    mode,
    person: "",
    find: "",
    pin: null,
    unit: 1,
    nameOf: (e) => e,
    only,
    rail: { board: batonBoard(model.sessions, BATON_NOW), picked: null },
    whole: { folds: OPEN_TREE, subs, byMachine },
  });
}

const CASES = (["active", "all"] as const).flatMap((mode) => [true, false].map((byMachine) => ({ mode, byMachine, name: `${mode}, Group by machine ${byMachine ? "on" : "off"}` })));
const box = (n: GraphNode): Box => ({ x: n.x, y: n.y, w: n.w, h: n.h });
const overlap = (a: Box, b: Box) => a.x < b.x + b.w && b.x < a.x + a.w && a.y < b.y + b.h && b.y < a.y + a.h;
const last = <T>(list: readonly T[]) => list[list.length - 1];
const byId = (g: Graph) => new Map(g.nodes.map((n) => [n.id, n]));
/** The lines that carry a head: a baton into a trunk node carries none. */
const headed = (g: Graph) => g.edges.filter((e) => !e.to.startsWith("tk:"));

describe("AMR-23: Active is the map of All with the live agents only", () => {
  it("has 12 or more live agents on 3 machines", () => {
    expect(MODEL.sessions.filter(live).length).toBeGreaterThanOrEqual(12);
    expect(new Set(MODEL.sessions.filter(live).map((s) => s.host)).size).toBe(3);
  });

  for (const c of CASES.filter((x) => x.mode === "active")) {
    it(`draws each live agent and no idle or done agent, and no state box (${c.name})`, () => {
      const g = graphOf("active", c.byMachine);
      const cards = g.nodes.filter((n): n is Extract<GraphNode, { kind: "session" | "orch" }> => n.kind === "session" || n.kind === "orch");
      expect(new Set(cards.map((n) => n.session.id))).toEqual(new Set(MODEL.sessions.filter(live).map((s) => s.id)));
      expect(g.nodes.some((n) => n.kind === "rest")).toBe(false);
      expect(g.nodes.some((n) => n.kind === "session" && !live(n.session))).toBe(false);
    });
  }

  it("draws the same people, machines and stations under Active and All", () => {
    for (const byMachine of [true, false]) {
      const a = graphOf("active", byMachine);
      const all = graphOf("all", byMachine);
      const kinds = (g: Graph) => new Set(g.nodes.map((n) => n.kind));
      expect(kinds(a)).toEqual(kinds(all));
      // Active draws a subset of the nodes of All, and every column stays where it stands.
      const at = byId(all);
      for (const n of a.nodes) {
        const same = at.get(n.id);
        if (same && (n.kind === "root" || n.kind === "person" || n.kind === "session" || n.kind === "orch")) expect(same.x, n.id).toBe(n.x);
      }
    }
  });
});

describe("AMR-23: one routing for every line", () => {
  for (const c of CASES) {
    describe(c.name, () => {
      const g = graphOf(c.mode, c.byMachine);
      const nodes = byId(g);

      it("routes every line, and every route enters the left side of its card (a same-column line enters the top)", () => {
        expect(g.edges.length).toBeGreaterThan(20);
        for (const e of g.edges) {
          expect(e.route, e.id).toBeDefined();
          const t = nodes.get(e.to)!;
          const end = last(e.route!.points);
          if (e.route!.to === "top") {
            // The one documented exception: a card above or below in the same column, or a row or a ring of a team.
            expect(end.y, e.id).toBe(t.y);
            expect(Math.abs(bearing(nodes.get(e.from)!, t)), e.id).toBeLessThan(1);
            continue;
          }
          expect(e.route!.to, e.id).toBe("left");
          expect(end.x, e.id).toBe(t.x);
          expect(end.y, e.id).toBeGreaterThanOrEqual(t.y);
          expect(end.y, e.id).toBeLessThanOrEqual(t.y + t.h);
        }
      });

      it("ends a lone line on the middle of the left side, and spreads shared ends from 20 to 80 %, never at a corner", () => {
        const into = new Map<string, GraphEdge[]>();
        for (const e of g.edges) if (e.route!.to === "left") into.set(e.to, [...(into.get(e.to) ?? []), e]);
        for (const [id, list] of into) {
          const t = nodes.get(id)!;
          const ends = new Set(list.map((e) => last(e.route!.points).y));
          for (const y of ends) {
            if (ends.size === 1) expect(Math.abs(y - (t.y + t.h / 2)), `${id}: a lone end is in the middle`).toBeLessThan(0.5);
            else {
              expect(y, `${id}: not at the top corner`).toBeGreaterThanOrEqual(t.y + 0.15 * t.h);
              expect(y, `${id}: not at the bottom corner`).toBeLessThanOrEqual(t.y + 0.85 * t.h);
            }
          }
        }
      });

      it("keeps every head clear of every other head, and outside every card", () => {
        const heads = headed(g).map((e) => ({ id: e.id, end: last(e.route!.points), side: e.route!.to }));
        for (const a of heads) {
          const hb = headBox(a.end, a.side);
          for (const n of g.nodes) expect(overlap(hb, box(n)), `${a.id}: the head stands under ${n.id}`).toBe(false);
        }
        // No two heads closer than one head, unless the lines join in one end.
        for (let i = 0; i < heads.length; i++)
          for (let j = i + 1; j < heads.length; j++) {
            const d = Math.hypot(heads[i].end.x - heads[j].end.x, heads[i].end.y - heads[j].end.y);
            if (d < 0.01) continue;
            expect(d, `${heads[i].id} and ${heads[j].id}`).toBeGreaterThanOrEqual(HEAD.across - 0.01);
          }
      });

      it("runs no route through a card, also with open heads (AMR-5d)", () => {
        // AMR-5d (task 4651): the open heads draw their sub-agent rows, so a line into a row and a baton pass the lane cards.
        const open = graphOf(c.mode, c.byMachine, OPEN_MODEL, OPEN_ROWS);
        const rowsOf = (head: string) => open.nodes.filter((n) => n.kind === "sub" && n.sessionId === head).length;
        expect([rowsOf("oa"), rowsOf("ob")]).toEqual([8, 3]);
        expect(open.edges.some((e) => e.kind === "baton" && e.from.startsWith("u:oa:")), "the baton of oa leaves its last row").toBe(true);
        for (const graph of [g, open]) {
          const all = graph.nodes.map((n) => ({ id: n.id, ...box(n) }));
          const at = byId(graph);
          for (const e of graph.edges) {
            // The line that the view draws: its route, else the curve of React Flow from the right handle to the left one.
            const s = at.get(e.from)!;
            const t = at.get(e.to)!;
            const points = e.route?.points ?? curvePoints({ x: s.x + s.w, y: s.y + s.h / 2 }, { x: t.x, y: t.y + t.h / 2 });
            const others = all.filter((b) => b.id !== e.from && b.id !== e.to);
            expect(crossedBoxes(points, others), e.id).toEqual([]);
            expect(crossedBoxes(points, all.filter((b) => b.id === e.from || b.id === e.to)), `${e.id} through its own card`).toEqual([]);
          }
        }
      });

      it("starts each line of the root on the right side of the root card", () => {
        const root = nodes.get("root")!;
        const lines = g.edges.filter((e) => e.from === "root");
        expect(lines.length).toBeGreaterThanOrEqual(2);
        for (const e of lines) {
          const first = e.route!.points[0];
          expect(first.x, e.id).toBe(root.x + root.w);
          expect(first.y, e.id).toBeGreaterThanOrEqual(root.y);
          expect(first.y, e.id).toBeLessThanOrEqual(root.y + root.h);
          // The first leg is level, so the line visibly leaves the card.
          expect(e.route!.points[1].y, e.id).toBe(first.y);
          expect(e.route!.points[1].x, e.id).toBeGreaterThan(first.x);
        }
      });

      it("enters each station of the stage column from the left, level, on its middle", () => {
        const stations = g.edges.filter((e) => e.to.startsWith("st:") || e.to.startsWith("pr:"));
        expect(stations.length).toBeGreaterThan(0);
        for (const e of stations) {
          const t = nodes.get(e.to)!;
          const p = e.route!.points;
          const end = last(p);
          expect(e.route!.to, e.id).toBe("left");
          expect(end.x, e.id).toBe(t.x);
          expect(p[p.length - 2].y, `${e.id}: the last leg is level`).toBe(end.y);
          expect(p[p.length - 2].x, `${e.id}: it comes from the left`).toBeLessThan(end.x);
          expect(Math.abs(end.y - (t.y + t.h / 2)), `${e.id}: the middle`).toBeLessThan(0.5);
        }
        // The trunk line into the station keeps its head, so the head stands in the open.
        const trunk = g.edges.filter((e) => e.kind === "trunk");
        expect(trunk.length).toBeGreaterThan(0);
        for (const e of trunk) expect(e.route!.to).toBe("left");
      });

      // AMR-27: a head means that work or a question moves, so a tree line has none.
      it("draws the one head on a dispatch line and a baton, and no head on a tree line or into a trunk node", () => {
        const kind = new Map(g.edges.map((e) => [e.id, e.kind]));
        for (const e of flowEdges(g, null)) {
          if (e.target.startsWith("tk:") || kind.get(e.id) === "tree") expect(e.markerEnd, e.id).toBeUndefined();
          else expect(e.markerEnd, e.id).toBeDefined();
        }
      });
    });
  }
});

/** The horizontal distance of two boxes: 0 when they stand in the same column. */
function bearing(s: GraphNode, t: GraphNode): number {
  return Math.min(Math.abs(t.x - s.x), Math.abs(t.x + t.w - (s.x + s.w)));
}

describe("AMR-23: each line comes from the right parent", () => {
  for (const c of CASES) {
    it(`pins the source of every line to the parent of its card (${c.name})`, () => {
      const g = graphOf(c.mode, c.byMachine);
      const nodes = byId(g);
      const sessions = new Map(MODEL.sessions.map((s) => [s.id, s]));
      const machineOf = (s: LensSession) => `m:${s.person}|host|${s.host}`;
      for (const e of g.edges) {
        const t = nodes.get(e.to)!;
        const f = nodes.get(e.from)!;
        if (e.kind === "baton" || e.kind === "trunk") continue;
        if (t.kind === "person") {
          expect(e.from, e.id).toBe("root");
        } else if (t.kind === "machine") {
          expect(f.kind, e.id).toBe("person");
          expect(e.from, e.id).toBe(`p:${t.person}`);
        } else if (t.kind === "session" || t.kind === "orch") {
          const s = sessions.get(t.session.id)!;
          if (e.kind === "dispatch") {
            // A dispatch line comes from a card that dispatched this agent.
            expect(f.kind === "session" || f.kind === "orch", e.id).toBe(true);
            expect(s.dispatchers, e.id).toContain((f as Extract<GraphNode, { kind: "session" | "orch" }>).session.id);
          } else if (f.kind === "person") {
            // With no machine node, the person holds an agent that has no orchestrator on its host.
            expect(c.byMachine, e.id).toBe(false);
            expect(e.from, e.id).toBe(`p:${s.person}`);
          } else if (f.kind === "machine") {
            // With the machine node, an agent stands under the machine of its OWN host and its own person.
            expect(c.byMachine, e.id).toBe(true);
            expect(e.from, e.id).toBe(machineOf(s));
          } else {
            throw new Error(`${e.id}: a tree line into an agent comes from a ${f.kind}`);
          }
        } else if (t.kind === "sub" || t.kind === "job" || t.kind === "submore" || t.kind === "subnote") {
          expect(e.from, e.id).toBe(`s:${t.sessionId}`);
        }
      }
      // Every agent card has a line into it from its holder.
      for (const n of g.nodes.filter((x) => x.kind === "session" || x.kind === "orch")) {
        const into = g.edges.filter((e) => e.to === n.id && e.kind !== "baton");
        expect(into.length, n.id).toBeGreaterThan(0);
      }
    });
  }

  it("keeps a lane of another host out of the machine of its orchestrator (Group by machine on)", () => {
    const g = graphOf("active", true);
    // a2 stands on H2 and its orchestrator oa on H1: its tree line comes from its own machine, and its dispatch line from oa.
    const into = g.edges.filter((e) => e.to === "s:a2").map((e) => `${e.kind}:${e.from}`);
    expect(into).toContain(`tree:m:${ANA}|host|${H2}`);
    expect(into).toContain("dispatch:s:oa");
    expect(into.some((x) => x === `tree:m:${ANA}|host|${H1}`)).toBe(false);
  });
});
