/**
 * FO-60 fence (`workflows_app.md` §16.4): the time limit of one step.
 *
 * Mutation 1: drop the `max` of `stepTimeoutProblem`. "names the ceiling" turns red.
 * Mutation 2: show the field with no ceiling. "a step type with no ceiling" turns red.
 */
import { createElement } from "react";
import { renderToStaticMarkup } from "react-dom/server";
import { describe, expect, it } from "vitest";

import NodeInspector from "./NodeInspector";
import { stepTimeoutProblem, stepTimeoutValue } from "./StepTimeoutField";
import type { Catalog, NodeType, WorkflowGraphNode } from "../lib/types";

const catalog: Catalog = {
  node_types: [],
  condition_ops: [],
  agents: [],
  integrations: [],
  tools: [],
  modules: [],
  step_timeouts: { agent: 600, tool: 120, module: 15 },
};

const draw = (type: NodeType, config: Record<string, unknown> = {}, from: Catalog | null = catalog) =>
  renderToStaticMarkup(
    createElement(NodeInspector, {
      node: { id: "n1", type, position: { x: 0, y: 0 }, data: { label: type, config } } as WorkflowGraphNode,
      catalog: from,
      upstreamIds: [],
      issues: [],
      triggerKinds: [],
      onConfig: () => {},
      onLabel: () => {},
      onDelete: () => {},
    }),
  );

describe("the time limit of a step", () => {
  it.each([["agent", 600], ["tool", 120], ["module", 15]] as const)("%s shows its own limit", (type, max) => {
    const html = draw(type);
    expect(html).toContain("Stop this step after (seconds)");
    expect(html).toContain(`limit of ${max} seconds`);
  });

  it.each(["trigger", "approval", "wait", "human_step", "studio_write", "output"] as const)(
    "a step type with no ceiling shows no field: %s",
    (type) => expect(draw(type)).not.toContain("Stop this step after"),
  );

  it("shows no field before the catalog loads", () => {
    expect(draw("tool", {}, null)).not.toContain("Stop this step after");
  });

  it("names the ceiling for a value above it", () => {
    expect(draw("tool", { timeout_seconds: 121 })).toContain("Use a whole number from 1 to 120.");
    expect(stepTimeoutProblem(120, 120)).toBeNull();
    for (const bad of [0, -1, 1.5, 121, "ten", true]) expect(stepTimeoutProblem(bad, 120)).not.toBeNull();
  });

  it("an empty field removes the setting", () => {
    expect(stepTimeoutValue("  ")).toBeUndefined();
    expect(JSON.stringify({ timeout_seconds: stepTimeoutValue("") })).toBe("{}");
    expect(stepTimeoutValue("30")).toBe(30);
  });
});
