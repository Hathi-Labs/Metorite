/**
 * The node build of the frame runtime (L4a, task 4784). Tests and the browser
 * spec use it. No route imports it.
 *
 * Two outputs, from the kit closure only:
 *
 *  - the bundle. esbuild bundles a screen with `@cc/ui/blocks` and the REAL React
 *    of the app (19.2.4), not `preact/compat`. `next/link` becomes a plain `<a>`,
 *    and a closure that holds `next/navigation`, `fetch(` or `useCachedResource`
 *    is refused (L4 pin 4);
 *  - the stylesheet. Tailwind reads `globals.css` with no automatic source, and
 *    scans the files of the kit closure only. Then each colour token of the app is
 *    an alias of a `--cc-*` value (`frameRuntime.ts`).
 *
 * L1a (task 4785) adds the runtime asset of a custom screen: one minified IIFE of
 * `screenRuntime.ts` with the icon shim in place of `lib/icons.tsx`, the frame
 * CSS, and the bundle of the compile worker. `scripts/build-screen-runtime.mjs`
 * writes them to `public/studio/screen/` before `next build`.
 *
 * This is not a second compile path for member code. Member code compiles in the
 * browser (L3, L1, D127.2). Chat artifacts compile in `lib/compileArtifact.ts`,
 * which this file does not touch. The runtime and the worker are repo code.
 */
import { createHash } from "node:crypto";
import { existsSync, readFileSync } from "node:fs";
import path from "node:path";

import { build, type BuildOptions, type Plugin } from "esbuild";

import { KIT_PART_NAMES } from "./kit/partNames";
import { SCREEN_RUNTIME_GLOBAL, SCREEN_TAILWIND_GLOBAL, SCREEN_TAILWIND_LIB, SCREEN_VENDOR_IMPORTS } from "./screenCompile";

import {
  COLOUR_LITERAL,
  FRAME_COLOUR_ALIASES,
  FRAME_SHAPE_ALIASES,
  KIT_BLOCKS_ENTRY,
  KIT_BLOCKS_SPECIFIER,
  KIT_ICON_SHIM,
  KIT_LINK_SHIM,
  KIT_MARKDOWN_MODULE,
  KIT_MARKDOWN_SHIM,
  KIT_PICKER_MODULE,
  KIT_PICKER_SHIM,
  KIT_WRITES_MODULE,
  KIT_WRITES_SHIM,
  frameAliasCss,
  refusedIn,
  refusedSpecifier,
} from "./frameRuntime";

/** `workbench/control_plane`. The deploy and the tests run from there, as for `compileArtifact`. */
const ROOT = process.cwd();

/** Paths of the kit closure are relative to the root, posix style. */
function rel(abs: string, root: string): string {
  return path.relative(root, abs).split(path.sep).join("/");
}

export interface KitBuildOptions {
  /** Resolve `@/lib/icons` to the icon shim (`KIT_ICON_SHIM`), so no copy of `lucide-react` goes in. */
  iconShim?: boolean;
  /** Minify the output, as the runtime asset is. */
  minify?: boolean;
}

/**
 * The plugin of the kit build: the entry, the `next/link` shim, the Markdown
 * of the Detail block, the picker of the Form block, the write switch of the
 * Table and the Board, the icon shim when asked, and the refusals. A refusal
 * is a build error that names the file or the specifier.
 */
