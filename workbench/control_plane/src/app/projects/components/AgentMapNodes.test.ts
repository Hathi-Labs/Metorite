/**
 * The node cards of the map (WS-MCP AMR-5). A server render draws no node of
 * `@xyflow/react`, so these tests render each card by itself.
 */
import { type ReactElement, createElement } from "react";
import { renderToStaticMarkup } from "react-dom/server";
import { describe, expect, it, vi } from "vitest";

import { type AgentMachine, MACHINE_NOT_REPORTED, limitsOfSessions, machineOfSession, machineRows, parseAgentMachines, roomRowWords } from "../lib/agentMachines";
import { accentForHue } from "@/lib/statusAccent";
import { type GraphNode, layoutGraph } from "../lib/agentGraph";
import { type LensSession, buildLensModel } from "../lib/agentLenses";
import { mapOf, run, session, splitFleet } from "../lib/agentLensesFixtures";
import { MACHINE_LIMIT_H, NODE_H, type MapSession, agentMapOutline, layoutAgentMap, machineLimitsHeight } from "../lib/agentMap";
import { pausedLimitOf } from "../lib/agentRuns";
import { AgentMapView, MapNodeCard } from "./AgentMapView";
import { SessionCard } from "./AgentSessionCard";
import { ReactFlowProvider } from "@xyflow/react";
import { batonBoard } from "../lib/agentBaton";
import { programStrip } from "../lib/agentProgram";
import { NEW_VIEW, foldView } from "../lib/agentScale";
import { AgentDetails, TEAM_TERM, machineNodeSelection, machineSelection, selectionNodeId, selectionNodeIds, selectionTitle } from "./AgentDetails";
import { AgentsOutline, laneOfWords } from "./AgentsOutline";
import { DownShort, MACHINE_CHIP_CLASS, MACHINE_CHIP_WARN, MachineChip, MachineChipFace, MachineRecords, WORK_LINE_CLASS, machineChipLabel } from "./AgentSessionCard";
import { CARD_FIT, CHEVRON_TIP, GraphCard, HEAD_TEAM_CHIP_CLASS, NODE_MOVE, ROLLUP_FIT, Rollup, cardNeeds, isDimmed, readingOrder } from "./AgentGraphLens";
import { ROW_FIT, rowSquares } from "./AgentSquares";
import { topologyChip } from "../lib/agentTeams";
import { GRAPH_H, GRAPH_W, labelWidth } from "../lib/agentGraph";
import { FOLDED_TREE, NO_MACHINE_HINT, NO_MACHINE_WORD, noMachineHint, OPEN_TREE, foldsToLevel, machineChipTone, machineNodeId, subsNodeId, toggleFold, wholeTree } from "../lib/agentTree";
import { DEFAULT_BY_MACHINE } from "../lib/agentMapLayout";

const NOW = Date.parse("2026-11-26T12:00:00Z");
const model = buildLensModel(splitFleet(), new Map(), { email: "ana@x.test" });
const graph = layoutGraph(model, { ...NEW_VIEW, mode: "active", person: "", find: "", pin: null, unit: 1, nameOf: (e) => e });
const byId = (id: string) => graph.nodes.find((n) => n.id === id)!;
type Data = Parameters<typeof GraphCard>[0]["data"];
const data = (node: GraphNode, over: Partial<Data> = {}) =>
  ({
    node, selected: false, dim: false, nowMs: NOW, nameOf: (e: string) => e, subsOpen: false, namesOnly: false,
    onPick: () => {}, onFold: () => {}, onHover: () => {}, onToggleSubs: () => {}, onRest: () => {},
    onBucket: () => {}, onPickSession: () => {}, onPickId: () => {}, ...over,
  }) as unknown as Data;
const draw = (id: string, over: Partial<Data> = {}) =>
  renderToStaticMarkup(createElement(GraphCard, { data: data(byId(id), over) }));
const text = (html: string) => html.replace(/<[^>]*>/g, " ").replace(/\s+/g, " ");

