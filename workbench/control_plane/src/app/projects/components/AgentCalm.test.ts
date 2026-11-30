/**
 * The calm Agents map (WS-MCP AMR-5c, task 4162, `agent_coordination.md`
 * §3.12.8). A working card of the map takes a still border in the working
 * accent. The idle lanes of one orchestrator draw as one trunk with short
 * branches. And the small leftovers of AMR-5.
 */
import { readFileSync } from "node:fs";
import { createElement } from "react";
import { renderToStaticMarkup } from "react-dom/server";
import { describe, expect, it } from "vitest";
import { ReactFlowProvider } from "@xyflow/react";

import { TOKEN_FLOW_THROUGH } from "@/app/workflows/lib/canvasLook";
import { AGENT_MARKS, AGENT_WORKING_BORDER } from "@/lib/statusAccent";

import { batonBoard } from "../lib/agentBaton";
import { type Graph, type GraphEdge, type GraphNode, type GraphOptions, TRUNK_BERTH, layoutGraph, linePath } from "../lib/agentGraph";
import { type Box, LANE, type Pt, ROUTE, closeRuns, crossedBoxes, routeRuns } from "../lib/agentLines";
import { LENS_STATES, type LensModel, buildLensModel, lensEdge, lensIcon, mapEdge } from "../lib/agentLenses";
import { bigFleet, run, session } from "../lib/agentLensesFixtures";
import { parseAgentMap } from "../lib/agentMap";
import { NEW_VIEW, blankCanvas } from "../lib/agentScale";
import { OPEN_TREE } from "../lib/agentTree";
import { GraphCard, Legend, flowEdges, focusTarget, markCentred } from "./AgentGraphLens";
import { SessionCard, ZOOM_CUE_SIZE } from "./AgentSessionCard";

const NOW = Date.parse("2026-11-26T12:00:00Z");
const ANA = "ana@x.test";

interface Lane {
  id: string;
  state?: string;
  kind?: string;
}
const lanes = (n: number, over: Partial<Lane> = {}, from = 0): Lane[] =>
  Array.from({ length: n }, (_, i) => ({ id: `l${String(from + i).padStart(2, "0")}`, state: "quiet", ...over }));

/** One orchestrator `o` that dispatched its lanes. */
function fleetOf(list: Lane[], more: Record<string, unknown> = {}): LensModel {
  const sessions = [
    session("o", { role: "orchestrator", ...more }),
    ...list.map((l) => session(l.id, { state: l.state ?? "quiet", role: "builder" })),
  ];
  const runs = sessions.map((s) => run(`r-${s.id}`, s.id));
  const lines = list.map((l) => ({ from: "o", to: l.id, ...(l.kind ? { kind: l.kind } : {}) }));
  const map = parseAgentMap({ sessions, runs, lines, children: [], count: runs.length, truncated: false, viewer: "admin" })!;
  return buildLensModel(map, new Map(), { email: ANA });
}

const draw = (model: LensModel, over: Partial<GraphOptions> = {}): Graph =>
  layoutGraph(model, {
    ...NEW_VIEW,
    mode: "all",
    person: "",
    find: "",
    pin: null,
    unit: 1,
    nameOf: (e) => e,
    rail: { board: batonBoard(model.sessions, NOW), picked: null },
    whole: { folds: OPEN_TREE, subs: new Map() },
    ...over,
  });

type Data = Parameters<typeof GraphCard>[0]["data"];
const card = (node: GraphNode, over: Partial<Data> = {}) =>
  renderToStaticMarkup(
    createElement(GraphCard, {
      data: {
        node, selected: false, dim: false, nowMs: NOW, nameOf: (e: string) => e, subsOpen: false, namesOnly: false,
        onPick: () => {}, onFold: () => {}, onHover: () => {}, onToggleSubs: () => {}, onRest: () => {},
        onBucket: () => {}, onPickSession: () => {}, onPickId: () => {}, ...over,
      } as unknown as Data,
    }),
  );
const text = (html: string) => html.replace(/<[^>]*>/g, " ").replace(/\s+/g, " ");
const byId = (g: Graph, id: string) => g.nodes.find((n) => n.id === id)!;

