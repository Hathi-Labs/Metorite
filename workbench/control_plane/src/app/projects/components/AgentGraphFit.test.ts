/**
 * AMR-24 (task 4809): Fit leaves room for the control bar at the bottom, with the minimap on or off.
 * At 1280 px the last machine row of the whole map stood behind the bar, with the old 6 % pad.
 */
import { describe, expect, it } from "vitest";
import { MINIMAP_SIZE, fitPadding } from "./AgentGraphLens";

const px = (v: unknown): number => parseFloat(String(v));

describe("fitPadding (AMR-24)", () => {
  it("keeps room for the control bar at the bottom while the minimap is off", () => {
    const pad = fitPadding(false) as { bottom: string };
    // The bar is about 40 px tall and stands 15 px above the box edge.
    expect(px(pad.bottom)).toBeGreaterThanOrEqual(56);
  });

  it("keeps room for the minimap at the bottom while it shows", () => {
    const pad = fitPadding(true) as { bottom: string };
    expect(px(pad.bottom)).toBeGreaterThanOrEqual(MINIMAP_SIZE.height);
  });

  it("keeps the same side padding in both cases", () => {
    const off = fitPadding(false) as Record<string, string>;
    const on = fitPadding(true) as Record<string, string>;
    expect([off.top, off.left, off.right]).toEqual([on.top, on.left, on.right]);
  });
});
