/**
 * FO-61b fence (`workflows_app.md` §16.5): the sample data box of the inspector.
 *
 * Mutation 1: show the box for each type. "a step that a safe test runs" turns red.
 * Mutation 2: show the pretty value and not the text. "keeps a wrong text" turns red.
 */
import { createElement } from "react";
import { renderToStaticMarkup } from "react-dom/server";
import { describe, expect, it } from "vitest";

import NodeInspector from "./NodeInspector";
import type { Catalog, NodeType, WorkflowGraphNode } from "../lib/types";

const catalog = {
  node_types: [], condition_ops: [], agents: [], integrations: [], tools: [], modules: [],
  sample_data_types: ["agent", "approval", "human_step", "pm_task", "studio_write", "tool"],
} as Catalog;

const draw = (type: NodeType, sampleText = "", from: Catalog | null = catalog) =>
  renderToStaticMarkup(
    createElement(NodeInspector, {
      node: { id: "n1", type, position: { x: 0, y: 0 }, data: { label: type, config: {} } } as WorkflowGraphNode,
      catalog: from,
      upstreamIds: [],
      issues: [],
      triggerKinds: [],
      onConfig: () => {},
      onLabel: () => {},
      onDelete: () => {},
      sampleText,
      onSampleText: () => {},
    }),
  );

describe("the sample data box", () => {
  it.each(["agent", "approval", "human_step", "pm_task", "studio_write", "tool"] as const)("shows for %s, and says that a real run ignores it", (type) => {
    const html = draw(type);
    expect(html).toContain("Sample data for a safe test");
    expect(html).toContain("A real run ignores it.");
    expect(html).toContain("Write it like this example: {");
    expect(html).toContain("cc-control"); // the shared Textarea
    expect(html).not.toContain("Clear the sample data");
  });

  it.each(["trigger", "condition", "set", "output"] as const)("a step that a safe test runs has no box: %s", (type) => {
    expect(draw(type)).not.toContain("Sample data");
  });

  it("shows nothing before the catalog loads, or from an older gateway", () => {
    expect(draw("tool", "", null)).not.toContain("Sample data");
    expect(draw("tool", "", { ...catalog, sample_data_types: undefined })).not.toContain("Sample data");
  });

  it("keeps a wrong text in the box, says so, and offers Clear", () => {
    const html = draw("agent", "{ half");
    expect(html).toContain(">{ half</textarea>");
    expect(html).toContain('aria-invalid="true"');
    expect(html).toContain("so it is not saved");
    expect(html).toContain("Clear the sample data");
  });
});
