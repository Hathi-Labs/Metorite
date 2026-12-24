/**
 * Serve the page of the map part to a browser test (STU-MAPS 11c, task 6242).
 *
 * The page lives at `http://maps.test/`, a host that only Playwright answers. Each request of the
 * page goes through `page.route`:
 *
 *   /                          the page (`mapViewHarness.tsx`, bundled by esbuild)
 *   /app/*                     the bundle, its chunks and its CSS (Tailwind over globals.css)
 *   /maps/*                    the static files of 11c under public/maps/ (worker, glyphs, sprites)
 *   /api/maps/tiles/z/x/y      a tile of the fixture street map file, unzipped as MAPS-1a D6 does.
 *                              204 when the file does not hold it. MAPS_TILES names another file.
 *                              A test may change `tileStatus` and `tileDelayMs` while the page runs.
 *   /api/maps/boundary/name    a built boundary file of gateway/maps/data/
 *
 * A request to any other host is aborted and kept in `outside`, so a test can show that each
 * call of the map goes to our own host.
 */
import { readFileSync } from "node:fs";
import path from "node:path";

import type { Page, Request, Route } from "@playwright/test";
import { build } from "esbuild";
import { PMTiles, type Source } from "pmtiles";

const ROOT = path.resolve(__dirname, "..", "..");
const REPO = path.resolve(ROOT, "..", "..");
export const HOST = "http://maps.test";
const FIXTURE = path.join(REPO, "tests", "fixtures", "maps", "street_map_fixture.pmtiles");
const BOUNDARIES = path.join(REPO, "apps", "services", "gateway", "gateway", "maps", "data");
const PUBLIC = path.join(ROOT, "public");

export interface Harness {
  files: Map<string, { body: Buffer; type: string }>;
  /** The path of the chunk that holds MapLibre. The page loads it on first use only. */
  engineChunk: string;
}

/** Bundle the page and compile its CSS. Slow (seconds), so a spec does it once. */
export async function buildHarness(): Promise<Harness> {
  const files = new Map<string, { body: Buffer; type: string }>();
  const out = await build({
    absWorkingDir: ROOT,
    entryPoints: { app: path.join(ROOT, "e2e", "maps", "mapViewHarness.tsx") },
    bundle: true,
    splitting: true,
    format: "esm",
    platform: "browser",
    target: "es2022",
    outdir: path.join(ROOT, ".maps-harness"),
    write: false,
    jsx: "automatic",
    tsconfig: path.join(ROOT, "tsconfig.json"),
    alias: { "next/link": path.join(ROOT, "src", "lib", "studio", "kitLink.tsx") },
    define: { "process.env.NODE_ENV": '"production"', "process.env.NEXT_PUBLIC_BRAND": '""' },
    logLevel: "silent",
  });
  for (const f of out.outputFiles) {
    const name = `/app/${path.basename(f.path)}`;
    files.set(name, { body: Buffer.from(f.contents), type: name.endsWith(".css") ? "text/css" : "text/javascript" });
  }
  const engine = [...files].filter(([k, f]) => k.endsWith(".js") && f.body.includes("MapLibre GL JS"));
  if (engine.length !== 1 || engine[0][0] === "/app/app.js") {
    throw new Error(`the harness bundle must hold MapLibre in one lazy chunk, and it holds ${engine.map((e) => e[0])}`);
  }
  files.set("/app/tailwind.css", { body: Buffer.from(await tailwindCss()), type: "text/css" });
  files.set("/", { body: Buffer.from(page(files)), type: "text/html" });
  return { files, engineChunk: engine[0][0] };
}

/** The app stylesheet: globals.css with the classes of the map part and the page. */
async function tailwindCss(): Promise<string> {
  const [{ default: postcss }, { default: tailwind }] = await Promise.all([import("postcss"), import("@tailwindcss/postcss")]);
  const globals = readFileSync(path.join(ROOT, "src", "app", "globals.css"), "utf8");
  const sources = [
    "src/components/ui/MapView.tsx",
    "src/components/ui/Button.tsx",
    "src/components/ui/Skeleton.tsx",
    // CRX 11d: the Map layout and the primitives that it draws.
    "src/app/crm/components/MapLayout.tsx",
    "src/components/ui/Badge.tsx",
    "src/components/ui/Input.tsx",
    "src/components/Icon.tsx",
    // STU-MAPS MAPS-1b-i: the map card of the chat and the card frame that it draws.
    "src/components/maps/MapToolCard.tsx",
    "src/components/RollupCard.tsx",
    "src/components/ui/Collapsible.tsx",
    "src/components/ui/ShowMore.tsx",
    // The pin dot classes (bg-cat-1 ... bg-destructive) are written in these two files only.
    "src/lib/statusAccent.ts",
    "src/lib/categorical.ts",
    "e2e/maps/mapViewHarness.tsx",
  ]
    .map((f) => `@source ${JSON.stringify(path.join(ROOT, f))};`)
    .join("\n");
  const input = globals.replace('@import "tailwindcss";', `@import "tailwindcss" source(none);\n${sources}`);
  const res = await postcss([tailwind({ base: ROOT })]).process(input, { from: path.join(ROOT, "src", "app", "maps-harness.css") });
  return res.css;
}

