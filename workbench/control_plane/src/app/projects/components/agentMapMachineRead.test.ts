/**
 * LIMIT-1c (task 4704): when the SW-103 map asks for the machine record. With
 * the limit flag off, no session has the `paused_limit` key, so the view
 * enables no read and sends no extra request.
 */
import { createElement } from "react";
import { renderToStaticMarkup } from "react-dom/server";
import { beforeEach, describe, expect, it, vi } from "vitest";

import { mapOf, run, session } from "../lib/agentLensesFixtures";
import { AgentMapView } from "./AgentMapView";

const asked = vi.hoisted(() => [] as boolean[]);
vi.mock("../lib/useAgentMachines", () => ({
  useAgentMachines: (enabled = true) => {
    asked.push(enabled);
    return { read: { kind: "loading" }, reload: () => {} };
  },
}));

const draw = (over: Record<string, unknown>, props: { phone?: boolean; initialByMachine?: boolean } = {}) =>
  renderToStaticMarkup(
    createElement(AgentMapView, {
      read: { kind: "ready", map: mapOf([session("a"), session("b", over)], [run("r1", "a")]) },
      showQuiet: false,
      onShowQuiet: () => {},
      phone: false,
      initialByMachine: true,
      ...props,
    }),
  );

describe("the machine read of the SW-103 map (LIMIT-1c)", () => {
  beforeEach(() => {
    asked.length = 0;
  });
  it("reads nothing when no session has the paused_limit key", () => {
    draw({});
    expect(asked).toEqual([false]);
  });
  it.each([null, "usage_limit"])("reads when a session has the key with %s", (value) => {
    draw({ paused_limit: value });
    expect(asked).toEqual([true]);
  });
  it("reads nothing without Group by machine, or on a phone", () => {
    draw({ paused_limit: null }, { initialByMachine: false });
    draw({ paused_limit: null }, { phone: true });
    expect(asked).toEqual([false, false]);
  });
});