describe("a working card of the map is calm (item 1)", () => {
  it("takes the still border of the working accent, and each other state keeps its edge", () => {
    expect(mapEdge("working")).toEqual({ edge: "working", border: AGENT_WORKING_BORDER });
    for (const state of LENS_STATES.filter((s) => s !== "working")) {
      expect(mapEdge(state), state).toEqual({ edge: lensEdge(state), border: "" });
    }
    for (const state of LENS_STATES) expect(mapEdge(state).edge, state).not.toBe("live");
  });

  it("takes the colour of the working mark of statusAccent.ts", () => {
    const token = AGENT_MARKS.working.replace(/^bg-/, "");
    expect(AGENT_WORKING_BORDER.split(" ")).toEqual(["border-2", `border-${token}`]);
  });

  it("has no style of its own that could move it", () => {
    const css = readFileSync(new URL("../../globals.css", import.meta.url), "utf-8");
    expect(css).not.toContain('data-agent-edge="working"');
  });

  it("draws the agent card and the orchestrator card with no spectrum", () => {
    const g = draw(fleetOf(lanes(2, { state: "working" })));
    for (const id of ["s:o", "s:l00"]) {
      const out = card(byId(g, id));
      expect(out, id).toContain('data-agent-edge="working"');
      expect(out, id).toContain(AGENT_WORKING_BORDER);
      expect(out, id).not.toContain('data-agent-edge="live"');
    }
    // Under 60 % zoom too.
    expect(card(byId(g, "s:l00"), { namesOnly: true })).toContain('data-agent-edge="working"');
    expect(g.nodes.map((n) => card(n)).join("")).not.toContain('data-agent-edge="live"');
  });

  it("draws the legend as the cards", () => {
    const out = renderToStaticMarkup(createElement(ReactFlowProvider, null, createElement(Legend)));
    expect(out).toContain('data-agent-edge="working"');
    expect(out).toContain(AGENT_WORKING_BORDER);
    expect(out).not.toContain('data-agent-edge="live"');
  });

  it("changes the map only: the phone card keeps the edge of the board card", () => {
    const s = fleetOf(lanes(1, { state: "working" })).byId.get("l00")!;
    const out = renderToStaticMarkup(createElement(SessionCard, { session: s, nowMs: NOW, onOpen: () => {} }));
    expect(out).toContain('data-agent-edge="live"');
    expect(out).not.toContain(AGENT_WORKING_BORDER);
  });
});

describe("a state reads without colour (verifier P1-1)", () => {
  const states: Array<[string, string]> = [
    ["working", "Working"],
    ["waiting_on_person", "Needs you"],
    ["failed", "Failed"],
    ["waiting", "Waiting"],
  ];
  const g = draw(fleetOf(states.map(([state], i) => ({ id: `l0${i}`, state }))));
  const cardOf = (i: number, over: Partial<Data> = {}) => card(byId(g, `s:l0${i}`), over);
  const footOf = (html: string) => text(html.slice(html.indexOf("data-agent-card-foot")));

  it("says a word in the foot of each agent card that is not idle or done", () => {
    states.forEach(([, word], i) => expect(footOf(cardOf(i)), word).toContain(word));
    // The word shows once.
    expect(footOf(cardOf(0)).match(/Working/g)).toHaveLength(1);
  });

  it("keeps the foot of an idle agent card empty", () => {
    const idle = draw(fleetOf(lanes(2)));
    expect(card(byId(idle, "s:l00"))).not.toContain("data-agent-lens-state");
  });

  it("lets the role chip give way in a full foot, never the state word", () => {
    const s = fleetOf(lanes(1, { state: "working" }));
    const out = card(byId(draw(s), "s:l00"));
    expect(out).toContain('<span class="inline-flex min-w-0" data-agent-role="builder">');
    expect(out).toMatch(/data-agent-lens-state="working" class="[^"]*shrink-0/);
  });

  /** The zoom cue of a card under 60 % zoom, as its state and the size of its icon. */
  const cue = (html: string) => {
    const at = /data-agent-zoom-cue="(\w+)"><svg[^>]*\swidth="(\d+)"/.exec(html);
    return at ? [at[1], Number(at[2])] : null;
  };

  it("draws the state icon large on a card that needs you or failed, and not on a working one", () => {
    const zoom = { namesOnly: true };
    expect(cue(cardOf(1, zoom))).toEqual(["you", ZOOM_CUE_SIZE]);
    expect(cue(cardOf(2, zoom))).toEqual(["failed", ZOOM_CUE_SIZE]);
    expect(cue(cardOf(0, zoom))).toBeNull();
    expect(cue(cardOf(3, zoom))).toBeNull();
    expect(lensIcon("you")).not.toBe(lensIcon("working"));
    expect(lensIcon("failed")).not.toBe(lensIcon("working"));
    // At full zoom the words say it, so no cue draws.
    expect(cue(cardOf(1))).toBeNull();
  });

  it("draws the same cue on an orchestrator card, which has no state icon of its own", () => {
    for (const [state, key] of [["waiting_on_person", "you"], ["failed", "failed"]]) {
      const orch = byId(draw(fleetOf(lanes(2), { state })), "s:o");
      expect(cue(card(orch, { namesOnly: true })), key).toEqual([key, ZOOM_CUE_SIZE]);
    }
    const working = byId(draw(fleetOf(lanes(2))), "s:o");
    expect(cue(card(working, { namesOnly: true }))).toBeNull();
  });
});