function page(files: Map<string, unknown>): string {
  const css = [...files.keys()].filter((k) => k.endsWith(".css")).map((k) => `<link rel="stylesheet" href="${k}">`);
  return (
    `<!doctype html><html lang="en"><head><meta charset="utf-8">` +
    `<meta name="viewport" content="width=device-width, initial-scale=1">${css.join("")}` +
    `<style>@font-face{font-family:GeistHarness;src:url(/fonts/geist.woff2) format("woff2");font-weight:100 900}` +
    `:root{--font-geist-sans:GeistHarness}</style></head>` +
    `<body class="bg-background text-foreground"><main class="p-4" id="root"></main>` +
    `<script type="module" src="/app/app.js"></script></body></html>`
  );
}

/** A street map file as a PMTiles source, read from disk. */
function fileSource(file: string): Source {
  const bytes = readFileSync(file);
  return {
    getKey: () => file,
    getBytes: async (offset: number, length: number) => ({
      data: bytes.buffer.slice(bytes.byteOffset + offset, bytes.byteOffset + offset + length),
    }),
  };
}

export interface Served {
  /** Each URL that the page asked for. */
  requests: string[];
  /** Each uncaught error of the page. A test expects none. */
  pageErrors: string[];
  /** Each URL to another host. The route aborted it. */
  outside: string[];
  /** Let a held boundary answer go. */
  release: () => void;
}

export interface ServeOptions {
  /** Hold the answer of the India outline until `release()` (the loading state). */
  hold?: boolean;
  /** Answer the India outline with 500 the first time (the failed state). */
  failOnce?: boolean;
  /** Answer the countries file with 500 the first time (a failure after the map is ready). */
  failCountriesOnce?: boolean;
  /** Answer every tile with this status (503: the street map file is missing, 404: no map flag, 204: no tile). */
  tileStatus?: number;
  /** Answer each tile for which this returns true with 500: a tile that keeps failing while the server is up. */
  badTile?: (z: number, x: number, y: number) => boolean;
  /** Hold each tile answer this long, in ms: a slow street map. */
  tileDelayMs?: number;
  /** Answer every boundary file with this status (404: no map flag, MAPS-1b-i). */
  boundaryStatus?: number;
}

/**
 * The answers of the map paths of our own host, as MAPS-1a D6 gives them: `/api/maps/tiles/z/x/y` from the fixture
 * street map file (204 when the file does not hold the tile), `/api/maps/boundary/<name>` from the built files, and
 * the static files of `public/maps/`. The page of the map part and the frame spec of MAPS-1a share it. The answerer
 * returns false for each other path.
 */
