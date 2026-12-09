#!/usr/bin/env node
/**
 * Build the runtime asset of a custom screen (L1a D3, task 4785).
 *
 *     npm run build:screen        # always builds
 *     npm run build / npm run dev # build first ONLY when the flag is on
 *
 * `prebuild` and `predev` run this script with `--if-flag`. Then it builds only
 * when `NEXT_PUBLIC_STUDIO_CODE_SCREENS` is "1" at build time, the truth test of
 * each public flag of the app (`publicFlags.test.ts`). It reads the env files
 * of the app as `next build` reads them (`@next/env`), so a flag in
 * `.env.local` counts. With the flag off it prints one line, exits 0 and
 * touches no file. So the deploy path does not change while the flag is off.
 *
 * It writes `public/studio/screen/` (git ignores it):
 *
 *   runtime.js          the frame runtime: React 19.2.4, react-dom/client,
 *                       @cc/ui/blocks and the shims, one minified IIFE
 *   kit.css             the frame stylesheet of the kit closure, for an org on the code-first fact
 *   kit-main.css        main's frame stylesheet, from the frozen class list of main's kit
 *                       (`__fixtures__/mainKitClasses.json`), for an org off the fact (STU-LAND review P0b)
 *   compile-worker.js   the compile worker, with the browser build of esbuild-wasm
 *   esbuild.wasm        the compiler, copied from node_modules/esbuild-wasm
 *   fixture.json        the fixture screen of the repo, for the dark preview page
 *   kit-classes.json    every class that kit.css defines (the screen compile leaves them out of its own CSS)
 *   screen-tailwind.css the Tailwind input of a screen's own classes (the worker compiles over it)
 *   screen-tailwind.js  the compile() of Tailwind, which the worker reads with importScripts for a
 *                       code-first org only. The worker bundle holds no copy of Tailwind.
 *   vendor/             one prebuilt IIFE for each curated library, and manifest.json
 *                       (name, version, sha256, bytes). STU-CF-R1, task 5547
 *   manifest.json       the version of the runtime, and the size of each file
 *
 * The swap is atomic. The script writes each file into
 * `public/studio/.screen-tmp-<pid>`, then moves the old folder away, moves the
 * new one in, and removes the old one. A failure removes the temp folder and
 * leaves the old `public/studio/screen` as it was. A failure with the flag on
 * exits 1, so the build stops.
 *
 * The build itself is `src/lib/studio/frameBuild.ts`. This script bundles that
 * file for node with esbuild (packages stay external), then calls it.
 *
 * Fence: `src/lib/studio/screenAssetBuild.test.ts`.
 */
import { brotliCompressSync, constants } from "node:zlib";
import { copyFileSync, existsSync, mkdirSync, mkdtempSync, readFileSync, renameSync, rmSync, statSync, writeFileSync } from "node:fs";
import { tmpdir } from "node:os";
import path from "node:path";
import { fileURLToPath, pathToFileURL } from "node:url";

export const ROOT = path.resolve(path.dirname(fileURLToPath(import.meta.url)), "..");
export const OUT = path.join(ROOT, "public", "studio", "screen");
export const FLAG = "NEXT_PUBLIC_STUDIO_CODE_SCREENS";

/** The truth test of a public flag of the app: the value "1", nothing else. */
export function flagOn(env) {
  return env[FLAG] === "1";
}

/** Bundle `frameBuild.ts` for node and build the runtime and the worker. */
export async function frameBuild(root) {
  const { build } = await import("esbuild");
  const tmp = mkdtempSync(path.join(tmpdir(), "cc-screen-build-"));
  try {
    const entry = path.join(tmp, "frameBuild.mjs");
    await build({
      absWorkingDir: root,
      entryPoints: [path.join(root, "src", "lib", "studio", "frameBuild.ts")],
      bundle: true,
      platform: "node",
      format: "esm",
      packages: "external",
      outfile: entry,
      tsconfig: path.join(root, "tsconfig.json"),
      logLevel: "warning",
    });
    // The bundle imports packages by name, so it must resolve them from the app.
    const near = path.join(root, "node_modules", `.cc-screen-build-${process.pid}.mjs`);
    copyFileSync(entry, near);
    let mod;
    try {
      mod = await import(pathToFileURL(near).href);
    } finally {
      rmSync(near, { force: true });
    }
    const [runtime, worker, vendors, tailwindLib] = await Promise.all([
      mod.buildScreenRuntime(root),
      mod.buildScreenCompileWorker(root),
      mod.buildScreenVendors(root),
      mod.buildScreenTailwind(root),
    ]);
    return { runtime, worker, vendors, tailwind: mod.screenTailwindInput(root), tailwindLib, kitClasses: mod.kitClassNames(runtime.css) };
  } finally {
    rmSync(tmp, { recursive: true, force: true });
  }
}

/**
 * Write each asset into `dir`, and return the manifest. `build` and `wasm` are
 * parameters so that a test can run the write without the 28 s build.
 */