export function kitPlugin(root: string = ROOT, opts: KitBuildOptions = {}): Plugin {
  return {
    name: "cc-kit-frame",
    setup(b) {
      b.onResolve({ filter: /^@cc\/ui\/blocks$/ }, () => ({ path: path.join(root, KIT_BLOCKS_ENTRY) }));
      // Always, and for the stylesheet too: `kitClosure` runs this plugin.
      b.onResolve({ filter: new RegExp(`^${KIT_MARKDOWN_MODULE}$`) }, () => ({ path: path.join(root, KIT_MARKDOWN_SHIM) }));
      b.onResolve({ filter: new RegExp(`^${KIT_PICKER_MODULE}$`) }, () => ({ path: path.join(root, KIT_PICKER_SHIM) }));
      b.onResolve({ filter: new RegExp(`^${KIT_WRITES_MODULE}$`) }, () => ({ path: path.join(root, KIT_WRITES_SHIM) }));
      if (opts.iconShim) {
        b.onResolve({ filter: /^@\/lib\/icons$/ }, () => ({ path: path.join(root, KIT_ICON_SHIM) }));
      }
      b.onResolve({ filter: /^next(\/.*)?$/ }, (args) => {
        if (args.path === "next/link") return { path: path.join(root, KIT_LINK_SHIM) };
        const why = refusedSpecifier(args.path);
        return why ? { errors: [{ text: `The kit closure may not import ${args.path}: ${why}.` }] } : null;
      });
      b.onLoad({ filter: /\.[cm]?[jt]sx?$/ }, (args) => {
        if (args.path.includes(`${path.sep}node_modules${path.sep}`)) return undefined;
        const found = refusedIn(readFileSync(args.path, "utf8"));
        if (!found.length) return undefined;
        return { errors: [{ text: `The kit closure refuses ${rel(args.path, root)}: ${found.join("; ")}.` }] };
      });
    },
  };
}

/**
 * The defines of a build of kit code for the frame: the kit closure, and the kit source of a vendor file
 * (`@cc/ui/maps`, MAPS-1a D3). A frame has no `process`, so no module of the closure reads the brand.
 * Fence: `lib/iconPack.test.ts`.
 */
const KIT_DEFINE: Readonly<Record<string, string>> = Object.freeze({
  "process.env.NODE_ENV": '"production"',
});

function kitOptions(root: string, opts: KitBuildOptions = {}): BuildOptions {
  return {
    minify: opts.minify === true,
    absWorkingDir: root,
    bundle: true,
    write: false,
    metafile: true,
    platform: "browser",
    target: ["es2020"],
    jsx: "automatic",
    logLevel: "silent",
    legalComments: "none",
    define: { ...KIT_DEFINE },
    tsconfig: path.join(root, "tsconfig.json"),
    plugins: [kitPlugin(root, opts)],
  };
}

/**
 * STU-LAND review P1 of PR 4156. Main's kit names: each value export of `@cc/ui/blocks` that is not a part of
 * the code-first kit (`KIT_PART_NAMES`), in source order. Today these are main's 13 names, and
 * `test_studio_code_tools.py` holds the rules off the fact to them.
 */
export function mainKitNames(root: string = ROOT): string[] {
  const parts = new Set(KIT_PART_NAMES);
  return kitEntryExports(root).map((e) => e.name).filter((n) => !parts.has(n));
}

/** Each value export of the kit entry: its name, its clause (`default as X`) and the module that it comes from. */
function kitEntryExports(root: string): { name: string; clause: string; from: string }[] {
  const src = readFileSync(path.join(root, KIT_BLOCKS_ENTRY), "utf8");
  const out: { name: string; clause: string; from: string }[] = [];
  for (const m of src.matchAll(/^export \{([^}]*)\} from "([^"]+)";/gm)) {
    for (const clause of m[1].split(",").map((c) => c.trim()).filter(Boolean)) {
      out.push({ name: clause.split(/\s+as\s+/).pop() as string, clause, from: m[2] });
    }
  }
  return out;
}

/**
 * The source of an entry that re-exports main's kit names from their own modules, never through the
 * barrel. So its closure holds the files that main's blocks draw with, and no file of a new kit part.
 */
export function mainKitEntry(root: string = ROOT): string {
  const main = new Set(mainKitNames(root));
  return kitEntryExports(root)
    .filter((e) => main.has(e.name))
    .map((e) => `export { ${e.clause} } from ${JSON.stringify(e.from)};`)
    .join("\n");
}

