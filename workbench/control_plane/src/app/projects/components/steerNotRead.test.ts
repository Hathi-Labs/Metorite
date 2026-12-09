/**
 * SW-64b (task 5620, `agent_coordination.md` §5.11). "Steer not read": the
 * map parse keeps `steer_unread` of a session node, the lens and the session
 * card show the chip for a count above 0, and the run panel shows the line.
 * A count of 0, a bad value and a missing key draw nothing.
 */
import { createElement } from "react";
import { renderToStaticMarkup } from "react-dom/server";
import { describe, expect, it } from "vitest";

import { accentForHue } from "@/lib/statusAccent";

import { buildLensModel } from "../lib/agentLenses";
import { mapOf, run, session } from "../lib/agentLensesFixtures";
import { type AgentRun, STEER_NOT_READ_TEXT, mergeRun, steerNotRead, steerUnreadOf } from "../lib/agentRuns";
import { SteerNotReadLine } from "./AgentRunPanel";
import { SessionCard, SteerNotReadChip, sessionSpoken } from "./AgentSessionCard";

const NO_KEY = Symbol("no key");
const ONE = { count: 1, oldest_at: "2026-12-08T10:00:00Z" };
const NONE = { count: 0, oldest_at: null };

const mapWith = (value: unknown) =>
  mapOf([session("lane", value === NO_KEY ? {} : { steer_unread: value })], [run("r1", "lane")]);

const lensOf = (value: unknown) => {
  const model = buildLensModel(mapWith(value));
  return model.sessions.find((s) => s.id === "lane")!;
};

const card = (value: unknown, onMap: boolean) =>
  renderToStaticMarkup(
    createElement(SessionCard, { session: lensOf(value), nowMs: Date.parse("2026-12-08T10:20:00Z"), onOpen: () => {}, onMap }),
  );

describe("the map parse of steer_unread (SW-64b)", () => {
  it("keeps the count and the oldest time of a node", () => {
    expect(mapWith(ONE).sessions[0].steer_unread).toEqual(ONE);
    expect(mapWith(NONE).sessions[0].steer_unread).toEqual(NONE);
  });

  it("has no key when the gateway sends none, and null for a bad value", () => {
    expect("steer_unread" in mapWith(NO_KEY).sessions[0]).toBe(false);
    for (const bad of [null, "1", { count: -1 }, { count: 1.5 }, [1]]) {
      expect(mapWith(bad).sessions[0].steer_unread, JSON.stringify(bad)).toBeNull();
    }
  });
});

describe("the session card chip (SW-64b)", () => {
  it("shows the chip for a count above 0, on the map card and the board card", () => {
    expect(lensOf(ONE).steerNotRead).toBe(true);
    for (const onMap of [true, false]) {
      const out = card(ONE, onMap);
      expect(out).toContain("data-agent-steer-unread");
      expect(out).toContain(STEER_NOT_READ_TEXT);
    }
    expect(sessionSpoken(lensOf(ONE), Date.parse("2026-12-08T10:20:00Z"))).toContain(`${STEER_NOT_READ_TEXT}.`);
  });

  it("hides the chip for a count of 0 and for a missing key", () => {
    for (const value of [NONE, NO_KEY, null]) {
      expect("steerNotRead" in lensOf(value)).toBe(false);
      for (const onMap of [true, false]) {
        expect(card(value, onMap)).not.toContain("data-agent-steer-unread");
      }
    }
  });

  it("takes its colour from statusAccent", () => {
    const out = renderToStaticMarkup(createElement(SteerNotReadChip, { on: true }));
    for (const cls of accentForHue("amber").chip.split(" ")) expect(out).toContain(cls);
    expect(renderToStaticMarkup(createElement(SteerNotReadChip, {}))).toBe("");
  });
});

describe("the run panel line (SW-64b)", () => {
  const draw = (value: unknown) => renderToStaticMarkup(createElement(SteerNotReadLine, { value }));

  it("shows the line for a count above 0, with no body and no sender", () => {
    const out = draw({ count: 2, oldest_at: ONE.oldest_at });
    expect(out).toContain("data-agent-steer-unread");
    expect(out).toContain(STEER_NOT_READ_TEXT);
    expect(out).toContain("2 steers");
  });

  it("hides the line for 0, a missing key and a bad value", () => {
    for (const value of [NONE, undefined, null, { count: "1" }]) {
      expect(draw(value), JSON.stringify(value)).toBe("");
    }
    expect(steerNotRead(ONE)).toBe(true);
    expect(steerUnreadOf({ count: 3 })).toEqual({ count: 3, oldest_at: null });
  });

  it("drops a held line when a fresh read has no key", () => {
    const held = { id: "r1", steer_unread: ONE } as unknown as AgentRun;
    const fresh = { id: "r1" } as unknown as AgentRun;
    expect("steer_unread" in mergeRun(held, fresh)).toBe(false);
  });
});