describe("the node cards of the map", () => {
  it("says the totals of the scope on the root", () => {
    const out = text(draw("root"));
    for (const part of ["Everyone", "64 agents · 4 active", "0 subagents"]) expect(out).toContain(part);
  });
  it("opens the details from the root, as from any node", () => {
    expect(draw("root")).toMatch(/role="button"[^>]*aria-label="Everyone\. 64 agents · 4 active\./);
    const details = renderToStaticMarkup(
      createElement(AgentDetails, {
        model, selection: { kind: "root", person: "" }, onSelect: () => {}, onOpenTask: () => {}, nameOf: (e: string) => e, nowMs: NOW,
      }),
    );
    expect(details).toContain('data-agent-details="root"');
  });
  it("draws untrusted names as text on each card", () => {
    const evil = splitFleet();
    evil.sessions[0].name = "<img src=x onerror=1>";
    const g = layoutGraph(buildLensModel(evil), {
      ...NEW_VIEW, mode: "active", person: "", find: "", pin: null, unit: 1, nameOf: () => "<img src=y>",
    });
    const out = g.nodes
      .map((node) => renderToStaticMarkup(createElement(GraphCard, { data: data(node, { nameOf: () => "<img src=y>" }) })))
      .join("");
    expect(out).toContain("&lt;img src=x");
    expect(out).not.toMatch(/<img src=[xy]/);
  });
  it("draws a folded person as a card with counts and squares", () => {
    const out = draw("p:ben@x.test");
    expect(out).toContain('data-agent-graph-person="folded"');
    expect(out).toContain("data-agent-squares");
    expect(text(out)).toContain("17 agents · 0 active");
    expect(text(out)).toContain("17 idle or done");
    expect(out).toContain('aria-label="Unfold ben@x.test"');
  });
  it("draws an open person with its counts and a chevron that folds", () => {
    const out = draw("p:ana@x.test");
    expect(out).toContain('data-agent-graph-person="open"');
    expect(out).not.toContain("data-agent-squares");
    expect(text(out)).toContain("47 agents · 4 active");
    expect(out).toContain('aria-label="Fold ana@x.test"');
  });
  it("draws the idle or done node", () => {
    expect(text(draw("r:ana@x.test"))).toContain("43 idle or done Show");
  });
  it("writes the wait as a fact of the card (G1, G2)", () => {
    expect(text(draw("s:lane-2"))).toContain("Waiting · CI · 4 min");
  });
  it("writes the task, the age and the wait on an orchestrator card too (G1, G2)", () => {
    const waits = splitFleet();
    waits.sessions[0] = { ...waits.sessions[0], state: "waiting", host: "metorite-home" };
    waits.runs[0] = { ...waits.runs[0], state: "waiting", waiting_on: "ci", waiting_until: "2026-11-26T12:25:00Z" };
    const g = layoutGraph(buildLensModel(waits), { ...NEW_VIEW, mode: "active", person: "", find: "", pin: null, unit: 1, nameOf: (e) => e });
    const node = g.nodes.find((n) => n.id === "s:boss")!;
    const seen = text(renderToStaticMarkup(createElement(GraphCard, { data: data(node) })));
    for (const part of ["boss", "5m ago", "#7 Task of boss", "metorite-home", "Waiting · CI · 25 min"]) expect(seen).toContain(part);
  });
  it("shows the subagent count at the foot of an orchestrator card, and its task while folded", () => {
    const subs = splitFleet();
    subs.sessions[0] = { ...subs.sessions[0], subagents: { total: 7, working: 2, failed: 0, done: 5, names: [] } };
    const g = layoutGraph(buildLensModel(subs), {
      ...foldView(NEW_VIEW, "s:boss", false, "ana@x.test"), mode: "active", person: "", find: "", pin: null, unit: 1, nameOf: (e) => e,
    });
    const node = g.nodes.find((n) => n.id === "s:boss")!;
    const out = renderToStaticMarkup(createElement(GraphCard, { data: data(node) }));
    for (const part of ["7 · 2 working", "#7 Task of boss", "agents folded"]) expect(text(out)).toContain(part);
    expect(out).toContain('data-agent-sub-toggle="boss"');
  });
  it("draws the name, the task, the age and the machine, then the count at the foot (G2)", () => {
    const evil = splitFleet();
    evil.sessions[1] = { ...evil.sessions[1], host: "metorite-home", subagents: { total: 7, working: 2, failed: 0, done: 5, names: [] } };
    const g = layoutGraph(buildLensModel(evil), { ...NEW_VIEW, mode: "active", person: "", find: "", pin: null, unit: 1, nameOf: (e) => e });
    const node = g.nodes.find((n) => n.id === "s:lane-1")!;
    const out = renderToStaticMarkup(createElement(GraphCard, { data: data(node) }));
    const seen = text(out);
    const order = ["lane-1", "5m ago", "#7 Task of lane-1", "metorite-home", "7 · 2 working"].map((part) => seen.indexOf(part));
    expect(order.every((i) => i >= 0)).toBe(true);
    expect(order).toEqual([...order].sort((a, b) => a - b));
    expect(out.indexOf("data-agent-card-foot")).toBeLessThan(out.lastIndexOf("data-agent-sub-count"));
  });
  // AMR-22 (task 4781): the sub-agent count was drawn on top of the role pill.
  const footOf = (id: string, index: number, waiting: boolean) => {
    const fleet = splitFleet();
    fleet.sessions[index] = {
      ...fleet.sessions[index], role: "orchestrator", subagents: { total: 21, working: 3, failed: 0, done: 0, names: [] },
      ...(waiting ? { state: "waiting" as const } : {}),
    };
    if (waiting) fleet.runs[index] = { ...fleet.runs[index], state: "waiting", waiting_on: "ci", waiting_until: "2026-11-26T12:46:00Z" };
    const g = layoutGraph(buildLensModel(fleet), { ...NEW_VIEW, mode: "active", person: "", find: "", pin: null, unit: 1, nameOf: (e) => e });
    const out = renderToStaticMarkup(createElement(GraphCard, { data: data(g.nodes.find((n) => n.id === id)!) }));
    return out.slice(out.indexOf("data-agent-card-foot"));
  };
  const countChip = (html: string) => /class="([^"]*)"[^>]*data-agent-sub-count/.exec(html)?.[1] ?? "";

  it("keeps the pills in their own box, before the room of the count (AMR-22)", () => {
    const foot = footOf("s:lane-1", 1, true);
    const pills = foot.indexOf("data-agent-foot-pills");
    expect(pills).toBeGreaterThan(-1);
    expect(foot.indexOf('title="Waiting · CI · 46 min"')).toBeGreaterThan(pills);
    expect(foot.indexOf('title="Role: Orchestrator"')).toBeGreaterThan(pills);
    // The role chip gives way first: under 3.5rem it goes to the hidden second line.
    expect(foot).toContain('class="flex h-5 min-w-0 flex-1 basis-14 items-center" data-agent-role="orchestrator"');
  });
  it("gives the count button and its room one width: no percent cap on either (AMR-22)", () => {
    for (const [id, index] of [["s:lane-1", 1], ["s:boss", 0]] as const) {
      for (const waiting of [true, false]) {
        const room = footOf(id, index, waiting);
        const classes = /<span[^>]*class="([^"]*invisible[^"]*)"/.exec(room)?.[1] ?? countChip(room);
        expect(classes, id).toContain("invisible");
        expect(classes, id).not.toContain("max-w-");
        const button = new RegExp('class="([^"]*absolute[^"]*)"[^>]*data-agent-sub-toggle').exec(room);
        if (button) expect(button[1], id).not.toContain("max-w-[");
      }
    }
  });
  it("takes the narrow count beside a wait pill, with the words in the title (AMR-22)", () => {
    for (const [id, index] of [["s:lane-1", 1], ["s:boss", 0]] as const) {
      const waits = footOf(id, index, true);
      expect(waits, id).toContain('data-agent-down-short="narrow"');
      expect(text(`<${waits}`), id).not.toContain("21 · 3 working");
      expect(waits, id).toContain("3 working");
      const free = footOf(id, index, false);
      expect(free, id).not.toContain('data-agent-down-short="narrow"');
      expect(text(`<${free}`), id).toContain("21 · 3 working");
    }
  });
  it("takes the narrow count on a head card with a failed sub-agent (AMR-22)", () => {
    const fleet = splitFleet();
    fleet.sessions[0] = { ...fleet.sessions[0], subagents: { total: 128, working: 100, failed: 12, done: 0, names: [] } };
    const g = layoutGraph(buildLensModel(fleet), { ...NEW_VIEW, mode: "active", person: "", find: "", pin: null, unit: 1, nameOf: (e) => e });
    const out = renderToStaticMarkup(createElement(GraphCard, { data: data(g.nodes.find((n) => n.id === "s:boss")!) }));
    expect(out).toContain('data-agent-down-short="narrow"');
    expect(out).toContain('data-agent-sub-failed=""');
    expect(out).toContain("100 working");
  });
  it("takes the narrow count on a paused card, so the Paused chip keeps its room (AMR-22 and LIMIT-1c)", () => {
    const fleet = splitFleet();
    fleet.sessions[0] = { ...fleet.sessions[0], paused_limit: "usage_limit", subagents: { total: 128, working: 100, failed: 0, done: 0, names: [] } };
    const g = layoutGraph(buildLensModel(fleet), { ...NEW_VIEW, mode: "active", person: "", find: "", pin: null, unit: 1, nameOf: (e) => e });
    const out = renderToStaticMarkup(createElement(GraphCard, { data: data(g.nodes.find((n) => n.id === "s:boss")!) }));
    expect(out).toContain('data-agent-paused="usage_limit"');
    expect(out).toContain('data-agent-down-short="narrow"');
    // The numbers stay those of the full form, and the title keeps every word.
    expect(out).toContain("100 working");
    // A card that is not paused, with the same count and no wait pill, keeps the wide form.
    fleet.sessions[0] = { ...fleet.sessions[0], paused_limit: undefined };
    const free = layoutGraph(buildLensModel(fleet), { ...NEW_VIEW, mode: "active", person: "", find: "", pin: null, unit: 1, nameOf: (e) => e });
    expect(renderToStaticMarkup(createElement(GraphCard, { data: data(free.nodes.find((n) => n.id === "s:boss")!) }))).not.toContain('data-agent-down-short="narrow"');
  });
  it("shows the same job numbers in the narrow count as in the full one (AMR-22)", () => {
    type Card = Parameters<typeof DownShort>[0]["session"];
    const card = (subs: number, total: number, working: number, failed: number) =>
      ({ subs: { total: subs, working: 0, failed: 0, done: subs }, jobs: { total, working, failed }, jobRows: [] }) as unknown as Card;
    const drawn = (session: Card, short: boolean) => renderToStaticMarkup(createElement(DownShort, { session, short }));
    // Open jobs, not the total: 9 jobs with 2 open read "2".
    for (const short of [false, true]) {
      expect(text(drawn(card(0, 9, 2, 0), short)).trim(), `open ${short}`).toBe("2");
      expect(text(drawn(card(0, 22, 1, 1), short)).trim(), `mix ${short}`).toBe("1 1");
    }
    // A failed job never joins the failed sub-agents.
    const out = drawn(card(1, 5, 0, 5), true);
    expect(out).not.toContain("data-agent-sub-failed");
    expect(out).toContain("data-agent-job-failed");
  });
  // AMR-5d (task 4651): the stress heads of the screen checks of AMR-20d and AMR-5c. The count button drew over
  // "Waiting · Deploy" and "Orchestrator", and the role chip passed the card edge. The browser check measures the
  // pixels. This test pins the parts that keep them apart: the pills in their box, then a room as wide as the button.
  const stressHead = (state: "waiting" | "waiting_on_person", total: number, working: number) => {
    const fleet = splitFleet();
    fleet.sessions[0] = { ...fleet.sessions[0], state, role: "orchestrator", subagents: { total, working, failed: 0, done: total - working, names: [] } };
    fleet.runs[0] =
      state === "waiting"
        ? { ...fleet.runs[0], state: "waiting", waiting_on: "deploy", waiting_until: null }
        : { ...fleet.runs[0], state: "awaiting" };
    // Ana looks, so her own head that asks reads "Needs you".
    const g = layoutGraph(buildLensModel(fleet, new Map(), { email: "ana@x.test" }), { ...NEW_VIEW, mode: "active", person: "", find: "", pin: null, unit: 1, nameOf: (e) => e });
    return renderToStaticMarkup(createElement(GraphCard, { data: data(g.nodes.find((n) => n.id === "s:boss")!) }));
  };
  for (const [name, state, total, working, fact] of [
    ["a head that waits on a release, with a role chip and 21 sub-agents", "waiting", 21, 3, "Waiting · Deploy"],
    ["a head that needs you, with a role chip and 3 sub-agents", "waiting_on_person", 3, 3, "Needs you"],
  ] as const) {
    it(`keeps the count button off the foot text of ${name} (AMR-5d)`, () => {
      const out = stressHead(state, total, working);
      const foot = out.slice(out.indexOf("data-agent-card-foot"), out.indexOf("data-agent-sub-toggle"));
      const pills = foot.slice(foot.indexOf("data-agent-foot-pills"));
      // The fact and the role chip stand in the pill box, in that order.
      expect(pills.indexOf(`title="${fact}"`)).toBeGreaterThan(-1);
      expect(pills.indexOf('data-agent-role="orchestrator"')).toBeGreaterThan(pills.indexOf(`title="${fact}"`));
      // The role chip leaves the line before it passes the room of the count, so it never passes the card edge.
      expect(pills).toContain('class="flex h-5 min-w-0 flex-1 basis-14 items-center" data-agent-role="orchestrator"');
      // After the pills, the hidden room of the count holds the line end. It draws what the button draws.
      const room = /<span aria-hidden="true" class="([^"]*\binvisible\b[^"]*)">/.exec(foot);
      expect(room, "the room of the count").not.toBeNull();
      expect(room!.index).toBeGreaterThan(foot.indexOf('data-agent-role="orchestrator"'));
      expect(room![1]).toContain("ml-auto");
      const button = out.slice(out.indexOf("data-agent-sub-toggle"));
      const shortOf = (html: string) => text(`<span ${html.slice(html.indexOf("data-agent-down-short"))}`).trim().split(" ")[0];
      expect(foot.slice(room!.index)).toContain('data-agent-down-short="narrow"');
      expect(button).toContain('data-agent-down-short="narrow"');
      expect(shortOf(foot.slice(room!.index)), "the room and the button say the same count").toBe(shortOf(button));
      expect(shortOf(button)).toBe(String(total));
    });
  }
  it("draws the same icons in the room as in the button, also with jobs only (AMR-22)", () => {
    const fleet = splitFleet();
    for (const index of [0, 1]) {
      fleet.sessions[index] = {
        ...fleet.sessions[index],
        subagents: { total: 0, working: 0, failed: 0, done: 0, names: [] },
        jobs: { total: 22, working: 1, failed: 1 } as never,
      };
    }
    const g = layoutGraph(buildLensModel(fleet), { ...NEW_VIEW, mode: "active", person: "", find: "", pin: null, unit: 1, nameOf: (e) => e });
    for (const id of ["s:boss", "s:lane-1"]) {
      const found = g.nodes.find((n) => n.id === id)! as GraphNode & { session: object };
      // The card gets its button from the job rows of the whole map.
      const jobRows = [{ id: "j", state: "working", jobState: "running", job: "ci", title: "CI", age: 1 }];
      const node = { ...found, subsOpen: false, session: { ...found.session, jobRows } } as unknown as GraphNode;
      const out = renderToStaticMarkup(createElement(GraphCard, { data: data(node) }));
      const icons = (html: string) => html.match(/lucide-[a-z0-9-]+/g) ?? [];
      const room = out.slice(out.indexOf("data-agent-card-foot"), out.indexOf("data-agent-sub-toggle"));
      // The room ends where the card ends. The fold chevron of a head card comes after it.
      const from = room.indexOf("data-agent-down-short");
      const roomIcons = icons(room.slice(from, room.indexOf("</div>", from)));
      const button = out.slice(out.indexOf("data-agent-sub-toggle"));
      const buttonIcons = icons(button.slice(button.indexOf("data-agent-down-short")));
      expect(out, id).toContain("data-agent-sub-toggle");
      expect(buttonIcons.length, id).toBeGreaterThan(0);
      expect(roomIcons, id).toEqual(buttonIcons);
    }
  });
  it("gives the tab stops column by column, from the scope to the agents", () => {
    expect(readingOrder(graph.nodes)[0].id).toBe("root");
    expect(readingOrder(graph.nodes).map((n) => n.x)).toEqual(graph.nodes.map((n) => n.x).sort((a, b) => a - b));
  });
  it("says a state node count once", () => {
    const sessions = model.sessions.filter((s) => s.state === "done");
    const bucket: GraphNode = { id: "k", kind: "bucket", person: "a", state: "done", sessions, next: 0, x: 0, y: 0, w: 1, h: 1 };
    const out = renderToStaticMarkup(createElement(GraphCard, { data: data(bucket) }));
    expect(text(out).match(/\+\d+/g)).toEqual([`+${sessions.length}`]);
  });
  it("moves a node in 200 ms, and not with reduced motion (G4)", () => {
    expect(NODE_MOVE).toContain("duration-200");
    expect(NODE_MOVE).toContain("motion-reduce:transition-none");
  });
  it("gives each node that folds one chevron", () => {
    for (const id of ["root", "p:ana@x.test", "p:ben@x.test", "s:boss"]) {
      expect(draw(id).split("data-agent-chevron").length - 1, id).toBe(1);
    }
  });
  it("sends the click of a state node with its next cards", () => {
    const bucket: GraphNode = {
      id: "k", kind: "bucket", person: "ana@x.test", state: "working", sessions: [], next: 12, x: 0, y: 0, w: 1, h: 1,
    };
    const onBucket = vi.fn();
    const card = GraphCard({ data: data(bucket, { onBucket }) }) as ReactElement<{ onOpen: () => void; word: string }>;
    expect(card.props.word).toBe("+0 working");
    card.props.onOpen();
    expect(onBucket).toHaveBeenCalledWith("ana@x.test", "working", 12);
  });
});

