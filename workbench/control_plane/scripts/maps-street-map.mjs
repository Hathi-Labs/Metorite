/**
 * Cut our street map file from a Protomaps build (STU-MAPS 11c, task 6242).
 *
 *     node scripts/maps-street-map.mjs --preset full    --out street_map.pmtiles
 *     node scripts/maps-street-map.mjs --preset local   --out street_map_local.pmtiles
 *     node scripts/maps-street-map.mjs --preset fixture --out ../../tests/fixtures/maps/street_map_fixture.pmtiles
 *     node scripts/maps-street-map.mjs --preset full --dry-run       # sizes only, reads directories
 *
 * `scripts/maps/build_street_map.sh` is the entry that a person runs. This file does the work.
 *
 * The source is one daily build of the Protomaps basemap (`https://build.protomaps.com/<date>.pmtiles`,
 * OpenStreetMap data, ODbL). The script reads it with HTTP range requests: the header, the root
 * directory, the leaf directories that the regions need, and the tile bytes of the regions. It never
 * reads the whole build (about 140 GB). It writes ONE PMTiles v3 file:
 *
 *   full     the world at zoom 0 to 6, and India in full (zoom 0 to 15). India is the DataMeet outline
 *            of `apps/services/gateway/gateway/maps/data/india-outline.geojson`, with one tile of margin
 *            at zoom 10. This is the file of the box (`MAPS_PMTILES_PATH`, MAPS-1a D6).
 *   local    the world at zoom 0 to 5, and central Bengaluru at zoom 5 to 14. For the local stack.
 *   fixture  a tiny file for the tests: the world at zoom 0 to 1, the tile of zoom 4 over Kashmir (it
 *            holds a country line, so the test of the hidden lines can fail), one block of
 *            Bengaluru at zoom 12, and the tile of zoom 6 over Dubai (the test of the parent tile).
 *            It is `tests/fixtures/maps/street_map_fixture.pmtiles`.
 *
 * The tiles stay as the build wrote them (MVT, gzip). The gateway unzips a tile (MAPS-1a D6).
 * A test never runs this script: it needs the network, and `full` downloads gigabytes. It has no
 * shebang, so `src/lib/maps/streetMap.test.ts` can import `range` (the shell entry runs `node`).
 */
import { closeSync, createReadStream, fsyncSync, openSync, readFileSync, renameSync, writeSync } from "node:fs";
import { createHash } from "node:crypto";
import path from "node:path";
import { fileURLToPath } from "node:url";
import { gunzipSync, gzipSync } from "node:zlib";

import { readVarint, tileIdToZxy, zxyToTileId } from "pmtiles";

const ROOT = path.resolve(path.dirname(fileURLToPath(import.meta.url)), "..");
const REPO = path.resolve(ROOT, "..", "..");
const OUTLINE = path.join(REPO, "apps", "services", "gateway", "gateway", "maps", "data", "india-outline.geojson");

/**
 * How many zoom levels up MapLibre looks for the ancestor of a missing tile (`maxUnderzooming`
 * of MapLibre 6). So a file that serves a map to zoom MAX_ZOOM holds the world to zoom
 * MAX_ZOOM - UNDERZOOM at least, or a deep view outside its regions draws water.
 */
export const UNDERZOOM = 10;

/** The newest Protomaps build that this repo was measured on. `--build` names another day. */
export const DEFAULT_BUILD = "20261212";
export const MAX_ZOOM = 15;
/** The zoom of the India mask. A tile above it is kept when its ancestor at this zoom is kept. */
const MASK_ZOOM = 10;

const BENGALURU = [77.5, 12.9, 77.7, 13.05];

/** Each preset: a list of regions. A region is a box or the India mask, from one zoom to another. */
export const PRESETS = {
  full: [
    { name: "world", box: [-180, -85.0511, 180, 85.0511], minzoom: 0, maxzoom: 6 },
    { name: "india", mask: "india", minzoom: 0, maxzoom: MAX_ZOOM },
  ],
  local: [
    { name: "world", box: [-180, -85.0511, 180, 85.0511], minzoom: 0, maxzoom: 5 },
    { name: "bengaluru", box: BENGALURU, minzoom: 5, maxzoom: 14 },
  ],
  fixture: [
    { name: "world", box: [-180, -85.0511, 180, 85.0511], minzoom: 0, maxzoom: 1 },
    { name: "kashmir", box: [74.5, 34.0, 75.5, 35.0], minzoom: 4, maxzoom: 4 },
    { name: "bengaluru", box: [77.58, 12.96, 77.6, 12.98], minzoom: 12, maxzoom: 12 },
    // One tile of zoom 6 over Dubai: past zoom 6 the map must draw this parent, never an empty tile.
    { name: "dubai", box: [55.25, 25.18, 55.3, 25.22], minzoom: 6, maxzoom: 6 },
  ],
};

