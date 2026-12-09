/**
 * The load count of a screen frame (L1a fix round, P1-1, task 4785).
 *
 * Mutations, each turns a named case red:
 *   - make `load` die at `n > 2` -> "the second load kills the frame".
 *   - let `kill` return true each time -> "a dead frame dies once, and stays dead".
 *   - keep one count for all frames -> "each frame has its own count".
 *   - make `stale` answer false -> "a frame that stops its beat goes within 10 s".
 *   - start the clock at a beat before the load -> "the clock starts at the first load".
 *   - let `rest` touch a frame that did not load -> "a frame that did not load is never stale".
 */
import { describe, expect, it } from "vitest";

import { BEAT_CHECK_MS, BEAT_FIRST_LOAD_LIMIT_MS, BEAT_GRACE_MS, BEAT_LIMIT_MS, createFrameWatch } from "./frameWatch";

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

  it("a frame that stops its beat goes within 10 s of its last beat (L1b D6)", () => {
    expect(BEAT_LIMIT_MS + BEAT_CHECK_MS).toBeLessThanOrEqual(10_000);
    const w = createFrameWatch();
    const f = {};
    w.load(f, 0);
    w.beat(f, 2_000);
    w.beat(f, 4_000);
    // The page checks each second. The last check before the limit keeps the frame.
    expect(w.stale(f, 4_000 + BEAT_LIMIT_MS)).toBe(false);
    expect(w.stale(f, 4_000 + BEAT_LIMIT_MS + BEAT_CHECK_MS)).toBe(true);
    expect(w.isDead(f)).toBe(true);
    expect(w.stale(f, 60_000)).toBe(false);
    // A beat after the death does not bring the frame back.
    w.beat(f, 60_000);
    expect(w.isDead(f)).toBe(true);
  });

  it("a frame that beats stays, and the first beat must come within the limit of the load", () => {
    const w = createFrameWatch();
    const f = {};
    w.load(f, 1_000);
    for (let t = 1_000; t <= 60_000; t += 2_000) {
      w.beat(f, t);
      expect(w.stale(f, t + BEAT_CHECK_MS)).toBe(false);
    }
    const g = {};
    w.load(g, 0);
    expect(w.stale(g, BEAT_LIMIT_MS + BEAT_CHECK_MS)).toBe(true);
  });

  it("the clock starts at the first load, even after an early beat", () => {
    const w = createFrameWatch();
    const f = {};
    w.beat(f, 0);
    w.load(f, 20_000);
    expect(w.stale(f, 20_000 + BEAT_CHECK_MS)).toBe(false);
  });

  // Fix round, review P2. Mutation: put back `!loads.has(frame)` in `stale` -> this case fails.
  it("a frame that mounted and never loaded goes when no beat comes within the limit", () => {
    const w = createFrameWatch();
    const f = {};
    w.mount(f, 0);
    expect(w.stale(f, BEAT_LIMIT_MS)).toBe(false);
    expect(w.stale(f, BEAT_LIMIT_MS + BEAT_CHECK_MS)).toBe(true);
    expect(w.isDead(f)).toBe(true);
  });

  // STU-CF-R2 (b): the scripts of a heavy screen (about 2 MB) block the beat before the first load.
  it("a frame that is slow to its first load is not stale before the longer limit", () => {
    const w = createFrameWatch({ codeFirst: true });
    const f = {};
    w.mount(f, 0);
    w.beat(f, 100);
    expect(BEAT_FIRST_LOAD_LIMIT_MS).toBeGreaterThan(BEAT_LIMIT_MS);
    expect(w.stale(f, 100 + BEAT_LIMIT_MS + BEAT_CHECK_MS)).toBe(false);
    w.load(f, 20_000);
    expect(w.stale(f, 20_000 + BEAT_LIMIT_MS)).toBe(false);
    expect(w.stale(f, 20_000 + BEAT_LIMIT_MS + BEAT_CHECK_MS)).toBe(true);
  });

  // STU-CF-R2 (a): a hidden tab throttles the timers, so the last beat is old when the tab shows again.
  it("a tab that shows again gives the frame a grace window to beat", () => {
    const w = createFrameWatch({ codeFirst: true });
    const f = {};
    w.load(f, 0);
    w.beat(f, 1_000);
    // Hidden for ten minutes: the parent rested at its last tick, the frame did not beat.
    w.rest(f, 600_000);
    w.resume(f, 660_000);
    expect(w.stale(f, 660_000 + BEAT_CHECK_MS)).toBe(false);
    expect(w.stale(f, 660_000 + BEAT_GRACE_MS + BEAT_LIMIT_MS)).toBe(false);
    // A frame that beats after the return stays.
    w.beat(f, 662_000);
    expect(w.stale(f, 662_000 + BEAT_LIMIT_MS)).toBe(false);
    // A frame that never beats again still dies.
    expect(w.stale(f, 660_000 + BEAT_GRACE_MS + BEAT_LIMIT_MS + BEAT_CHECK_MS)).toBe(true);
    const g = {};
    expect(() => w.resume(g, 0)).not.toThrow();
    expect(w.stale(g, 100_000)).toBe(false);
  });

  it("a later mount and a slow first load never move the clock back", () => {
    const w = createFrameWatch();
    const f = {};
    w.mount(f, 0);
    w.beat(f, 1_000);
    w.mount(f, 50_000);
    expect(w.stale(f, 1_000 + BEAT_LIMIT_MS + BEAT_CHECK_MS)).toBe(true);
    const g = {};
    w.mount(g, 0);
    w.beat(g, 2_000);
    w.load(g, 8_000);
    expect(w.stale(g, 8_000 + BEAT_LIMIT_MS)).toBe(false);
  });

  it("a frame with no clock is never stale, and a rest starts the clock again", () => {
    const w = createFrameWatch();
    const f = {};
    w.rest(f, 0);
    expect(w.stale(f, 100_000)).toBe(false);
    w.load(f, 0);
    w.rest(f, 50_000);
    expect(w.stale(f, 50_000 + BEAT_CHECK_MS)).toBe(false);
    expect(w.stale(f, 50_000 + BEAT_LIMIT_MS + BEAT_CHECK_MS)).toBe(true);
  });
  // STU-LAND review P0d of PR 4156: off the code-first fact a shown tab gives no grace, as on main.
  it("off the code-first fact, resume changes nothing", () => {
    const w = createFrameWatch();
    const f = {};
    w.load(f, 0);
    w.beat(f, 1_000);
    w.resume(f, 600_000);
    expect(w.stale(f, 1_000 + BEAT_LIMIT_MS + BEAT_CHECK_MS)).toBe(true);
  });
});