describe("the cards of the whole map with Group by machine (AMR-7, AMR-20)", () => {
  const whole = layoutGraph(
    buildLensModel(
      {
        ...splitFleet(),
        sessions: splitFleet().sessions.map((s, i) => (i < 3 ? { ...s, host: "metorite-home", host_kind: "server" as const, host_source: "reported" as const } : s)),
      },
      new Map(),
      { email: "ana@x.test" },
    ),
    { ...NEW_VIEW, mode: "all", person: "", find: "", pin: null, unit: 1, nameOf: (e) => e, whole: { folds: OPEN_TREE, subs: new Map(), byMachine: true } },
  );
  const machine = whole.nodes.find((n) => n.kind === "machine" && n.label === "metorite-home")!;
  const unnamed = whole.nodes.find((n) => n.kind === "machine" && n.machineKey === "none")!;
  const drawNode = (node: GraphNode, over: Partial<Data> = {}) =>
    renderToStaticMarkup(createElement(GraphCard, { data: data(node, over) }));
  it("draws a machine with its name, its kind icon and its rollup", () => {
    const out = drawNode(machine);
    expect(out).toContain('data-agent-graph-machine="open"');
    expect(text(out)).toContain("metorite-home");
    expect(out).toContain('data-agent-rollup=""');
    expect(out).toMatch(/aria-label="Machine metorite-home, Server, reported\. \d+ agents?/);
    expect(text(drawNode(unnamed))).toContain(NO_MACHINE_WORD);
  });
  it("gives each parent node a chevron, and Shift and a click folds the whole branch", () => {
    const onFold = vi.fn();
    const out = drawNode(machine, { onFold });
    expect(out).toContain("data-agent-chevron");
    expect(out).toContain(`title="${CHEVRON_TIP}"`);
    for (const id of ["root", "p:ana@x.test"]) expect(drawNode(whole.nodes.find((n) => n.id === id)!)).toContain("data-agent-chevron");
  });
  it("hides the rollup line under 60 % zoom, and keeps the name", () => {
    const out = drawNode(machine, { namesOnly: true });
    expect(out).not.toContain("data-agent-rollup");
    expect(text(out)).toContain("metorite-home");
  });
});

describe("a collapsed node of the whole map shows its rollup at every zoom (AMR-7)", () => {
  const m = buildLensModel(
    {
      ...splitFleet(),
      sessions: splitFleet().sessions.map((x, i) =>
        i < 3
          ? { ...x, host: "metorite-home", host_kind: "server" as const, host_source: "reported" as const, subagents: { total: 4, working: 2, failed: 0, done: 2, names: [] } }
          : x,
      ),
    },
    new Map(),
    { email: "ana@x.test" },
  );
  const base = { ...NEW_VIEW, mode: "all" as const, person: "", find: "", pin: null, unit: 1, nameOf: (e: string) => e };
  const collapsed = layoutGraph(m, { ...base, whole: { folds: FOLDED_TREE, subs: new Map() } });
  const draw = (node: GraphNode, namesOnly: boolean) =>
    renderToStaticMarkup(createElement(GraphCard, { data: data(node, { namesOnly }) }));
  const person = collapsed.nodes.find((n) => n.id === "p:ana@x.test")!;
  it("draws the rollup of a collapsed person card, under 60 % zoom too", () => {
    for (const namesOnly of [false, true]) {
      const out = text(draw(person, namesOnly));
      expect(out).toContain("ana@x.test");
      expect(out).toMatch(/\d+ machines? ·/);
      expect(out).toMatch(/\d+ agents/);
    }
    expect(draw(person, true)).toContain('data-agent-rollup="large"');
  });
  it("draws the rollup of a collapsed machine and orchestrator under 60 % zoom", () => {
    const toOrch = layoutGraph(m, { ...base, whole: { folds: foldsToLevel(wholeTree(m, { person: "" }), "orchestrators"), subs: new Map() } });
    const orch = toOrch.nodes.find((n) => n.kind === "orch" && n.folded)!;
    expect(draw(orch, true)).toContain('data-agent-rollup="large"');
    const grouped = wholeTree(m, { person: "", byMachine: true });
    const toMachines = layoutGraph(m, { ...base, whole: { folds: foldsToLevel(grouped, "machines"), subs: new Map(), byMachine: true } });
    const machine = toMachines.nodes.find((n) => n.kind === "machine")!;
    expect(draw(machine, true)).toContain('data-agent-rollup="large"');
    expect(text(draw(machine, true))).toMatch(/\d+ agents?/);
  });
  it("draws the rollup of an agent whose sub-agent rows are folded", () => {
    const tree = wholeTree(m, { person: "" });
    const agentWithSubs = tree.sessions.find((x) => x.subs.total > 0 && x.dispatchers.length > 0)!;
    const folds = toggleFold(OPEN_TREE, tree, subsNodeId(agentWithSubs.id), false);
    const g = layoutGraph(m, { ...base, whole: { folds, subs: new Map() } });
    const card = g.nodes.find((n) => n.id === `s:${agentWithSubs.id}`)!;
    expect(text(draw(card, true))).toContain("4 subagents · 2 working");
  });
});

describe("the large rollup fits its card at the zoom of Fit (AMR-7)", () => {
  // A five-part rollup with two-digit counts: the brief's own example, and worse.
  const parts = ["12 need you", "14 machines", "47 agents", "96 subagents", "31 working"];
  const out = renderToStaticMarkup(createElement(Rollup, { parts, large: true, lines: ROLLUP_FIT.person }));
  it("keeps 'needs you' first, on its own line, in the warning tone, and never clamped", () => {
    const need = out.slice(out.indexOf("data-agent-rollup-need"));
    expect(need.slice(0, need.indexOf("</span>"))).toContain("12 need you");
    expect(out.indexOf("data-agent-rollup-need")).toBeLessThan(out.indexOf("data-agent-rollup-rest"));
    expect(out).toMatch(/data-agent-rollup-need="" class="[^"]*text-warning/);
    expect(out).not.toMatch(/data-agent-rollup-need="" class="[^"]*line-clamp/);
  });
  it("clamps the other parts to the lines that the card holds, with the full text in the title", () => {
    expect(out).toMatch(/data-agent-rollup-rest="" class="[^"]*line-clamp-2/);
    expect(out).toContain('title="12 need you · 14 machines · 47 agents · 96 subagents · 31 working"');
    const orch = renderToStaticMarkup(createElement(Rollup, { parts, large: true, lines: ROLLUP_FIT.orch }));
    expect(orch).toMatch(/data-agent-rollup-rest="" class="[^"]*line-clamp-1/);
  });
  it("fits each card box: the name, the needs-you line and the clamped lines", () => {
    const tall = (rest: number) => ROLLUP_FIT.pad + ROLLUP_FIT.nameLine + (1 + rest) * ROLLUP_FIT.line;
    expect(tall(ROLLUP_FIT.person)).toBeLessThanOrEqual(GRAPH_H.card);
    expect(tall(ROLLUP_FIT.orch)).toBeLessThanOrEqual(GRAPH_H.orch);
  });
  it("draws a person card of the whole map with the clamp", () => {
    const fleetModel = buildLensModel(splitFleet(), new Map(), { email: "ana@x.test" });
    const g = layoutGraph(fleetModel, {
      ...NEW_VIEW, mode: "all", person: "", find: "", pin: null, unit: 1, nameOf: (e) => e,
      whole: { folds: FOLDED_TREE, subs: new Map() },
    });
    const person = g.nodes.find((n) => n.id === "p:ana@x.test")!;
    const html = renderToStaticMarkup(createElement(GraphCard, { data: data(person, { namesOnly: true }) }));
    expect(html).toMatch(/data-agent-rollup-rest="" class="[^"]*line-clamp-2/);
  });
});

