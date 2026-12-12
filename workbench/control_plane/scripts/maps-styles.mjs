#!/usr/bin/env node
/**
 * The style files and the local assets of the map part (STU-MAPS 11c, task 6242).
 *
 *     node scripts/maps-styles.mjs            # write the two styles, copy the MapLibre worker
 *     node scripts/maps-styles.mjs --assets   # also download the glyphs and the sprites (network)
 *     node scripts/maps-styles.mjs --check    # no write, no network: exit 1 when a file is stale
 *
 * It writes:
 *
 *   src/lib/maps/styles/light.json, dark.json
 *       The flavors `light` and `dark` of `@protomaps/basemaps`, language `en`. Each URL uses the
 *       `cc-map:` scheme, so MapView gives each request to its transport and no browser calls another
 *       host. The style draws no line of the `boundaries` layer: the country lines of OpenStreetMap
 *       differ from the official outline of India, so MapView draws the DataMeet outline on top
 *       (CRX rule 7). The light flavor takes the land and the water of the approved look
 *       (`project-docs/research/crm_map_2026-12/prototype/index.html`).
 *   public/maps/maplibre-gl-worker.mjs
 *       A copy of the worker of the `maplibre-gl` of package.json. A page loads it from our own host.
 *       A screen frame uses a `blob:` worker instead (MAPS-1a D3).
 *   public/maps/glyphs/<font stack>/<n*256>-<n*256+255>.pbf and public/maps/sprites/{light,dark}[@2x].{json,png}
 *       The glyphs and the sprites of `protomaps/basemaps-assets` at ASSETS_COMMIT (`--assets` only).
 *       Fonts: Noto, SIL Open Font License. `public/maps/assets.json` holds the commit, the count and one
 *       sha256 over every file, so `--check` can see a changed or a missing file with no network.
 *
 * `--check` also reads the layer list of the street map fixture
 * (`tests/fixtures/maps/street_map_fixture.pmtiles`) and fails when a style names another layer.
 * Fences: `src/lib/maps/styles.test.ts` and this `--check` (11c done-when 3).
 */
import { createHash } from "node:crypto";
import { copyFileSync, existsSync, mkdirSync, readdirSync, readFileSync, statSync, writeFileSync } from "node:fs";
import path from "node:path";
import { fileURLToPath } from "node:url";
import { gunzipSync } from "node:zlib";

const ROOT = path.resolve(path.dirname(fileURLToPath(import.meta.url)), "..");
const REPO = path.resolve(ROOT, "..", "..");
const STYLES = path.join(ROOT, "src", "lib", "maps", "styles");
const PUBLIC = path.join(ROOT, "public", "maps");
const FIXTURE = path.join(REPO, "tests", "fixtures", "maps", "street_map_fixture.pmtiles");

