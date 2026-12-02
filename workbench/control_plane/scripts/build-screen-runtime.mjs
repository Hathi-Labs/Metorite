#!/usr/bin/env node
/**
 * Build the runtime asset of a custom screen (L1a D3, task 4785).
 *
 *     npm run build:screen        # also runs before `npm run build` and `npm run dev`
 *
 * It writes `public/studio/screen/` (git ignores it):
 *
 *   runtime.js          the frame runtime: React 19.2.4, react-dom/client,
 *                       @cc/ui/blocks and the shims, one minified IIFE
 *   kit.css             the frame stylesheet of the kit closure
 *   compile-worker.js   the compile worker, with the browser build of esbuild-wasm
 *   esbuild.wasm        the compiler, copied from node_modules/esbuild-wasm
 *   fixture.json        the fixture screen of the repo, for the dark preview page
 *   manifest.json       the version of the runtime, and the size of each file
 *
 * The build itself is `src/lib/studio/frameBuild.ts`. This script bundles that
 * file for node with esbuild (packages stay external), then calls it.
 */
import { brotliCompressSync, constants } from "node:zlib";
import { copyFileSync, mkdirSync, mkdtempSync, readFileSync, rmSync, statSync, writeFileSync } from "node:fs";
import { tmpdir } from "node:os";
import path from "node:path";
import { fileURLToPath, pathToFileURL } from "node:url";

import { build } from "esbuild";

const ROOT = path.resolve(path.dirname(fileURLToPath(import.meta.url)), "..");
const OUT = path.join(ROOT, "public", "studio", "screen");

const tmp = mkdtempSync(path.join(tmpdir(), "cc-screen-build-"));
try {
  const entry = path.join(tmp, "frameBuild.mjs");
  await build({
    absWorkingDir: ROOT,
    entryPoints: [path.join(ROOT, "src", "lib", "studio", "frameBuild.ts")],
    bundle: true,
    platform: "node",
    format: "esm",
    packages: "external",
    outfile: entry,
    tsconfig: path.join(ROOT, "tsconfig.json"),
    logLevel: "warning",
  });
  // The bundle imports packages by name, so it must resolve them from the app.
  const near = path.join(ROOT, "node_modules", ".cc-screen-build.mjs");
  copyFileSync(entry, near);
  let mod;
  try {
    mod = await import(pathToFileURL(near).href);
  } finally {
    rmSync(near, { force: true });
  }
  const [runtime, worker] = await Promise.all([mod.buildScreenRuntime(ROOT), mod.buildScreenCompileWorker(ROOT)]);

  mkdirSync(OUT, { recursive: true });
  writeFileSync(path.join(OUT, "runtime.js"), runtime.js);
  writeFileSync(path.join(OUT, "kit.css"), runtime.css);
  writeFileSync(path.join(OUT, "compile-worker.js"), worker);
  copyFileSync(path.join(ROOT, "node_modules", "esbuild-wasm", "esbuild.wasm"), path.join(OUT, "esbuild.wasm"));
  const fixture = readFileSync(path.join(ROOT, "src", "lib", "studio", "kitScreenFixture.tsx"), "utf8");
  writeFileSync(path.join(OUT, "fixture.json"), JSON.stringify({ "index.tsx": fixture }));

  const br = (buf) => brotliCompressSync(buf, { params: { [constants.BROTLI_PARAM_QUALITY]: 11 } }).length;
  const sizes = {};
  for (const name of ["runtime.js", "kit.css", "compile-worker.js", "esbuild.wasm"]) {
    const buf = readFileSync(path.join(OUT, name));
    sizes[name] = { bytes: statSync(path.join(OUT, name)).size, brotli: br(buf) };
  }
  const manifest = { version: runtime.version, runtime: "runtime.js", css: "kit.css", sizes };
  writeFileSync(path.join(OUT, "manifest.json"), JSON.stringify(manifest, null, 2));
  for (const [name, s] of Object.entries(sizes)) {
    console.log(`screen runtime: ${name} ${s.bytes} bytes, ${s.brotli} with brotli`);
  }
  console.log(`screen runtime: version ${runtime.version}, written to ${path.relative(ROOT, OUT)}`);
} finally {
  rmSync(tmp, { recursive: true, force: true });
}
