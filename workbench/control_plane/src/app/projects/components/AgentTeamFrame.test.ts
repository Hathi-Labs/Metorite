/**
 * AMR-8 (task 4209): the frame of a team and a rolled-up team, as drawn. A
 * server render draws no node of `@xyflow/react`, so these tests render each
 * part by itself.
 */
import { createElement } from "react";
import { renderToStaticMarkup } from "react-dom/server";
import { describe, expect, it, vi } from "vitest";

import { GRAPH_H, type GraphOptions, layoutGraph } from "../lib/agentGraph";
import { buildLensModel } from "../lib/agentLenses";
import { run, session } from "../lib/agentLensesFixtures";
import { parseAgentMap } from "../lib/agentMap";
import { NEW_VIEW } from "../lib/agentScale";
import { OPEN_TREE, toggleFold, wholeTree } from "../lib/agentTree";
import { GraphCard, ROLLUP_FIT, TeamFrame, foldHolder } from "./AgentGraphLens";

const NOW = Date.parse("2026-11-26T12:00:00Z");
const sessions = [
  session("o", { role: "orchestrator", name: "<b>lead</b>" }),
  session("b", { role: "builder" }),
  session("v", { role: "verifier" }),
];
const map = parseAgentMap({
  sessions,
  runs: sessions.map((s) => run(`r-${s.id}`, s.id)),
  lines: [
    { from: "o", to: "b", kind: "hands_off_to" },
    { from: "o", to: "v", kind: "verifies" },
  ],
  count: 3,
  truncated: false,
  viewer: "admin",
})!;
const model = buildLensModel(map, new Map(), { email: "ana@x.test" });
const options = (folds = OPEN_TREE): GraphOptions => ({
  ...NEW_VIEW, mode: "all", person: "", find: "", pin: null, unit: 1, nameOf: (e) => e, whole: { folds, subs: new Map() },
});
const text = (html: string) => html.replace(/<[^>]*>/g, " ").replace(/\s+/g, " ");

describe("the frame of a team (AMR-8)", () => {
  const g = layoutGraph(model, options());
  const frame = g.frames![0];
  const lead = g.nodes.find((n) => n.id === "s:o")!;

  it("says its topology, (inferred), and its count, and its chevron folds the orchestrator", () => {
    const onFold = vi.fn();
    const html = renderToStaticMarkup(createElement(TeamFrame, { data: { frame, lead, onFold, namesOnly: false } }));
    const out = text(html);
    expect(out).toContain("Pipeline (inferred)");
    expect(out).toContain("3 agents · 1 verifier");
    expect(html).toContain('data-agent-team="pipeline"');
    expect(html).toContain("data-agent-team-inferred");
    expect(html).toContain("data-agent-chevron");
    // The agent's own name is untrusted text.
    expect(html).toContain("&lt;b&gt;lead&lt;/b&gt;");
    expect(html).not.toContain("<b>lead</b>");
  });

  it("draws no chevron on a frame with no orchestrator to fold", () => {
    const html = renderToStaticMarkup(createElement(TeamFrame, { data: { frame, lead: null, onFold: () => {}, namesOnly: false } }));
    expect(html).not.toContain("data-agent-chevron");
  });

  it("draws a rolled-up team as one card: Pipeline · 3 agents · working", () => {
    const rolled = layoutGraph(model, options(toggleFold(OPEN_TREE, wholeTree(model, { person: "" }), "s:o", false)));
    const node = rolled.nodes.find((n) => n.id === "s:o")!;
    const data = {
      node, selected: false, dim: false, nowMs: NOW, nameOf: (e: string) => e, subsOpen: false, namesOnly: false,
      onPick: () => {}, onFold: () => {}, onHover: () => {}, onToggleSubs: () => {}, onRest: () => {},
      onBucket: () => {}, onPickSession: () => {}, onPickId: () => {}, reach: null,
    } as unknown as Parameters<typeof GraphCard>[0]["data"];
    const out = text(renderToStaticMarkup(createElement(GraphCard, { data })));
    expect(out).toContain("Pipeline (inferred) · 3 agents · working");
  });
});

describe("the review fixes of the frame (AMR-8)", () => {
  const tree = wholeTree(model, { person: "" });
  const open = layoutGraph(model, options());
  const rolled = layoutGraph(model, options(toggleFold(OPEN_TREE, tree, "s:o", false)));
  const cardOf = (g: typeof open, namesOnly: boolean) => {
    const node = g.nodes.find((n) => n.id === "s:o")!;
    const data = {
      node, selected: false, dim: false, nowMs: NOW, nameOf: (e: string) => e, subsOpen: false, namesOnly,
      onPick: () => {}, onFold: () => {}, onHover: () => {}, onToggleSubs: () => {}, onRest: () => {},
      onBucket: () => {}, onPickSession: () => {}, onPickId: () => {}, reach: null,
    } as unknown as Parameters<typeof GraphCard>[0]["data"];
    return renderToStaticMarkup(createElement(GraphCard, { data }));
  };

  it("keeps the focus with the fold: the frame chevron and the card chevron name the same fold", () => {
    expect(foldHolder(open, "s:o")).toBe("frame");
    expect(foldHolder(rolled, "s:o")).toBe("node");
    const lead = open.nodes.find((n) => n.id === "s:o")!;
    const frameHtml = renderToStaticMarkup(createElement(TeamFrame, { data: { frame: open.frames![0], lead, onFold: () => {}, namesOnly: false } }));
    expect(frameHtml).toContain('data-agent-fold="s:o"');
    expect(cardOf(rolled, false)).toContain('data-agent-fold="s:o"');
    // The open card holds no chevron of its own: the frame holds the fold.
    expect(cardOf(open, false)).not.toContain('data-agent-fold="s:o"');
  });

  it("fits the rollup of a rolled-up team: its own line, and two large lines that fit the card", () => {
    const tall = ROLLUP_FIT.pad + ROLLUP_FIT.nameLine + ROLLUP_FIT.team * ROLLUP_FIT.line;
    expect(tall).toBeLessThanOrEqual(GRAPH_H.orch);
    const small = cardOf(rolled, false);
    expect(small).toMatch(/data-agent-rollup="" title="Pipeline \(inferred\) · 3 agents · working"/);
    const large = cardOf(rolled, true);
    expect(large).toContain('data-agent-rollup="large" title="Pipeline · 3 agents · working"');
    expect(large).toContain("line-clamp-2");
  });
});
