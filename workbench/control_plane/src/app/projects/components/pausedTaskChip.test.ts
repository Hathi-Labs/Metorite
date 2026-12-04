/**
 * FLEET-4 (task 5084). The limit chip of a task card and of the task page:
 * its words for each wire word, its colour from `statusAccent.ts`, and
 * nothing when the gateway sends no key.
 */
import { createElement } from "react";
import { renderToStaticMarkup } from "react-dom/server";
import { describe, expect, it } from "vitest";

import { agentPausedLimitChip } from "@/lib/statusAccent";

import { PausedLimitChip } from "./AgentSessionCard";
import { type AgentRun, type PausedLimit, mergeRun, pausedLimitOf, pausedTaskText } from "../lib/agentRuns";

const draw = (limit: PausedLimit | null | undefined, resetsAt?: string | null) =>
  renderToStaticMarkup(createElement(PausedLimitChip, { limit, resetsAt, onTask: true }));

describe("the limit chip on a task", () => {
  it("names the reset time in UTC for a subscription limit", () => {
    const out = draw("usage_limit", "2026-12-04T09:30:00+02:00");
    expect(out).toContain("Resumes at 07:30 UTC");
    expect(out).toContain("It resets on 2026-12-04 at 07:30 UTC.");
  });

  it("keeps the plain words with no reset time or a damaged one", () => {
    expect(pausedTaskText("usage_limit", null)).toBe("Paused: limit");
    expect(pausedTaskText("usage_limit", "soon")).toBe("Paused: limit");
  });

  it("names the act for credits and for a sign-in, with no time", () => {
    expect(pausedTaskText("credits_out", "2026-12-04T09:30:00Z")).toBe("Needs credits");
    expect(pausedTaskText("signed_out", "2026-12-04T09:30:00Z")).toBe("Needs a sign-in");
  });

  it("wears the status colour of statusAccent", () => {
    expect(draw("credits_out")).toContain(agentPausedLimitChip());
  });

  it("draws nothing with no key and no limit", () => {
    expect(draw(pausedLimitOf(undefined))).toBe("");
    expect(draw(null)).toBe("");
  });

  it("drops a held reset time when a fresh run has no key", () => {
    const held = { id: "r", paused_limit: "usage_limit", paused_resets_at: "2026-12-04T09:30:00Z" } as AgentRun;
    const next = mergeRun(held, { id: "r" } as AgentRun);
    expect("paused_resets_at" in next).toBe(false);
  });
});