// ── Tile math ────────────────────────────────────────────────────────────────

function lngToX(lng, z) {
  return Math.min(2 ** z - 1, Math.max(0, Math.floor(((lng + 180) / 360) * 2 ** z)));
}
function latToY(lat, z) {
  const r = (Math.max(-85.0511, Math.min(85.0511, lat)) * Math.PI) / 180;
  const y = ((1 - Math.log(Math.tan(r) + 1 / Math.cos(r)) / Math.PI) / 2) * 2 ** z;
  return Math.min(2 ** z - 1, Math.max(0, Math.floor(y)));
}
function tileCenter(z, x, y) {
  const n = Math.PI - (2 * Math.PI * (y + 0.5)) / 2 ** z;
  return [((x + 0.5) / 2 ** z) * 360 - 180, (180 / Math.PI) * Math.atan(Math.sinh(n))];
}

/** Each tile of a box at one zoom. */
function* boxTiles(box, z) {
  const [w, s, e, n] = box;
  for (let x = lngToX(w, z); x <= lngToX(e, z); x++) {
    for (let y = latToY(n, z); y <= latToY(s, z); y++) yield [x, y];
  }
}

function ringContains(ring, [px, py]) {
  let inside = false;
  for (let i = 0, j = ring.length - 1; i < ring.length; j = i++) {
    const [xi, yi] = ring[i];
    const [xj, yj] = ring[j];
    if (yi > py !== yj > py && px < ((xj - xi) * (py - yi)) / (yj - yi) + xi) inside = !inside;
  }
  return inside;
}

/** The tiles of MASK_ZOOM that touch the India outline, with one tile of margin. */
function indiaMask() {
  const doc = JSON.parse(readFileSync(OUTLINE, "utf8"));
  const geom = doc.features[0].geometry;
  const polys = geom.type === "Polygon" ? [geom.coordinates] : geom.coordinates;
  const z = MASK_ZOOM;
  const hit = new Set();
  const key = (x, y) => x * 2 ** z + y;
  for (const poly of polys) {
    for (const [lng, lat] of poly[0]) hit.add(key(lngToX(lng, z), latToY(lat, z)));
    const xs = poly[0].map((p) => p[0]);
    const ys = poly[0].map((p) => p[1]);
    for (const [x, y] of boxTiles([Math.min(...xs), Math.min(...ys), Math.max(...xs), Math.max(...ys)], z)) {
      const c = tileCenter(z, x, y);
      if (ringContains(poly[0], c) && !poly.slice(1).some((h) => ringContains(h, c))) hit.add(key(x, y));
    }
  }
  const out = new Set();
  for (const k of hit) {
    const x = Math.floor(k / 2 ** z);
    const y = k % 2 ** z;
    for (let dx = -1; dx <= 1; dx++) for (let dy = -1; dy <= 1; dy++) {
      const nx = x + dx;
      const ny = y + dy;
      if (nx >= 0 && ny >= 0 && nx < 2 ** z && ny < 2 ** z) out.add(key(nx, ny));
    }
  }
  return [...out].map((k) => [Math.floor(k / 2 ** z), k % 2 ** z]);
}

/** The sorted, unique tile ids of a preset. */
export function wantedIds(preset) {
  const ids = [];
  for (const region of PRESETS[preset]) {
    if (region.box) {
      for (let z = region.minzoom; z <= region.maxzoom; z++) {
        for (const [x, y] of boxTiles(region.box, z)) ids.push(zxyToTileId(z, x, y));
      }
      continue;
    }
    const mask = indiaMask();
    for (let z = region.minzoom; z <= region.maxzoom; z++) {
      if (z <= MASK_ZOOM) {
        const seen = new Set();
        for (const [x, y] of mask) seen.add(zxyToTileId(z, x >> (MASK_ZOOM - z), y >> (MASK_ZOOM - z)));
        ids.push(...seen);
      } else {
        const k = 2 ** (z - MASK_ZOOM);
        for (const [mx, my] of mask) {
          for (let x = mx * k; x < (mx + 1) * k; x++) for (let y = my * k; y < (my + 1) * k; y++) ids.push(zxyToTileId(z, x, y));
        }
      }
    }
  }
  const sorted = Float64Array.from(ids).sort();
  const out = [];
  for (const id of sorted) if (out.length === 0 || out[out.length - 1] !== id) out.push(id);
  return out;
}