describe("the map in light mode reads the tokens of the app (verifier P2-2)", () => {
  it("inherits each token on the React Flow root, which takes the class light", () => {
    expect((TOKEN_FLOW_THROUGH as Record<string, string>)["--primary"]).toBe("inherit");
    const source = readFileSync(new URL("./AgentGraphLens.tsx", import.meta.url), "utf-8");
    expect(source).toContain('style={{ ...TOKEN_FLOW_THROUGH, "--xy-background-color": "transparent" } as React.CSSProperties}');
    // The map still follows the theme of the app.
    expect(source).toContain('colorMode={resolvedTheme === "light" ? "light" : "dark"}');
  });
});

const linesOfO = (g: Graph) => g.edges.filter((e) => e.from === "s:o" && e.to.startsWith("s:"));
const trunked = (g: Graph) => g.edges.filter((e) => e.route?.trunk);
const startOf = (e: GraphEdge) => `${e.route!.points[0].x},${e.route!.points[0].y}`;

/** No routed line crosses a card that it does not join, and no two runs of two groups lie side by side. */
function expectClean(g: Graph) {
  const cards = g.nodes.filter((n) => n.kind === "session" || n.kind === "orch" || n.kind === "context");
  const group = (e: GraphEdge) => e.route!.trunk?.key ?? e.id;
  const routed = g.edges.filter((e) => e.route);
  for (const e of routed) {
    const others = cards.filter((n) => n.id !== e.from && n.id !== e.to);
    expect(crossedBoxes(e.route!.points, others), e.id).toEqual([]);
    const runs = routed.filter((o) => group(o) !== group(e)).flatMap((o) => routeRuns(o.route!.points, group(o)));
    expect(closeRuns(e.route!.points, runs, group(e), LANE), e.id).toBe(0);
  }
}

/** Each branch is: out of the source, along the one upright run, then a short turn in to its card. */
function expectOneTrunk(g: Graph, branches: readonly GraphEdge[]) {
  expect(new Set(branches.map(startOf)).size).toBe(1);
  expect(new Set(branches.map((e) => e.route!.trunk!.x)).size).toBe(1);
  const x = branches[0].route!.trunk!.x;
  for (const e of branches) {
    const p = e.route!.points;
    const end = p[p.length - 1];
    const target = byId(g, e.to);
    expect(end.x, e.id).toBe(target.x);
    // A branch is short: one turn offset, or the straight line when the card is level with the start.
    if (p.length > 2) {
      expect(p, e.id).toHaveLength(4);
      expect([p[1].x, p[2].x], e.id).toEqual([x, x]);
      expect(end.x - x, e.id).toBeGreaterThan(0);
      expect(end.x - x, e.id).toBeLessThanOrEqual(ROUTE.offset + 2 * LANE);
    }
  }
}

