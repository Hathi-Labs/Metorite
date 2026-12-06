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
import { readFileSync } from "node:fs";
import path from "node:path";

import { build, type BuildOptions, type Plugin } from "esbuild";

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
    define: { "process.env.NODE_ENV": '"production"' },
    tsconfig: path.join(root, "tsconfig.json"),
    plugins: [kitPlugin(root, opts)],
  };
}

/** The source files of the kit closure, relative to the root and sorted. node_modules is left out. */
export async function kitClosure(root: string = ROOT): Promise<string[]> {
  const result = await build({
    ...kitOptions(root),
    entryPoints: [path.join(root, KIT_BLOCKS_ENTRY)],
    format: "esm",
    // React is the runtime, not a file of the kit.
    external: ["react", "react-dom", "react/jsx-runtime"],
  });
  return Object.keys(result.metafile?.inputs ?? {})
    .filter((p) => !p.includes("node_modules/"))
    .map((p) => rel(path.resolve(root, p), root))
    .sort();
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

/** The frame runtime of a custom screen (L1a D3), as the build step writes it. */
export interface ScreenRuntimeBuild {
  /** The minified IIFE of `screenRuntime.ts`. */
  js: string;
  /** The frame stylesheet of the kit closure. */
  css: string;
  /** The first 16 hex of the SHA-256 of the JS and the CSS. Part of the compile cache key. */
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
  const [bundle, css] = await Promise.all([
    buildFrameBundle(`import "./${SCREEN_RUNTIME_ENTRY}";`, root, root, { iconShim: true, minify: true }),
    kitClosure(root).then((files) => buildFrameCss(files, root)),
  ]);
  const version = createHash("sha256").update(bundle.js).update("\u0000").update(css).digest("hex").slice(0, 16);
  return { js: bundle.js, css, version, inputs: bundle.inputs };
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
  });
  return result.outputFiles?.[0]?.text ?? "";
}