// ── Reading the build ────────────────────────────────────────────────────────

/** The total size and the ETag of the build, from its first answer. Each later answer must match. */
let SOURCE = null;

/** Forget the build of an earlier run (a test runs several). */
export function resetSource() {
  SOURCE = null;
}

class Fatal extends Error {}

/**
 * Read `length` bytes at `offset`. The host must answer 206 with the exact range: a 200 would send
 * the whole build (about 140 GB), so the read stops at once. The body streams into a buffer of the
 * asked size, and a byte past it stops the read. A change of size or ETag mid-run means that the
 * build moved under the run, and the run stops with no retry.
 */
export async function range(url, offset, length, tries = 4) {
  for (let i = 1; ; i++) {
    const ctl = new AbortController();
    try {
      const res = await fetch(url, { headers: { Range: `bytes=${offset}-${offset + length - 1}` }, signal: ctl.signal });
      if (res.status !== 206) {
        ctl.abort();
        throw new Fatal(`street map: the host answered ${res.status} to a range request, not 206`);
      }
      const cr = /^bytes (\d+)-(\d+)\/(\d+)$/.exec(res.headers.get("content-range") ?? "");
      if (!cr || Number(cr[1]) !== offset || Number(cr[2]) !== offset + length - 1) {
        ctl.abort();
        throw new Fatal(`street map: the host sent the range ${res.headers.get("content-range")}, not ${offset}+${length}`);
      }
      const seen = { total: Number(cr[3]), etag: res.headers.get("etag") ?? "" };
      if (SOURCE && (SOURCE.total !== seen.total || SOURCE.etag !== seen.etag)) {
        ctl.abort();
        throw new Fatal(`street map: the build changed during the run (${SOURCE.total} ${SOURCE.etag} -> ${seen.total} ${seen.etag})`);
      }
      SOURCE ??= seen;
      const out = new Uint8Array(length);
      let at = 0;
      for await (const chunk of res.body) {
        if (at + chunk.length > length) {
          ctl.abort();
          throw new Fatal(`street map: the host sent more than ${length} bytes`);
        }
        out.set(chunk, at);
        at += chunk.length;
      }
      if (at !== length) throw new Error(`asked ${length} bytes, got ${at}`);
      return out;
    } catch (err) {
      if (err instanceof Fatal) throw err;
      if (i >= tries) throw new Error(`street map: range ${offset}+${length} failed: ${err.message}`);
      await new Promise((r) => setTimeout(r, 1000 * i));
    }
  }
}

/**
 * Check the build before the run uses it. A daily build must be in the list of Protomaps with the
 * size that the host answers. Another URL is used as it is, and the run prints its size and ETag.
 */
async function checkBuild(build) {
  if (/^https:/.test(build)) {
    console.log(`  source ${SOURCE.total} bytes, etag ${SOURCE.etag} (a URL, not checked against the list)`);
    return;
  }
  const res = await fetch("https://build-metadata.protomaps.dev/builds.json");
  if (!res.ok) throw new Error(`street map: the list of builds answered ${res.status}`);
  const entry = (await res.json()).find((b) => b.key === `${build}.pmtiles`);
  if (!entry) throw new Error(`street map: the build ${build} is not in the list of Protomaps`);
  if (entry.size !== SOURCE.total) {
    throw new Error(`street map: the build ${build} has ${SOURCE.total} bytes, and the list says ${entry.size}`);
  }
  console.log(`  source ${SOURCE.total} bytes, the size of the list, etag ${SOURCE.etag}`);
}

function readHeader(b) {
  const v = new DataView(b.buffer, b.byteOffset, b.byteLength);
  const u64 = (o) => Number(v.getBigUint64(o, true));
  if (new TextDecoder().decode(b.slice(0, 7)) !== "PMTiles" || b[7] !== 3) throw new Error("not a PMTiles v3 file");
  return {
    rootOffset: u64(8), rootLength: u64(16), metaOffset: u64(24), metaLength: u64(32),
    leafOffset: u64(40), leafLength: u64(48), dataOffset: u64(56), dataLength: u64(64),
    internalCompression: b[97], tileCompression: b[98], tileType: b[99],
  };
}