export async function writeScreenAssets(root, dir, { build = frameBuild, wasm = path.join(root, "node_modules", "esbuild-wasm", "esbuild.wasm") } = {}) {
  const { runtime, worker, vendors = [], tailwind = "", tailwindLib = "", kitClasses = [] } = await build(root);
  writeFileSync(path.join(dir, "runtime.js"), runtime.js);
  writeFileSync(path.join(dir, "kit.css"), runtime.css);
  // STU-LAND review P0b of PR 4156: main's sheet, for an org off the code-first fact. A build with no
  // `mainCss` (a test) writes none, and the manifest then names no `mainCss`.
  const hasMainCss = typeof runtime.mainCss === "string";
  if (hasMainCss) writeFileSync(path.join(dir, "kit-main.css"), runtime.mainCss);
  writeFileSync(path.join(dir, "compile-worker.js"), worker);
  copyFileSync(wasm, path.join(dir, "esbuild.wasm"));
  writeFileSync(path.join(dir, "screen-tailwind.css"), tailwind);
  // STU-LAND review of PR 4156: Tailwind is its own asset, so the worker of an org off the fact stays small.
  writeFileSync(path.join(dir, "screen-tailwind.js"), tailwindLib);
  writeFileSync(path.join(dir, "kit-classes.json"), JSON.stringify(kitClasses));
  // STU-CF-R1 (task 5547): one prebuilt file for each curated library, with a manifest.
  mkdirSync(path.join(dir, "vendor"), { recursive: true });
  const vendorManifest = { vendors: {} };
  for (const v of vendors) {
    const file = `${v.spec.replace(/^@/, "").replace(/\//g, "__")}.js`;
    writeFileSync(path.join(dir, "vendor", file), v.js);
    vendorManifest.vendors[v.spec] = { file, version: v.version, sha256: v.sha256, bytes: Buffer.byteLength(v.js) };
  }
  writeFileSync(path.join(dir, "vendor", "manifest.json"), JSON.stringify(vendorManifest, null, 2));
  const fixture = readFileSync(path.join(root, "src", "lib", "studio", "kitScreenFixture.tsx"), "utf8");
  writeFileSync(path.join(dir, "fixture.json"), JSON.stringify({ "index.tsx": fixture }));

  const br = (buf) => brotliCompressSync(buf, { params: { [constants.BROTLI_PARAM_QUALITY]: 11 } }).length;
  const sizes = {};
  const named = ["runtime.js", "kit.css", ...(hasMainCss ? ["kit-main.css"] : []), "compile-worker.js", "esbuild.wasm", "screen-tailwind.css", "screen-tailwind.js", "kit-classes.json"];
  for (const name of named) {
    const buf = readFileSync(path.join(dir, name));
    sizes[name] = { bytes: statSync(path.join(dir, name)).size, brotli: br(buf) };
  }
  for (const v of vendors) {
    const file = vendorManifest.vendors[v.spec].file;
    sizes[`vendor/${file}`] = { bytes: vendorManifest.vendors[v.spec].bytes, brotli: br(readFileSync(path.join(dir, "vendor", file))) };
  }
  const manifest = {
    version: runtime.version,
    runtime: "runtime.js",
    css: "kit.css",
    ...(hasMainCss ? { mainCss: "kit-main.css" } : {}),
    kitClasses: "kit-classes.json",
    kitClassCount: kitClasses.length,
    sizes,
  };
  writeFileSync(path.join(dir, "manifest.json"), JSON.stringify(manifest, null, 2));
  return manifest;
}

/**
 * Build into `<parent>/.screen-tmp-<pid>`, then swap it in for `out`. A failure
 * removes the temp folder and leaves `out` as it was.
 */
export async function swapInto(out, write) {
  const parent = path.dirname(out);
  mkdirSync(parent, { recursive: true });
  const tmp = path.join(parent, `.screen-tmp-${process.pid}`);
  const old = path.join(parent, `.screen-old-${process.pid}`);
  rmSync(tmp, { recursive: true, force: true });
  rmSync(old, { recursive: true, force: true });
  mkdirSync(tmp);
  let result;
  try {
    result = await write(tmp);
  } catch (err) {
    rmSync(tmp, { recursive: true, force: true });
    throw err;
  }
  const hadOld = existsSync(out);
  if (hadOld) renameSync(out, old);
  try {
    renameSync(tmp, out);
  } catch (err) {
    if (hadOld) renameSync(old, out);
    rmSync(tmp, { recursive: true, force: true });
    throw err;
  }
  rmSync(old, { recursive: true, force: true });
  return result;
}

/**
 * The script. `--if-flag` builds only when the flag is on, and `--dev` reads
 * the env files of `next dev`. Returns the manifest, or null when it skipped.
 *
 * @param {string[]} argv
 * @param {Record<string, string | undefined>} [env]
 * @param {{ root?: string, out?: string, loadEnv?: boolean, build?: (root: string) => Promise<{ runtime: { js: string, css: string, mainCss?: string, version: string }, worker: string }>, wasm?: string }} [options]
 */
export async function main(argv, env = process.env, { root = ROOT, out = OUT, loadEnv = true, ...opts } = {}) {
  if (argv.includes("--if-flag")) {
    if (loadEnv) {
      // `next build` reads `.env*` itself. This script runs before it, so it
      // reads the same files. A value already in the environment wins.
      // `@next/env` is CommonJS, and node finds no named export in it.
      const nextEnv = await import("@next/env");
      (nextEnv.loadEnvConfig ?? nextEnv.default.loadEnvConfig)(root, argv.includes("--dev"), { info: () => {}, error: console.error });
    }
    if (!flagOn(env)) {
      console.log(`screen runtime: ${FLAG} is off, so no build (npm run build:screen builds it)`);
      return null;
    }
  }
  const manifest = await swapInto(out, (dir) => writeScreenAssets(root, dir, opts));
  for (const [name, s] of Object.entries(manifest.sizes)) {
    console.log(`screen runtime: ${name} ${s.bytes} bytes, ${s.brotli} with brotli`);
  }
  console.log(`screen runtime: version ${manifest.version}, written to ${path.relative(root, out)}`);
  return manifest;
}

if (process.argv[1] && pathToFileURL(path.resolve(process.argv[1])).href === import.meta.url) {
  try {
    await main(process.argv.slice(2));
  } catch (err) {
    console.error("screen runtime: the build FAILED, and public/studio/screen did not change.");
    console.error(err);
    process.exit(1);
  }
}
