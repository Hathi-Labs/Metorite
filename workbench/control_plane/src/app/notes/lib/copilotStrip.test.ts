/**
 * Task 5060. A stopped copilot run must not read as "Listening" on the
 * recording screen. The gateway marks the stop with `refs.stopped`.
 */
import { describe, expect, it } from "vitest";
import { eventKey, isStopEvent, ringStopped, stripFrame, stripLine, takeNew } from "./copilotStrip";

describe("isStopEvent", () => {
  it("is true only for a status event marked stopped", () => {
    expect(isStopEvent({ kind: "status", refs: { stopped: true } })).toBe(true);
    expect(isStopEvent({ kind: "status", refs: {} })).toBe(false);
    expect(isStopEvent({ kind: "suggestion", refs: { stopped: true } })).toBe(false);
    expect(isStopEvent(null)).toBe(false);
    expect(isStopEvent(undefined)).toBe(false);
  });
});

describe("stripLine", () => {
  it("says off when the switch is off, even after a stop", () => {
    expect(stripLine(false, true, 3)).toBe("Off for this meeting.");
  });

  it("shows the stop and the next step in place of Listening", () => {
    const line = stripLine(true, true, 2);
    expect(line).not.toContain("Listening");
    expect(line).toContain("Turn it off and on");
  });

  it("counts the suggestions while it listens", () => {
    expect(stripLine(true, false, 0)).toMatch(/^Listening/);
    expect(stripLine(true, false, 1)).toBe("Listening · 1 suggestion so far");
    expect(stripLine(true, false, 2)).toBe("Listening · 2 suggestions so far");
  });
});

describe("ringStopped (task 5075)", () => {
  const tip = { kind: "suggestion" as const, refs: {} };
  const stop = { kind: "status" as const, refs: { stopped: true } };
  const listening = { kind: "status" as const, refs: {} };

  it("reads a stop that follows old suggestions of an earlier run", () => {
    expect(ringStopped([listening, tip, tip, stop])).toBe(true);
  });

  it("reads a fresh start after a stop as running", () => {
    expect(ringStopped([tip, listening])).toBe(false);
  });

  it("is false for an empty ring or one with no status", () => {
    expect(ringStopped([])).toBe(false);
    expect(ringStopped([tip])).toBe(false);
  });
});

describe("stripFrame (task 5075)", () => {
  it("gives a stop a frame that differs from on and off", () => {
    const on = stripFrame(true, false);
    const off = stripFrame(false, false);
    const stopped = stripFrame(true, true);
    expect(new Set([on, off, stopped]).size).toBe(3);
    expect(stopped).toContain("warning");
    expect(stripFrame(false, true)).toBe(off);
  });
});

describe("takeNew (task 5132)", () => {
  const a = { ts: 1, kind: "suggestion" as const, text: "Ask about the budget" };
  const b = { ts: 2, kind: "suggestion" as const, text: "Quote the pilot price" };

  it("counts each event once when a reconnect replays the ring", () => {
    const seen = new Set<string>();
    let count = 0;
    for (const e of [a, b, a, b]) if (takeNew(seen, e)) count += 1;
    expect(count).toBe(2);
  });

  it("counts a later event after a replay", () => {
    const seen = new Set<string>();
    expect([a, b, a, b, { ...b, ts: 3 }].filter((e) => takeNew(seen, e))).toHaveLength(3);
  });

  it("gives the same key the console page uses", () => {
    expect(eventKey(a)).toBe("1|suggestion|Ask about the budget");
    expect(eventKey({ ...a, ts: null })).toBe("|suggestion|Ask about the budget");
  });
});