function unzip(bytes, compression) {
  if (compression === 2) return gunzipSync(bytes);
  if (compression === 1 || compression === 0) return bytes;
  throw new Error(`street map: internal compression ${compression} is not gzip`);
}

/** A PMTiles directory: tileId, runLength, length, offset of each entry. */
export function parseDirectory(bytes) {
  const p = { buf: bytes, pos: 0 };
  const n = readVarint(p);
  const ids = new Array(n);
  let last = 0;
  for (let i = 0; i < n; i++) ids[i] = last += readVarint(p);
  const runs = Array.from({ length: n }, () => readVarint(p));
  const lens = Array.from({ length: n }, () => readVarint(p));
  const out = [];
  for (let i = 0; i < n; i++) {
    const v = readVarint(p);
    const offset = v === 0 && i > 0 ? out[i - 1].offset + out[i - 1].length : v - 1;
    out.push({ tileId: ids[i], runLength: runs[i], length: lens[i], offset });
  }
  return out;
}

/** The first index of `ids` with a value >= `value`. */
function lowerBound(ids, value) {
  let lo = 0;
  let hi = ids.length;
  while (lo < hi) {
    const mid = (lo + hi) >> 1;
    if (ids[mid] < value) lo = mid + 1;
    else hi = mid;
  }
  return lo;
}

/** Each wanted tile that the build holds: [tileId, source offset, length]. Reads leaf directories as needed. */
async function locate(url, header, ids, stats) {
  const found = [];
  const visit = async (entries, leafBase) => {
    const leaves = [];
    for (let i = 0; i < entries.length; i++) {
      const e = entries[i];
      if (e.runLength === 0) {
        const end = i + 1 < entries.length ? entries[i + 1].tileId : Infinity;
        const a = lowerBound(ids, e.tileId);
        if (a < ids.length && ids[a] < end) leaves.push(e);
        continue;
      }
      for (let k = lowerBound(ids, e.tileId); k < ids.length && ids[k] < e.tileId + e.runLength; k++) {
        found.push([ids[k], e.offset, e.length]);
      }
    }
    for (const group of coalesce(leaves, 64 * 1024, 8 * 1024 * 1024)) {
      const bytes = await range(url, leafBase + group.start, group.end - group.start);
      stats.directoryBytes += bytes.length;
      for (const leaf of group.items) {
        const raw = bytes.subarray(leaf.offset - group.start, leaf.offset - group.start + leaf.length);
        await visit(parseDirectory(unzip(raw, header.internalCompression)), leafBase);
      }
    }
  };
  const root = await range(url, header.rootOffset, header.rootLength);
  stats.directoryBytes += root.length;
  await visit(parseDirectory(unzip(root, header.internalCompression)), header.leafOffset);
  return found.sort((a, b) => a[0] - b[0]);
}

/** Join items (sorted by offset) into reads, while the gap is small and the read stays short. */
function coalesce(items, gap, maxRead) {
  const sorted = [...items].sort((a, b) => a.offset - b.offset);
  const out = [];
  for (const it of sorted) {
    const last = out[out.length - 1];
    if (last && it.offset - last.end <= gap && it.offset + it.length - last.start <= maxRead) {
      last.end = Math.max(last.end, it.offset + it.length);
      last.items.push(it);
    } else {
      out.push({ start: it.offset, end: it.offset + it.length, items: [it] });
    }
  }
  return out;
}

// ── Writing the file ─────────────────────────────────────────────────────────

function varints(values) {
  const out = [];
  for (let v of values) {
    while (v >= 0x80) {
      out.push((v % 0x80) | 0x80);
      v = Math.floor(v / 0x80);
    }
    out.push(v);
  }
  return out;
}

export function serializeDirectory(entries) {
  const vals = [entries.length];
  let last = 0;
  for (const e of entries) {
    vals.push(e.tileId - last);
    last = e.tileId;
  }
  for (const e of entries) vals.push(e.runLength);
  for (const e of entries) vals.push(e.length);
  entries.forEach((e, i) => {
    const prev = entries[i - 1];
    vals.push(i > 0 && e.offset === prev.offset + prev.length ? 0 : e.offset + 1);
  });
  return gzipSync(Uint8Array.from(varints(vals)), { level: 9 });
}