/** The source files that `entry` (or the kit entry) reaches, relative to the root and sorted. node_modules is left out. */
async function closureOf(root: string, entry?: string): Promise<string[]> {
  const STDIN = "cc-main-kit-entry.ts";
  const result = await build({
    ...kitOptions(root),
    ...(entry === undefined
      ? { entryPoints: [path.join(root, KIT_BLOCKS_ENTRY)] }
      : { stdin: { contents: entry, resolveDir: root, sourcefile: STDIN, loader: "ts" as const } }),
    format: "esm",
    // React is the runtime, not a file of the kit.
    external: ["react", "react-dom", "react/jsx-runtime"],
  });
  return Object.keys(result.metafile?.inputs ?? {})
    .filter((p) => !p.includes("node_modules/") && p !== STDIN)
    .map((p) => rel(path.resolve(root, p), root))
    .sort();
}

/**
 * STU-LAND review P1 of PR 4156. The class closure of main's kit names (`mainKitEntry`). Main's sheet comes
 * from these files, so a class that a later PR adds to Button, Input or a Studio block reaches it, and a file
 * of a new kit part never does.
 */
export function mainKitClosure(root: string = ROOT): Promise<string[]> {
  return closureOf(root, mainKitEntry(root));
}

/** The source files of the kit closure, relative to the root and sorted. node_modules is left out. */
export function kitClosure(root: string = ROOT): Promise<string[]> {
  return closureOf(root);
}

export interface FrameBundle {
  js: string;
  /** Every input of the bundle, node_modules included, relative to the root. */
  inputs: string[];
}

/**
 * Bundle `entrySource` (a module that mounts a screen) with the kit and React.
 * `resolveDir` is where its relative imports start. The output is one IIFE.
 */
export async function buildFrameBundle(
  entrySource: string,
  resolveDir: string = ROOT,
  root: string = ROOT,
  opts: KitBuildOptions = {},
): Promise<FrameBundle> {
  const result = await build({
    ...kitOptions(root, opts),
    stdin: { contents: entrySource, resolveDir, sourcefile: "frame-entry.tsx", loader: "tsx" },
    format: "iife",
  });
  return {
    js: result.outputFiles?.[0]?.text ?? "",
    inputs: Object.keys(result.metafile?.inputs ?? {}).map((p) => rel(path.resolve(root, p), root)),
  };
}

/** A custom property of the app that the frame aliases, or that holds a colour value. */
function strippedInFrame(prop: string, value: string): boolean {
  if (!prop.startsWith("--")) return false;
  if (prop in FRAME_COLOUR_ALIASES || prop in FRAME_SHAPE_ALIASES) return true;
  return COLOUR_LITERAL.test(value);
}

/**
 * The frame stylesheet: the CSS of the app, with utilities from `files` only.
 * `files` is the kit closure (`kitClosure`). The token blocks of `globals.css`
 * lose every colour value, and the aliases to `--cc-*` take their place.
 */
export async function buildFrameCss(files: readonly string[], root: string = ROOT): Promise<string> {
  // `@tailwindcss/postcss` is the plugin of the app build (`postcss.config.mjs`).
  // `postcss` is its own dependency, from the same lock file.
  const [{ default: postcss }, { default: tailwind }] = await Promise.all([
    import("postcss"),
    import("@tailwindcss/postcss"),
  ]);
  const globals = readFileSync(path.join(root, "src", "app", "globals.css"), "utf8");
  const IMPORT = '@import "tailwindcss";';
  if (!globals.includes(IMPORT)) throw new Error(`globals.css has no ${IMPORT} line, so the frame build cannot scope it.`);
  const sources = files.map((f) => `@source ${JSON.stringify(path.join(root, f))};`).join("\n");
  const input = globals.replace(IMPORT, `@import "tailwindcss" source(none);\n${sources}`);
  const out = await postcss([
    tailwind({ base: root }),
    {
      postcssPlugin: "cc-frame-tokens",
      OnceExit(css) {
        css.walkRules((rule) => {
          const sel = rule.selectors.map((s) => s.trim());
          if (!sel.every((s) => s === ":root" || s === ":host" || s === ".light")) return;
          rule.walkDecls((d) => {
            if (strippedInFrame(d.prop, d.value)) d.remove();
          });
          if (rule.nodes.length === 0) rule.remove();
        });
      },
    },
  ]).process(input, { from: path.join(root, "src", "app", "frame-kit.css") });
  return `${out.css}\n/* ${KIT_BLOCKS_SPECIFIER}: each app token reads a --cc-* value (frameRuntime.ts). */\n${frameAliasCss()}`;
}

