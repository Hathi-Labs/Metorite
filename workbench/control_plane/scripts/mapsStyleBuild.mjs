/**
 * The pure build of the two map styles (STU-MAPS 11c, task 6242). `scripts/maps-styles.mjs` writes
 * the files with it, and `src/lib/maps/styles.test.ts` compares the files with it. This module has
 * no shebang, so a test can import it (a shebang breaks the import of the test runner).
 */
import { createHash } from "node:crypto";
import { existsSync, readdirSync, readFileSync, statSync } from "node:fs";
import path from "node:path";
import { fileURLToPath } from "node:url";
import { gunzipSync } from "node:zlib";

const ROOT = path.resolve(path.dirname(fileURLToPath(import.meta.url)), "..");
const REPO = path.resolve(ROOT, "..", "..");
export const STYLES_DIR = path.join(ROOT, "src", "lib", "maps", "styles");
export const PUBLIC_DIR = path.join(ROOT, "public", "maps");
export const FIXTURE = path.join(REPO, "tests", "fixtures", "maps", "street_map_fixture.pmtiles");
/** The commit of `tangrams/icons`, the MIT icons that the sprites derive from. Its notice ships with them. */
export const ICONS_COMMIT = "92510779634f4a006c61ea70e50cb8c52c765a81";

/** The commit of `protomaps/basemaps-assets` that the glyphs and the sprites come from. */
export const ASSETS_COMMIT = "028c18f713baecad011301ff7a69acc39bcc2ae7";
/** The sprite set of basemaps 5.x. */
export const SPRITE_VERSION = "v4";
export const SPRITES = ["light", "dark"];
/** The zoom range of the street map file. MapView over-zooms past it. */
export const TILE_MAX_ZOOM = 15;

/** The land and the water of the approved look, for the light flavor only. */
const LIGHT_LOOK = { background: "#dde8f2", water: "#dde8f2", earth: "#f5f4f0" };

/** `#rrggbb` or `rgba(r, g, b, a)` to [r, g, b]. */
function channels(css) {
  const hex = /^#([0-9a-f]{6})$/i.exec(css);
  if (hex) return [0, 2, 4].map((i) => parseInt(hex[1].slice(i, i + 2), 16));
  const fn = /\(([^)]*)\)/.exec(css);
  return fn[1].split(",").slice(0, 3).map((v) => Number(v.trim()));
}
/** Mix a colour toward another by `t`, as `#rrggbb`. */
function toward(css, to, t) {
  const [a, b] = [channels(css), channels(to)];
  return `#${a.map((v, i) => Math.round(v + (b[i] - v) * t).toString(16).padStart(2, "0")).join("")}`;
}

/**
 * The light flavor, calmed toward the land of the approved look: the land cover and the parks keep
 * a hint of their hue, so the points of the CRM stay the loudest thing on the map.
 */
function lightFlavor(base) {
  const earth = LIGHT_LOOK.earth;
  const landcover = Object.fromEntries(Object.entries(base.landcover).map(([k, v]) => [k, toward(v, earth, 0.7)]));
  const calm = Object.fromEntries(
    ["park_a", "park_b", "wood_a", "wood_b", "scrub_a", "scrub_b"].map((k) => [k, toward(base[k], earth, 0.45)]),
  );
  return { ...base, ...LIGHT_LOOK, ...calm, landcover };
}

/** The halo of a dark label. A label over a pale region fill reads only with a wide, dark halo. */
export const DARK_HALO_WIDTH = 2;

/** A dark label layer with a halo of at least DARK_HALO_WIDTH px. */
function withStrongHalo(layer) {
  const width = layer.paint?.["text-halo-width"];
  if (layer.type !== "symbol" || typeof width !== "number" || width >= DARK_HALO_WIDTH) return layer;
  return { ...layer, paint: { ...layer.paint, "text-halo-width": DARK_HALO_WIDTH, "text-halo-blur": 0.5 } };
}

/** The two styles, as objects. */
export async function buildStyles() {
  const basemaps = await import("@protomaps/basemaps");
  const version = JSON.parse(readFileSync(path.join(ROOT, "node_modules", "@protomaps", "basemaps", "package.json"), "utf8")).version;
  const out = {};
  for (const mode of SPRITES) {
    const flavor = mode === "light" ? lightFlavor(basemaps.namedFlavor(mode)) : basemaps.namedFlavor(mode);
    const layers = basemaps
      .layers("protomaps", flavor, { lang: "en" })
      // Rule 7: no line of the street map may stand for a border. MapView draws the official outline.
      .filter((l) => l["source-layer"] !== "boundaries")
      .map((l) => (mode === "dark" ? withStrongHalo(l) : l));
    out[mode] = {
      version: 8,
      name: `cc-map-${mode}`,
      metadata: { "cc:generator": "scripts/maps-styles.mjs", "cc:basemaps": version, "cc:assets": ASSETS_COMMIT },
      glyphs: "cc-map://glyphs/{fontstack}/{range}.pbf",
      sprite: `cc-map://sprites/${mode}`,
      sources: {
        // `sparse`: the file holds the world to zoom 6 only, so past it a tile outside India is a 404
        // (MapView throws one for each tile that the file does not hold). A sparse source draws that
        // tile from the nearest ancestor that exists, so the land outside India stays land.
        protomaps: { type: "vector", tiles: ["cc-map://tiles/{z}/{x}/{y}"], maxzoom: TILE_MAX_ZOOM, sparse: true },
      },
      layers,
    };
  }
  return out;
}