describe("the idle lanes of one orchestrator draw as one trunk (item 2)", () => {
  it("joins 12 idle lanes into one trunk with short branches", () => {
    const g = draw(fleetOf(lanes(12, { kind: "hands_off_to" })));
    const lines = linesOfO(g);
    expect(lines).toHaveLength(12);
    expect(lines.every((e) => e.route?.trunk)).toBe(true);
    expectOneTrunk(g, lines);
    expectClean(g);
    // ONE label with a count, on no card.
    const labels = lines.flatMap((e) => (e.label ? [e.label] : []));
    expect(labels.map((l) => l.text)).toEqual(["hands off to ×12"]);
    const [l] = labels;
    expect(l.x + l.w).toBeLessThan(lines[0].route!.trunk!.x);
    for (const n of g.nodes) {
      const hit = l.x < n.x + n.w && n.x < l.x + l.w && l.y < n.y + n.h && n.y < l.y + l.h;
      expect(hit, n.id).toBe(false);
    }
  });

  it("keeps the label of a trunk of two", () => {
    const g = draw(fleetOf(lanes(2, { kind: "hands_off_to" })));
    expectOneTrunk(g, trunked(g));
    expect(g.edges.flatMap((e) => (e.label ? [e.label.text] : []))).toEqual(["hands off to ×2"]);
  });

  it("holds with Group by machine on", () => {
    const g = draw(fleetOf(lanes(6)), { whole: { folds: OPEN_TREE, subs: new Map(), byMachine: true } });
    expect(trunked(g)).toHaveLength(6);
    expectOneTrunk(g, trunked(g));
    expectClean(g);
  });

  it("holds for done lanes, and keeps each working or waiting lane on its own line", () => {
    const g = draw(
      fleetOf([
        ...lanes(4),
        ...lanes(2, { state: "done" }, 4),
        ...lanes(2, { state: "working" }, 6),
        ...lanes(1, { state: "waiting" }, 8),
      ]),
    );
    expect(trunked(g).map((e) => e.to).sort()).toEqual(["s:l00", "s:l01", "s:l02", "s:l03", "s:l04", "s:l05"]);
    expectOneTrunk(g, trunked(g));
    const live = linesOfO(g).filter((e) => !e.route!.trunk);
    expect(live).toHaveLength(3);
    expect(new Set(live.map(startOf)).size).toBe(3);
    expect(live.map(startOf)).not.toContain(startOf(trunked(g)[0]));
    expectClean(g);
  });

  it("draws one trunk for each kind of line, so a label never names a wrong branch", () => {
    const g = draw(fleetOf([...lanes(4, { kind: "hands_off_to" }), ...lanes(3, { kind: "reviews" }, 4)]));
    const keys = [...new Set(trunked(g).map((e) => e.route!.trunk!.key))];
    expect(keys).toHaveLength(2);
    const groups = keys.map((k) => trunked(g).filter((e) => e.route!.trunk!.key === k));
    for (const list of groups) expectOneTrunk(g, list);
    const [a, b] = groups.map((list) => list[0].route!.trunk!.x);
    expect(Math.abs(a - b)).toBeGreaterThanOrEqual(LANE);
    expect(g.edges.flatMap((e) => (e.label ? [e.label.text] : [])).sort()).toEqual(["hands off to ×4", "reviews ×3"]);
  });

  it("draws no trunk for one idle lane", () => {
    expect(trunked(draw(fleetOf([...lanes(1), ...lanes(3, { state: "working" }, 1)])))).toEqual([]);
  });

  it("draws no trunk under Active", () => {
    expect(trunked(draw(fleetOf(lanes(6)), { mode: "active", whole: null }))).toEqual([]);
  });

  it("keeps each trunk of a large fleet clear of every card", () => {
    const g = draw(buildLensModel(bigFleet(100), new Map(), { email: ANA }));
    expect(trunked(g).length).toBeGreaterThan(0);
    const cards = g.nodes.filter((n) => n.kind === "session" || n.kind === "orch");
    for (const e of trunked(g)) {
      expect(crossedBoxes(e.route!.points, cards.filter((n) => n.id !== e.from && n.id !== e.to)), e.id).toEqual([]);
    }
  });

  it("holds for an orchestrator outside the project (AMR-5b)", () => {
    const sessions = [
      { id: "far", name: "far-orch", person: "ben@x.test", context: true, context_project: null },
      ...lanes(5).map((l) => session(l.id, { state: l.state })),
    ];
    const runs = lanes(5).map((l) => run(`r-${l.id}`, l.id));
    const lines = lanes(5).map((l) => ({ from: "far", to: l.id }));
    const map = parseAgentMap({ sessions, runs, lines, children: [], count: runs.length, truncated: false, viewer: "admin" })!;
    const g = draw(buildLensModel(map, new Map(), { email: ANA }));
    expect(trunked(g).map((e) => e.from)).toEqual(Array(5).fill("c:far"));
    expectOneTrunk(g, trunked(g));
    const cards = g.nodes.filter((n) => n.kind === "session" || n.kind === "context");
    for (const e of trunked(g)) {
      expect(crossedBoxes(e.route!.points, cards.filter((n) => n.id !== e.from && n.id !== e.to)), e.id).toEqual([]);
    }
  });

  it("draws the lit lines last, so a dim branch never covers a lit one", () => {
    const g = draw(fleetOf(lanes(4)));
    const lit = new Set(["s:o", "s:l01"]);
    const out = flowEdges(g, lit);
    expect(out).toHaveLength(g.edges.length);
    expect(out.at(-1)!.id).toBe("s:o>s:l01");
    // With no hover, the order of the layout stays.
    expect(flowEdges(g, null).map((e) => e.id)).toEqual(g.edges.map((e) => e.id));
  });
});