describe("the host chip is the machine (AMR-20, task 4374)", () => {
  const m = buildLensModel(
    {
      ...splitFleet(),
      sessions: splitFleet().sessions.map((x, i) =>
        i < 3 ? { ...x, host: "metorite-home", host_kind: "server" as const, host_source: "reported" as const } : x,
      ),
    },
    new Map(),
    { email: "ana@x.test" },
  );
  const base = { ...NEW_VIEW, mode: "all" as const, person: "", find: "", pin: null, unit: 1, nameOf: (e: string) => e };
  const g = layoutGraph(m, { ...base, whole: { folds: OPEN_TREE, subs: new Map() } });
  const named = m.sessions.find((x) => x.host === "metorite-home")!;
  const plain = m.sessions.find((x) => !x.host)!;
  const cardOf = (id: string) => g.nodes.find((n) => n.id === `s:${id}`)!;
  it("draws the machine node by default (AMR-20d), and none with Group by machine off", () => {
    expect(DEFAULT_BY_MACHINE).toBe(true);
    const byDefault = layoutGraph(m, { ...base, whole: { folds: OPEN_TREE, subs: new Map(), byMachine: DEFAULT_BY_MACHINE } });
    const machines = byDefault.nodes.filter((n): n is Extract<GraphNode, { kind: "machine" }> => n.kind === "machine");
    expect(machines.map((n) => n.label)).toEqual(expect.arrayContaining(["metorite-home", NO_MACHINE_WORD]));
    // Off, the host chip alone names the machine.
    expect(g.nodes.some((n) => n.kind === "machine")).toBe(false);
  });
  it("says how to fix 'Machine not named': the node tip and label, the chip tip and the machine card (AMR-20d)", () => {
    const byDefault = layoutGraph(m, { ...base, whole: { folds: OPEN_TREE, subs: new Map(), byMachine: true } });
    const node = (label: string) => byDefault.nodes.find((n) => n.kind === "machine" && n.label === label)!;
    const unnamedNode = node(NO_MACHINE_WORD);
    const none = renderToStaticMarkup(createElement(GraphCard, { data: data(unnamedNode) }));
    const hint = noMachineHint(unnamedNode.kind === "machine" ? unnamedNode.sessions.length : 0);
    expect(none).toContain(`title="${hint}"`);
    expect(none).toMatch(/aria-label="Machine Machine not named\.[^"]* (These agents|This agent) sent no machine name\./);
    // AMR-20d: the name wraps to two lines on its taller node, so it reads whole at Fit.
    expect(none).toMatch(/class="line-clamp-2 min-w-0 leading-tight[^"]*"[^>]*data-agent-machine-name=""/);
    // A named machine gets no hint.
    expect(renderToStaticMarkup(createElement(GraphCard, { data: data(node("metorite-home")) }))).not.toContain(NO_MACHINE_HINT);
    // The host chip of a card with no host.
    const chip = renderToStaticMarkup(createElement(GraphCard, { data: data(cardOf(plain.id), { onMachine: () => {} }) }));
    // AMR-20d: the chip of one card speaks of one agent.
    expect(chip).toContain(`title="${NO_MACHINE_WORD}. ${noMachineHint(1)}"`);
    expect(renderToStaticMarkup(createElement(GraphCard, { data: data(cardOf(named.id)) }))).not.toContain(NO_MACHINE_HINT);
    // The machine card in the dock shows it as text, so a phone reads it with no hover.
    const card = (selection: ReturnType<typeof machineSelection>) =>
      renderToStaticMarkup(createElement(AgentDetails, { model: m, selection, onSelect: () => {}, onOpenTask: () => {}, nameOf: (e: string) => e, nowMs: NOW }));
    const unnamedAll = m.sessions.filter((x) => !x.host).length;
    expect(card(machineSelection(plain))).toContain(`data-agent-machine-hint="">${noMachineHint(unnamedAll)}</p>`);
    expect(card(machineSelection(named))).not.toContain(NO_MACHINE_HINT);
  });
  it("shows the host and the kind icon on the chip, and 'Machine not named' with no host", () => {
    const out = renderToStaticMarkup(createElement(GraphCard, { data: data(cardOf(named.id), { onMachine: () => {} }) }));
    expect(out).toMatch(/<button[^>]*aria-label="Open the machine metorite-home"[^>]*data-agent-machine="host\|metorite-home"|<button[^>]*data-agent-machine="host\|metorite-home"[^>]*aria-label="Open the machine metorite-home"/);
    expect(out).toContain("lucide-server");
    const none = renderToStaticMarkup(createElement(GraphCard, { data: data(cardOf(plain.id), { onMachine: () => {} }) }));
    expect(text(none)).toContain(NO_MACHINE_WORD);
    expect(none).toContain(`aria-label="${machineChipLabel(NO_MACHINE_WORD)}"`);
    // With no handler, the chip is no button.
    const still = renderToStaticMarkup(createElement(GraphCard, { data: data(cardOf(named.id)) }));
    expect(still).not.toContain("Open the machine");
    expect(still).toContain('data-agent-machine="host|metorite-home"');
  });
  it("opens the machine card with a click on the chip, and never the card under it", () => {
    const onOpen = vi.fn();
    const chip = MachineChipFace({ session: named, onOpen }) as ReactElement<{ onClick: (e: { stopPropagation: () => void }) => void }>;
    const stop = vi.fn();
    chip.props.onClick({ stopPropagation: stop });
    expect(onOpen).toHaveBeenCalledTimes(1);
    expect(stop).toHaveBeenCalledTimes(1);
    // The card hands its own session to the action of the map.
    const onMachine = vi.fn();
    const card = GraphCard({ data: data(cardOf(named.id), { onMachine }) }) as ReactElement<{ children: ReactElement<{ onMachine: () => void }>[] }>;
    const sessionCard = (Array.isArray(card.props.children) ? card.props.children : [card.props.children])[0];
    sessionCard.props.onMachine();
    expect(onMachine).toHaveBeenCalledWith(named);
  });
  it("draws the machine card in the dock: the host, the kind, the source, the live sessions and no made-up health", () => {
    const selection = machineSelection(named);
    expect(selection).toEqual({ kind: "machine", key: "host|metorite-home", from: named.id });
    expect(selectionTitle(m, selection, (e) => e)).toBe("metorite-home");
    // The ring follows the dock: no card lights for a machine (review P3).
    expect(selectionNodeId(selection)).toBeNull();
    const out = renderToStaticMarkup(
      createElement(AgentDetails, { model: m, selection, onSelect: () => {}, onOpenTask: () => {}, nameOf: (e: string) => e, nowMs: NOW }),
    );
    expect(out).toContain('data-agent-details="machine"');
    for (const part of ["metorite-home", "Server", "Reported by the agent", "Health", "Not reported", "Live sessions on this machine"]) {
      expect(text(out)).toContain(part);
    }
    // A machine with no name opens too, under "Machine not named".
    expect(selectionTitle(m, machineSelection(plain), (e) => e)).toBe(NO_MACHINE_WORD);
    // A machine that left the map closes its card.
    expect(selectionTitle(m, { kind: "machine", key: "cloud|gone|reported", from: "x" }, (e) => e)).toBeNull();
  });
});

describe("the host chip shows its whole text when the row has room (AMR-20 review P2-1)", () => {
  it("takes the width of its text up to 75 % of the row, and the work line gives way first", () => {
    expect(MACHINE_CHIP_CLASS).toContain("max-w-[75%]");
    expect(MACHINE_CHIP_CLASS).not.toContain("max-w-[50%]");
    expect(MACHINE_CHIP_CLASS).not.toContain("shrink-0");
    expect(MACHINE_CHIP_CLASS).toContain("min-w-0");
    // The work line starts at no width, so it takes only the room the chip leaves.
    expect(WORK_LINE_CLASS).toContain("basis-0");
    expect(WORK_LINE_CLASS).toContain("flex-1");
    expect(WORK_LINE_CLASS).toContain("truncate");
  });
  it("fits 'Machine not named' and a host of 20 letters in the narrowest card with no cut", () => {
    // The text width (6.2 units a letter at 11 px, as the line labels), the icon, its gap and the padding.
    const chipWidth = (label: string) => labelWidth(label) - 10 + 11 + 2 + 8;
    // The inner width of a card: its width less the padding of the face (px-2.5 on each side).
    for (const w of [GRAPH_W.orch, GRAPH_W.session]) {
      const room = 0.75 * (w - 20);
      expect(chipWidth(NO_MACHINE_WORD), String(w)).toBeLessThanOrEqual(room);
      expect(chipWidth("metorite-home-server"), String(w)).toBeLessThanOrEqual(room);
    }
  });
  it("draws the chip and the work line with these classes, title and name kept", () => {
    const m = buildLensModel(splitFleet(), new Map(), { email: "ana@x.test" });
    const plain = m.sessions.find((x) => !x.host)!;
    const out = renderToStaticMarkup(createElement(MachineChip, { session: plain, onOpen: () => {} }));
    expect(out).toContain("max-w-[75%]");
    // AMR-20d: the tip keeps the whole name, then says how to fix it.
    expect(out).toContain(`title="${NO_MACHINE_WORD}. ${noMachineHint(1)}"`);
    expect(out).toContain(`aria-label="${machineChipLabel(NO_MACHINE_WORD)}"`);
  });
});

