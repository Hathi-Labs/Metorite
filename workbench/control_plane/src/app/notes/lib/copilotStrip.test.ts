/**
 * Task 5060. A stopped copilot run must not read as "Listening" on the
 * recording screen. The gateway marks the stop with `refs.stopped`.
 */
import { describe, expect, it } from "vitest";
import { isStopEvent, stripLine } from "./copilotStrip";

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
