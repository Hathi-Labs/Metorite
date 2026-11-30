/**
 * WFC-2 fence (task 3256, D223): the inspector of the AI step.
 *
 * An Ask Mira node shows the step and its message, with nothing to choose. A
 * node that names a retired agent (a graph of before) shows that name read
 * only, with the upgrade note, and no select. No node shows the free-text
 * "Model tier" field, because the platform picks the model (D90).
 *
 * Mutation 1: draw a `<select>` of the agents again. "no select" turns red.
 * Mutation 2: put the "Model tier" field back. "no model field" turns red.
 * Mutation 3: drop the note of a retired node. "the upgrade note" turns red.
 *
 * WFC-2c (task 4373): the note says "retired" only for a name of the old
 * registry (`RETIRED_AGENT_NAMES`). An agent of the org or a typo gets the
 * words that Workflows does not offer it. When the catalog offers no agent,
 * an Ask Mira node shows that the AI step did not load, not "retired".
 * Mutation 4: read every unoffered name as retired. The first two WFC-2c cases
 * turn red.
 */
import { createElement } from "react";
import { renderToStaticMarkup } from "react-dom/server";
import { describe, expect, it } from "vitest";

import NodeInspector, { retiredAgentNote, unofferedAgentNote } from "./NodeInspector";
import type { Catalog, WorkflowGraphNode } from "../lib/types";

const catalog: Catalog = {
  node_types: [],
  condition_ops: ["equals"],
  agents: [
    {
      name: "orchestrator",
      label: "Ask Mira",
      description: "Give Mira, the Metorite assistant, a message about the data of this run.",
      tags: [],
      integrations: [],
    },
  ],
  integrations: [],
  tools: [],
  modules: [],
};

const agentNode = (config: Record<string, unknown>, label = "Step"): WorkflowGraphNode => ({
  id: "step_1",
  type: "agent",
  position: { x: 0, y: 0 },
  data: { label, config },
});

const draw = (node: WorkflowGraphNode, served: Catalog = catalog) =>
  renderToStaticMarkup(
    createElement(NodeInspector, {
      node,
      catalog: served,
      upstreamIds: [],
      issues: [],
      triggerKinds: [],
      onConfig: () => {},
      onLabel: () => {},
      onDelete: () => {},
    }),
  );

describe("NodeInspector, the AI step", () => {
  it("shows Ask Mira and its message, with nothing to choose", () => {
    const html = draw(agentNode({ agent: "orchestrator", message: "Sort {{trigger.body}}" }));
    expect(html).toContain("Ask Mira");
    expect(html).toContain("<textarea");
    expect(html).not.toContain("<select");
    expect(html).not.toContain(retiredAgentNote("Ask Mira"));
  });

  it("shows a retired agent read only, with the upgrade note and no select", () => {
    const html = draw(agentNode({ agent: "crm-assistant", message: "Score this lead" }));
    expect(html).toContain("crm-assistant");
    expect(html).toContain(
      "This step uses an assistant that Metorite retired. Replace it with Ask Mira.",
    );
    expect(html).toContain("Score this lead");
    expect(html).not.toContain("<select");
    expect(html).not.toContain("<textarea");
  });

  it("shows no model field, even when an old node stores a model", () => {
    for (const agent of ["orchestrator", "crm-assistant"]) {
      const html = draw(agentNode({ agent, message: "", model: "tier-balanced" }));
      expect(html, agent).not.toContain("Model tier");
      expect(html, agent).not.toContain("tier-balanced");
    }
  });

  it("does not call an agent of the org or a typo retired (WFC-2c)", () => {
    for (const agent of ["lead-scorer", "crm-asistant"]) {
      const html = draw(agentNode({ agent, message: "Score this lead" }));
      expect(html, agent).toContain(agent);
      expect(html, agent).toContain(
        "This step uses an assistant that Workflows does not offer. Replace it with Ask Mira.",
      );
      expect(html, agent).not.toContain("retired");
      expect(html, agent).not.toContain("<textarea");
    }
  });

  it("does not call an Ask Mira node retired when no agent loads (WFC-2c)", () => {
    const html = draw(agentNode({ agent: "orchestrator", message: "Sort" }), {
      ...catalog,
      agents: [],
    });
    expect(html).toContain("The AI step did not load. Reload the page to try again.");
    expect(html).not.toContain("retired");
    expect(html).not.toContain(unofferedAgentNote("Ask Mira"));
  });

  it("still calls a name of the old registry retired when no agent loads", () => {
    const html = draw(agentNode({ agent: "email-assistant", message: "" }), {
      ...catalog,
      agents: [],
    });
    expect(html).toContain(retiredAgentNote("Ask Mira"));
  });

  it("offers Ask Mira to a node with no agent", () => {
    const html = draw(agentNode({ agent: "", message: "" }));
    expect(html).toContain("Use Ask Mira");
    expect(html).not.toContain(retiredAgentNote("Ask Mira"));
  });
});