// AMR-22 (task 4781): the person card of the map was cut. The squares wrapped to a second row, and the foot ran past the edge.
describe("a folded person card keeps all its words inside its box (AMR-22)", () => {
  const DENSITIES = [0.92, 1, 1.08];
  /** The room of one row of squares, in px, less what the "+N" needs. */
  const inner = (u: number) => GRAPH_W.person * u - ROW_FIT.border - ROW_FIT.inset * u;

  it("draws one row of squares that never wraps, and a bounded number of them", () => {
    for (const u of DENSITIES) {
      const step = (ROW_FIT.side + ROW_FIT.gap) * u;
      for (const total of [1, 5, 15, 16, 20, 28, 120, 1000]) {
        const n = rowSquares(total, GRAPH_W.person * u, u);
        expect(n, `${total} at ${u}`).toBeLessThanOrEqual(total);
        // The squares, then the room of "+N" when some are left out, fit in one row.
        const rest = total > n ? ROW_FIT.plus + ROW_FIT.digit * String(total).length : 0;
        expect(n * step - ROW_FIT.gap * u + rest, `${total} at ${u}`).toBeLessThanOrEqual(inner(u));
      }
      // Few agents show them all. Many show at most one row, and never 28 as before.
      expect(rowSquares(1, GRAPH_W.person * u, u)).toBe(1);
      expect(rowSquares(120, GRAPH_W.person * u, u)).toBeLessThan(15);
      expect(rowSquares(120, GRAPH_W.person * u, u)).toBeGreaterThan(8);
    }
  });
  it("draws that row with no wrap and a '+N' for the rest, for 1, 20 and 120 agents", () => {
    const fleet = (n: number) => {
      const f = splitFleet();
      f.sessions = Array.from({ length: n }, (_, i) => ({ ...f.sessions[0], id: `m${i}`, name: `m${i}`, person: "ana@x.test", state: "waiting" as const }));
      f.runs = [];
      return f;
    };
    for (const n of [1, 20, 120]) {
      const g = layoutGraph(buildLensModel(fleet(n), new Map(), { email: "ana@x.test" }), {
        ...NEW_VIEW, mode: "all", person: "", find: "", pin: null, unit: 1, nameOf: (e) => e, whole: { folds: FOLDED_TREE, subs: new Map() },
      });
      const html = renderToStaticMarkup(createElement(GraphCard, { data: data(g.nodes.find((x) => x.id === "p:ana@x.test")!) }));
      const shown = (html.match(/data-agent-square="/g) ?? []).length;
      expect(shown, String(n)).toBe(rowSquares(n, GRAPH_W.person, 1));
      expect(html, String(n)).toMatch(/class="[^"]*flex-nowrap[^"]*" data-agent-squares=""/);
      expect(html, String(n)).not.toMatch(/class="[^"]*flex-wrap[^"]*" data-agent-squares=""/);
      if (n > shown) expect(text(html), String(n)).toContain(`+${n - shown}`);
      else expect(html).not.toContain("data-agent-squares-more");
    }
  });
  it("says at its foot only what the lines above leave out, with the full words in the title", () => {
    const m = buildLensModel(
      {
        ...splitFleet(),
        sessions: splitFleet().sessions.map((x, i) =>
          i < 3 ? { ...x, host: "metorite-home", host_kind: "server" as const, host_source: "reported" as const, subagents: { total: 120, working: 2, failed: 0, done: 118, names: [] } } : x,
        ),
      },
      new Map(),
      { email: "ana@x.test" },
    );
    const g = layoutGraph(m, { ...NEW_VIEW, mode: "all", person: "", find: "", pin: null, unit: 1, nameOf: (e) => e, whole: { folds: FOLDED_TREE, subs: new Map() } });
    const html = renderToStaticMarkup(createElement(GraphCard, { data: data(g.nodes.find((x) => x.id === "p:ana@x.test")!) }));
    const foot = /data-agent-rollup="" title="([^"]*)"[^>]*>([\s\S]*?)<\/div>/.exec(html);
    expect(foot).not.toBeNull();
    // The agents, who works and who needs you are on the lines above: the foot holds the machines and the sub-agents.
    expect(text(foot![2])).toMatch(/^\s*1 machine · 360 subagents\s*$/);
    expect(foot![1]).toMatch(/^1 machine · 47 agents · 360 subagents · 2 working/);
    expect(text(html)).toContain("47 agents · 4 active");
  });
  it("gives a folded person card the height of its worst case, at every density", () => {
    expect(CARD_FIT.countLines).toBeGreaterThanOrEqual(3);
    for (const u of DENSITIES) {
      expect(cardNeeds(u), String(u)).toBeLessThanOrEqual(GRAPH_H.card * u);
    }
    // The layout gives that height to the node, so the node is as tall as the card needs.
    const g = layoutGraph(buildLensModel(splitFleet(), new Map(), { email: "ana@x.test" }), {
      ...NEW_VIEW, mode: "all", person: "", find: "", pin: null, unit: 0.92, nameOf: (e) => e, whole: { folds: FOLDED_TREE, subs: new Map() },
    });
    const person = g.nodes.find((x) => x.id === "p:ana@x.test")!;
    expect(person.h).toBeCloseTo(GRAPH_H.card * 0.92, 5);
    expect(cardNeeds(0.92)).toBeLessThanOrEqual(person.h);
  });
  it("gives an open person card, and the root card, the height of their lines at every density", () => {
    // Border, padding, the head (avatar or name line), a gap and the count line of 11 px.
    const open = (u: number) => 2 + 12 * u + Math.max(28, 20 * u + 16.5) + 4 * u + 16.5;
    // The name, the totals (two lines when they wrap), "needs you" and the sub-agents, and 3 gaps.
    const root = (u: number) => 2 + 20 * u + 16.5 * 4 + 6 * u;
    for (const u of DENSITIES) {
      expect(open(u), String(u)).toBeLessThanOrEqual(GRAPH_H.person * u);
      expect(root(u), String(u)).toBeLessThanOrEqual(GRAPH_H.root * u);
    }
  });
  it("gives the machine rollup a title, and the names of the root, person and machine one", () => {
    const m = buildLensModel(
      { ...splitFleet(), sessions: splitFleet().sessions.map((x, i) => (i < 3 ? { ...x, host: "metorite-home", host_kind: "server" as const, host_source: "reported" as const } : x)) },
      new Map(),
      { email: "ana@x.test" },
    );
    const g = layoutGraph(m, { ...NEW_VIEW, mode: "all", person: "", find: "", pin: null, unit: 1, nameOf: (e) => e, whole: { folds: OPEN_TREE, subs: new Map(), byMachine: true } });
    const machine = renderToStaticMarkup(createElement(GraphCard, { data: data(g.nodes.find((x) => x.kind === "machine" && x.label === "metorite-home")!) }));
    expect(machine).toMatch(/data-agent-rollup="" title="[^"]+" class="[^"]*line-clamp-2/);
    expect(machine).toContain('title="metorite-home"');
    expect(renderToStaticMarkup(createElement(GraphCard, { data: data(g.nodes.find((x) => x.id === "p:ana@x.test")!) }))).toContain('title="ana@x.test"');
    expect(renderToStaticMarkup(createElement(GraphCard, { data: data(g.nodes.find((x) => x.id === "root")!) }))).toContain('title="Everyone"');
  });
  it("drops the icon of the root card under 60 % zoom, so its name at 20 px has the room", () => {
    const g = layoutGraph(buildLensModel(splitFleet(), new Map(), { email: "ana@x.test" }), {
      ...NEW_VIEW, mode: "all", person: "", find: "", pin: null, unit: 1, nameOf: (e) => e, whole: { folds: OPEN_TREE, subs: new Map() },
    });
    const root = g.nodes.find((x) => x.id === "root")!;
    expect(renderToStaticMarkup(createElement(GraphCard, { data: data(root, { namesOnly: true }) }))).not.toContain("lucide-users");
    expect(renderToStaticMarkup(createElement(GraphCard, { data: data(root) }))).toContain("lucide-users");
  });
});

/* ── LIMIT-1c (task 4704, §3.12.20) ─────────────────────────────────────── */

const PAUSED = "Paused: limit";
/** The server sends no `paused_limit` key at all. */
const NO_FIELD = Symbol("no field");
/** An orchestrator and its lane that wait on the limit of VJ PC, and a session on another machine. */
const limited = (paused: unknown = "usage_limit") => {
  const box = { host: "VJ PC", host_kind: "computer", host_source: "reported" };
  const extra = paused === NO_FIELD ? {} : { paused_limit: paused };
  return mapOf(
    [
      session("chief", { ...box, ...extra }),
      session("worker", { ...box, ...extra }),
      session("away", { host: "gcp-box", host_kind: "computer", host_source: "reported" }),
    ],
    [run("l1", "chief"), run("l2", "worker"), run("l3", "away")],
    [{ from: "chief", to: "worker" }],
  );
};
const RECORDS = parseAgentMachines({
  machines: [
    {
      connection_id: "c1",
      member_email: "ana@x.test",
      reported_at: "2026-11-26T11:59:00Z",
      offline: false,
      host_label: "vj pc",
      limits: [
        { kind: "subscription", since: "2026-11-26T11:00:00Z", resets_at: null, account_masked: "a***@example.com", lanes: ["chief"] },
        { kind: "api_credits", since: "2026-11-26T11:00:00Z", resets_at: null, account_masked: "a***@example.com", lanes: ["chief"] },
      ],
    },
  ],
})!.machines;
const limitsOf = (on: readonly (LensSession | MapSession)[]) => limitsOfSessions(RECORDS, on);
const whole = (map: ReturnType<typeof limited>, withLimits: boolean) =>
  layoutGraph(buildLensModel(map, new Map(), { email: "ana@x.test" }), {
    ...NEW_VIEW, mode: "all", person: "", find: "", pin: null, unit: 1, nameOf: (e: string) => e,
    whole: { folds: OPEN_TREE, subs: null, byMachine: true },
    ...(withLimits ? { limitsOf } : {}),
  });
const card = (node: GraphNode, over: Partial<Data> = {}) =>
  renderToStaticMarkup(createElement(GraphCard, { data: data(node, over) }));
const everyCard = (g: ReturnType<typeof whole>, over: Partial<Data> = {}) =>
  g.nodes.filter((n) => ["root", "person", "machine", "orch", "session"].includes(n.kind)).map((n) => card(n, over)).join("");
const machines = (g: ReturnType<typeof whole>) =>
  g.nodes.filter((n): n is Extract<GraphNode, { kind: "machine" }> => n.kind === "machine");

describe("a paused session on the whole map (LIMIT-1c)", () => {
  const g = whole(limited(), true);
  const of = (id: string) => g.nodes.find((n) => n.id === `s:${id}`)!;

  it("says 'Paused: limit' on the orchestrator card and on the session card", () => {
    for (const id of ["chief", "worker"]) {
      const out = card(of(id));
      expect(text(out), id).toContain(PAUSED);
      expect(out, id).toContain('data-agent-paused="usage_limit"');
      expect(out, id).toContain("bg-destructive/10 text-destructive");
      expect(out, id).toMatch(/aria-label="[^"]*Paused: limit\./);
    }
    expect(card(of("away"))).not.toContain("data-agent-paused");
  });
  it("leads the name with the paused glyph under 60 % zoom", () => {
    for (const id of ["chief", "worker"]) {
      const out = card(of(id), { namesOnly: true });
      expect(out, id).toContain('data-agent-paused="usage_limit"');
      expect(out, id).toContain('title="Paused: limit"');
    }
  });
  it("says it on the phone card of two lines, and names the kind in the tip", () => {
    const s = buildLensModel(limited("credits_out")).byId.get("worker")!;
    const out = renderToStaticMarkup(createElement(SessionCard, { session: s, nowMs: NOW, onOpen: () => {} }));
    expect(text(out)).toContain(PAUSED);
    expect(out).toContain('title="The API credits of this machine ran out."');
  });
  it("says it on the outline of the phone and in the details", () => {
    const model = buildLensModel(limited(), new Map(), { email: "ana@x.test" });
    const outline = renderToStaticMarkup(
      createElement(AgentsOutline, {
        tree: wholeTree(model, { person: "", ended: { ids: new Set(), open: true } }), folds: OPEN_TREE, subs: null, find: "",
        onFind: () => {}, onFold: () => {}, onCollapseAll: () => {}, onExpandAll: () => {}, onOpenSession: () => {}, nameOf: (e: string) => e,
      }),
    );
    expect(outline.split('data-agent-paused="usage_limit"').length - 1).toBe(2);
    const details = renderToStaticMarkup(
      createElement(AgentDetails, {
        model, selection: { kind: "session", id: "worker" }, onSelect: () => {}, onOpenTask: () => {}, nameOf: (e: string) => e, nowMs: NOW,
      }),
    );
    expect(text(details)).toContain(PAUSED);
  });
  it("draws no chip with no field, a null or an unknown word", () => {
    for (const value of [NO_FIELD, null, "other", 1, ""]) {
      const map = limited(value);
      expect(everyCard(whole(map, false)), String(value)).not.toContain("data-agent-paused");
    }
    expect("paused_limit" in limited(NO_FIELD).sessions[0]).toBe(false);
    expect(limited("other").sessions[0].paused_limit).toBeNull();
    expect([pausedLimitOf("usage_limit"), pausedLimitOf("credits_out"), pausedLimitOf("USAGE_LIMIT")]).toEqual(["usage_limit", "credits_out", null]);
  });
});

/* ── FLEET-3 (task 5083, §3.12.20 D252): the kind signed_out ────────────── */

const SIGN_IN = "Paused: needs a sign-in";