/**
 * Main's frame stylesheet, for an org off the code-first fact (STU-LAND review P0b and P1 of PR 4156). It is the
 * sheet of `buildFrameCss` over the class closure of main's kit names (`mainKitClosure`), not over the whole
 * kit. So a live screen of such an org keeps main's layout when the kit grows: `grid-cols-3` or `md:hidden`
 * come only from the sheet of a code-first org. A class that a later PR adds to a shared block, such as
 * Button, reaches both sheets, because `runtime.js` draws that block for every org.
 */
export async function buildMainFrameCss(root: string = ROOT): Promise<string> {
  return buildFrameCss(await mainKitClosure(root), root);
}

/** The frame runtime of a custom screen (L1a D3), as the build step writes it. */
export interface ScreenRuntimeBuild {
  /** The minified IIFE of `screenRuntime.ts`. */
  js: string;
  /** The frame stylesheet of the kit closure, for an org on the code-first fact. */
  css: string;
  /** Main's frame stylesheet (`buildMainFrameCss`), for an org off the code-first fact. */
  mainCss: string;
  /** The first 16 hex of the SHA-256 of the JS and the two sheets. Part of the compile cache key. */
  version: string;
  /** Every input of the runtime bundle, relative to the root. */
  inputs: string[];
}

/** The entry of the runtime, relative to the root. */
export const SCREEN_RUNTIME_ENTRY = "src/lib/studio/screenRuntime.ts";

/** The worker of the compile, relative to the root. */
export const SCREEN_WORKER_ENTRY = "src/lib/studio/screenCompile.worker.ts";

/** Build the runtime asset: React 19.2.4, `react-dom/client`, the kit and the shims, minified. */
export async function buildScreenRuntime(root: string = ROOT): Promise<ScreenRuntimeBuild> {
  const [bundle, css, mainCss] = await Promise.all([
    buildFrameBundle(`import "./${SCREEN_RUNTIME_ENTRY}";`, root, root, { iconShim: true, minify: true }),
    kitClosure(root).then((files) => buildFrameCss(files, root)),
    buildMainFrameCss(root),
  ]);
  const version = createHash("sha256").update(bundle.js).update("\u0000").update(css).update("\u0000").update(mainCss)
    .digest("hex").slice(0, 16);
  return { js: bundle.js, css, mainCss, version, inputs: bundle.inputs };
}

/**
 * Bundle the compile worker with `esbuild-wasm` (its browser build) into one
 * classic worker script. The worker loads the wasm from `/studio/screen/esbuild.wasm`.
 */
export async function buildScreenCompileWorker(root: string = ROOT): Promise<string> {
  const result = await build({
    absWorkingDir: root,
    entryPoints: [path.join(root, SCREEN_WORKER_ENTRY)],
    bundle: true,
    write: false,
    format: "iife",
    platform: "browser",
    mainFields: ["browser", "module", "main"],
    target: ["es2020"],
    minify: true,
    logLevel: "silent",
    legalComments: "none",
    tsconfig: path.join(root, "tsconfig.json"),
    // A worker has no `process`.
    define: { "process.env.NODE_ENV": '"production"', "process.env": "{}" },
    // The worker never reads the types of node esbuild at run time.
    external: ["esbuild"],
    plugins: [
      {
        // STU-LAND review of PR 4156: Tailwind is its own asset (`buildScreenTailwind`). A copy in the worker
        // grows the download of every org, so the build refuses it.
        name: "cc-worker-no-tailwind",
        setup(b) {
          b.onResolve({ filter: /^tailwindcss(\/.*)?$/ }, (args) => ({
            errors: [{ text: `The compile worker may not bundle ${args.path}. It loads ${SCREEN_TAILWIND_LIB} instead.` }],
          }));
        },
      },
    ],
  });
  return result.outputFiles?.[0]?.text ?? "";
}

/**
 * The Tailwind asset of the compile worker (STU-LAND review of PR 4156): one minified classic script that puts
 * `{ compile }` of the `tailwindcss` package on `self[SCREEN_TAILWIND_GLOBAL]`. The worker reads it with
 * `importScripts` for a code-first org only.
 */
