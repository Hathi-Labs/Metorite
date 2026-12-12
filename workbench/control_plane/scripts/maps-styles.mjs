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
 * The build of the styles is `scripts/mapsStyleBuild.mjs`, a module with no shebang.
 * Fences: `src/lib/maps/styles.test.ts` and this `--check` (11c done-when 3).
 */
import { copyFileSync, mkdirSync, writeFileSync } from "node:fs";
import path from "node:path";
import { fileURLToPath } from "node:url";

import {
  ASSETS_COMMIT,
  assetFiles,
  assetsDigest,
  checkMapFiles,
  ICONS_COMMIT,
  PUBLIC_DIR,
  SPRITE_VERSION,
  SPRITES,
  STYLES_DIR,
  workerSource,
} from "./mapsStyleBuild.mjs";

const ASSETS_URL = `https://raw.githubusercontent.com/protomaps/basemaps-assets/${ASSETS_COMMIT}`;
const ICONS_LICENSE_URL = `https://raw.githubusercontent.com/tangrams/icons/${ICONS_COMMIT}/LICENSE.md`;

function render(obj) {
  return `${JSON.stringify(obj, null, 1)}\n`;
}

async function download(url, to) {
  for (let i = 1; ; i++) {
    try {
      const res = await fetch(url);
      if (!res.ok) throw new Error(`HTTP ${res.status}`);
      mkdirSync(path.dirname(to), { recursive: true });
      writeFileSync(to, Buffer.from(await res.arrayBuffer()));
      return;
    } catch (err) {
      if (i >= 4) throw new Error(`maps assets: ${url}: ${err.message}`);
      await new Promise((r) => setTimeout(r, 500 * i));
    }
  }
}

const asset = (rel) => `${ASSETS_URL}/${rel.split("/").map(encodeURIComponent).join("/")}`;

async function fetchAssets(stacks) {
  const jobs = [];
  for (const stack of stacks) {
    for (let n = 0; n < 256; n++) {
      const range = `${n * 256}-${n * 256 + 255}`;
      jobs.push([asset(`fonts/${stack}/${range}.pbf`), path.join(PUBLIC_DIR, "glyphs", stack, `${range}.pbf`)]);
    }
  }
  for (const name of SPRITES) {
    for (const scale of ["", "@2x"]) {
      for (const ext of ["json", "png"]) {
        jobs.push([asset(`sprites/${SPRITE_VERSION}/${name}${scale}.${ext}`), path.join(PUBLIC_DIR, "sprites", `${name}${scale}.${ext}`)]);
      }
    }
  }
  jobs.push([asset("fonts/OFL.txt"), path.join(PUBLIC_DIR, "glyphs", "OFL.txt")]);
  // The sprites derive from the MIT icons of tangrams/icons, so their notice ships beside them.
  jobs.push([ICONS_LICENSE_URL, path.join(PUBLIC_DIR, "sprites", "LICENSE-tangrams-icons.txt")]);
  let i = 0;
  await Promise.all(
    Array.from({ length: 16 }, async () => {
      while (i < jobs.length) {
        const [url, to] = jobs[i++];
        await download(url, to);
      }
    }),
  );
}

async function main(argv) {
  if (argv.includes("--check")) {
    const { problems } = await checkMapFiles();
    if (problems.length) {
      for (const p of problems) console.error(`maps styles: ${p}`);
      process.exit(1);
    }
    console.log("maps styles: the styles, the worker and the assets are current");
    return;
  }
  const { styles, stacks } = await checkMapFiles();
  mkdirSync(STYLES_DIR, { recursive: true });
  for (const [mode, style] of Object.entries(styles)) writeFileSync(path.join(STYLES_DIR, `${mode}.json`), render(style));
  mkdirSync(PUBLIC_DIR, { recursive: true });
  copyFileSync(workerSource(), path.join(PUBLIC_DIR, "maplibre-gl-worker.mjs"));
  if (argv.includes("--assets")) {
    await fetchAssets(stacks);
    const files = assetFiles();
    writeFileSync(path.join(PUBLIC_DIR, "assets.json"), render({ commit: ASSETS_COMMIT, stacks, files: files.length, sha256: assetsDigest(files) }));
  }
  console.log(`maps styles: wrote the styles (${stacks.length} font stacks)`);
}

if (process.argv[1] && path.resolve(process.argv[1]) === fileURLToPath(import.meta.url)) {
  main(process.argv.slice(2)).catch((err) => {
    console.error(err.message ?? err);
    process.exit(1);
  });
}
