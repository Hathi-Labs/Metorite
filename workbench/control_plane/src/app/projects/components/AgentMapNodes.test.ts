/**
 * The node cards of the map (WS-MCP AMR-5). A server render draws no node of
 * `@xyflow/react`, so these tests render each card by itself.
 */
import { type ReactElement, createElement } from "react";
import { renderToStaticMarkup } from "react-dom/server";
import { describe, expect, it, vi } from "vitest";

import { limitsOfSessions, parseAgentMachines } from "../lib/agentMachines";
import { type GraphNode, layoutGraph } from "../lib/agentGraph";
import { type LensSession, buildLensModel } from "../lib/agentLenses";
import { mapOf, run, session, splitFleet } from "../lib/agentLensesFixtures";
import { MACHINE_LIMIT_H, NODE_H, type MapSession, agentMapOutline, layoutAgentMap, machineLimitsHeight } from "../lib/agentMap";
import { pausedLimitOf } from "../lib/agentRuns";
import { AgentMapView, MapNodeCard } from "./AgentMapView";
import { AgentsOutline } from "./AgentsOutline";
import { SessionCard } from "./AgentSessionCard";
import { ReactFlowProvider } from "@xyflow/react";
import { batonBoard } from "../lib/agentBaton";
import { programStrip } from "../lib/agentProgram";
import { NEW_VIEW, foldView } from "../lib/agentScale";
import { AgentDetails, machineSelection, selectionNodeId, selectionTitle } from "./AgentDetails";
import { MACHINE_CHIP_CLASS, MachineChip, WORK_LINE_CLASS, machineChipLabel } from "./AgentSessionCard";
import { CHEVRON_TIP, GraphCard, NODE_MOVE, ROLLUP_FIT, Rollup, readingOrder } from "./AgentGraphLens";
import { GRAPH_H, GRAPH_W, labelWidth } from "../lib/agentGraph";
import { FOLDED_TREE, NO_MACHINE_WORD, OPEN_TREE, foldsToLevel, subsNodeId, toggleFold, wholeTree } from "../lib/agentTree";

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
  it("draws no machine node by default", () => {
    expect(g.nodes.some((n) => n.kind === "machine")).toBe(false);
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
    const chip = MachineChip({ session: named, onOpen }) as ReactElement<{ onClick: (e: { stopPropagation: () => void }) => void }>;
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
    expect(out).toContain(`title="${NO_MACHINE_WORD}"`);
    expect(out).toContain(`aria-label="${machineChipLabel(NO_MACHINE_WORD)}"`);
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
  it("gives a machine node no limit of the machine of a lane that hangs under it", () => {
    // The lane runs on gcp-box, under the orchestrator on VJ PC. Its limit is not the limit of VJ PC.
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
    const only = machines(graph);
    expect(only.map((n) => n.label.toLowerCase())).toEqual(["vj pc"]);
    expect(card(only[0])).not.toContain("data-machine-limit");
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