export async function buildScreenTailwind(root: string = ROOT): Promise<string> {
  const result = await build({
    absWorkingDir: root,
    stdin: {
      contents: `import { compile } from "tailwindcss";\nself.${SCREEN_TAILWIND_GLOBAL} = Object.freeze({ compile });\n`,
      resolveDir: root,
      sourcefile: "screen-tailwind-entry.js",
      loader: "js",
    },
    bundle: true,
    write: false,
    format: "iife",
    platform: "browser",
    mainFields: ["browser", "module", "main"],
    target: ["es2020"],
    minify: true,
    logLevel: "silent",
    legalComments: "none",
    define: { "process.env.NODE_ENV": '"production"', "process.env": "{}" },
  });
  return result.outputFiles?.[0]?.text ?? "";
}

// ─── the curated libraries and the CSS of a screen's own classes (STU-CF-R1, task 5547) ───

/** The blocks of `source` that open with `opener` at the start of a line, with their braces matched. A comment that names the opener is no block. */
function cssBlocks(source: string, opener: string): string[] {
  const out: string[] = [];
  const next = (from: number): number => {
    const m = new RegExp(`^${opener}\\s*\\{`, "m").exec(source.slice(from));
    return m ? from + m.index : -1;
  };
  let at = next(0);
  while (at !== -1) {
    let depth = 0;
    let end = at;
    for (let i = source.indexOf("{", at); i < source.length; i++) {
      if (source[i] === "{") depth++;
      else if (source[i] === "}" && --depth === 0) {
        end = i + 1;
        break;
      }
    }
    out.push(source.slice(at, end));
    at = next(end);
  }
  return out;
}

/**
 * The input of the Tailwind compile of a screen. It holds the default theme of Tailwind, then it
 * clears the colour palette, then it adds the `@theme inline` blocks of `globals.css`. So a colour
 * class resolves to a token of the app (`bg-card`), which the frame stylesheet aliases to a `--cc-*`
 * value, and `bg-red-500` makes no CSS. It has no preflight: the kit CSS has it.
 */
export function screenTailwindInput(root: string = ROOT): string {
  const theme = readFileSync(path.join(root, "node_modules", "tailwindcss", "theme.css"), "utf8");
  const globals = readFileSync(path.join(root, "src", "app", "globals.css"), "utf8");
  const tokens = cssBlocks(globals, "@theme inline").join("\n");
  if (!tokens) throw new Error("globals.css has no @theme inline block, so the screen CSS has no tokens.");
  return [
    "@layer theme, base, components, utilities;",
    `@layer theme {\n${theme}\n}`,
    "@theme { --color-*: initial; }",
    tokens,
    "@layer utilities { @tailwind utilities; }",
  ].join("\n");
}

/** The runtime modules that a library file reads from the frame, and never bundles. */
const FRAME_SHARED = ["react", "react/jsx-runtime", "react/jsx-dev-runtime", "react-dom", "react-dom/client"];

export interface ScreenVendorBuild {
  spec: string;
  version: string;
  js: string;
  sha256: string;
  /** Every input of the bundle, relative to the root. A test reads which package went in. */
  inputs: string[];
}

/**
 * A script that puts `css` FIRST in the head of the frame, as one `<style>` (MAPS-1a D3). First, so the kit sheet
 * and the screen sheet in the body come later and win for each class that they define too: a class of the map part
 * then never beats the order of a shorthand and a longhand of the screen. `style-src 'unsafe-inline'` of the frame
 * lets a `<style>` element in. A frame with no document (a node test) skips it.
 */
export function vendorSheetScript(spec: string, css: string): string {
  return (
    `(function(){if(typeof document==="undefined")return;var s=document.createElement("style");` +
    `s.setAttribute("data-cc-vendor",${JSON.stringify(spec)});s.textContent=${JSON.stringify(css)};` +
    `var h=document.head||document.documentElement;h.insertBefore(s,h.firstChild);})();\n`
  );
}