const meets = (a: Box, b: Box) => a.x < b.x + b.w && b.x < a.x + a.w && a.y < b.y + b.h && b.y < a.y + a.h;
/** The boxes of the legs of a path. A curve gives one box for each of its short pieces. */
const legs = (path: readonly Pt[]): Box[] =>
  path.slice(1).map((b, i) => {
    const a = path[i];
    return { x: Math.min(a.x, b.x) - 1, y: Math.min(a.y, b.y) - 1, w: Math.abs(a.x - b.x) + 2, h: Math.abs(a.y - b.y) + 2 };
  });
const labelled = (g: Graph) => g.edges.filter((e) => e.label);

/** Each label is on no card, no other label and, for a trunk, on NO line of the map. */
function expectLabelPlaces(g: Graph) {
  for (const e of labelled(g)) {
    const l = e.label!;
    for (const n of g.nodes) expect(meets(l, n), `${l.text} on ${n.id}`).toBe(false);
    for (const o of labelled(g)) if (o !== e) expect(meets(l, o.label!), `${l.text} on ${o.label!.text}`).toBe(false);
    if (e.route?.trunk) {
      for (const o of g.edges) {
        const path = linePath(o, byId(g, o.from), byId(g, o.to));
        expect(legs(path).some((k) => meets(l, k)), `${l.text} on the line ${o.id}`).toBe(false);
      }
      // Left of its own trunk, and beside it: within one label height of its ends.
      expect(l.x + l.w, l.text).toBeLessThan(e.route.trunk.x);
      const ys = trunked(g).filter((o) => o.from === e.from).flatMap((o) => o.route!.points.map((p) => p.y));
      expect(l.y, l.text).toBeGreaterThanOrEqual(Math.min(...ys) - 2 * l.h);
      expect(l.y + l.h, l.text).toBeLessThanOrEqual(Math.max(...ys) + 2 * l.h);
    } else {
      // Another label never lies on a trunk, where it would name its lines.
      for (const t of trunked(g)) expect(legs(t.route!.points).some((k) => meets(l, k)), `${l.text} on the trunk of ${t.id}`).toBe(false);
    }
  }
}

/** The map of the mixed case of the verifier: two kinds, one kind with no label, and a working lane. */
const mixedKinds = () =>
  fleetOf([
    { id: "b0", state: "working", kind: "hands_off_to" },
    ...lanes(5, { kind: "hands_off_to" }, 1),
    ...lanes(4, {}, 6),
    ...lanes(4, { kind: "reviews" }, 10),
  ]);

/** A fan-out team: builders, a verifier, a reviewer and a merger under one orchestrator. */
function fanOut(): LensModel {
  const team: Array<[string, string, string, string]> = [
    ["b0", "builder", "working", "hands_off_to"],
    ["b1", "builder", "quiet", "hands_off_to"],
    ["b2", "builder", "quiet", "hands_off_to"],
    ["v3", "verifier", "waiting", "verifies"],
    ["r4", "reviewer", "quiet", "reviews"],
    ["m5", "merger", "quiet", "merges"],
  ];
  const sessions = [session("o", { role: "orchestrator" }), ...team.map(([id, role, state]) => session(id, { role, state }))];
  const runs = sessions.map((s) => run(`r-${s.id}`, s.id));
  const lines = team.map(([to, , , kind]) => ({ from: "o", to, kind }));
  return buildLensModel(parseAgentMap({ sessions, runs, lines, children: [], count: runs.length, truncated: false, viewer: "admin" })!, new Map(), { email: ANA });
}

