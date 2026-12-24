/**
 * FO-60 fence (`workflows_app.md` §16.4): the time limit of one step.
 *
 * Mutation 1: drop the `max` of `stepTimeoutProblem`. "names the ceiling" turns red.
 * Mutation 2: show the field with no ceiling. "a step type with no ceiling" turns red.
 * Mutation 3: make the `onChange` of the inspector do nothing. "writes the setting" turns red.
 */
import { createElement } from "react";
import { renderToStaticMarkup } from "react-dom/server";
import { describe, expect, it, vi } from "vitest";

import NodeInspector from "./NodeInspector";
import StepTimeoutField, { stepTimeoutProblem, stepTimeoutValue } from "./StepTimeoutField";
import type { Catalog, NodeType, WorkflowGraphNode } from "../lib/types";

const catalog: Catalog = {
  node_types: [],
  condition_ops: [],
  agents: [],
  integrations: [],
  tools: [],
  modules: [],
  step_timeouts: { agent: 600, tool: 120, module: 10 },
};

/** The field as the inspector draws it, with its real `onChange`. No DOM here. */
const field = vi.hoisted(() => {
  const seen: { onChange?: (e: { target: { value: string } }) => void } = {};
  return {
    seen,
    capture(render: () => void) {
      render();
      return (value: string) => seen.onChange!({ target: { value } });
    },
  };
});
vi.mock("./StepTimeoutField", async (load) => {
  const real = await load<typeof import("./StepTimeoutField")>();
  return {
    ...real,
    default: (props: Parameters<typeof StepTimeoutField>[0]) => {
      const el = real.default(props);
      // label > [span, input, span]
      field.seen.onChange = el?.props.children[1].props.onChange;
      return el;
    },
  };
});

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
  it.each([["agent", 600], ["tool", 120], ["module", 10]] as const)("%s shows its own limit", (type, max) => {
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

  it("writes the setting of the node, and an emptied field clears it", () => {
    const onConfig = vi.fn();
    const tree = createElement(NodeInspector, {
      node: { id: "n1", type: "tool", position: { x: 0, y: 0 }, data: { label: "t", config: {} } } as WorkflowGraphNode,
      catalog,
      upstreamIds: [],
      issues: [],
      triggerKinds: [],
      onConfig,
      onLabel: () => {},
      onDelete: () => {},
    });
    const change = field.capture(() => renderToStaticMarkup(tree));
    change("30");
    change("");
    expect(onConfig.mock.calls).toEqual([[{ timeout_seconds: 30 }], [{ timeout_seconds: undefined }]]);
  });

  it("an empty field removes the setting", () => {
    expect(stepTimeoutValue("  ")).toBeUndefined();
    expect(JSON.stringify({ timeout_seconds: stepTimeoutValue("") })).toBe("{}");
    expect(stepTimeoutValue("30")).toBe(30);
  });
});
