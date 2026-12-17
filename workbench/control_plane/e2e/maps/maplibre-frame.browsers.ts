/**
 * STU-MAPS rung-0 spike (task 6235): can MapLibre GL JS draw a map inside the
 * Studio app frame, with tiles handed in as bytes by the parent?
 *
 * Carried from the branch `stu-maps-spike` (commit 7f1ecaa7cd) by STU-MAPS 11c
 * (task 6242). Its name ends in `.browsers.ts`, so the `ci` project of pr-check
 * does not collect it: `ci` has no SwiftShader. MAPS-1a adds its frame spec to
 * the same config.
 *
 * TEST-ONLY. It changes no product code. It builds an opaque-origin
 * `sandbox="allow-scripts"` iframe (same attributes as `CustomScreen`) with
 * `FRAME_CSP` (+ optional worker-src), inlines MapLibre, and records what
 * happens. Variant A must pass. The other variants RECORD their outcome and
 * never fail the run, because their outcome is the finding.
 *
 * Run: npx playwright test -c e2e/maps-browsers.config.ts
 *
 * MapLibre 6 ships ESM only, and its worker is a separate file. In an opaque
 * origin it fetches the worker URL, and `connect-src 'none'` blocks that. So
 * the spike gives a `.cjs`-suffixed (classic worker) URL that it builds from
 * the worker source, and strips the `export` from that source.
 */
import { readFileSync } from "node:fs";
import { dirname, join } from "node:path";

import { expect, test } from "@playwright/test";

import { FRAME_CSP } from "../../src/lib/theme/sandbox-frame";

// cwd is workbench/control_plane when Playwright runs.
const pkgPath = join(process.cwd(), "node_modules", "maplibre-gl", "package.json");
const DIST = join(dirname(pkgPath), "dist");
const VERSION: string = JSON.parse(readFileSync(pkgPath, "utf-8")).version;

const rawLib = readFileSync(join(DIST, "maplibre-gl.mjs"), "utf-8");
const rawWorker = readFileSync(join(DIST, "maplibre-gl-worker.mjs"), "utf-8");
const CSS = readFileSync(join(DIST, "maplibre-gl.css"), "utf-8");