/** Each font stack that a style names, one font in each. */
export function fontStacks(style) {
  const found = new Set();
  const walk = (v) => {
    if (Array.isArray(v)) {
      if (v.length > 0 && v.every((x) => typeof x === "string") && v.some((x) => /^Noto /.test(x))) {
        for (const x of v) if (/^Noto /.test(x)) found.add(x);
      }
      v.forEach(walk);
    } else if (v && typeof v === "object") Object.values(v).forEach(walk);
  };
  for (const layer of style.layers) walk(layer.layout ?? {});
  return [...found].sort();
}

/** The `vector_layers` of a PMTiles v3 file. */
export function fileLayers(file) {
  const b = readFileSync(file);
  if (b.toString("ascii", 0, 7) !== "PMTiles" || b[7] !== 3) throw new Error(`${file} is not a PMTiles v3 file`);
  const off = Number(b.readBigUInt64LE(24));
  const len = Number(b.readBigUInt64LE(32));
  const raw = b.subarray(off, off + len);
  const meta = JSON.parse((b[97] === 2 ? gunzipSync(raw) : raw).toString("utf8"));
  return meta.vector_layers.map((l) => l.id).sort();
}

/** The worker of the `maplibre-gl` in node_modules, which a page loads from public/maps/. */
export function workerSource() {
  return path.join(ROOT, "node_modules", "maplibre-gl", "dist", "maplibre-gl-worker.mjs");
}

/** Every asset path under public/maps (glyphs and sprites, their notices too), posix, sorted. */
export function assetFiles() {
  const out = [];
  const walk = (dir) => {
    if (!existsSync(dir)) return;
    for (const name of readdirSync(dir)) {
      const full = path.join(dir, name);
      if (statSync(full).isDirectory()) walk(full);
      else out.push(path.relative(PUBLIC_DIR, full).split(path.sep).join("/"));
    }
  };
  walk(path.join(PUBLIC_DIR, "glyphs"));
  walk(path.join(PUBLIC_DIR, "sprites"));
  return out.sort();
}

/** One sha256 over the paths and the bytes of the asset files. */
export function assetsDigest(files) {
  const h = createHash("sha256");
  for (const f of files) {
    h.update(`${f}\n`);
    h.update(createHash("sha256").update(readFileSync(path.join(PUBLIC_DIR, f))).digest("hex"));
  }
  return h.digest("hex");
}

/**
 * Each problem of the map files, with no write and no network. `maps-styles.mjs --check` prints
 * them, and `src/lib/maps/styles.test.ts` expects none, so a bump of maplibre-gl with a stale
 * worker copy, or a stale style, fails in CI too.
 */
export async function checkMapFiles() {
  const styles = await buildStyles();
  const stacks = [...new Set(Object.values(styles).flatMap(fontStacks))].sort();
  const problems = [];
  for (const [mode, style] of Object.entries(styles)) {
    const file = path.join(STYLES_DIR, `${mode}.json`);
    const now = existsSync(file) ? JSON.parse(readFileSync(file, "utf8")) : null;
    if (JSON.stringify(now) !== JSON.stringify(style)) problems.push(`src/lib/maps/styles/${mode}.json differs from a fresh build`);
  }
  const worker = path.join(PUBLIC_DIR, "maplibre-gl-worker.mjs");
  if (!existsSync(worker) || !readFileSync(worker).equals(readFileSync(workerSource()))) {
    problems.push("public/maps/maplibre-gl-worker.mjs is not the worker of the maplibre-gl in node_modules");
  }
  const manifest = path.join(PUBLIC_DIR, "assets.json");
  const want = existsSync(manifest) ? JSON.parse(readFileSync(manifest, "utf8")) : null;
  const files = assetFiles();
  if (!want) problems.push("public/maps/assets.json is missing: run with --assets");
  else {
    if (want.commit !== ASSETS_COMMIT) problems.push(`public/maps/assets.json names commit ${want.commit}`);
    if (JSON.stringify(want.stacks) !== JSON.stringify(stacks)) problems.push(`the styles name the font stacks ${stacks.join(", ")}`);
    if (want.files !== files.length || want.sha256 !== assetsDigest(files)) problems.push("a glyph or a sprite file changed or is missing");
  }
  for (const stack of stacks) {
    if (!existsSync(path.join(PUBLIC_DIR, "glyphs", stack, "0-255.pbf"))) problems.push(`no glyphs for the font stack ${stack}`);
  }
  if (!existsSync(path.join(PUBLIC_DIR, "sprites", "LICENSE-tangrams-icons.txt"))) problems.push("the MIT notice of the sprite icons is missing");
  const layers = fileLayers(FIXTURE);
  for (const [mode, style] of Object.entries(styles)) {
    for (const l of style.layers) {
      if (l["source-layer"] && !layers.includes(l["source-layer"])) problems.push(`${mode}: ${l.id} names the layer ${l["source-layer"]}`);
    }
  }
  return { styles, stacks, problems };
}