/** The root directory and the leaf directories, with the root inside the first 16 KiB. */
export function directories(entries) {
  const limit = 16384 - 127;
  const root = serializeDirectory(entries);
  if (root.length <= limit) return { root, leaves: new Uint8Array(0) };
  for (let size = 4096; ; size = Math.ceil(size * 1.2)) {
    const rootEntries = [];
    const parts = [];
    let offset = 0;
    for (let i = 0; i < entries.length; i += size) {
      const leaf = serializeDirectory(entries.slice(i, i + size));
      rootEntries.push({ tileId: entries[i].tileId, runLength: 0, length: leaf.length, offset });
      parts.push(leaf);
      offset += leaf.length;
    }
    const top = serializeDirectory(rootEntries);
    if (top.length <= limit) return { root: top, leaves: Buffer.concat(parts) };
  }
}

function header127(h) {
  const b = Buffer.alloc(127);
  b.write("PMTiles", 0, "ascii");
  b[7] = 3;
  const u64 = (o, v) => b.writeBigUInt64LE(BigInt(v), o);
  u64(8, h.rootOffset); u64(16, h.rootLength); u64(24, h.metaOffset); u64(32, h.metaLength);
  u64(40, h.leafOffset); u64(48, h.leafLength); u64(56, h.dataOffset); u64(64, h.dataLength);
  u64(72, h.addressed); u64(80, h.entries); u64(88, h.contents);
  b[96] = 1; // clustered: the data is in the order of the tile ids
  b[97] = 2; // internal compression: gzip
  b[98] = h.tileCompression;
  b[99] = h.tileType;
  b[100] = h.minZoom;
  b[101] = h.maxZoom;
  const i32 = (o, v) => b.writeInt32LE(Math.round(v * 1e7), o);
  i32(102, h.bounds[0]); i32(106, h.bounds[1]); i32(110, h.bounds[2]); i32(114, h.bounds[3]);
  b[118] = h.centerZoom;
  i32(119, h.center[0]); i32(123, h.center[1]);
  return b;
}

/** The layout of the new file: one entry for each run of tiles, and one place for each content. */
function layout(found) {
  const placed = new Map();
  const entries = [];
  let cursor = 0;
  let addressed = 0;
  for (const [tileId, srcOffset, length] of found) {
    let offset = placed.get(srcOffset);
    if (offset === undefined) {
      offset = cursor;
      placed.set(srcOffset, offset);
      cursor += length;
    }
    addressed++;
    const last = entries[entries.length - 1];
    if (last && last.offset === offset && last.tileId + last.runLength === tileId) last.runLength++;
    else entries.push({ tileId, runLength: 1, length, offset });
  }
  return { entries, placed, dataLength: cursor, addressed };
}

function bounds(preset) {
  let [w, s, e, n] = [180, 90, -180, -90];
  for (const r of PRESETS[preset]) {
    const box = r.box ?? [68, 6, 97.5, 37.1];
    [w, s, e, n] = [Math.min(w, box[0]), Math.min(s, box[1]), Math.max(e, box[2]), Math.max(n, box[3])];
  }
  return [w, s, e, n];
}

/** The sha256 of a file, read as a stream (the full file is gigabytes). */
async function sha256File(file) {
  const hash = createHash("sha256");
  for await (const chunk of createReadStream(file)) hash.update(chunk);
  return hash.digest("hex");
}