describe("the place of a trunk label (verifier P1-2)", () => {
  it("never names a wrong branch when one source has trunks of three kinds", () => {
    const g = draw(mixedKinds());
    expect(new Set(trunked(g).map((e) => e.route!.trunk!.key)).size).toBe(3);
    expectLabelPlaces(g);
    // No spot beside the inner trunk: one label for all, true for each, left of every trunk.
    const trunkLabels = trunked(g).filter((e) => e.label);
    expect(trunkLabels.map((e) => e.label!.text)).toEqual(["hands off to ×5, reviews ×4"]);
    const leftmost = Math.min(...trunked(g).map((e) => e.route!.trunk!.x));
    expect(trunkLabels[0].label!.x + trunkLabels[0].label!.w).toBeLessThan(leftmost);
  });

  it("gives each trunk its own label when each has a free spot beside it", () => {
    const g = draw(fleetOf(Array.from({ length: 9 }, (_, i) => ({ id: `l0${i}`, state: "quiet", kind: i % 2 ? "reviews" : "hands_off_to" }))));
    expectLabelPlaces(g);
    expect(trunked(g).flatMap((e) => (e.label ? [e.label.text] : [])).sort()).toEqual(["hands off to ×5", "reviews ×4"]);
  });

  it("draws no trunk label in a fan-out team where other lines hold each spot", () => {
    const g = draw(fanOut());
    expect(trunked(g).map((e) => e.to).sort()).toEqual(["s:b1", "s:b2"]);
    expectLabelPlaces(g);
    expect(trunked(g).filter((e) => e.label)).toEqual([]);
    // The single lines keep their labels, off the trunk.
    expect(labelled(g).map((e) => e.label!.text)).toContain("reviews");
  });

  it("holds each place on a fleet of many teams and both densities", () => {
    for (const unit of [1, 0.875]) {
      for (const size of [30, 100]) expectLabelPlaces(draw(buildLensModel(bigFleet(size), new Map(), { email: ANA }), { unit }));
      for (const model of [mixedKinds(), fanOut(), fleetOf(lanes(12, { kind: "hands_off_to" }))]) expectLabelPlaces(draw(model, { unit }));
    }
  });
});

/** The length that two legs of two lines share, along one straight run. */
function shared(a: { a: Pt; b: Pt }, b: { a: Pt; b: Pt }): number {
  for (const [along, across] of [["x", "y"], ["y", "x"]] as const) {
    const flat = [a.a, a.b, b.a, b.b].every((p) => Math.abs(p[across] - a.a[across]) < 0.01);
    if (!flat) continue;
    return Math.max(0, Math.min(Math.max(a.a[along], a.b[along]), Math.max(b.a[along], b.b[along])) - Math.max(Math.min(a.a[along], a.b[along]), Math.min(b.a[along], b.b[along])));
  }
  return 0;
}

describe("the shared run of a trunk draws once (verifier P2-1)", () => {
  it("lets no two resting branches stack, past the corner where the run turns down", () => {
    for (const model of [fleetOf(lanes(12)), fleetOf([...lanes(2), ...lanes(2, { state: "working" }, 2), ...lanes(5, {}, 4)]), mixedKinds()]) {
      const g = draw(model);
      const keys = new Set(trunked(g).map((e) => e.route!.trunk!.key));
      for (const key of keys) {
        const list = trunked(g).filter((e) => e.route!.trunk!.key === key);
        const drawn = list.flatMap((e) => routeRuns(e.route!.trunk!.draw!, e.id));
        for (const p of drawn) {
          for (const q of drawn) {
            if (p.group < q.group) expect(shared(p, q), `${p.group} and ${q.group}`).toBeLessThanOrEqual(2 * ROUTE.radius);
          }
        }
        // Together the resting parts draw the whole path of each branch.
        for (const e of list) {
          for (const { a, b } of routeRuns(e.route!.points, e.id)) {
            for (let f = 0; f <= 1; f += 0.05) {
              const at = { x: a.x + (b.x - a.x) * f, y: a.y + (b.y - a.y) * f };
              const on = drawn.some((s) => at.x >= Math.min(s.a.x, s.b.x) - 0.5 && at.x <= Math.max(s.a.x, s.b.x) + 0.5 && at.y >= Math.min(s.a.y, s.b.y) - 0.5 && at.y <= Math.max(s.a.y, s.b.y) + 0.5);
              expect(on, `${e.id} at ${at.x},${at.y}`).toBe(true);
            }
          }
        }
      }
    }
  });

  it("draws the part at rest, and the whole path when the line is lit", () => {
    const g = draw(fleetOf(lanes(6)));
    const edge = trunked(g).find((e) => e.route!.trunk!.draw!.length === 2)!;
    const points = (lit: ReadonlySet<string> | null) => (flowEdges(g, lit).find((f) => f.id === edge.id)!.data as { points: Pt[] }).points;
    expect(points(null)).toBe(edge.route!.trunk!.draw);
    expect(points(new Set(["s:o"]))).toBe(edge.route!.trunk!.draw);
    expect(points(new Set(["s:o", edge.to]))).toBe(edge.route!.points);
  });
});

