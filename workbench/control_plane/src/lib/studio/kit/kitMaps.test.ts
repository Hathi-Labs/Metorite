/**
 * `@cc/ui/maps`, the map part of a screen (STU-MAPS MAPS-1a D3 and D4, task 6291).
 *
 * Mutations, each turns a named case red:
 *   - map a token of the part to a `--cc-*` name that `FRAME_COLOUR_ALIASES` does not give it -> "reads the --cc-* partner".
 *   - read a 204 of the lane as an empty tile -> "reads a lane answer as a page reads a fetch".
 *   - drop the `code` of a lane refusal -> "keeps the code of a lane refusal".
 *   - fetch in the kit file -> "holds no network call and no second engine".
 */
import { readFileSync } from "node:fs";
import path from "node:path";

import { afterEach, describe, expect, it, vi } from "vitest";

import { retryDelay } from "@/lib/maps/tileLoader";
import { MAP_TOKENS, type MapRequest } from "@/lib/maps/types";
import { FRAME_COLOUR_ALIASES, refusedIn } from "@/lib/studio/frameRuntime";

import { FRAME_MAP_TOKENS, laneBytes, laneTransport, mapLane } from "./maps";

const TILE: MapRequest = { kind: "tile", z: 1, x: 0, y: 0 };

afterEach(() => {
  vi.unstubAllGlobals();
});

describe("the map part of a screen", () => {
  it("reads the --cc-* partner of each of the 19 tokens of the part, as the frame aliases it", () => {
    expect(MAP_TOKENS).toHaveLength(19);
    expect(Object.keys(FRAME_MAP_TOKENS).sort()).toEqual([...MAP_TOKENS].sort());
    for (const name of MAP_TOKENS) expect(FRAME_MAP_TOKENS[name], name).toBe(FRAME_COLOUR_ALIASES[`--${name}`]);
  });

  it("reads a lane answer as a page reads a fetch: bytes for 200, null for 204, the status for each other", () => {
    const bytes = new ArrayBuffer(4);
    expect(laneBytes(TILE, { status: 200, bytes })).toBe(bytes);
    expect(laneBytes(TILE, { status: 204 })).toBeNull();
    expect(() => laneBytes(TILE, { status: 404 })).toThrow(expect.objectContaining({ status: 404, kind: "tile" }));
    expect(() => laneBytes(TILE, { status: 400 })).toThrow(expect.objectContaining({ status: 400 }));
    // A 429 keeps its wait, so the tile loader asks once more after it.
    let err: unknown;
    try {
      laneBytes(TILE, { status: 429, retryAfterMs: 2000 });
    } catch (e) {
      err = e;
    }
    expect(retryDelay(err)).toBe(2000);
    // A 200 with no bytes, or no answer, is a bad gateway, never a tile.
    expect(() => laneBytes(TILE, { status: 200 })).toThrow(expect.objectContaining({ status: 502 }));
    expect(() => laneBytes(TILE, null)).toThrow(expect.objectContaining({ status: 502 }));
  });

  it("with no lane (the fact is off), each request fails with 404: maps are off for the company", async () => {
    vi.stubGlobal("window", {});
    expect(mapLane()).toBeNull();
    await expect(laneTransport(TILE, new AbortController().signal)).rejects.toMatchObject({ status: 404 });
  });

  it("keeps the code of a lane refusal, so the tile loader retries a full queue once", async () => {
    const busy = Object.assign(new Error("busy"), { code: "runtime_busy" });
    const tile = vi.fn(async () => {
      throw busy;
    });
    vi.stubGlobal("window", { cc: { maps: { tile, openCredit: async () => true } } });
    const err = await laneTransport(TILE, new AbortController().signal).catch((e: unknown) => e);
    expect(err).toBe(busy);
    expect(retryDelay(err)).toBe(400);
    expect(tile).toHaveBeenCalledWith(TILE);
  });

  it("drops an answer that no request waits for", async () => {
    const ctl = new AbortController();
    const tile = vi.fn(async () => {
      ctl.abort();
      return { status: 200, bytes: new ArrayBuffer(1) };
    });
    vi.stubGlobal("window", { cc: { maps: { tile, openCredit: async () => true } } });
    await expect(laneTransport(TILE, ctl.signal)).rejects.toMatchObject({ name: "AbortError" });
  });

  it("holds no network call and no second engine", () => {
    const src = readFileSync(path.join(__dirname, "maps.tsx"), "utf8");
    expect(refusedIn(src)).toEqual([]);
    expect(src).not.toMatch(/from\s*["']maplibre-gl|import\(\s*["']maplibre-gl|@\/lib\/maps\/host/);
    expect(src).toContain('import BaseMapView, { type MapViewProps as BaseMapViewProps } from "@/components/ui/MapView";');
  });
});