/** The package of a specifier: `motion/react` gives `motion`, and `@scope/a/b` gives `@scope/a`. */
export function packageOfSpec(spec: string): string {
  return spec.split("/").slice(0, spec.startsWith("@") ? 2 : 1).join("/");
}

/** An ES module that reads each export of *spec* from the frame. The names come from a build of the package. */
export async function esmShim(root: string, spec: string): Promise<string> {
  const built = await build({
    absWorkingDir: root, entryPoints: [spec], bundle: true, write: false, metafile: true, format: "esm",
    platform: "browser", outdir: "esm-shim", logLevel: "silent",
  });
  const names = Object.values(built.metafile?.outputs ?? {}).flatMap((o) => o.exports);
  const named = names.filter((n) => n !== "default");
  return (
    `const m = globalThis.${SCREEN_RUNTIME_GLOBAL}.modules[${JSON.stringify(spec)}];\n` +
    (named.length ? `export const { ${named.join(", ")} } = m;\n` : "") +
    (names.includes("default") ? "export default m.default;\n" : "")
  );
}

/**
 * True when the package that *from* reads is the version that the frame holds (STU-LIB-2). A package can hold an
 * older major of a library of the list, such as the `zustand` 4 of a helper of drei. Such a copy stays in the file.
 */
export function sameVersion(root: string, from: string, spec: string): boolean {
  const name = packageOfSpec(spec);
  const read = (dir: string): string | null => {
    const file = path.join(dir, "node_modules", name, "package.json");
    return existsSync(file) ? (JSON.parse(readFileSync(file, "utf8")) as { version: string }).version : null;
  };
  for (let dir = from || root; ; dir = path.dirname(dir)) {
    const found = read(dir);
    if (found !== null) return found === read(root);
    if (dir === path.dirname(dir)) return true;
  }
}

/** The layer order of Tailwind 4, as `kit.css` declares it. */
export const FRAME_LAYER_ORDER = "@layer properties, theme, base, components, utilities;";

/**
 * A package sheet and its token bridge, in the `components` layer (STU-LIB-1). The package sheet goes first in the
 * head, so it must declare the whole layer order: a layer takes its rank at its first name. In `components`, a rule
 * of the package wins over the reset of `base`, and a utility class of a screen wins over the package.
 */
export function bridgedSheet(sheet: string, bridge: string): string {
  return `${FRAME_LAYER_ORDER}\n@layer components {\n${sheet}\n${bridge}\n}\n`;
}