describe("a session that waits on a sign-in (FLEET-3)", () => {
  const g = whole(limited("signed_out"), true);
  const of = (id: string) => g.nodes.find((n) => n.id === `s:${id}`)!;

  it("says 'Paused: needs a sign-in' on the cards, the glyph tip and the label, never 'Paused: limit'", () => {
    for (const id of ["chief", "worker"]) {
      const out = card(of(id));
      expect(text(out), id).toContain(SIGN_IN);
      expect(text(out), id).not.toContain(PAUSED);
      expect(out, id).toContain('data-agent-paused="signed_out"');
      expect(out, id).toMatch(/aria-label="[^"]*Paused: needs a sign-in\./);
    }
    // The chip keeps the one look of the paused chip: only the words change.
    expect(card(of("worker"))).toContain("bg-destructive/10 text-destructive");
  });
  it("says it on the phone card, the outline and the details, with its own tip", () => {
    const model = buildLensModel(limited("signed_out"), new Map(), { email: "ana@x.test" });
    const phone = renderToStaticMarkup(createElement(SessionCard, { session: model.byId.get("worker")!, nowMs: NOW, onOpen: () => {} }));
    expect(text(phone)).toContain(SIGN_IN);
    expect(phone).toContain('title="A sign-in of this machine is gone. A person must sign in again."');
    const outline = renderToStaticMarkup(
      createElement(AgentsOutline, {
        tree: wholeTree(model, { person: "", ended: { ids: new Set(), open: true } }), folds: OPEN_TREE, subs: null, find: "",
        onFind: () => {}, onFold: () => {}, onCollapseAll: () => {}, onExpandAll: () => {}, onOpenSession: () => {}, nameOf: (e: string) => e,
      }),
    );
    expect(outline.split('data-agent-paused="signed_out"').length - 1).toBe(2);
    expect(text(outline)).toContain(SIGN_IN);
    const details = renderToStaticMarkup(
      createElement(AgentDetails, {
        model, selection: { kind: "session", id: "worker" }, onSelect: () => {}, onOpenTask: () => {}, nameOf: (e: string) => e, nowMs: NOW,
      }),
    );
    expect(text(details)).toContain(SIGN_IN);
  });
  it("needs its own member only, and the two limit kinds need nobody (D7)", () => {
    const mine = buildLensModel(limited("signed_out"), new Map(), { email: "Ana@x.test" });
    expect(mine.byId.get("worker")!.state).toBe("you");
    const other = buildLensModel(limited("signed_out"), new Map(), { email: "ben@x.test" });
    expect(other.byId.get("worker")!.state).toBe("working");
    expect(buildLensModel(limited("signed_out")).byId.get("worker")!.state).toBe("working");
    for (const word of ["usage_limit", "credits_out"]) {
      const model = buildLensModel(limited(word), new Map(), { email: "ana@x.test" });
      expect(model.byId.get("worker")!.state, word).toBe("working");
    }
    expect(mine.byId.get("away")!.state).toBe("working");
  });
  it("reads the third word of the wire", () => {
    expect(pausedLimitOf("signed_out")).toBe("signed_out");
    expect(pausedLimitOf("Signed_out")).toBeNull();
  });
});

describe("a machine node of the whole map with a Claude limit (LIMIT-1c)", () => {
  const g = whole(limited(), true);
  const plain = whole(limited(), false);
  const vj = machines(g).find((n) => n.label === "VJ PC")!;
  const other = machines(g).find((n) => n.label === "gcp-box")!;

  it("shows both badges and the masked account on the machine of the record only", () => {
    const out = card(vj);
    expect(text(out)).toContain("API credits out");
    expect(text(out)).toContain("Claude limit reached");
    expect(text(out)).toContain("a***@example.com");
    expect(out).toContain('aria-label="Machine VJ PC');
    expect(out).toContain("API credits out, account a***@example.com.");
    expect(card(other)).not.toContain("data-machine-limit");
  });
  it("grows the card by one row for each limit, and keeps the badge under 60 % zoom", () => {
    const before = machines(plain).find((n) => n.label === "VJ PC")!;
    expect(vj.h).toBe(before.h + 2 * MACHINE_LIMIT_H);
    expect(other.h).toBe(before.h);
    expect(card(vj, { namesOnly: true })).toContain('data-machine-limit="subscription"');
  });
  it("overlaps no other machine node", () => {
    const list = machines(g).sort((a, b) => a.y - b.y);
    for (let i = 1; i < list.length; i++) expect(list[i].y).toBeGreaterThanOrEqual(list[i - 1].y + list[i - 1].h);
  });
  it("gives each machine node only the limit of its own host, also for a lane of another host (AMR-20d)", () => {
    // The lane runs on gcp-box, under the orchestrator on VJ PC. Under AMR-20d it stands under the node of gcp-box,
    // and its limit is the limit of gcp-box only. The node of VJ PC shows no limit.
    const on = (host: string) => ({ host, host_kind: "computer", host_source: "reported" });
    const map = mapOf(
      [session("chief", on("vj pc")), session("far", on("gcp-box"))],
      [run("l1", "chief"), run("l2", "far")],
      [{ from: "chief", to: "far" }],
    );
    const gcp = parseAgentMachines({
      machines: [
        {
          connection_id: "c2",
          member_email: "ana@x.test",
          reported_at: "2026-11-26T11:59:00Z",
          offline: false,
          host_label: "gcp-box",
          limits: [{ kind: "api_credits", since: null, resets_at: null, account_masked: "o***@example.com", lanes: ["far"] }],
        },
      ],
    })!.machines;
    const graph = layoutGraph(buildLensModel(map, new Map(), { email: "ana@x.test" }), {
      ...NEW_VIEW, mode: "all", person: "", find: "", pin: null, unit: 1, nameOf: (e: string) => e,
      whole: { folds: OPEN_TREE, subs: null, byMachine: true },
      limitsOf: (list) => limitsOfSessions(gcp, list),
    });
    const nodes = machines(graph);
    expect(nodes.map((n) => n.label.toLowerCase()).sort()).toEqual(["gcp-box", "vj pc"]);
    const of = (label: string) => card(nodes.find((n) => n.label.toLowerCase() === label)!);
    expect(of("vj pc")).not.toContain("data-machine-limit");
    expect(of("gcp-box")).toContain("data-machine-limit");
  });
  it("shows no badge with no machine read", () => {
    expect(everyCard(plain)).not.toContain("data-machine-limit");
  });
});

describe("the SW-103 map with a Claude limit (LIMIT-1c)", () => {
  const draw103 = (map: ReturnType<typeof limited>, options: Parameters<typeof layoutAgentMap>[2]) => {
    const layout = layoutAgentMap(map, NOW, options);
    const html = (id: string) =>
      renderToStaticMarkup(
        createElement(ReactFlowProvider, null, createElement(MapNodeCard, {
          data: { node: layout.nodes.find((n) => n.id === id)!, onPick: () => {}, onToggle: () => {}, nowMs: NOW },
        })),
      );
    return { layout, html };
  };
  const machineIds = (l: { nodes: { id: string; kind: string; label: string }[] }) =>
    Object.fromEntries(l.nodes.filter((n) => n.kind === "machine").map((n) => [n.label, n.id]));

  it("shows the badge on the machine node, in a taller card that overlaps no node", () => {
    const { layout, html } = draw103(limited(), { groupByMachine: true, limitsOf });
    const ids = machineIds(layout);
    const out = html(ids["VJ PC"]);
    expect(text(out)).toContain("API credits out");
    expect(text(out)).toContain("Claude limit reached");
    expect(text(out)).toContain("a***@example.com");
    expect(out).toMatch(/aria-label="Machine VJ PC\.[^"]*API credits out, account a\*\*\*@example\.com\./);
    expect(html(ids["gcp-box"])).not.toContain("data-machine-limit");
    const column = layout.nodes.filter((n) => n.kind === "machine").sort((a, b) => a.y - b.y);
    expect(column.find((n) => n.id === ids["VJ PC"])!.h).toBe(NODE_H.machine + 2 * MACHINE_LIMIT_H);
    for (let i = 1; i < column.length; i++) expect(column[i].y).toBeGreaterThanOrEqual(column[i - 1].y + column[i - 1].h);
  });
  it("makes room under a machine card that is taller than its one session", () => {
    const tall = (): ReturnType<typeof limitsOf> =>
      limitsOf(limited().sessions.slice(0, 1)).map((l) => ({ ...l, resets_at: "2026-11-26T15:00:00Z" }));
    const map = mapOf([
      session("one", { host: "a-box", host_kind: "computer", host_source: "reported" }),
      session("two", { host: "b-box", host_kind: "computer", host_source: "reported" }),
    ]);
    const { nodes } = layoutAgentMap(map, NOW, { groupByMachine: true, limitsOf: tall });
    const column = nodes.filter((n) => n.kind === "machine").sort((a, b) => a.y - b.y);
    expect(column[0].h).toBe(NODE_H.machine + machineLimitsHeight(column[0].limits!));
    expect(column[0].h).toBeGreaterThan(NODE_H.session);
    expect(column[1].y).toBeGreaterThanOrEqual(column[0].y + column[0].h);
  });
  it("says 'Paused: limit' on the session node and in the phone outline", () => {
    const { html } = draw103(limited(), {});
    expect(text(html("s:worker"))).toContain(PAUSED);
    expect(html("s:worker")).toMatch(/aria-label="worker\. Paused: limit\./);
    expect(html("s:away")).not.toContain("data-agent-paused");
    const phone = renderToStaticMarkup(
      createElement(AgentMapView, { read: { kind: "ready", map: limited() }, showQuiet: false, onShowQuiet: () => {}, phone: true, nowMs: NOW }),
    );
    expect(phone.split('data-agent-paused="usage_limit"').length - 1).toBe(2);
    expect(agentMapOutline(limited(), NOW)[0].sessions.filter((s) => s.pausedLimit)).toHaveLength(2);
  });
  it("shows no badge and no chip with no field from the server", () => {
    const { layout, html } = draw103(limited(NO_FIELD), { groupByMachine: true });
    const all = layout.nodes.map((n) => html(n.id)).join("");
    expect(all).not.toContain("data-machine-limit");
    expect(all).not.toContain("data-agent-paused");
    expect(layout.nodes.filter((n) => n.kind === "machine").every((n) => n.h === NODE_H.machine)).toBe(true);
    expect("pausedLimit" in layout.nodes.find((n) => n.id === "s:worker")!).toBe(false);
  });
});

describe("a merged machine reads 'checked' only when every session is checked (AMR-20c, task 4418)", () => {
  const base = { ...NEW_VIEW, mode: "all" as const, person: "", find: "", pin: null, unit: 1, nameOf: (e: string) => e };
  const on = (id: string, host: string, source: string, over: Record<string, unknown> = {}) =>
    session(id, { host, host_kind: "server", host_source: source, ...over });
  /** What the node, the machine card and the Health fact of `metorite-home` say. */
  const read = (rows: ReturnType<typeof session>[], lines: { from: string; to: string }[] = []) => {
    const m = buildLensModel(mapOf(rows, [], lines), new Map(), { email: "ana@x.test" });
    const g = layoutGraph(m, { ...base, whole: { folds: OPEN_TREE, subs: new Map(), byMachine: true } });
    const nodes = g.nodes.filter((n) => n.kind === "machine" && n.label.toLowerCase() === "metorite-home");
    const first = m.sessions.find((x) => x.host?.toLowerCase() === "metorite-home")!;
    const card = renderToStaticMarkup(
      createElement(AgentDetails, {
        model: m, selection: machineSelection(first), onSelect: () => {}, onOpenTask: () => {}, nameOf: (e: string) => e, nowMs: NOW,
      }),
    );
    const health = programStrip(m.sessions, batonBoard(m.sessions, NOW), { nowMs: NOW, mapSessions: wholeTree(m, { person: "" }).sessions })
      .find((x) => x.key === "health")!
      .facts.filter((f) => f.key.startsWith("machine"));
    return {
      nodes: nodes.map((n) => renderToStaticMarkup(createElement(GraphCard, { data: data(n) })).match(/aria-label="(Machine [^"]*?)\. /)![1]),
      card: text(card),
      health: JSON.stringify(health),
    };
  };
  it("reads one checked and one reported session on one name as reported: the node, the card and the tip", () => {
    const out = read([on("a", "metorite-home", "checked"), on("b", "Metorite-Home", "reported")]);
    expect(out.nodes).toHaveLength(1);
    expect(out.nodes[0].toLowerCase()).toBe("machine metorite-home, server, reported");
    expect(out.card).toContain("Reported by the agent");
    expect(out.card).not.toContain("Checked by a box token");
    // The Health fact shows no source at all, so it can claim no check.
    expect(out.health).toContain("2 live");
    expect(out.health).not.toContain("checked");
  });
  it("reads a node as reported when the reporting session stands elsewhere on the map", () => {
    // Ben reports the name. Ana's checked node and the one card of the name both read "reported".
    const out = read([on("a", "metorite-home", "checked"), on("b", "metorite-home", "reported", { person: "ben@x.test" })]);
    expect(out.nodes).toEqual(["Machine metorite-home, Server, reported", "Machine metorite-home, Server, reported"]);
    // A reporting lane under an orchestrator on another host draws under no node of its name.
    const lane = read(
      [on("a", "metorite-home", "checked"), on("o", "laptop", "reported"), on("l", "metorite-home", "reported")],
      [{ from: "o", to: "l" }],
    );
    expect(lane.nodes).toEqual(["Machine metorite-home, Server, reported"]);
    expect(lane.card).not.toContain("Checked by a box token");
  });
  it("reads a name as checked when every session of it is checked", () => {
    const out = read([on("a", "metorite-home", "checked"), on("b", "metorite-home", "checked")]);
    expect(out.nodes).toEqual(["Machine metorite-home, Server, checked"]);
    expect(out.card).toContain("Checked by a box token");
  });
});

