/**
 * The range reader of the street map build (STU-MAPS 11c, `scripts/maps-street-map.mjs`).
 *
 * A Protomaps build is about 140 GB. A host that ignores the range and answers 200 would send all
 * of it, so the reader takes only a 206 with the exact range, stops past the asked bytes, and stops
 * when the size or the ETag of the build changes during a run.
 */
import { createServer, type Server } from "node:http";
import path from "node:path";
import { fileURLToPath } from "node:url";

import { afterAll, beforeAll, beforeEach, describe, expect, it } from "vitest";

import { TILE_MAX_ZOOM } from "./requests";

const ROOT = fileURLToPath(new URL("../../..", import.meta.url));

interface Region {
  name: string;
  box?: number[];
  minzoom: number;
  maxzoom: number;
}
interface Script {
  range(url: string, offset: number, length: number, tries?: number): Promise<Uint8Array>;
  resetSource(): void;
  PRESETS: Record<string, Region[]>;
  MAX_ZOOM: number;
  UNDERZOOM: number;
}
const script = () => import(/* @vite-ignore */ path.join(ROOT, "scripts", "maps-street-map.mjs")) as Promise<Script>;

const BODY = Buffer.from(Array.from({ length: 1000 }, (_, i) => i % 251));
let mode = "good";
let server: Server;
let url = "";

beforeAll(async () => {
  server = createServer((req, res) => {
    const m = /bytes=(\d+)-(\d+)/.exec(req.headers.range ?? "");
    const [a, b] = m ? [Number(m[1]), Number(m[2])] : [0, BODY.length - 1];
    if (mode === "200") {
      res.writeHead(200, { "content-length": BODY.length, etag: '"one"' });
      return res.end(BODY);
    }
    const etag = mode === "etag" && a > 0 ? '"two"' : '"one"';
    const total = mode === "size" && a > 0 ? BODY.length + 1 : BODY.length;
    const start = mode === "shifted" ? a + 1 : a;
    const end = mode === "long" ? b + 5 : b;
    res.writeHead(206, { "content-range": `bytes ${start}-${mode === "long" ? b : end}/${total}`, etag });
    res.end(BODY.subarray(start, end + 1));
  });
  await new Promise<void>((r) => server.listen(0, "127.0.0.1", () => r()));
  const addr = server.address();
  url = `http://127.0.0.1:${typeof addr === "object" && addr ? addr.port : 0}/build.pmtiles`;
});
afterAll(() => new Promise<void>((r) => server.close(() => r())));
beforeEach(async () => (await script()).resetSource());

describe("the range reader of the street map build", () => {
  it("reads the exact bytes of a 206", async () => {
    mode = "good";
    const { range } = await script();
    expect(Buffer.from(await range(url, 10, 20, 1))).toEqual(BODY.subarray(10, 30));
  });

  it("refuses a 200, which would send the whole build", async () => {
    mode = "200";
    const { range } = await script();
    await expect(range(url, 10, 20, 1)).rejects.toThrow(/answered 200 .* not 206/);
  });

  it("refuses a range other than the one it asked for", async () => {
    mode = "shifted";
    const { range } = await script();
    await expect(range(url, 10, 20, 1)).rejects.toThrow(/sent the range/);
  });

  it("stops at a byte past the asked length", async () => {
    mode = "long";
    const { range } = await script();
    await expect(range(url, 10, 20, 1)).rejects.toThrow(/more than 20 bytes/);
  });

  it("stops when the ETag or the size of the build changes during a run", async () => {
    const { range } = await script();
    for (const m of ["etag", "size"]) {
      (await script()).resetSource();
      mode = m;
      await range(url, 0, 10, 1);
      await expect(range(url, 10, 20, 1)).rejects.toThrow(/the build changed during the run/);
    }
  });
});

describe("the presets of the street map file", () => {
  it("each preset that serves a map holds the world to MAX_ZOOM - UNDERZOOM, so a deep view never draws water", async () => {
    const { PRESETS, MAX_ZOOM, UNDERZOOM } = await script();
    expect(MAX_ZOOM).toBe(TILE_MAX_ZOOM);
    // MapLibre 6 looks 10 levels up for the ancestor of a missing tile (maxUnderzooming).
    expect(UNDERZOOM).toBe(10);
    for (const [name, regions] of Object.entries(PRESETS)) {
      // The fixture holds single tiles for the tests and never serves a member.
      if (name === "fixture") continue;
      const world = regions.find((r) => r.box && r.box[0] === -180 && r.box[2] === 180);
      expect(world, `${name} has no world region`).toBeTruthy();
      expect(world!.minzoom, name).toBe(0);
      expect(world!.maxzoom, name).toBeGreaterThanOrEqual(MAX_ZOOM - UNDERZOOM);
    }
  });
});