async function main(argv) {
  const arg = (name, dflt) => {
    const i = argv.indexOf(name);
    return i >= 0 ? argv[i + 1] : dflt;
  };
  const preset = arg("--preset", "full");
  const build = arg("--build", DEFAULT_BUILD);
  const out = arg("--out");
  const dry = argv.includes("--dry-run");
  if (!PRESETS[preset]) throw new Error(`street map: no preset ${preset}`);
  if (!dry && !out) throw new Error("street map: --out FILE is needed (or --dry-run)");
  const url = /^https:/.test(build) ? build : `https://build.protomaps.com/${build}.pmtiles`;

  const stats = { directoryBytes: 0 };
  const header = readHeader(await range(url, 0, 127));
  await checkBuild(build);
  const ids = wantedIds(preset);
  const found = await locate(url, header, ids, stats);
  const plan = layout(found);
  const byZoom = {};
  const seen = new Set();
  for (const [tileId, srcOffset, length] of found) {
    const z = tileIdToZxy(tileId)[0];
    byZoom[z] ??= { tiles: 0, bytes: 0 };
    byZoom[z].tiles++;
    if (!seen.has(srcOffset)) {
      seen.add(srcOffset);
      byZoom[z].bytes += length;
    }
  }
  const dirs = directories(plan.entries);
  const meta = JSON.parse(new TextDecoder().decode(unzip(await range(url, header.metaOffset, header.metaLength), header.internalCompression)));
  meta["cc:extract"] = { build: url, bytes: SOURCE.total, etag: SOURCE.etag, preset, regions: PRESETS[preset].map((r) => r.name) };
  const metaBytes = gzipSync(Buffer.from(JSON.stringify(meta)), { level: 9 });
  const total = 127 + dirs.root.length + metaBytes.length + dirs.leaves.length + plan.dataLength;
  console.log(`street map: preset ${preset}, build ${build}`);
  for (const [z, v] of Object.entries(byZoom)) {
    console.log(`  zoom ${String(z).padStart(2)}: ${String(v.tiles).padStart(9)} tiles, ${(v.bytes / 1e6).toFixed(1).padStart(9)} MB`);
  }
  console.log(`  ${found.length} tiles, ${plan.placed.size} contents, file ${(total / 1e6).toFixed(1)} MB (${total} bytes)`);
  console.log(`  read ${(stats.directoryBytes / 1e6).toFixed(1)} MB of directories`);
  if (dry) {
    console.log(`  peak memory ${Math.round(process.resourceUsage().maxRSS / 1024)} MB (the directories and the layout, no tile)`);
    return;
  }

  const tmp = `${out}.part`;
  const fd = openSync(tmp, "w");
  try {
    const rootOffset = 127;
    const metaOffset = rootOffset + dirs.root.length;
    const leafOffset = metaOffset + metaBytes.length;
    const dataOffset = leafOffset + dirs.leaves.length;
    const h = header127({
      rootOffset, rootLength: dirs.root.length, metaOffset, metaLength: metaBytes.length,
      leafOffset, leafLength: dirs.leaves.length, dataOffset, dataLength: plan.dataLength,
      addressed: plan.addressed, entries: plan.entries.length, contents: plan.placed.size,
      tileCompression: header.tileCompression, tileType: header.tileType,
      minZoom: Math.min(...PRESETS[preset].map((r) => r.minzoom)), maxZoom: Math.max(...PRESETS[preset].map((r) => r.maxzoom)),
      bounds: bounds(preset), centerZoom: 4, center: [78.9, 21.5],
    });
    writeSync(fd, h, 0, h.length, 0);
    writeSync(fd, dirs.root, 0, dirs.root.length, rootOffset);
    writeSync(fd, metaBytes, 0, metaBytes.length, metaOffset);
    if (dirs.leaves.length) writeSync(fd, dirs.leaves, 0, dirs.leaves.length, leafOffset);
    const lengthOf = new Map(found.map((f) => [f[1], f[2]]));
    const contents = [...plan.placed.keys()].map((offset) => ({ offset, length: lengthOf.get(offset) }));
    const groups = coalesce(contents, 512 * 1024, 16 * 1024 * 1024);
    let done = 0;
    const workers = Array.from({ length: 6 }, async () => {
      while (groups.length) {
        const g = groups.shift();
        const bytes = await range(url, header.dataOffset + g.start, g.end - g.start);
        for (const c of g.items) {
          const at = dataOffset + plan.placed.get(c.offset);
          writeSync(fd, bytes, c.offset - g.start, c.length, at);
        }
        done += g.items.length;
        if (done % 20000 < g.items.length) console.log(`  ${done} of ${contents.length} contents`);
      }
    });
    await Promise.all(workers);
    fsyncSync(fd);
  } finally {
    closeSync(fd);
  }
  renameSync(tmp, out);
  const sha = await sha256File(out);
  console.log(`street map: wrote ${out}`);
  console.log(`  size ${total} bytes, sha256 ${sha}`);
  console.log(`  peak memory ${Math.round(process.resourceUsage().maxRSS / 1024)} MB`);
}

if (process.argv[1] && path.resolve(process.argv[1]) === fileURLToPath(import.meta.url)) {
  main(process.argv.slice(2)).catch((err) => {
    console.error(err.message ?? err);
    process.exit(1);
  });
}