describe("AMR-20d: a machine node opens its machine card, and a lane apart says whose it is (task 4597)", () => {
  const on = (host: string | null) => (host ? { host, host_kind: "server", host_source: "reported" } : {});
  // An orchestrator on Ingenuity: one lane there, two on metorite-home, one with no host.
  const m = buildLensModel(
    mapOf(
      [
        session("o78", { name: "metorite-78", ...on("Ingenuity") }),
        session("loc", on("Ingenuity")),
        session("h1", on("metorite-home")),
        session("h2", on("metorite-home")),
        session("silent", on(null)),
        session("b1", { person: "ben@x.test", ...on("metorite-home") }),
      ],
      [],
      ["loc", "h1", "h2", "silent"].map((to) => ({ from: "o78", to })),
    ),
    new Map(),
    { email: "ana@x.test" },
  );
  const base = { ...NEW_VIEW, mode: "all" as const, person: "", find: "", pin: null, unit: 1, nameOf: (e: string) => e };
  const g = layoutGraph(m, { ...base, whole: { folds: OPEN_TREE, subs: new Map(), byMachine: true } });
  const machines = g.nodes.filter((n): n is Extract<GraphNode, { kind: "machine" }> => n.kind === "machine");
  const t = wholeTree(m, { person: "", byMachine: true });
  const card = (selection: NonNullable<ReturnType<typeof machineNodeSelection>>) =>
    renderToStaticMarkup(
      createElement(AgentDetails, { model: m, selection, onSelect: () => {}, onOpenTask: () => {}, nameOf: (e: string) => e, nowMs: NOW, mapSessions: t.sessions }),
    );

  it("opens the machine card of the person of the node, with the count of the node, and lights the node", () => {
    for (const n of machines) {
      const selection = machineNodeSelection(n.person, n.sessions)!;
      expect(selection).toMatchObject({ kind: "machine", key: n.machineKey, person: n.person });
      const html = card(selection);
      expect(html).toContain('data-agent-details="machine"');
      // The truth check: the card counts the agents that the node holds.
      expect(text(html)).toContain(`Agents ${n.sessions.length} ·`);
      expect(selectionNodeId(selection)).toBe(n.id);
      expect(selectionTitle(m, selection, (e) => e)).toBe(n.label);
    }
    // Ana and Ben both run on metorite-home: each node opens the card of its own person.
    const home = machines.filter((n) => n.label === "metorite-home");
    expect(home.map((n) => n.sessions.length).sort()).toEqual([1, 2]);
    // MCAP-2 (task 4398, finding F2): the host chip opens the card of the member of its card on that machine,
    // so it counts what the node of that member counts, and what the Machines panel counts (one match, B6).
    const h1 = m.byId.get("h1")!;
    const own = home.find((n) => n.person === h1.person)!;
    expect(text(card(machineSelection(h1) as NonNullable<ReturnType<typeof machineNodeSelection>>))).toContain(`Agents ${own.sessions.length} ·`);
  });
  it("says the hint of 'Machine not named' for one agent on its node and its card", () => {
    const none = machines.find((n) => n.label === NO_MACHINE_WORD)!;
    expect(none.sessions).toHaveLength(1);
    const html = renderToStaticMarkup(createElement(GraphCard, { data: data(none) }));
    expect(html).toContain(`title="${noMachineHint(1)}"`);
    expect(noMachineHint(1)).toMatch(/^This agent sent no machine name\./);
    expect(card(machineNodeSelection(none.person, none.sessions)!)).toContain(`data-agent-machine-hint="">${noMachineHint(1)}</p>`);
  });
  it("writes 'of <orchestrator>' on the row of a lane under another machine than its orchestrator", () => {
    const html = renderToStaticMarkup(
      createElement(AgentsOutline, {
        tree: t,
        folds: OPEN_TREE,
        subs: new Map(),
        find: "",
        onFind: () => {},
        onFold: () => {},
        onCollapseAll: () => {},
        onExpandAll: () => {},
        onOpenSession: () => {},
        nameOf: (e: string) => e,
      }),
    );
    const row = (id: string) => html.slice(html.indexOf(`data-agent-outline-id="s:${id}"`), html.indexOf("</li>", html.indexOf(`data-agent-outline-id="s:${id}"`)));
    for (const id of ["h1", "h2", "silent"]) expect(row(id)).toContain(`data-agent-outline-of="">${laneOfWords("metorite-78")}</span>`);
    // A lane on the host of its orchestrator stands under it, and needs no words.
    expect(row("loc")).not.toContain("data-agent-outline-of");
  });
});

describe("AMR-20d round 2: a team across machines, a folded machine and a machine pick (task 4597)", () => {
  const on = (host: string) => ({ host, host_kind: "server", host_source: "reported" });
  // A pipeline led on Ingenuity: one lane there, two on metorite-home.
  const m = buildLensModel(
    mapOf(
      [
        session("pipe", { name: "pipe head", topology: "pipeline", role: "orchestrator", ...on("Ingenuity") }),
        session("p1", { role: "builder", ...on("Ingenuity") }),
        session("p2", { role: "verifier", ...on("metorite-home") }),
        session("p3", { role: "merger", ...on("metorite-home") }),
      ],
      [],
      ["p1", "p2", "p3"].map((to) => ({ from: "pipe", to })),
    ),
    new Map(),
    { email: "ana@x.test" },
  );
  const base = { ...NEW_VIEW, mode: "all" as const, person: "", find: "", pin: null, unit: 1, nameOf: (e: string) => e };
  const t = wholeTree(m, { person: "", byMachine: true });
  const layout = (folds = OPEN_TREE) => layoutGraph(m, { ...base, whole: { folds, subs: new Map(), byMachine: true } });
  const headOf = (g: ReturnType<typeof layout>) => g.nodes.find((n) => n.id === "s:pipe")!;

  it("D1: the head of a team with no frame shows the topology chip, in its tip, its spoken label and the dock", () => {
    const g = layout();
    expect(g.frames ?? []).toHaveLength(0);
    const html = renderToStaticMarkup(createElement(GraphCard, { data: data(headOf(g)) }));
    expect(html).toMatch(/data-agent-team-chip="" title="Team Pipeline: 4 agents · 1 verifier, 2 on other machines"[^>]*>Pipeline</);
    expect(html).toMatch(/aria-label="Orchestrator pipe head\.[^"]*Team Pipeline: 4 agents · 1 verifier, 2 on other machines\."/);
    expect(html).toMatch(/title="2 on other machines" data-agent-orch-elsewhere=""[^>]*>2 elsewhere<\/span>/);
    // At Fit the chip stays, as on a frame.
    const fit = renderToStaticMarkup(createElement(GraphCard, { data: data(headOf(g), { namesOnly: true }) }));
    expect(fit).toMatch(/data-agent-team-chip=""[^>]*>Pipeline</);
    // The dock names the team.
    const dock = renderToStaticMarkup(
      createElement(AgentDetails, { model: m, selection: { kind: "session", id: "pipe" }, onSelect: () => {}, onOpenTask: () => {}, nameOf: (e: string) => e, nowMs: NOW, tree: t }),
    );
    expect(text(dock)).toContain(`${TEAM_TERM} Pipeline · 4 agents · 1 verifier · 2 here · 2 on other machines`);
    // A team in one frame shows no second chip on its head card.
    const one = buildLensModel(
      mapOf([session("h", { topology: "pipeline", ...on("x") }), session("a", on("x"))], [], [{ from: "h", to: "a" }]),
      new Map(),
      { email: "ana@x.test" },
    );
    const framed = layoutGraph(one, { ...base, whole: { folds: OPEN_TREE, subs: new Map(), byMachine: true } });
    expect(framed.frames).toHaveLength(1);
    expect(renderToStaticMarkup(createElement(GraphCard, { data: data(framed.nodes.find((n) => n.id === "s:h")!) }))).not.toContain("data-agent-team-chip");
  });

  it("D4: the folded head says what it folds here and what stands on other machines, and its chevron says it folds here only", () => {
    const folds = toggleFold(OPEN_TREE, t, "s:pipe", false);
    const head = headOf(layout(folds));
    expect(head.kind === "orch" && head.hidden).toBe(1);
    const html = renderToStaticMarkup(createElement(GraphCard, { data: data(head) }));
    // The spread line says the chip and the count elsewhere once. The rollup says what it folds here.
    expect(text(html)).toContain("1 folded here");
    expect(text(html)).not.toContain("4 agents ·");
    expect(html.split(">Pipeline<").length - 1).toBe(1);
    expect(text(html)).not.toContain("Pipeline · ");
    expect(html).toContain('aria-label="Unfold pipe head, its lanes on this machine only"');
  });

  it("D2: a folded machine draws no line for the agents that it hides", () => {
    const home = machineNodeId("ana@x.test", "host|metorite-home");
    const g = layout(toggleFold(OPEN_TREE, t, home, false));
    expect(g.edges.filter((e) => e.from === home || e.to === home).map((e) => e.kind)).toEqual(["tree"]);
    expect(g.edges.some((e) => e.kind === "dispatch" && (e.to === home || e.from === home))).toBe(false);
  });

  it("D5: a pick of a machine node lights the node and the agent cards of that person on it, and dims the rest", () => {
    const g = layout();
    const home = g.nodes.find((n): n is Extract<GraphNode, { kind: "machine" }> => n.kind === "machine" && n.label === "metorite-home")!;
    const lit = selectionNodeIds(m, machineNodeSelection(home.person, home.sessions), false);
    expect([...lit].sort()).toEqual([home.id, "s:p2", "s:p3"].sort());
    expect(isDimmed("s:pipe", null, lit)).toBe(true);
    expect(isDimmed("s:p2", null, lit)).toBe(false);
  });

  it("D7: a machine name wraps to two lines, so a long host reads whole at Fit", () => {
    const g = layout();
    const home = g.nodes.find((n) => n.kind === "machine" && n.label === "metorite-home")!;
    const html = renderToStaticMarkup(createElement(GraphCard, { data: data(home, { namesOnly: true }) }));
    expect(html).toMatch(/title="metorite-home" class="line-clamp-2 min-w-0 leading-tight \[overflow-wrap:anywhere\][^"]*"[^>]*data-agent-machine-name=""/);
    expect(home.h).toBe(GRAPH_H.machine);
  });
});

