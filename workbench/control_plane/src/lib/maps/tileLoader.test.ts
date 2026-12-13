/**
 * The tile loader of the map part (STU-MAPS 11c): one call for each z/x/y, a bounded LRU, a call
 * that stops when no waiter needs it, and a retry only when the answer asks for one. A sparse source
 * asks for one ancestor once for each child that misses, so without the loader twelve children cost
 * twelve calls of the same tile.
 */
import { describe, expect, it } from "vitest";

import { retryAfterMs } from "./host";
import { BUSY_RETRY_MS, createTileLoader, MAX_RETRY_AFTER_MS, retryDelay } from "./tileLoader";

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

  it("retries runtime_busy once, a 429 only after its Retry-After, and nothing else", async () => {
    const lane = Object.assign(new Error("lane"), { code: "runtime_busy" });
    const limited = (retryAfter?: number) => Object.assign(new Error("429"), { status: 429, retryAfterMs: retryAfter });
    expect(retryDelay(lane)).toBe(BUSY_RETRY_MS);
    expect(retryDelay(limited(2000))).toBe(2000);
    // door_limiter counts each refused call in fixed windows: a 429 with no Retry-After, or with a
    // long one, gets no retry.
    expect(retryDelay(limited())).toBeNull();
    expect(retryDelay(limited(MAX_RETRY_AFTER_MS + 1))).toBeNull();
    expect(retryDelay(Object.assign(new Error("x"), { status: 503 }))).toBeNull();
    expect(retryAfterMs("2")).toBe(2000);
    expect(retryAfterMs("Thu, 01 Jan 1970 00:00:03 GMT", 1000)).toBe(2000);
    expect(retryAfterMs(null)).toBeUndefined();
    expect(retryAfterMs("soon")).toBeUndefined();

    const waits: number[] = [];
    const sleep = async (ms: number) => void waits.push(ms);
    let n = 0;
    const once = createTileLoader(async () => {
      if (n++ === 0) throw limited(1500);
      return buf(3);
    }, { sleep });
    expect((await once.load("k"))!.byteLength).toBe(3);
    expect(waits).toEqual([1500]);

    const twice = createTileLoader(async () => {
      throw lane;
    }, { sleep });
    await expect(twice.load("k")).rejects.toBe(lane);
    expect(twice.calls).toBe(2);

    const bare = createTileLoader(async () => {
      throw limited();
    }, { sleep });
    await expect(bare.load("k")).rejects.toThrow("429");
    expect(bare.calls).toBe(1);

    const down = createTileLoader(async () => {
      throw Object.assign(new Error("down"), { status: 503 });
    }, { sleep });
    await expect(down.load("k")).rejects.toThrow("down");
    expect(down.calls).toBe(1);
    // A failure is not kept: the next ask calls again.
    await expect(down.load("k")).rejects.toThrow("down");
    expect(down.calls).toBe(2);
  });

  it("aborts a call when every waiter of it aborted, and keeps it while one still waits", async () => {
    const signals: AbortSignal[] = [];
    const loader = createTileLoader(
      (_key, signal) =>
        new Promise((resolve, reject) => {
          signals.push(signal);
          signal.addEventListener("abort", () => reject(Object.assign(new Error("aborted"), { name: "AbortError" })));
          setTimeout(() => resolve(buf(4)), 30);
        }),
    );
    // Two waiters of one call. One leaves: the call goes on, and the other gets the bytes.
    const a = new AbortController();
    const b = new AbortController();
    const first = loader.load("9/1/1", a.signal);
    const second = loader.load("9/1/1", b.signal);
    a.abort();
    await expect(first).rejects.toMatchObject({ name: "AbortError" });
    expect((await second)!.byteLength).toBe(4);
    expect(signals[0].aborted).toBe(false);
    expect(loader.aborts).toBe(0);

    // Two waiters of one call, and both leave: the call stops, and nothing is kept.
    const c = new AbortController();
    const d = new AbortController();
    const third = loader.load("9/2/2", c.signal);
    const fourth = loader.load("9/2/2", d.signal);
    c.abort();
    d.abort();
    await expect(third).rejects.toMatchObject({ name: "AbortError" });
    await expect(fourth).rejects.toMatchObject({ name: "AbortError" });
    expect(signals[1].aborted).toBe(true);
    expect(loader.aborts).toBe(1);
    expect(loader.size).toBe(1);
    // A later ask starts a new call, and does not join the aborted one.
    expect((await loader.load("9/2/2"))!.byteLength).toBe(4);
    expect(loader.calls).toBe(3);
  });

  it("an abort during the wait of a retry stops the retry", async () => {
    let calls = 0;
    let wake: () => void = () => undefined;
    const sleep = (_ms: number, signal?: AbortSignal) =>
      new Promise<void>((resolve, reject) => {
        wake = resolve;
        signal?.addEventListener("abort", () => reject(Object.assign(new Error("aborted"), { name: "AbortError" })));
      });
    const loader = createTileLoader(async () => {
      calls++;
      throw Object.assign(new Error("lane"), { code: "runtime_busy" });
    }, { sleep });
    const ctl = new AbortController();
    const ask = loader.load("k", ctl.signal);
    await new Promise((r) => setTimeout(r, 0));
    ctl.abort();
    wake();
    await expect(ask).rejects.toMatchObject({ name: "AbortError" });
    await new Promise((r) => setTimeout(r, 5));
    expect(calls).toBe(1);
  });

  it("Try again forgets the missing tiles and keeps the others", async () => {
    let calls = 0;
    const loader = createTileLoader(async (key) => (calls++, key === "miss" ? null : buf(2)));
    await loader.load("miss");
    await loader.load("hit");
    loader.clearMisses();
    await loader.load("miss");
    await loader.load("hit");
    expect(calls).toBe(3);
  });
});