/** `export{A as B,C}` -> `window.__ml={B:A,C}`: the lib runs as an inline module. */
function libToGlobal(src: string): string {
  const m = /export\s*\{([^}]*)\};?\s*(\/\/# sourceMappingURL[\s\S]*)?$/.exec(src);
  if (!m) throw new Error("no export clause in maplibre-gl.mjs");
  const items = m[1].split(",").map((s) => {
    const [a, b] = s.trim().split(/\s+as\s+/);
    return b ? `${b}:${a}` : a;
  });
  return src.slice(0, m.index) + `window.__ml={${items.join(",")}};`;
}
/** The worker runs as a classic script, so it cannot carry an `export`. */
function workerToClassic(src: string): string {
  return src.replace(/export\s*\{[^}]*\};?\s*(\/\/# sourceMappingURL[\s\S]*)?$/, "");
}

const LIB = libToGlobal(rawLib);
const WORKER_B64 = Buffer.from(workerToClassic(rawWorker), "utf-8").toString("base64");

type WorkerMode = "blob" | "data" | "default";
/** The result that the frame posts at the end of a variant. */
type SpikeFinal = {
  loadFired: boolean;
  tilesLoaded: boolean;
  tileReqs: number;
  px: { red: number; blue: number; green: number };
  fetchFrame: string;
  fetchWorker: string;
  viol: { dir: string; blocked: string }[];
};
/** One report that the frame posts to the page. */
type Rep = { kind: string; data: SpikeFinal };
type Variant = { name: string; csp: string; mode: WorkerMode; strict: boolean };

const VARIANTS: Variant[] = [
  { name: "A: FRAME_CSP + worker-src blob:, blob worker", csp: `${FRAME_CSP}; worker-src blob:`, mode: "blob", strict: true },
  { name: "B: FRAME_CSP unchanged, blob worker", csp: FRAME_CSP, mode: "blob", strict: false },
  { name: "C: FRAME_CSP unchanged, data: worker (no CSP change)", csp: FRAME_CSP, mode: "data", strict: false },
  { name: "D: FRAME_CSP + worker-src data:, data: worker", csp: `${FRAME_CSP}; worker-src data:`, mode: "data", strict: false },
  { name: "E: FRAME_CSP unchanged, MapLibre default worker", csp: FRAME_CSP, mode: "default", strict: false },
];

const FRAME_SCRIPT = (mode: WorkerMode) => `
const ml = window.__ml;
const rep = (kind, data) => parent.postMessage({ __rep: true, kind, data }, "*");
const viol = [], errs = [];
document.addEventListener("securitypolicyviolation", (e) =>
  viol.push({ dir: e.violatedDirective, blocked: e.blockedURI }));
addEventListener("error", (e) => errs.push("error: " + e.message));
addEventListener("unhandledrejection", (e) =>
  errs.push("rejection: " + ((e.reason && e.reason.message) || e.reason)));
let tileReqs = 0, tileBytes = 0, n = 0;
const waiting = new Map();
addEventListener("message", (e) => {
  const d = e.data;
  if (d && d.__tile && waiting.has(d.id)) { waiting.get(d.id)(d.bytes); waiting.delete(d.id); }
});
ml.addProtocol("cc", async (params) => {
  const m = /^cc:\\/\\/(\\d+)\\/(\\d+)\\/(\\d+)/.exec(params.url);
  tileReqs++;
  const id = ++n;
  const bytes = await new Promise((res) => {
    waiting.set(id, res);
    parent.postMessage({ __tile: true, id, z: +m[1], x: +m[2], y: +m[3] }, "*");
  });
  tileBytes += bytes.byteLength;
  return { data: bytes };
});
const wtext = new TextDecoder().decode(Uint8Array.from(atob(${JSON.stringify(WORKER_B64)}), (c) => c.charCodeAt(0)));
const mode = ${JSON.stringify(mode)};
try {
  if (mode === "blob")
    ml.setWorkerUrl(URL.createObjectURL(new Blob([wtext], { type: "text/javascript" })) + "#.cjs");
  else if (mode === "data")
    ml.setWorkerUrl("data:text/javascript;charset=utf-8," + encodeURIComponent(wtext) + "#.cjs");
} catch (e) { errs.push("setWorkerUrl: " + e); }

const result = { version: ml.getVersion(), mode, loadFired: false, idleFired: false, tilesLoaded: false,
  mapErrors: [], px: null };
let reported = false;
async function finish(why) {
  if (reported) return; reported = true;
  // CSP probe 1: fetch from the frame.
  let fetchFrame;
  try { await fetch("https://example.com", { mode: "no-cors" }); fetchFrame = "RESOLVED (CSP did not hold)"; }
  catch (e) { fetchFrame = "blocked: " + e; }
  // CSP probe 2: fetch from a worker that this frame starts itself.
  let fetchWorker;
  try {
    const w = new Worker(URL.createObjectURL(new Blob(
      ["fetch('https://example.com',{mode:'no-cors'}).then(()=>postMessage('RESOLVED'),e=>postMessage('blocked: '+e))"],
      { type: "text/javascript" })));
    fetchWorker = await new Promise((res) => {
      w.onmessage = (e) => res(String(e.data)); w.onerror = (e) => res("worker error: " + e.message);
      setTimeout(() => res("timeout"), 4000);
    });
  } catch (e) { fetchWorker = "cannot start worker: " + e; }
  await new Promise((r) => setTimeout(r, 300));
  rep("final", { why, ...result, tileReqs, tileBytes, fetchFrame, fetchWorker, viol, errs });
}
try {
  const map = new ml.Map({
    container: "map", center: [0, 0], zoom: 2, fadeDuration: 0, attributionControl: false, interactive: false,
    canvasContextAttributes: { preserveDrawingBuffer: true },
    style: { version: 8,
      sources: {
        t: { type: "raster", tiles: ["cc://{z}/{x}/{y}"], tileSize: 256 },
        pt: { type: "geojson", data: { type: "Feature", properties: {}, geometry: { type: "Point", coordinates: [0, 0] } } },
        rt: { type: "geojson", data: { type: "Feature", properties: {}, geometry: { type: "LineString", coordinates: [[-30, -10], [30, 10]] } } } },
      layers: [
        { id: "t", type: "raster", source: "t", paint: { "raster-fade-duration": 0 } },
        { id: "rt", type: "line", source: "rt", paint: { "line-color": "#00c800", "line-width": 6 } },
        { id: "pt", type: "circle", source: "pt", paint: { "circle-color": "#0000ff", "circle-radius": 14 } }] } });
  map.on("error", (e) => result.mapErrors.push(String((e && e.error && e.error.message) || e)));
  map.on("load", () => { result.loadFired = true; });
  map.on("idle", () => {
    result.idleFired = true; result.tilesLoaded = map.areTilesLoaded();
    const c = map.getCanvas(), t = document.createElement("canvas"); t.width = c.width; t.height = c.height;
    const ctx = t.getContext("2d"); ctx.drawImage(c, 0, 0);
    const d = ctx.getImageData(0, 0, t.width, t.height).data;
    const px = { total: t.width * t.height, red: 0, blue: 0, green: 0 };
    for (let i = 0; i < d.length; i += 4) {
      const r = d[i], g = d[i + 1], b = d[i + 2], a = d[i + 3];
      if (a < 200) continue;
      if (b > 200 && r < 60 && g < 60) px.blue++;
      else if (g > 150 && r < 60 && b < 60) px.green++;
      else if (r > 180 && g < 90 && b < 90) px.red++;
    }
    result.px = px; finish("idle");
  });
} catch (e) { errs.push("new Map: " + (e && e.message || e)); }
setTimeout(() => finish("timeout 15s"), 15000);
`;

function buildSrcdoc(v: Variant): string {
  return (
    `<!doctype html><html><head><meta charset="utf-8">` +
    `<meta http-equiv="Content-Security-Policy" content="${v.csp}">` +
    `<style>${CSS}\nhtml,body{margin:0}#map{width:400px;height:300px}</style></head>` +
    `<body><div id="map"></div>` +
    `<script type="module">${LIB}</script>` +
    `<script type="module">${FRAME_SCRIPT(v.mode)}</script></body></html>`
  );
}

const HOST = `<!doctype html><html><body><script>
window.__reps = [];
function png() {
  const c = document.createElement("canvas"); c.width = c.height = 256;
  const x = c.getContext("2d"); x.fillStyle = "rgb(220,40,40)"; x.fillRect(0, 0, 256, 256);
  x.fillStyle = "rgb(250,120,120)"; x.fillRect(0, 0, 128, 4);
  return new Promise((r) => c.toBlob((b) => b.arrayBuffer().then(r), "image/png"));
}
const cache = png();
addEventListener("message", async (e) => {
  const d = e.data; if (!d) return;
  if (d.__rep) window.__reps.push({ kind: d.kind, data: d.data });
  if (d.__tile) {
    const bytes = (await cache).slice(0);
    e.source.postMessage({ __tile: true, id: d.id, bytes }, "*", [bytes]);
  }
});
</script></body></html>`;

for (const v of VARIANTS) {
  test(`maplibre in the app frame — ${v.name}`, async ({ page, browserName }) => {
    test.setTimeout(80_000);
    const consoleMsgs: string[] = [];
    page.on("console", (m) => {
      if (["error", "warning"].includes(m.type())) consoleMsgs.push(`${m.type()}: ${m.text().slice(0, 300)}`);
    });
    page.on("pageerror", (e) => consoleMsgs.push(`pageerror: ${e.message.slice(0, 300)}`));

    await page.setContent(HOST);
    await page.evaluate((srcdoc) => {
      const f = document.createElement("iframe");
      f.id = "f";
      f.setAttribute("sandbox", "allow-scripts"); // same as CustomScreen: nothing else
      f.setAttribute("allow", "");
      f.style.cssText = "width:420px;height:320px;border:0";
      f.srcdoc = srcdoc;
      document.body.appendChild(f);
    }, buildSrcdoc(v));

    await page
      .waitForFunction(() => (window as unknown as { __reps: Rep[] }).__reps.some((r) => r.kind === "final"), null, { timeout: 40_000 })
      .catch(() => undefined);
    const reps = (await page.evaluate(() => (window as unknown as { __reps: Rep[] }).__reps)) as Rep[];
    const final = reps.find((r) => r.kind === "final")?.data;
    const out = { browser: browserName, variant: v.name, maplibre: VERSION, final: final ?? "NO REPORT (frame script never ran or hung)", console: consoleMsgs.slice(0, 8) };
    console.log("SPIKE_RESULT " + JSON.stringify(out));
    await test.info().attach("result.json", { body: JSON.stringify(out, null, 2), contentType: "application/json" });

    if (v.strict) {
      expect(final, "frame reported").toBeTruthy();
      if (!final) return;
      expect(final.loadFired, "map load event").toBe(true);
      expect(final.tileReqs, "tiles requested through cc://").toBeGreaterThan(0);
      expect(final.tilesLoaded, "areTilesLoaded").toBe(true);
      expect(final.px.red, "raster tile pixels drawn").toBeGreaterThan(1000);
      expect(final.px.blue, "marker pixels drawn").toBeGreaterThan(50);
      expect(final.px.green, "route pixels drawn").toBeGreaterThan(50);
      expect(final.fetchFrame, "frame fetch").toMatch(/^blocked/);
      expect(final.fetchWorker, "worker fetch").toMatch(/^blocked/);
      expect(final.viol.some((x: { dir: string }) => /connect-src/.test(x.dir))).toBe(true);
    }
  });
}
