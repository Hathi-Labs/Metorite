// @vitest-environment node
/**
 * Task 6459. The page counts its changes, and a screen asks (`changesLeft.ts`).
 *
 * Mutations: look at once while a write waits, and "a fast write" fails. Drop the look after a write, and "asks
 * again" fails. Drop `live`, and "a stopped watch" fails.
 */
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

import { watchChanges } from "./changesLeft";
import type { PageChanges, StudioDataDoor } from "../dataDoor";

function world() {
  const now = { left: 5, card: false };
  let asked = 0;
  const door: StudioDataDoor = {
    scope: "t", read: async () => [], run: async () => ({ ok: true }),
    changes: async () => { asked += 1; return { ...now }; },
  };
  const told: PageChanges[] = [];
  return { now, door, told, tell: (c: PageChanges) => { told.push(c); }, asked: () => asked };
}

describe("the changes that a page can still send (task 6459)", () => {
  beforeEach(() => { vi.useFakeTimers(); });
  afterEach(() => { vi.useRealTimers(); });

  it("asks at the start, and asks again after each write", async () => {
    const w = world();
    watchChanges(w.door, false, w.tell)();
    const stop = watchChanges(w.door, false, w.tell);
    w.now.left = 4;
    await vi.advanceTimersByTimeAsync(0);
    expect(w.told).toEqual([{ left: 5, card: false }]);
    stop();
    watchChanges(w.door, false, w.tell);
    await vi.advanceTimersByTimeAsync(5000);
    expect(w.told.at(-1)).toEqual({ left: 4, card: false });
    expect(w.asked()).toBe(3);
  });

  it("a fast write looks for no card, and a slow one tells of the card that waits", async () => {
    const w = world();
    w.now.card = true;
    const stop = watchChanges(w.door, true, w.tell);
    await vi.advanceTimersByTimeAsync(900);
    expect(w.asked()).toBe(0);
    await vi.advanceTimersByTimeAsync(200);
    expect(w.told).toEqual([{ left: 5, card: true }]);
    stop();
    await vi.advanceTimersByTimeAsync(5000);
    expect(w.asked()).toBe(1);
  });

  it("a stopped watch tells nothing, a failed look tells nothing, and a door with no count is never asked", async () => {
    const w = world();
    watchChanges(w.door, false, w.tell)();
    watchChanges({ ...w.door, changes: async () => { throw new Error("busy"); } }, false, w.tell);
    watchChanges({ scope: "t", read: w.door.read, run: w.door.run }, true, w.tell);
    await vi.advanceTimersByTimeAsync(3000);
    expect(w.told).toEqual([]);
    expect(vi.getTimerCount()).toBe(0);
  });
});
