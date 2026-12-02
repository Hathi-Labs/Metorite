/**
 * The calm Agents map (WS-MCP AMR-5c, task 4162, `agent_coordination.md`
 * §3.12.8). A working card of the map takes a still border in the working
 * accent, and a working card says "Working" in line 1. And the small
 * leftovers of AMR-5. Item 2, one trunk for idle lanes, is not built.
 */
import { readFileSync } from "node:fs";
import { createElement } from "react";
import { renderToStaticMarkup } from "react-dom/server";
import { describe, expect, it } from "vitest";
import { ReactFlowProvider } from "@xyflow/react";

import { TOKEN_FLOW_THROUGH } from "@/app/workflows/lib/canvasLook";
import { AGENT_MARKS, AGENT_WORKING_BORDER } from "@/lib/statusAccent";

import { batonBoard } from "../lib/agentBaton";
import { type Graph, type GraphNode, type GraphOptions, layoutGraph } from "../lib/agentGraph";
import { LENS_STATES, type LensModel, buildLensModel, lensEdge, lensIcon, mapEdge } from "../lib/agentLenses";
import { run, session } from "../lib/agentLensesFixtures";
import { parseAgentMap } from "../lib/agentMap";
import { NEW_VIEW, blankCanvas } from "../lib/agentScale";
import { OPEN_TREE } from "../lib/agentTree";
import { GraphCard, Legend, focusTarget, markCentred } from "./AgentGraphLens";
import { SessionCard, ZOOM_CUE_SIZE } from "./AgentSessionCard";

const NOW = Date.parse("2026-11-26T12:00:00Z");
const ANA = "ana@x.test";

interface Lane {
  id: string;
  state?: string;
  kind?: string;
  role?: string | null;
}
const lanes = (n: number, over: Partial<Lane> = {}, from = 0): Lane[] =>
  Array.from({ length: n }, (_, i) => ({ id: `l${String(from + i).padStart(2, "0")}`, state: "quiet", ...over }));

/** One orchestrator `o` that dispatched its lanes. */
function fleetOf(list: Lane[], more: Record<string, unknown> = {}): LensModel {
  const sessions = [
    session("o", { role: "orchestrator", ...more }),
    ...list.map((l) => session(l.id, { state: l.state ?? "quiet", role: l.role === undefined ? "builder" : l.role })),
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
  const headOf = (html: string) => text(html.slice(0, html.indexOf("data-agent-card-foot")));
  const footOf = (html: string) => text(html.slice(html.indexOf("data-agent-card-foot")));
  /** The head word of a map card: its text, and the classes that keep it whole. */
  const headAge = (html: string) => /<span class="([^"]*)" data-agent-head-age="(\w+)"(?: title="[^"]*")?>([^<]*)<\/span>/.exec(html);

  it("says Working beside the age in line 1 of a working agent card, whole, and the name cuts first", () => {
    const out = cardOf(0);
    const at = headAge(out)!;
    expect(at[3]).toMatch(/^Working · \S/);
    expect(at[1].split(" ")).toEqual(expect.arrayContaining(["shrink-0", "whitespace-nowrap", "ml-auto"]));
    expect(out).toContain('<span class="min-w-0 truncate text-sm font-semibold">l00</span>');
    expect(out.indexOf("l00</span>")).toBeLessThan(out.indexOf("data-agent-head-age"));
    // The word shows once as text, and not in the foot.
    expect(text(out).match(/Working/g)).toHaveLength(1);
    expect(footOf(out)).not.toContain("Working");
  });

  it("says Working in line 1 of a working orchestrator card too", () => {
    const orch = card(byId(draw(fleetOf(lanes(2))), "s:o"));
    // The narrow card: the word only, so the name keeps the width that it has beside an age.
    expect(headAge(orch)![3]).toBe("Working");
    expect(orch).toMatch(/data-agent-head-age="working" title="Working · \S/);
    expect(headAge(orch)![1].split(" ")).toEqual(expect.arrayContaining(["shrink-0", "whitespace-nowrap"]));
    expect(footOf(orch)).not.toContain("Working");
    // Under 60 % zoom line 1 holds the name only.
    expect(headAge(card(byId(draw(fleetOf(lanes(2))), "s:o"), { namesOnly: true }))).toBeNull();
  });

  it("gives a card that does not work only its age in line 1", () => {
    for (const i of [1, 2, 3]) expect(headOf(cardOf(i)), `${i}`).not.toContain("Working");
    const idle = card(byId(draw(fleetOf(lanes(2))), "s:l00"));
    expect(headAge(idle)![3]).not.toContain("Working");
  });

  it("keeps the foot as main draws it: the fact, the whole role chip, no state pill for working", () => {
    states.slice(1).forEach(([, word], i) => expect(footOf(cardOf(i + 1)), word).toContain(word));
    for (const i of [0, 1, 2, 3]) expect(cardOf(i), `${i}`).toContain('<span class="flex h-5 min-w-0 flex-1 basis-14 items-center" data-agent-role="builder">');
    expect(cardOf(0)).not.toContain('data-agent-lens-state="working"');
    expect(card(byId(draw(fleetOf(lanes(2))), "s:l00"))).not.toContain("data-agent-lens-state");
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

  it("draws the foot of an orchestrator as main does: the fact and the role chip, no state pill", () => {
    const foot = (state: string) => {
      const out = card(byId(draw(fleetOf(lanes(2), { state })), "s:o"));
      return text(out.slice(out.indexOf("data-agent-card-foot")));
    };
    for (const state of ["quiet", "working"]) {
      expect(foot(state), state).toContain("Orchestrator");
      expect(foot(state), state).not.toMatch(/Idle|Working/);
    }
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
