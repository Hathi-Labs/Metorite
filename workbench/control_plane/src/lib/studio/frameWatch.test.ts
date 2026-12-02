/**
 * The load count of a screen frame (L1a fix round, P1-1, task 4785).
 *
 * Mutations, each turns a named case red:
 *   - make `load` die at `n > 2` -> "the second load kills the frame".
 *   - let `kill` return true each time -> "a dead frame dies once, and stays dead".
 *   - keep one count for all frames -> "each frame has its own count".
 */
import { describe, expect, it } from "vitest";

import { createFrameWatch } from "./frameWatch";

describe("the frame watch", () => {
  it("the first load is the srcdoc, and the second load kills the frame", () => {
    const w = createFrameWatch();
    const f = {};
    expect(w.load(f)).toBe(false);
    expect(w.isDead(f)).toBe(false);
    expect(w.load(f)).toBe(true);
    expect(w.isDead(f)).toBe(true);
  });

  it("a dead frame dies once, and stays dead", () => {
    const w = createFrameWatch();
    const f = {};
    w.load(f);
    expect(w.load(f)).toBe(true);
    expect(w.load(f)).toBe(false);
    expect(w.left(f)).toBe(false);
    expect(w.isDead(f)).toBe(true);
  });

  it("the left event kills the frame before its second load", () => {
    const w = createFrameWatch();
    const f = {};
    w.load(f);
    expect(w.left(f)).toBe(true);
    expect(w.isDead(f)).toBe(true);
    expect(w.load(f)).toBe(false);
  });

  it("each frame has its own count", () => {
    const w = createFrameWatch();
    const a = {};
    const b = {};
    expect(w.load(a)).toBe(false);
    expect(w.load(b)).toBe(false);
    expect(w.isDead(a) || w.isDead(b)).toBe(false);
    expect(w.load(b)).toBe(true);
    expect(w.isDead(a)).toBe(false);
  });
});
