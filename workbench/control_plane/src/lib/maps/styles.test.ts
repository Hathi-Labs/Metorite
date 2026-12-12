/**
 * The styles of the street map (STU-MAPS 11c done-when 3, task 6242).
 *
 * - They equal a fresh build from `@protomaps/basemaps` (`scripts/maps-styles.mjs`).
 * - They hold no `https:` URL: each URL is `cc-map:`, and the glyphs and the sprite are local.
 * - They draw no line of the `boundaries` layer, so no border of the street map shows (CRX rule 7).
 * - They name only the layers of the built street map file. The list is pinned here, and the
 *   fixture file must hold the same list.
 *
 * `node scripts/maps-styles.mjs --check` checks the copy of the worker and the asset files too.
 */
import { existsSync, readFileSync } from "node:fs";
import path from "node:path";
import { fileURLToPath } from "node:url";

import { describe, expect, it } from "vitest";

import { FONT_STACKS, parseMapUrl } from "./requests";
import { mapStyle } from "./styles";
import type { StyleSpec } from "./types";

const ROOT = fileURLToPath(new URL("../../..", import.meta.url));
const FIXTURE = path.resolve(ROOT, "..", "..", "tests", "fixtures", "maps", "street_map_fixture.pmtiles");

/** The layers of a Protomaps v4 build. A new build that moves a layer fails here. */
const PROTOMAPS_LAYERS = ["boundaries", "buildings", "earth", "landcover", "landuse", "places", "pois", "roads", "water"];

interface Script {
  DARK_HALO_WIDTH: number;
  checkMapFiles(): Promise<{ problems: string[] }>;
  buildStyles(): Promise<Record<string, StyleSpec>>;
  fileLayers(file: string): string[];
  fontStacks(style: StyleSpec): string[];
}
/**
 * The build module, not `maps-styles.mjs`: a shebang line breaks the import of the test runner
 * ("SyntaxError: Invalid or unexpected token"). So the script has the shebang, and the module has none.
 */
const script = () => import(/* @vite-ignore */ path.join(ROOT, "scripts", "mapsStyleBuild.mjs")) as Promise<Script>;

describe("the styles of the street map", () => {
  it("equal a fresh build from @protomaps/basemaps", async () => {
    const fresh = await (await script()).buildStyles();
    for (const mode of ["light", "dark"] as const) {
      expect(JSON.parse(JSON.stringify(mapStyle(mode)))).toEqual(JSON.parse(JSON.stringify(fresh[mode])));
    }
  }, 30_000);

  for (const mode of ["light", "dark"] as const) {
    it(`hold no outside URL, and each URL parses to a request of the closed set (${mode})`, () => {
      const style = mapStyle(mode);
      const text = JSON.stringify(style);
      expect(text).not.toMatch(/https?:/);
      expect(text).not.toMatch(/\/\/(?!tiles|glyphs|sprites|boundary)/);
      expect(parseMapUrl(style.sprite! + ".json")).toEqual({ kind: "sprite", name: mode, ratio: 1, ext: "json" });
      expect(parseMapUrl(style.sprite! + "@2x.png")).toEqual({ kind: "sprite", name: mode, ratio: 2, ext: "png" });
      for (const stack of FONT_STACKS) {
        const url = style.glyphs!.replace("{fontstack}", encodeURIComponent(stack)).replace("{range}", "256-511");
        expect(parseMapUrl(url)).toEqual({ kind: "glyph", stack, start: 256 });
      }
      const source = style.sources.protomaps as unknown as { tiles: string[]; sparse: boolean };
      const tiles = source.tiles;
      expect(tiles).toEqual(["cc-map://tiles/{z}/{x}/{y}"]);
      // A tile that the file does not hold draws from its nearest ancestor (MapLibre 6, `sparse`).
      expect(source.sparse).toBe(true);
      expect(parseMapUrl(tiles[0].replace("{z}", "4").replace("{x}", "11").replace("{y}", "6"))).toEqual({ kind: "tile", z: 4, x: 11, y: 6 });
    });

    it(`hide every border line of the street map (${mode})`, () => {
      const style = mapStyle(mode);
      expect(style.layers.filter((l) => l["source-layer"] === "boundaries")).toEqual([]);
      expect(style.layers.length).toBeGreaterThan(50);
    });

    it(`name only the layers of the built file, and only the local font stacks (${mode})`, async () => {
      const style = mapStyle(mode);
      const used = new Set(style.layers.map((l) => l["source-layer"]).filter(Boolean));
      for (const name of used) expect(PROTOMAPS_LAYERS).toContain(name);
      expect((await script()).fontStacks(style)).toEqual([...FONT_STACKS]);
    });
  }

  it("the check of `maps-styles.mjs --check` finds no problem: styles, worker copy, assets, notices", async () => {
    // The same function as the script, so CI fails on a maplibre-gl bump with a stale worker copy.
    const { problems } = await (await script()).checkMapFiles();
    expect(problems).toEqual([]);
  }, 60_000);

  it("the build module has no shebang, so a test can import it", () => {
    const text = readFileSync(path.join(ROOT, "scripts", "mapsStyleBuild.mjs"), "utf8");
    expect(text.startsWith("#!")).toBe(false);
  });

  it("a dark label has a wide halo, so it reads over a pale region fill", async () => {
    const { DARK_HALO_WIDTH } = await script();
    const halos = mapStyle("dark").layers.filter((l) => l.type === "symbol" && l.paint?.["text-halo-width"] !== undefined);
    expect(halos.length).toBeGreaterThan(5);
    for (const l of halos) expect(l.paint?.["text-halo-width"], l.id).toBeGreaterThanOrEqual(DARK_HALO_WIDTH);
    expect(DARK_HALO_WIDTH).toBeGreaterThanOrEqual(2);
  });

  it("the fixture street map file holds the pinned layer list", async () => {
    expect(existsSync(FIXTURE)).toBe(true);
    expect((await script()).fileLayers(FIXTURE)).toEqual(PROTOMAPS_LAYERS);
  });

  it("each font stack has its glyphs, and each sprite is a local file", () => {
    const pub = path.join(ROOT, "public", "maps");
    for (const stack of FONT_STACKS) {
      expect(existsSync(path.join(pub, "glyphs", stack, "0-255.pbf")), stack).toBe(true);
      expect(existsSync(path.join(pub, "glyphs", stack, "65280-65535.pbf")), stack).toBe(true);
    }
    for (const name of ["light", "dark", "light@2x", "dark@2x"]) {
      expect(existsSync(path.join(pub, "sprites", `${name}.json`))).toBe(true);
      expect(existsSync(path.join(pub, "sprites", `${name}.png`))).toBe(true);
    }
    const manifest = JSON.parse(readFileSync(path.join(pub, "assets.json"), "utf8")) as { stacks: string[] };
    expect(manifest.stacks).toEqual([...FONT_STACKS]);
  });
});
