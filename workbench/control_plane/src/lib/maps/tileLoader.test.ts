/**
 * The tile loader of the map part (STU-MAPS 11c): one call for each z/x/y, a bounded LRU, and one
 * retry of a busy answer. A sparse source asks for one ancestor once for each child that misses,
 * so without the loader twelve children cost twelve calls of the same tile.
 */
import { describe, expect, it } from "vitest";

import { createTileLoader, isBusy } from "./tileLoader";

const buf = (n: number) => new Uint8Array(n).fill(7).buffer;

describe("the tile loader", () => {
  it("joins the requests in flight: twelve asks for one ancestor make one call", async () => {
    let calls = 0;
    let release: () => void = () => undefined;
    const gate = new Promise<void>((r) => (release = r));
    const loader = createTileLoader(async () => {
      calls++;
      await gate;
      return buf(10);
    });
    const asks = Array.from({ length: 12 }, () => loader.load("6/41/27"));
    release();
    const got = await Promise.all(asks);
    expect(calls).toBe(1);
    expect(got.every((b) => b !== null && b.byteLength === 10)).toBe(true);
  });

  it("keeps the answer, a missing tile too, so a later ask makes no call", async () => {
    let calls = 0;
    const loader = createTileLoader(async (key) => {
      calls++;
      return key === "7/83/54" ? null : buf(5);
    });
    expect(await loader.load("7/83/54")).toBeNull();
    expect(await loader.load("7/83/54")).toBeNull();
    await loader.load("6/41/27");
    await loader.load("6/41/27");
    expect(calls).toBe(2);
  });

  it("gives each caller its own copy, so a transfer to the worker never empties the cache", async () => {
    const loader = createTileLoader(async () => buf(8));
    const a = (await loader.load("k"))!;
    structuredClone(a, { transfer: [a] });
    expect(a.byteLength).toBe(0);
    expect((await loader.load("k"))!.byteLength).toBe(8);
  });

  it("drops the oldest tile past the count, and past the bytes", async () => {
    let calls = 0;
    const byCount = createTileLoader(async () => (calls++, buf(1)), { maxEntries: 2 });
    for (const k of ["a", "b", "c"]) await byCount.load(k);
    await byCount.load("a");
    expect(calls).toBe(4);
    expect(byCount.size).toBe(2);

    calls = 0;
    const byBytes = createTileLoader(async () => (calls++, buf(40)), { maxBytes: 100 });
    for (const k of ["a", "b", "c"]) await byBytes.load(k);
    expect(byBytes.size).toBe(2);
    await byBytes.load("c");
    expect(calls).toBe(3);
  });

  it("asks once more after a busy answer, and fails on a second one or on any other error", async () => {
    const busy = Object.assign(new Error("busy"), { status: 429 });
    const lane = Object.assign(new Error("lane"), { code: "runtime_busy" });
    expect(isBusy(busy) && isBusy(lane)).toBe(true);
    expect(isBusy(Object.assign(new Error("x"), { status: 503 }))).toBe(false);

    const waits: number[] = [];
    const sleep = async (ms: number) => void waits.push(ms);
    let n = 0;
    const once = createTileLoader(async () => {
      if (n++ === 0) throw busy;
      return buf(3);
    }, { sleep, retryDelayMs: 250 });
    expect((await once.load("k"))!.byteLength).toBe(3);
    expect(waits).toEqual([250]);

    const twice = createTileLoader(async () => {
      throw lane;
    }, { sleep });
    await expect(twice.load("k")).rejects.toBe(lane);
    expect(twice.calls).toBe(2);

    const down = createTileLoader(async () => {
      throw Object.assign(new Error("down"), { status: 503 });
    }, { sleep });
    await expect(down.load("k")).rejects.toThrow("down");
    expect(down.calls).toBe(1);
    // A failure is not kept: the next ask calls again.
    await expect(down.load("k")).rejects.toThrow("down");
    expect(down.calls).toBe(2);
  });
});
