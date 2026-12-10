/**
 * Task 5611. A page overlay leaves room for a dock that sits beside the page,
 * and for no other form of the assistant.
 */
import { describe, expect, it } from "vitest";

import { assistantRoom, DOCK_MIN_VIEWPORT } from "./assistant";

const docked = { open: true, mode: "dock" as const, width: 400 };

describe("assistantRoom", () => {
  it("is the width of a dock beside the page", () => {
    expect(assistantRoom(docked, 1440, false)).toBe(400);
    expect(assistantRoom(docked, DOCK_MIN_VIEWPORT, false)).toBe(400);
  });

  it("is 0 for a dock that floats over the page, so the overlay stays above it", () => {
    expect(assistantRoom(docked, DOCK_MIN_VIEWPORT - 1, false)).toBe(0);
  });

  it("is 0 when closed, on a phone and in the full view", () => {
    expect(assistantRoom({ ...docked, open: false }, 1440, false)).toBe(0);
    expect(assistantRoom(docked, 390, true)).toBe(0);
    expect(assistantRoom({ ...docked, mode: "full" }, 1440, false)).toBe(0);
  });
});