describe("AMR-20d round 3: the head chip of a team with no frame stays in its card (task 4597)", () => {
  const on = (host: string) => ({ host, host_kind: "server", host_source: "reported" });
  // A long inferred topology, 12 sub-agents, a wait line and a role chip on the head.
  const m = buildLensModel(
    mapOf(
      [
        session("boss", {
          name: "a head with a long name for the card",
          role: "orchestrator",
          state: "waiting",
          subagents: { total: 12, working: 3, failed: 0, done: 9, names: ["builder"] },
          ...on("Ingenuity"),
        }),
        ...["w1", "w2", "w3"].map((id) => session(id, { role: "builder", ...on("metorite-home") })),
        session("w4", { role: "builder", ...on("Ingenuity") }),
      ],
      [{ run_id: "r-boss", session_id: "boss", task_id: "t", task_number: 7, title: "Task", state: "waiting", quiet: false, age: 60, waiting_on: "ci", waiting_until: "2026-11-26T12:25:00Z" }],
      ["w1", "w2", "w3", "w4"].map((to) => ({ from: "boss", to })),
    ),
    new Map(),
    { email: "ana@x.test" },
  );
  const base = { ...NEW_VIEW, mode: "all" as const, person: "", find: "", pin: null, unit: 1, nameOf: (e: string) => e };
  const g = layoutGraph(m, { ...base, whole: { folds: OPEN_TREE, subs: new Map(), byMachine: true } });
  const head = g.nodes.find((n) => n.id === "s:boss")!;
  const spreadOf = (html: string) => {
    const at = html.indexOf("data-agent-head-spread");
    // The line ends where the next line of the card starts.
    return html.slice(at, html.indexOf("</span></span>", html.indexOf("data-agent-orch-elsewhere", at)));
  };
  const footOf = (html: string) => html.slice(html.indexOf("data-agent-card-foot"));

  it("gives the chip its own class, which shrinks and cuts with an ellipsis, with the whole words in its title", () => {
    expect(HEAD_TEAM_CHIP_CLASS).not.toContain("shrink-0");
    expect(HEAD_TEAM_CHIP_CLASS).toMatch(/\bmin-w-0\b/);
    expect(HEAD_TEAM_CHIP_CLASS).toMatch(/\btruncate\b/);
    expect(HEAD_TEAM_CHIP_CLASS).toMatch(/\bmax-w-full\b/);
    expect(head.kind === "orch" && head.team && topologyChip(head.team)).toBe("Orchestrator and workers (inferred)");
  });

  for (const [label, over] of [
    ["zoom 1.0", {}],
    ["Fit", { namesOnly: true }],
  ] as const) {
    it(`puts the chip on its own line under the name, never in the foot with the wait, the role or the sub-agent button (${label})`, () => {
      const html = renderToStaticMarkup(createElement(GraphCard, { data: data(head, over) }));
      const line = spreadOf(html);
      expect(line).toContain('data-agent-team-chip=""');
      expect(line).toContain(`class="${HEAD_TEAM_CHIP_CLASS}`);
      expect(line).toContain('title="Team Orchestrator and workers (inferred): 5 agents, 3 on other machines"');
      expect(line).toMatch(/>3 elsewhere$/);
      expect(footOf(html)).not.toContain("data-agent-team-chip");
      // The name comes first, then the spread line.
      expect(html.indexOf("data-agent-head-spread")).toBeGreaterThan(html.indexOf("a head with a long name"));
    });
  }

  it("makes the card of a head with lanes elsewhere taller, and the layout keeps every card apart", () => {
    expect(head.h).toBe(GRAPH_H.orchSpread);
    expect(GRAPH_H.orchSpread).toBeGreaterThan(GRAPH_H.orch);
    for (const a of g.nodes) {
      for (const b of g.nodes) {
        if (a.id >= b.id) continue;
        expect(a.x < b.x + b.w && b.x < a.x + a.w && a.y < b.y + b.h && b.y < a.y + a.h, `${a.id} and ${b.id}`).toBe(false);
      }
    }
  });
});

describe("MCAP-2 (task 4398): the host chip shows its machine's health", () => {
  const m = buildLensModel(
    {
      ...splitFleet(),
      sessions: splitFleet().sessions.map((x, i) =>
        i < 3 ? { ...x, host: "metorite-home", host_kind: "server" as const, host_source: "reported" as const } : x,
      ),
    },
    new Map(),
    { email: "ana@x.test" },
  );
  const named = m.sessions.find((x) => x.host === "metorite-home")!;
  const plain = m.sessions.find((x) => !x.host)!;
  const at = (minsAgo: number) => new Date(NOW - minsAgo * 60_000).toISOString();
  const record = (over: Partial<AgentMachine> = {}): AgentMachine => ({
    connection_id: "c-home",
    member_email: named.person,
    reported_at: at(1),
    offline: false,
    mem_free_mb: 6144,
    disk_free_mb: 50_000,
    load_1m: 1,
    sessions: 2,
    sign_in_state: "signed_in",
    account_state: "ok",
    quota_state: "ok",
    ci_lane_busy: 0,
    leases: {},
    idle_counts: {},
    mem_total_mb: 16384,
    cpu_pct: 34,
    cpu_pct_peak_15m: 71,
    disk_busy_pct: 12,
    host_label: " Metorite-Home ",
    room_for: 2,
    room_limit: "ram",
    ...over,
  });
  const withRecords = (records: AgentMachine[] | null, child: ReturnType<typeof createElement>) =>
    renderToStaticMarkup(createElement(MachineRecords.Provider, { value: { records, nowMs: NOW } }, child));

  it("takes the warning tone only on the server's words: offline, quota near or out, no room for disk or RAM", () => {
    expect(machineChipTone(null)).toBe("ok");
    expect(machineChipTone(record())).toBe("ok");
    expect(machineChipTone(record({ offline: true }))).toBe("warning");
    expect(machineChipTone(record({ quota_state: "near_limit" }))).toBe("warning");
    expect(machineChipTone(record({ quota_state: "limited" }))).toBe("warning");
    expect(machineChipTone(record({ room_for: 0, room_limit: "disk" }))).toBe("warning");
    expect(machineChipTone(record({ room_for: 0, room_limit: "ram" }))).toBe("warning");
    // Room limited by CPU, or a busy disk with room left, is no warning: the server decides the limit.
    expect(machineChipTone(record({ room_for: 0, room_limit: "cpu" }))).toBe("ok");
    expect(machineChipTone(record({ disk_busy_pct: 95, room_for: 1, room_limit: "disk" }))).toBe("ok");
    // The warning tone is the statusAccent amber chip, no raw colour.
    expect(MACHINE_CHIP_WARN).toBe(accentForHue("amber").chip);
  });

  it("writes the seven rows, and 'Not reported' for each field that the machine does not send", () => {
    expect(machineRows(record(), NOW)).toEqual([
      { term: "CPU", value: "34%, peak 71% in 15 min" },
      { term: "RAM", value: "10.0 GB of 16.0 GB (63%)" },
      { term: "Disk busy", value: "12%" },
      { term: "Quota", value: "Quota ok" },
      { term: "Agents", value: "2" },
      { term: "Last report", value: "1 min ago" },
      { term: "Room", value: "Room for 2 more agents (limited by RAM)" },
    ]);
    const bare = record({
      cpu_pct: null, cpu_pct_peak_15m: null, mem_total_mb: null, disk_busy_pct: null,
      quota_state: null, sessions: null, room_for: null, room_limit: null,
    });
    expect(machineRows(bare, NOW).map((r) => r.value)).toEqual([
      MACHINE_NOT_REPORTED, MACHINE_NOT_REPORTED, MACHINE_NOT_REPORTED, MACHINE_NOT_REPORTED,
      MACHINE_NOT_REPORTED, "1 min ago", MACHINE_NOT_REPORTED,
    ]);
    expect(machineRows(record({ offline: true, reported_at: at(12) }), NOW)[5].value).toBe("Offline since 12 min");
    expect(roomRowWords({ room_for: 1, room_limit: "offline" })).toBe("Room for 1 more agent");
  });

  it("finds the record of the same member on the folded label, and none for another member or no name", () => {
    expect(machineOfSession([record()], named)?.connection_id).toBe("c-home");
    expect(machineOfSession([record({ member_email: "someone@x.test" })], named)).toBeNull();
    expect(machineOfSession([record({ host_label: null })], { person: named.person, host: null })).toBeNull();
    expect(machineOfSession(null, named)).toBeNull();
  });

  it("draws the tone on the chip only with a record that warns, and no tone or card with no record (flag off)", () => {
    const chip = createElement(MachineChip, { session: named, onOpen: () => {} });
    expect(withRecords(null, chip)).not.toContain("data-agent-machine-tone");
    expect(withRecords([record()], chip)).not.toContain("data-agent-machine-tone");
    const warn = withRecords([record({ offline: true })], chip);
    expect(warn).toContain('data-agent-machine-tone="warning"');
    expect(warn).toContain(MACHINE_CHIP_WARN.split(" ")[0]);
    // A chip with a hover card drops the native tip, so the name is not read twice.
    expect(withRecords([record()], chip)).not.toContain("title=");
    expect(withRecords(null, chip)).toContain("title=");
  });

  it("shows the same rows on the Health line of the dock's machine card, and 'Not reported' with no record", () => {
    const props = { model: m, selection: machineSelection(named), onSelect: () => {}, onOpenTask: () => {}, nameOf: (e: string) => e, nowMs: NOW };
    const on = text(withRecords([record()], createElement(AgentDetails, props)));
    for (const row of machineRows(record(), NOW)) expect(on).toContain(`${row.term} ${row.value}`);
    const off = text(withRecords(null, createElement(AgentDetails, props)));
    expect(off).toContain("Health Not reported");
    // "Machine not named" has no record, so its Health line reads "Not reported".
    const none = text(withRecords([record()], createElement(AgentDetails, { ...props, selection: machineSelection(plain) })));
    expect(none).toContain("Health Not reported");
  });
});
