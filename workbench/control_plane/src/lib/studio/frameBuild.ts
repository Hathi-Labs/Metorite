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
 * This is not a second compile path for member code. Member code compiles in the
 * browser (L3, L1, D127.2). Chat artifacts compile in `lib/compileArtifact.ts`,
 * which this file does not touch.
 */
import { readFileSync } from "node:fs";
import path from "node:path";

import { build, type BuildOptions, type Plugin } from "esbuild";

import {
  COLOUR_LITERAL,
  FRAME_COLOUR_ALIASES,
  FRAME_SHAPE_ALIASES,
  KIT_BLOCKS_ENTRY,
  KIT_BLOCKS_SPECIFIER,
  KIT_LINK_SHIM,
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

/**
 * The plugin of the kit build: the entry, the `next/link` shim, and the refusals.
 * A refusal is a build error that names the file or the specifier.
 */
export function kitPlugin(root: string = ROOT): Plugin {
  return {
    name: "cc-kit-frame",
    setup(b) {
      b.onResolve({ filter: /^@cc\/ui\/blocks$/ }, () => ({ path: path.join(root, KIT_BLOCKS_ENTRY) }));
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

function kitOptions(root: string): BuildOptions {
  return {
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
    plugins: [kitPlugin(root)],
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
export async function buildFrameBundle(entrySource: string, resolveDir: string = ROOT, root: string = ROOT): Promise<FrameBundle> {
  const result = await build({
    ...kitOptions(root),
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