describe("a woken lane keeps clear of the trunk (verifier P3)", () => {
  it("runs its upright at least the berth to the left of the trunk", () => {
    const g = draw(fleetOf([...lanes(2), ...lanes(1, { state: "working" }, 2), ...lanes(5, {}, 3)]));
    const x = trunked(g)[0].route!.trunk!.x;
    const woken = g.edges.find((e) => e.to === "s:l02" && e.from === "s:o")!;
    const uprights = routeRuns(woken.route!.points, "w").filter((r) => Math.abs(r.a.x - r.b.x) < 0.01);
    expect(uprights.length).toBeGreaterThan(0);
    for (const r of uprights) expect(x - r.a.x).toBeGreaterThanOrEqual(TRUNK_BERTH);
    expectClean(g);
  });
});

describe("the leftovers of AMR-5", () => {
  const model = fleetOf(lanes(2));
  const view = { mode: "active" as const, find: "", selected: null, nameOf: (e: string) => e };
  const quiet = model.sessions.filter((s) => s.id !== "o");

  it("names each view that draws no map, so it sets no first-map measure", () => {
    expect(blankCanvas([], view)).toBe("empty");
    expect(blankCanvas(quiet, view)).toBe("idle");
    expect(blankCanvas(model.sessions, { ...view, find: "no such name" })).toBe("no-match");
    expect(blankCanvas(model.sessions, view)).toBeNull();
    expect(blankCanvas(quiet, { ...view, mode: "all" })).toBeNull();
    expect(blankCanvas(quiet, { ...view, selected: "l00" })).toBeNull();
    expect(blankCanvas(quiet, { ...view, find: "l00" })).toBeNull();
    const source = readFileSync(new URL("./AgentLenses.tsx", import.meta.url), "utf-8");
    expect(source).toContain("model.sessions.length > 0 && blank === null;");
    expect(source).toContain("useMapTiming(drawn, map);");
  });

  it("centres each request once, also after the map mounts again", () => {
    const g = draw(model);
    const asked = { id: "s:l00", n: 1 };
    expect(focusTarget(g, asked)?.id).toBe("s:l00");
    // A card that does not draw yet keeps the request.
    expect(focusTarget({ nodes: [] }, asked)).toBeNull();
    expect(focusTarget(g, asked)?.id).toBe("s:l00");
    markCentred(asked);
    // A new mount reads the same request object, and moves nothing.
    expect(focusTarget(g, asked)).toBeNull();
    // A new request for the same card centres it again.
    expect(focusTarget(g, { id: "s:l00", n: 2 })?.id).toBe("s:l00");
    expect(focusTarget(g, null)).toBeNull();
  });

  it("says the state in the foot of an orchestrator that waits on nothing", () => {
    const foot = (state: string) => {
      const out = card(byId(draw(fleetOf(lanes(2), { state })), "s:o"));
      return text(out.slice(out.indexOf("data-agent-card-foot")));
    };
    expect(foot("working")).toContain("Working");
    expect(foot("quiet")).toContain("Idle");
    // A wait keeps its own fact, and the state shows once.
    expect(foot("waiting").match(/Waiting/g)).toHaveLength(1);
  });

  it("keeps the chevron room on the name only, so the count line of a person has the full width", () => {
    const g = draw(model);
    const out = card(byId(g, `p:${ANA}`));
    expect(out).toMatch(/class="truncate pr-6 font-semibold/);
    expect(out).toContain('<span class="flex min-w-0 items-center gap-2">');
    expect(out).toContain('title="3 agents · 1 active"');
  });
});