export function mapAnswerer(opts: ServeOptions = {}, gate: Promise<void> = Promise.resolve()): (route: Route, url: URL) => Promise<boolean> {
  const tiles = new PMTiles(fileSource(process.env.MAPS_TILES || FIXTURE));
  let failed = false;
  let countriesFailed = false;
  return async (route, url) => {
    const tile = /^\/api\/maps\/tiles\/(\d+)\/(\d+)\/(\d+)$/.exec(url.pathname);
    if (tile) {
      if (opts.tileDelayMs) await new Promise((r) => setTimeout(r, opts.tileDelayMs));
      // The page may have aborted the request while it waited: then the answer goes nowhere.
      const answer = (o: Parameters<Route["fulfill"]>[0]) => route.fulfill(o).catch(() => undefined);
      if (opts.badTile?.(Number(tile[1]), Number(tile[2]), Number(tile[3]))) await answer({ status: 500, contentType: "application/json", body: '{"error":"bad_tile"}' });
      else if (opts.tileStatus === 204) await answer({ status: 204 });
      else if (opts.tileStatus) await answer({ status: opts.tileStatus, contentType: "application/json", body: '{"error":"street_map_missing"}' });
      else {
        const got = await tiles.getZxy(Number(tile[1]), Number(tile[2]), Number(tile[3]));
        await answer(got ? { status: 200, contentType: "application/x-protobuf", body: Buffer.from(got.data) } : { status: 204 });
      }
      return true;
    }
    const boundary = /^\/api\/maps\/boundary\/(india-outline|india-states|india-districts|countries)$/.exec(url.pathname);
    if (boundary) {
      if (opts.boundaryStatus) {
        await route.fulfill({ status: opts.boundaryStatus, contentType: "application/json", body: '{"detail":"Not Found"}' });
        return true;
      }
      if (boundary[1] === "india-outline") {
        if (opts.failOnce && !failed) {
          failed = true;
          await route.fulfill({ status: 500, contentType: "application/json", body: '{"error":"test"}' });
          return true;
        }
        if (opts.hold) await gate;
      }
      if (boundary[1] === "countries" && opts.failCountriesOnce && !countriesFailed) {
        countriesFailed = true;
        await route.fulfill({ status: 500, contentType: "application/json", body: '{"error":"test"}' });
        return true;
      }
      await route.fulfill({ status: 200, contentType: "application/geo+json", body: readFileSync(path.join(BOUNDARIES, `${boundary[1]}.geojson`)) });
      return true;
    }
    if (url.pathname.startsWith("/maps/")) {
      try {
        const body = readFileSync(path.join(PUBLIC, decodeURIComponent(url.pathname)));
        const type = url.pathname.endsWith(".mjs") ? "text/javascript" : url.pathname.endsWith(".json") ? "application/json" : url.pathname.endsWith(".png") ? "image/png" : "application/x-protobuf";
        await route.fulfill({ status: 200, contentType: type, body });
      } catch {
        await route.fulfill({ status: 404 });
      }
      return true;
    }
    return false;
  };
}

export async function serveHarness(p: Page, harness: Harness, opts: ServeOptions = {}): Promise<Served> {
  const served: Served = { requests: [], pageErrors: [], outside: [], release: () => undefined };
  p.on("pageerror", (e) => served.pageErrors.push(e.message));
  let released: () => void = () => undefined;
  const gate = new Promise<void>((r) => (released = r));
  served.release = () => released();
  const answerMap = mapAnswerer(opts, gate);
  p.on("request", (r: Request) => served.requests.push(r.url()));

  await p.route(/.*/, async (route: Route) => {
    const url = new URL(route.request().url());
    if (url.origin !== HOST) {
      served.outside.push(url.href);
      return route.abort("blockedbyclient");
    }
    const file = harness.files.get(url.pathname);
    if (file) return route.fulfill({ status: 200, contentType: file.type, body: file.body });
    if (url.pathname === "/fonts/geist.woff2") {
      return route.fulfill({ status: 200, contentType: "font/woff2", body: readFileSync(path.join(ROOT, "node_modules", "geist", "dist", "fonts", "geist-sans", "Geist-Variable.woff2")) });
    }
    if (await answerMap(route, url)) return;
    return route.fulfill({ status: 404 });
  });
  return served;
}

/** The launch arguments that WebGL needs in a headless Chromium with no GPU (the spike of 7f1ecaa7cd). */
export const WEBGL_ARGS = ["--use-angle=swiftshader", "--enable-unsafe-swiftshader", "--ignore-gpu-blocklist"];

/**
 * The tiles and the boundary files at the origin of a REAL page (CRX 11d, the captures of the CRM
 * page). `page.route` answers `/api/maps/tiles/z/x/y` from the fixture street map file and
 * `/api/maps/boundary/name` from the built files. The static files of `public/maps/` come from the
 * dev server of the page.
 */
export async function serveMapFiles(p: Page): Promise<void> {
  const tiles = new PMTiles(fileSource(process.env.MAPS_TILES || FIXTURE));
  await p.route("**/api/maps/tiles/**", async (route) => {
    const m = /\/api\/maps\/tiles\/(\d+)\/(\d+)\/(\d+)$/.exec(new URL(route.request().url()).pathname);
    if (!m) return route.fulfill({ status: 404 });
    const got = await tiles.getZxy(Number(m[1]), Number(m[2]), Number(m[3]));
    if (!got) return route.fulfill({ status: 204 }).catch(() => undefined);
    return route.fulfill({ status: 200, contentType: "application/x-protobuf", body: Buffer.from(got.data) }).catch(() => undefined);
  });
  await p.route("**/api/maps/boundary/*", (route) => {
    const name = new URL(route.request().url()).pathname.split("/").pop() ?? "";
    if (!/^(india-outline|india-states|india-districts|countries)$/.test(name)) return route.fulfill({ status: 404 });
    return route.fulfill({ status: 200, contentType: "application/geo+json", body: readFileSync(path.join(BOUNDARIES, `${name}.geojson`)) });
  });
}