/** The commit of `protomaps/basemaps-assets` that the glyphs and the sprites come from. */
export const ASSETS_COMMIT = "028c18f713baecad011301ff7a69acc39bcc2ae7";
const ASSETS_URL = `https://raw.githubusercontent.com/protomaps/basemaps-assets/${ASSETS_COMMIT}`;
/** The sprite set of basemaps 5.x. */
const SPRITE_VERSION = "v4";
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
      .filter((l) => l["source-layer"] !== "boundaries");
    out[mode] = {
      version: 8,
      name: `cc-map-${mode}`,
      metadata: { "cc:generator": "scripts/maps-styles.mjs", "cc:basemaps": version, "cc:assets": ASSETS_COMMIT },
      glyphs: "cc-map://glyphs/{fontstack}/{range}.pbf",
      sprite: `cc-map://sprites/${mode}`,
      sources: {
        protomaps: { type: "vector", tiles: ["cc-map://tiles/{z}/{x}/{y}"], maxzoom: TILE_MAX_ZOOM },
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

function render(obj) {
  return `${JSON.stringify(obj, null, 1)}\n`;
}

function workerSource() {
  return path.join(ROOT, "node_modules", "maplibre-gl", "dist", "maplibre-gl-worker.mjs");
}

/** Every asset path under public/maps (glyphs and sprites), posix, sorted. */
function assetFiles() {
  const out = [];
  const walk = (dir) => {
    if (!existsSync(dir)) return;
    for (const name of readdirSync(dir)) {
      const full = path.join(dir, name);
      if (statSync(full).isDirectory()) walk(full);
      else out.push(path.relative(PUBLIC, full).split(path.sep).join("/"));
    }
  };
  walk(path.join(PUBLIC, "glyphs"));
  walk(path.join(PUBLIC, "sprites"));
  return out.sort();
}

function assetsDigest(files) {
  const h = createHash("sha256");
  for (const f of files) {
    h.update(`${f}\n`);
    h.update(createHash("sha256").update(readFileSync(path.join(PUBLIC, f))).digest("hex"));
  }
  return h.digest("hex");
}

async function download(rel, to) {
  for (let i = 1; ; i++) {
    try {
      const res = await fetch(`${ASSETS_URL}/${rel.split("/").map(encodeURIComponent).join("/")}`);
      if (!res.ok) throw new Error(`HTTP ${res.status}`);
      mkdirSync(path.dirname(to), { recursive: true });
      writeFileSync(to, Buffer.from(await res.arrayBuffer()));
      return;
    } catch (err) {
      if (i >= 4) throw new Error(`maps assets: ${rel}: ${err.message}`);
      await new Promise((r) => setTimeout(r, 500 * i));
    }
  }
}

async function fetchAssets(stacks) {
  const jobs = [];
  for (const stack of stacks) {
    for (let n = 0; n < 256; n++) {
      const range = `${n * 256}-${n * 256 + 255}`;
      jobs.push([`fonts/${stack}/${range}.pbf`, path.join(PUBLIC, "glyphs", stack, `${range}.pbf`)]);
    }
  }
  for (const name of SPRITES) {
    for (const scale of ["", "@2x"]) {
      for (const ext of ["json", "png"]) {
        jobs.push([`sprites/${SPRITE_VERSION}/${name}${scale}.${ext}`, path.join(PUBLIC, "sprites", `${name}${scale}.${ext}`)]);
      }
    }
  }
  jobs.push(["fonts/OFL.txt", path.join(PUBLIC, "glyphs", "OFL.txt")]);
  let i = 0;
  await Promise.all(
    Array.from({ length: 16 }, async () => {
      while (i < jobs.length) {
        const [rel, to] = jobs[i++];
        await download(rel, to);
      }
    }),
  );
}

async function main(argv) {
  const check = argv.includes("--check");
  const styles = await buildStyles();
  const stacks = [...new Set(Object.values(styles).flatMap(fontStacks))].sort();
  const problems = [];

  // 1. The styles.
  for (const [mode, style] of Object.entries(styles)) {
    const file = path.join(STYLES, `${mode}.json`);
    if (check) {
      const now = existsSync(file) ? JSON.parse(readFileSync(file, "utf8")) : null;
      if (JSON.stringify(now) !== JSON.stringify(style)) problems.push(`${path.relative(ROOT, file)} differs from a fresh build`);
    } else {
      mkdirSync(STYLES, { recursive: true });
      writeFileSync(file, render(style));
    }
  }

  // 2. The worker of a page.
  const worker = path.join(PUBLIC, "maplibre-gl-worker.mjs");
  if (check) {
    if (!existsSync(worker) || !readFileSync(worker).equals(readFileSync(workerSource()))) {
      problems.push("public/maps/maplibre-gl-worker.mjs is not the worker of the maplibre-gl in node_modules");
    }
  } else {
    mkdirSync(PUBLIC, { recursive: true });
    copyFileSync(workerSource(), worker);
  }

  // 3. The glyphs and the sprites.
  const manifest = path.join(PUBLIC, "assets.json");
  if (!check && argv.includes("--assets")) {
    await fetchAssets(stacks);
    const files = assetFiles();
    writeFileSync(manifest, render({ commit: ASSETS_COMMIT, stacks, files: files.length, sha256: assetsDigest(files) }));
  }
  if (check) {
    const want = existsSync(manifest) ? JSON.parse(readFileSync(manifest, "utf8")) : null;
    const files = assetFiles();
    if (!want) problems.push("public/maps/assets.json is missing: run with --assets");
    else {
      if (want.commit !== ASSETS_COMMIT) problems.push(`public/maps/assets.json names commit ${want.commit}`);
      if (JSON.stringify(want.stacks) !== JSON.stringify(stacks)) problems.push(`the styles name the font stacks ${stacks.join(", ")}`);
      if (want.files !== files.length || want.sha256 !== assetsDigest(files)) problems.push("a glyph or a sprite file changed or is missing");
    }
    for (const stack of stacks) {
      if (!existsSync(path.join(PUBLIC, "glyphs", stack, "0-255.pbf"))) problems.push(`no glyphs for the font stack ${stack}`);
    }
  }

  // 4. The layers of the street map file.
  if (check) {
    const layers = fileLayers(FIXTURE);
    for (const [mode, style] of Object.entries(styles)) {
      for (const l of style.layers) {
        if (l["source-layer"] && !layers.includes(l["source-layer"])) problems.push(`${mode}: ${l.id} names the layer ${l["source-layer"]}`);
      }
    }
  }

  if (problems.length) {
    for (const p of problems) console.error(`maps styles: ${p}`);
    process.exit(1);
  }
  console.log(check ? "maps styles: the styles, the worker and the assets are current" : `maps styles: wrote the styles (${stacks.length} font stacks)`);
}

if (process.argv[1] && path.resolve(process.argv[1]) === fileURLToPath(import.meta.url)) {
  main(process.argv.slice(2)).catch((err) => {
    console.error(err.message ?? err);
    process.exit(1);
  });
}