/** The worker of a package as a classic script: its last `export {…}` comes off (the spike of task 6235). */
export function classicWorker(src: string): string {
  return src.replace(/export\s*\{[^}]*\};?\s*(\/\/# sourceMappingURL[^\n]*)?\s*$/, "");
}

/** The first 12 hex of the sha256 over the source files of a kit build, sorted: the `version` of a kit source. */
export function kitSourceVersion(root: string, inputs: readonly string[]): string {
  const hash = createHash("sha256");
  for (const f of [...inputs].filter((p) => !p.includes("node_modules/")).sort()) {
    hash.update(f).update("\u0000").update(readFileSync(path.join(root, f))).update("\u0000");
  }
  return `kit-${hash.digest("hex").slice(0, 12)}`;
}

/**
 * One minified IIFE for each curated library. It registers the exports of the library into
 * `__ccScreen.modules[spec]`. React and the libraries that it `needs` come from that table too,
 * so the frame has one React and one `three`.
 *
 * MAPS-1a D3 adds two shapes:
 *
 * - **A package with a worker and a sheet** (`maplibre-gl`). The file puts the sheet of the package first in the head,
 *   and gives `setWorkerUrl` a `blob:` URL of the worker with the suffix `#.cjs`. The frame has `connect-src 'none'`,
 *   so the engine cannot fetch its worker. It has `worker-src blob:` with the `studio_maps` fact only.
 * - **A kit source** (`source: "kit"`, `@cc/ui/maps`). The build bundles its repo file with the kit plugin: the
 *   icon shim, the `next/link` shim, and the refusal of a network call. Each other library of the list comes from the
 *   frame, so the engine goes in once. The sheet of the file is the frame CSS of its own source files
 *   (`buildFrameCss`), first in the head. Its `version` is the sha256 of those files (`kitSourceVersion`).
 */
export async function buildScreenVendors(root: string = ROOT, only?: readonly string[]): Promise<ScreenVendorBuild[]> {
  const fromFrame = (spec: string) => `module.exports = globalThis.${SCREEN_RUNTIME_GLOBAL}.modules[${JSON.stringify(spec)}];\n`;
  // A screen reads `import X from "lib"` as the default export only when the module says that it is an ES module.
  // So a file registers a copy that says it (STU-LIB-2). With no default export, it registers the namespace.
  const register = (name: string, ns: string) =>
    `globalThis.${SCREEN_RUNTIME_GLOBAL}.register(${JSON.stringify(name)}, "default" in ${ns} ? ` +
    `Object.defineProperty(Object.assign({}, ${ns}), "__esModule", { value: true }) : ${ns});\n`;
  // A subpath that another file provides reads as an ES module (STU-LIB-2). A package of `"type": "module"` takes the
  // whole of a CommonJS shim as its default import, so `import Konva from "konva/lib/Core.js"` would get no Konva.
  const provided = new Map(
    await Promise.all(SCREEN_VENDOR_IMPORTS.flatMap((v) => v.provides ?? []).map(async (p) => [p, await esmShim(root, p)] as const)),
  );
  return Promise.all(
    SCREEN_VENDOR_IMPORTS.filter((v) => !only || only.includes(v.spec)).map(async (v) => {
      const others = SCREEN_VENDOR_IMPORTS.filter((o) => o.spec !== v.spec);
      const shared = new Set([...FRAME_SHARED, ...others.flatMap((o) => [o.spec, ...(o.provides ?? [])])]);
      const kit = v.source === "kit";
      if (kit && !v.entry) throw new Error(`The kit source ${v.spec} names no entry file.`);
      const pkgDir = path.join(root, "node_modules", v.pkg ?? v.spec);
      // An alias (`pkg`) is the package that goes in. The frame names the module `spec`. A kit source is a repo file.
      const from = kit ? path.join(root, v.entry as string) : (v.pkg ?? v.spec);
      const worker = !kit && v.worker ? classicWorker(readFileSync(path.join(pkgDir, v.worker), "utf8")) : null;
      const provides = v.provides ?? [];
      const entry =
        (v.patch ? `import ${JSON.stringify(path.join(root, v.patch))};\n` : "") +
        provides.map((p, i) => `import * as p${i} from ${JSON.stringify(p)};\n`).join("") +
        `import * as m from ${JSON.stringify(from)};\n` +
        (worker === null
          ? ""
          : `m.setWorkerUrl(URL.createObjectURL(new Blob([${JSON.stringify(worker)}], { type: "text/javascript" })) + "#.cjs");\n`) +
        register(v.spec, "m") +
        provides.map((p, i) => register(p, `p${i}`)).join("");
      const result = await build({
        absWorkingDir: root,
        stdin: { contents: entry, resolveDir: root, sourcefile: "vendor-entry.js", loader: "js" },
        bundle: true,
        write: false,
        metafile: true,
        format: "iife",
        platform: "browser",
        mainFields: ["browser", "module", "main"],
        target: ["es2020"],
        minify: true,
        logLevel: "silent",
        legalComments: "none",
        ...(kit
          ? {
              jsx: "automatic" as const,
              tsconfig: path.join(root, "tsconfig.json"),
              // The defines of `kitOptions`: a frame has no `process`, and it draws Lucide in each brand.
              define: { ...KIT_DEFINE },
            }
          : { define: { "process.env.NODE_ENV": '"production"' } }),
        plugins: [
          {
            name: "cc-vendor-frame",
            setup(b) {
              // This library is not in `shared`, so its entry import reads the real package.
              b.onResolve({ filter: /^[^./]/ }, (args) =>
                shared.has(args.path) && sameVersion(root, args.resolveDir, args.path)
                  ? { path: args.path, namespace: "cc-vendor-frame" }
                  : null,
              );
              b.onLoad({ filter: /.*/, namespace: "cc-vendor-frame" }, (args) => ({ contents: provided.get(args.path) ?? fromFrame(args.path), loader: "js" }));
              // A kit source imports the sheet of a library that the frame already holds (MapView imports the sheet of
              // the engine). The vendor file of that library brings the sheet, so the import is empty here.
              b.onResolve({ filter: /\.css$/ }, (args) => (kit ? { path: args.path, namespace: "cc-vendor-empty" } : null));
              b.onLoad({ filter: /.*/, namespace: "cc-vendor-empty" }, () => ({ contents: "", loader: "js" }));
            },
          },
          ...(kit ? [kitPlugin(root, { iconShim: true })] : []),
        ],
      });
      const bundle = result.outputFiles?.[0]?.text ?? "";
      const keys = Object.keys(result.metafile?.inputs ?? {});
      const inputs = keys.map((f) => rel(path.resolve(root, f), root));
      // The repo files of a kit source: no package, no module of a plugin namespace (`cc-vendor-frame:react`), no stdin.
      const own = keys
        .filter((k) => !k.includes("node_modules/") && !/^[a-z-]+:/.test(k) && !k.startsWith("<") && k !== "vendor-entry.js")
        .map((k) => rel(path.resolve(root, k), root));
      let sheet = "";
      // The classes of the part live in its script files. The JSON of a style holds no class.
      if (kit) sheet = await buildFrameCss(own.filter((p) => /\.[cm]?[jt]sx?$/.test(p)), root);
      else if (v.css) sheet = [v.css].flat().map((s) => readFileSync(path.join(pkgDir, s), "utf8")).join("\n");
      if (v.bridge) sheet = bridgedSheet(sheet, readFileSync(path.join(root, v.bridge), "utf8"));
      const js = (sheet ? vendorSheetScript(v.spec, sheet) : "") + bundle;
      const version = kit ? kitSourceVersion(root, own) : v.version;
      return { spec: v.spec, version, js, sha256: createHash("sha256").update(js).digest("hex"), inputs };
    }),
  );
}

/**
 * The selectors of a selector list. A comma splits the list only outside brackets and parentheses, and
 * never when it is escaped: `.max-w-\[min\(100\%\,calc\(100vw-4rem\)\)\]` is one selector, and
 * `.x:where(.dark, .dark *)` is one selector too (STU-LAND review P0b of PR 4156).
 */
function selectorList(list: string): string[] {
  const out: string[] = [];
  let depth = 0;
  let start = 0;
  for (let i = 0; i < list.length; i++) {
    const ch = list[i];
    if (ch === "\\") i++;
    else if (ch === "(" || ch === "[") depth++;
    else if (ch === ")" || ch === "]") depth = Math.max(0, depth - 1);
    else if (ch === "," && depth === 0) {
      out.push(list.slice(start, i));
      start = i + 1;
    }
  }
  out.push(list.slice(start));
  return out;
}

/**
 * STU-CF-R3 (task 5554). Every class that the utilities layer of the kit stylesheet defines, sorted,
 * with the CSS escapes undone (`.px-2\.5` is `px-2.5`, `.hover\:bg-x:hover` is `hover:bg-x`). The screen
 * compile drops each of these from its own candidates. A screen block that defines a kit class again
 * comes later in the sheet, and its copy would beat the kit's order of shorthand and longhand rules
 * (`px-2.5` over `pl-8` on a search field with an icon).
 */
export function kitClassNames(css: string): string[] {
  const out = new Set<string>();
  const unescape = (raw: string) =>
    raw
      .replace(/\\([0-9a-fA-F]{1,6})\s?/g, (_m, hex: string) => String.fromCodePoint(parseInt(hex, 16)))
      .replace(/\\(.)/g, "$1");
  for (const block of cssBlocks(css, "@layer utilities")) {
    for (const m of block.matchAll(/(?<=^|[{};])\s*([^{};]+)\{/g)) {
      for (const sel of selectorList(m[1])) {
        const lead = /^\s*\.((?:\\[0-9a-fA-F]{1,6}\s?|\\.|[^\\\s.:,>+~[{&])+)/.exec(sel);
        if (lead) out.add(unescape(lead[1]));
      }
    }
  }
  return [...out].sort();
}
