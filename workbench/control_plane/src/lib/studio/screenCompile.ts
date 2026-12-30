/**
 * The browser compile of a custom screen (L1a D1 and D2, task 4785,
 * `ai_studio_rows/L1.md`).
 *
 * A screen is a map of files, path to source. It compiles in the viewer's
 * browser, in a Web Worker on the origin of the app (`screenCompile.worker.ts`),
 * with `esbuild-wasm` 0.28.1 (L3). It never compiles on a server: no request goes
 * to `/api/artifacts/compile`, and chat artifacts keep `lib/compileArtifact.ts`.
 *
 * This module holds three parts:
 *
 *  - the policy, which the worker and the node tests share: the limits of the
 *    source (5 MiB in at most 2,000 files, `limits.ts`), the import plugin, and
 *    the compile itself over an esbuild API ({@link compileWithEsbuild}). A screen
 *    imports a relative file of its map, `react`, `react/jsx-runtime`,
 *    `react-dom/client` or `@cc/ui/blocks`, and nothing else. The runtime in the
 *    frame (`screenRuntime.ts`) serves those four from one global;
 *  - the client: the worker, the 10 s limit, and the compile cache. The cache is
 *    in memory only, an LRU of 8 entries, keyed by the SHA-256 of the canonical
 *    file map, the compiler version and the runtime version (D1). It never
 *    writes IndexedDB, `localStorage` or `sessionStorage` (AGENTS.md rule 9);
 *  - the loader of the prebuilt runtime asset (D3).
 *
 * Each failure is one code of `codeErrors.ts` with its sentence (§19.10 rule 17).
 * A compile error also carries the file, the line and the column, for the author.
 * Fences: `screenCompile.test.ts` and `e2e/studio-custom-screen.spec.ts`.
 */
import type { BuildFailure, Message, Plugin, PluginBuild } from "esbuild";

import { STUDIO_LIMITS } from "./limits";
import { SCREEN_ERRORS, SOURCE_FACT_ERRORS, type ScreenErrorCode } from "./screenErrors";

/** A screen: each path, relative and posix, to its source. */
export type ScreenFiles = Readonly<Record<string, string>>;

/**
 * The file whose default export is the screen, when the caller names none. The
 * fixture of the repo keeps it. A draft screen names its own entry, such as
 * `screens/Visits.tsx` (G16b-2, task 5072).
 */
export const SCREEN_ENTRY = "index.tsx";

/** The global of the frame runtime. The bundle of a screen reads its imports from it. */
export const SCREEN_RUNTIME_GLOBAL = "__ccScreen";

/**
 * STU-LAND review of PR 4156. Tailwind is its own asset of the compile worker (`screen-tailwind.js`), not a part
 * of `compile-worker.js`. The worker reads it with `importScripts` only for a code-first org, and the script puts
 * `{ compile }` of the `tailwindcss` package on this global of the worker.
 */
export const SCREEN_TAILWIND_GLOBAL = "__ccScreenTailwind";

/** The file of the Tailwind asset, under `SCREEN_ASSET_BASE`. */
export const SCREEN_TAILWIND_LIB = "screen-tailwind.js";

/** The bare imports that a screen may name. Each other bare import is refused. */
export const SCREEN_ALLOWED_IMPORTS: readonly string[] = Object.freeze([
  "react",
  "react/jsx-runtime",
  "react-dom/client",
  "@cc/ui/blocks",
]);

/**
 * The curated libraries that a screen may import (STU-CF-R1, task 5547). The ONE list, and the one
 * place that names a version for each. `scripts/build-screen-runtime.mjs` writes one prebuilt file
 * for each of them under `public/studio/screen/vendor/`, and `screenAssetBuild.test.ts` holds each
 * `version` equal to the pin in `package.json`. A library file registers itself into the frame
 * global and reads `react`, `react-dom` and `react/jsx-runtime` from the one React of the runtime.
 * `needs` lists the libraries that it shares with, so that one copy of `three` serves the whole
 * frame. A subpath such as `three/examples/...` is not on the list, and a screen may not import it.
 * STU-STORE-3: `scripts/build-studio-kit.mjs` writes this list to `screen_imports.json` of the outside
 * kit, and the gateway check of a folder reads that file. Run the script after a change here.
 */
export interface ScreenVendor {
  spec: string;
  /**
   * The name in `package.json` when it is an npm alias of `spec`. The vendor build reads this package, and the
   * frame still names the module `spec`. Absent: the package is `spec`.
   */
  pkg?: string;
  /** The version in `package.json`. A kit source (`source: "kit"`) has no package, so it reads `kit`. */
  version: string;
  /** The libraries of this list that this one reads from the frame, not from its own file. */
  needs: readonly string[];
  /**
   * STU-MAPS MAPS-1a D3. `kit`: the entry is repo source, not an npm package. The vendor build bundles
   * {@link ScreenVendor.entry} with the kit plugin, and `screenVendors.test.ts` pins the sha256 of its file in
   * place of a pin of `package.json`.
   */
  source?: "kit";
  /** The repo file of a kit source, relative to `workbench/control_plane`. */
  entry?: string;
  /**
   * STU-MAPS MAPS-1a D3. The fact that opens a dark entry. `maps` is the `studio_maps` fact of the shell read. Off the
   * fact, `resolveScreenImport` refuses the entry, and its words name only the libraries that the org may import.
   * `scripts/build-studio-kit.mjs` writes a dark entry to `dark_vendors` of `screen_imports.json`, never to `vendors`
   * (MAPS-4). So the gateway check takes it only for an org on the fact.
   */
  dark?: "maps";
  /** The stylesheets of the package, relative to the package. The vendor file puts them first in the head of the frame. */
  css?: string | readonly string[];
  /**
   * STU-LIB-2 (task 7367). Subpaths that this file registers too, for the other vendor files that read them. A screen
   * may not import one. A library that reads one `needs` this entry.
   */
  provides?: readonly string[];
  /** A repo file that the vendor file runs before the package, relative to `workbench/control_plane` (task 7378). */
  patch?: string;
  /**
   * STU-LIB-1 (task 7366). A repo stylesheet that follows {@link ScreenVendor.css}, relative to `workbench/control_plane`.
   * It points the colours of the package at the app tokens. With a bridge, both sheets go into the `components`
   * cascade layer, so a Tailwind class of a screen wins over a rule of the package.
   */
  bridge?: string;
  /**
   * The worker of the package, relative to the package (MapLibre). The vendor file makes a `blob:` URL of it with the
   * suffix `#.cjs`, and gives it to `setWorkerUrl`, as the spike of task 6235 did. The frame has `worker-src blob:`
   * only with the `studio_maps` fact (`SCREEN_MAP_CSP`).
   */
  worker?: string;
}

// STU-LAND (task 5554): no `xlsx`. The npm 0.18.5 has CVE-2023-30533 and CVE-2024-22363, the fixed
// SheetJS ships only as a tarball from its own CDN, and no part of the product needs it. CSV goes
// through papaparse.
export const SCREEN_VENDOR_IMPORTS: readonly ScreenVendor[] = Object.freeze([
  { spec: "recharts", version: "3.11.3", needs: [] },
  { spec: "date-fns", version: "4.4.0", needs: [] },
  // STU-LAND review of PR 4156: zod 4 from the alias `zod4`. GHSA-mrhx-c7xc-m3w5 affects zod 3, and a saved screen
  // locks to the major of its library. The `zod` of the app (openai) stays zod 3.
  { spec: "zod", pkg: "zod4", version: "4.6.7", needs: [] },
  { spec: "react-hook-form", version: "7.93.0", needs: [] },
  { spec: "@tanstack/react-table", version: "9.3.1", needs: [] },
  { spec: "papaparse", version: "5.7.1", needs: [] },
  { spec: "three", version: "0.187.0", needs: [] },
  { spec: "@react-three/fiber", version: "9.8.2", needs: ["three"] },
  { spec: "@react-three/drei", version: "10.7.9", needs: ["three", "@react-three/fiber", "zustand"] },
  { spec: "mathjs", version: "15.3.0", needs: [] },
  // STU-LIB-1 (task 7366). `core` and `sortable` read `utilities` from the frame, so each one `needs` it.
  { spec: "@dnd-kit/core", version: "6.3.1", needs: ["@dnd-kit/utilities"] },
  { spec: "@dnd-kit/sortable", version: "10.0.0", needs: ["@dnd-kit/core", "@dnd-kit/utilities"] },
  { spec: "@dnd-kit/utilities", version: "3.2.2", needs: [] },
  // STU-LIB-1. Node and line diagrams. The bridge points the colours of the React Flow sheet at the app tokens.
  { spec: "@xyflow/react", version: "12.11.2", needs: [], css: "dist/style.css", bridge: "src/lib/studio/kit/xyflow-bridge.css" },
  { spec: "@dagrejs/dagre", version: "3.1.5", needs: [] },
  // STU-LIB-2 (task 7367). `libraryHints.ts` holds the one line of use for each library.
  { spec: "motion/react", version: "14.14.0", needs: [] },
  // One FullCalendar engine for the page. The plugins and the React part read `core` and its subpaths from the frame.
  {
    spec: "@fullcalendar/core", version: "6.1.21", needs: [], bridge: "src/lib/studio/kit/fullcalendar-bridge.css",
    provides: ["@fullcalendar/core/index.js", "@fullcalendar/core/internal", "@fullcalendar/core/internal.js", "@fullcalendar/core/preact.js"],
  },
  { spec: "@fullcalendar/react", version: "6.1.21", needs: ["@fullcalendar/core"] },
  { spec: "@fullcalendar/daygrid", version: "6.1.21", needs: ["@fullcalendar/core"] },
  { spec: "@fullcalendar/timegrid", version: "6.1.21", needs: ["@fullcalendar/core"] },
  { spec: "@fullcalendar/list", version: "6.1.21", needs: ["@fullcalendar/core"] },
  { spec: "@fullcalendar/interaction", version: "6.1.21", needs: ["@fullcalendar/core"] },
  {
    spec: "react-day-picker", version: "9.14.0", needs: ["date-fns"], css: "src/style.css",
    bridge: "src/lib/studio/kit/day-picker-bridge.css",
  },
  {
    spec: "react-grid-layout", version: "2.4.0", needs: [], css: ["css/styles.css", "../react-resizable/css/styles.css"],
    bridge: "src/lib/studio/kit/grid-layout-bridge.css",
  },
  { spec: "react-resizable-panels", version: "4.28.2", needs: [] },
  // The alias `echarts6`: the `echarts` 5 of the app has GHSA-fgmj-fm8m-jvvx.
  { spec: "echarts", pkg: "echarts6", version: "6.1.0", needs: [] },
  // `react-konva` reads the one Konva of the frame, so `konva` provides the two subpaths that it imports.
  { spec: "konva", version: "10.8.0", needs: [], provides: ["konva/lib/Core.js", "konva/lib/Global.js"] },
  { spec: "react-konva", version: "19.2.7", needs: ["konva"] },
  { spec: "@tanstack/react-virtual", version: "3.15.6", needs: [] },
  { spec: "cmdk", version: "1.1.1", needs: [] },
  { spec: "embla-carousel-react", version: "8.6.0", needs: [] },
  { spec: "react-markdown", version: "9.1.0", needs: [] },
  { spec: "remark-gfm", version: "4.0.1", needs: [] },
  { spec: "fuse.js", version: "7.5.0", needs: [] },
  { spec: "qrcode", version: "1.5.4", needs: [] },
  { spec: "jsbarcode", version: "3.12.3", needs: [] },
  { spec: "signature_pad", version: "5.1.12", needs: [] },
  { spec: "zustand", version: "5.1.0", needs: [] },
  // Task 7378. The rich text editor. `react` holds the one Tiptap core and ProseMirror of the frame, and the
  // starter kit reads them. `kit/tiptap-guard.ts` puts the paste guard on each editor of the frame.
  {
    spec: "@tiptap/react", version: "3.30.6", needs: [], patch: "src/lib/studio/kit/tiptap-guard.ts",
    bridge: "src/lib/studio/kit/tiptap-bridge.css",
    provides: [
      "@tiptap/core", "@tiptap/core/jsx-runtime", "@tiptap/pm/dropcursor", "@tiptap/pm/gapcursor",
      "@tiptap/pm/history", "@tiptap/pm/model", "@tiptap/pm/state", "@tiptap/pm/view",
    ],
  },
  { spec: "@tiptap/starter-kit", version: "3.30.6", needs: ["@tiptap/react"] },
  // STU-MAPS MAPS-1a D3 (task 6291), dark behind the `studio_maps` fact. The engine, with its worker and its CSS, and
  // the one map part for a screen (`kit/maps.tsx`, a build of `components/ui/MapView.tsx`).
  { spec: "maplibre-gl", version: "6.22.0", needs: [], dark: "maps" as const, css: "dist/maplibre-gl.css", worker: "dist/maplibre-gl-worker.mjs" },
  { spec: "@cc/ui/maps", version: "kit", needs: ["maplibre-gl"], dark: "maps" as const, source: "kit" as const, entry: "src/lib/studio/kit/maps.tsx" },
].map((v) => Object.freeze(v)));

/** The specifiers of {@link SCREEN_VENDOR_IMPORTS}. */
export const SCREEN_VENDOR_SPECS: readonly string[] = Object.freeze(SCREEN_VENDOR_IMPORTS.map((v) => v.spec));

/**
 * The specifiers that an org may import (MAPS-1a D3): each entry with no `dark`, and the `maps` entries only with
 * the `studio_maps` fact. The refusal of an import names this list, so an org off the fact reads the words of the
 * server port, which reads the same split from `screen_imports.json`.
 */
export function vendorSpecsFor(maps: boolean): readonly string[] {
  return SCREEN_VENDOR_IMPORTS.filter((v) => !v.dark || (v.dark === "maps" && maps)).map((v) => v.spec);
}

/**
 * The libraries to load for `specs`, each one after the libraries that it needs. A spec that is
 * not on the list is dropped.
 */
export function vendorLoadOrder(specs: Iterable<string>): string[] {
  const out: string[] = [];
  const visit = (spec: string) => {
    const v = SCREEN_VENDOR_IMPORTS.find((x) => x.spec === spec);
    if (!v || out.includes(spec)) return;
    for (const n of v.needs) visit(n);
    out.push(spec);
  };
  for (const s of [...specs].sort((a, b) => SCREEN_VENDOR_SPECS.indexOf(a) - SCREEN_VENDOR_SPECS.indexOf(b))) visit(s);
  return out;
}

/** The compiler. Part of the cache key, so a new compiler never reads an old output. */
export const COMPILER_VERSION = "esbuild-wasm@0.28.1";

/** Where the build step writes the runtime, the CSS, the worker and the wasm (`scripts/build-screen-runtime.mjs`). */
export const SCREEN_ASSET_BASE = "/studio/screen";

/** The entries of the compile cache (D1). */
export const COMPILE_CACHE_SIZE = 8;

/** One problem of a compile, for the author: the file, the line and the column (1-based). */
export interface CompileProblem {
  file: string;
  line: number;
  column: number;
  text: string;
}

/** A failure: one code, its sentence, and the problems of a compile. */
export interface ScreenCodeError {
  code: ScreenErrorCode;
  message: string;
  problems?: CompileProblem[];
}

/**
 * A compile that worked. `vendors` lists the curated libraries that the screen imports, each one
 * after the libraries that it needs. `css` is the CSS of the classes that the screen writes
 * (`screenTailwindCss`), empty when the compiler has no Tailwind.
 */
export type CompileResult = { ok: true; js: string; vendors: string[]; css: string } | { ok: false; error: ScreenCodeError };

/**
 * What one compile of a code block gives its page (G16b-2): the entry, the
 * compiler, the runtime version, and the verdict. The runtime is null when its
 * asset did not load. It holds no output text.
 */
export interface ScreenCompileOutcome {
  entry: string;
  compiler: string;
  runtime: string | null;
  error: ScreenCodeError | null;
}

export function codeError(code: ScreenErrorCode, problems?: CompileProblem[]): ScreenCodeError {
  return problems && problems.length ? { code, message: SCREEN_ERRORS[code], problems } : { code, message: SCREEN_ERRORS[code] };
}

/**
 * The limit of the start of the compiler: the first download of the wasm (13.9 MB,
 * 2.7 MB with brotli) and its start (L1a fix round, P2-2). The 10 s limit of a
 * compile starts only when the worker says `ready`. A browser-only number, not a
 * Studio limit (`limits.ts`).
 */
export const COMPILER_START_SECONDS = 60;

/** "index.tsx:3:8 The screen may not import …", for the author. */
export function problemLine(p: CompileProblem): string {
  return `${p.file}:${p.line}:${p.column} ${p.text}`;
}

// ─── the policy ────────────────────────────────────────────────────────────

const PATH_RE = /^[A-Za-z0-9_][A-Za-z0-9_.-]*(?:\/[A-Za-z0-9_][A-Za-z0-9_.-]*)*\.(?:tsx|ts|jsx|js)$/;

/** The UTF-8 bytes of the source of a screen: each path and each file. */
export function sourceBytes(files: ScreenFiles): number {
  const enc = new TextEncoder();
  let n = 0;
  for (const [p, src] of Object.entries(files)) n += enc.encode(p).length + enc.encode(src).length;
  return n;
}

/**
 * A refusal of the source before any compile, or null. Over 5 MiB or over 2,000
 * files is `limit_exceeded`. A path that is not relative and posix, or a map with
 * no entry file, is `compile_failed` with the file.
 */
export function sourceRefusal(files: ScreenFiles, entry: string = SCREEN_ENTRY): ScreenCodeError | null {
  const paths = Object.keys(files);
  const lim = STUDIO_LIMITS.browser;
  if (paths.length > lim.source_files || sourceBytes(files) > lim.source_bytes) return codeError("limit_exceeded");
  for (const p of paths) {
    if (!PATH_RE.test(p) || p.split("/").some((seg) => seg === "." || seg === "..")) {
      return codeError("compile_failed", [{ file: p, line: 1, column: 1, text: "A file of a screen has a relative path that ends in .tsx, .ts, .jsx or .js." }]);
    }
    if (typeof files[p] !== "string") {
      return codeError("compile_failed", [{ file: p, line: 1, column: 1, text: "A file of a screen holds text." }]);
    }
  }
  if (!Object.hasOwn(files, entry)) {
    return codeError("compile_failed", [{ file: entry, line: 1, column: 1, text: `A screen has the file ${entry}, and its default export is the screen.` }]);
  }
  return null;
}

/** posix `dirname` and `join` for the paths of a file map. */
function joinPath(fromFile: string, spec: string): string | null {
  const parts = fromFile.split("/").slice(0, -1);
  for (const seg of spec.split("/")) {
    if (seg === "" || seg === ".") continue;
    if (seg === "..") {
      if (!parts.length) return null;
      parts.pop();
    } else parts.push(seg);
  }
  return parts.join("/");
}

const EXTENSIONS = ["", ".tsx", ".ts", ".jsx", ".js", "/index.tsx", "/index.ts"];

/** Where an import of a screen goes: a file of the map, the runtime, or a refusal. */
export type ScreenImport =
  | { kind: "file"; path: string }
  | { kind: "runtime"; spec: string }
  | { kind: "vendor"; spec: string }
  | { kind: "refused"; why: string };

/**
 * Where one import of a screen goes. `vendors` is the code-first fact (the curated libraries). `maps` is the
 * `studio_maps` fact (MAPS-1a D3): it opens the dark `maps` entries, and only with `vendors`.
 */
export function resolveScreenImport(spec: string, importer: string, files: ScreenFiles, vendors = true, maps = false): ScreenImport {
  if (spec.startsWith("./") || spec.startsWith("../")) {
    const base = joinPath(importer, spec);
    if (base !== null) {
      for (const ext of EXTENSIONS) {
        const p = base + ext;
        if (p && Object.hasOwn(files, p)) return { kind: "file", path: p };
      }
      // G16b-2: a module file runs on the server, so no compile map holds it.
      if (base.split("/")[0].toLowerCase() === "modules") {
        return { kind: "refused", why: `A screen may not import "${spec}". A file under modules/ runs on the server, and a screen runs in the browser.` };
      }
      // Task 5566 (P3): a name or a folder that starts with a dot never runs in a screen (`isScreenSource` of
      // `draftScreens.ts`), so the import finds no file. Name the rule and the rename.
      const dotted = base.split("/").filter((part) => part.startsWith("."));
      if (dotted.length > 0) {
        const parts = base.split("/").map((part) => part.replace(/^\.+/, ""));
        // A name of dots only has no rename to show (PR 4764 review nit).
        const example = parts.every(Boolean) ? `, such as "${parts.join("/")}"` : "";
        return {
          kind: "refused",
          why: `The file "${spec}" has a name that starts with a dot ("${dotted[0]}"). A screen never runs such a file. `
            + `Rename it without the dot${example}, and import the new name.`,
        };
      }
    }
    return { kind: "refused", why: `The file "${spec}" is not a file of this screen.` };
  }
  if (SCREEN_ALLOWED_IMPORTS.includes(spec)) return { kind: "runtime", spec };
  const allowed = vendorSpecsFor(maps);
  if (vendors && allowed.includes(spec)) return { kind: "vendor", spec };
  const hint = spec === "lucide-react" || spec.startsWith("lucide-react/") ? " Draw icons with Icon from @cc/ui/blocks." : "";
  // STU-LAND (task 5554): off the code-first fact a screen imports what it imported on main, with main's words.
  if (!vendors) return { kind: "refused", why: `A screen may not import "${spec}". A screen imports a file of its own, react, react/jsx-runtime, react-dom/client or @cc/ui/blocks.${hint}` };
  return {
    kind: "refused",
    why:
      `A screen may not import "${spec}". A screen imports a file of its own, react, react/jsx-runtime, react-dom/client, @cc/ui/blocks, ` +
      `or a library of the list.${maps ? " The map imports are maplibre-gl and @cc/ui/maps." : ""} ` +
      `Mira reads the list with studio_describe(part="libraries"), and the outside kit has it in AGENTS.md.${hint}`,
  };
}

const ENTRY_NS = "cc-screen-entry";
const FILE_NS = "cc-screen";
const RUNTIME_NS = "cc-runtime";

/**
 * A folder that is on no disk. Each file of a screen loads with it as its
 * folder, so a template import such as `import(\`./${x}\`)` finds no file and
 * fails. Without it, node esbuild reads the folder of the process for the glob.
 */
const NO_DISK_DIR = "/__cc_screen_no_disk__";

/**
 * The esbuild warnings of an import with a computed name, `import(m)` and
 * `require(n)`. The compile makes each one an error (acceptance 2).
 */
const COMPUTED_IMPORT_LOG_IDS = ["unsupported-dynamic-import", "unsupported-require-call"] as const;

/** The text of each refusal of a computed import, for the author. */
export const COMPUTED_IMPORT_TEXT =
  'A screen may not import a computed name. Write the name of the file in quotes, as in import("./part").';

function loaderOf(p: string): "tsx" | "ts" | "jsx" | "js" {
  return p.endsWith(".tsx") ? "tsx" : p.endsWith(".ts") ? "ts" : p.endsWith(".jsx") ? "jsx" : "js";
}

/**
 * The plugin of the compile. Every path resolves here, so esbuild never reads a
 * disk or a network. The four runtime imports become a read of the frame global.
 */
export function screenImportPlugin(
  files: ScreenFiles, entry: string = SCREEN_ENTRY, vendors: Set<string> = new Set(), allowVendors = true, maps = false,
): Plugin {
  return {
    name: "cc-screen-imports",
    setup(b: PluginBuild) {
      b.onResolve({ filter: /.*/ }, (args) => {
        if (args.kind === "entry-point") return { path: "entry", namespace: ENTRY_NS };
        // The entry stub sits at the root of the map, so its import names the path from the root.
        const importer = args.namespace === FILE_NS ? args.importer : SCREEN_ENTRY;
        const to = resolveScreenImport(args.path, importer, files, allowVendors, maps);
        if (to.kind === "file") return { path: to.path, namespace: FILE_NS };
        if (to.kind === "runtime") return { path: to.spec, namespace: RUNTIME_NS };
        if (to.kind === "vendor") {
          vendors.add(to.spec);
          return { path: to.spec, namespace: RUNTIME_NS };
        }
        return { errors: [{ text: to.why }] };
      });
      b.onLoad({ filter: /.*/, namespace: ENTRY_NS }, () => ({
        contents:
          `import Screen from ${JSON.stringify(`./${entry}`)};\n` +
          `globalThis.${SCREEN_RUNTIME_GLOBAL}.mount(Screen);\n`,
        loader: "js",
        resolveDir: NO_DISK_DIR,
      }));
      b.onLoad({ filter: /.*/, namespace: FILE_NS }, (args) => ({
        contents: files[args.path],
        loader: loaderOf(args.path),
        resolveDir: NO_DISK_DIR,
      }));
      b.onLoad({ filter: /.*/, namespace: RUNTIME_NS }, (args) => ({
        contents: `module.exports = globalThis.${SCREEN_RUNTIME_GLOBAL}.modules[${JSON.stringify(args.path)}];\n`,
        loader: "js",
      }));
    },
  };
}

// ─── the CSS of a screen's own classes (STU-CF-R1, task 5547) ───────────────

/** What the compile needs of the `compile()` of the `tailwindcss` package. */
export interface TailwindApi {
  compile(css: string, options?: Record<string, unknown>): Promise<{ build(candidates: string[]): string }>;
}

/** The most class candidates that one screen gives the compiler. */
export const TAILWIND_CANDIDATE_LIMIT = 4000;

const QUOTED_RE = /"((?:[^"\\\n]|\\.)*)"|'((?:[^'\\\n]|\\.)*)'|`((?:[^`\\]|\\.)*)`/g;
/**
 * A word that can be a class. A comma and a `>` are legal only INSIDE `[...]` or `(...)`, as in
 * `grid-cols-[272px_minmax(0,1fr)_320px]` and `[&>svg]:size-4`. The first version refused both, so each such class
 * had no CSS and nobody heard of it: a layout of three columns drew as one (owner, 2026-12-10, task 5554). Outside
 * the brackets they end a word of prose or of markup.
 */
const CANDIDATE_RE = /^[!-]?[A-Za-z0-9_@\[][^\s"'`<{}\\;$]*$/;
const BRACKETED_RE = /\[[^\]]*\]|\([^)]*\)/g;
const isCandidate = (w: string): boolean => CANDIDATE_RE.test(w) && !/[,>]/.test(w.replace(BRACKETED_RE, ""));

/**
 * The class candidates of a screen: each word of each quoted text. Most words are no class, and
 * Tailwind ignores them. The scan is the one of `@tailwindcss/browser`, wider than a parse, so a
 * class that a screen builds from a literal still gets its CSS. A class built from parts at run
 * time is not seen.
 */
export function tailwindCandidates(files: ScreenFiles): string[] {
  const out = new Set<string>();
  for (const src of Object.values(files)) {
    for (const m of src.matchAll(QUOTED_RE)) {
      const text = m[1] ?? m[2] ?? m[3] ?? "";
      for (const w of text.split(/\s+/)) {
        if (w && w.length <= 120 && isCandidate(w)) out.add(w);
        if (out.size >= TAILWIND_CANDIDATE_LIMIT) return [...out];
      }
    }
  }
  return [...out];
}

/**
 * STU-CF-R3 (task 5554). The candidates that the screen CSS must define: the ones of `tailwindCandidates`
 * that the kit stylesheet does not define. The frame sheet holds the kit block, then the screen block.
 * A class that both define would come twice, and the later copy would win over the kit's order of a
 * shorthand and a longhand (`px-2.5` over `pl-8` on the search field with an icon). So the screen
 * never redefines a kit class, and the order of the two blocks stops mattering for them.
 */
export function screenCandidates(files: ScreenFiles, kitSet?: ReadonlySet<string>): string[] {
  const all = tailwindCandidates(files);
  return kitSet && kitSet.size ? all.filter((c) => !kitSet.has(c)) : all;
}

/**
 * The CSS for the classes of a screen, over `themeCss` (`screenTailwindInput` in `frameBuild.ts`).
 * Each colour class reads a token of the app (`bg-card`, `text-muted-foreground`), and the frame
 * stylesheet aliases each token to a `--cc-*` value. The input has no raw palette.
 */
export async function screenTailwindCss(tailwind: TailwindApi, themeCss: string, files: ScreenFiles, kitSet?: ReadonlySet<string>): Promise<string> {
  const candidates = screenCandidates(files, kitSet);
  if (!candidates.length) return "";
  const compiler = await tailwind.compile(themeCss, {
    loadStylesheet: async (id: string) => {
      throw new Error(`The screen stylesheet reads no file (${id}).`);
    },
  });
  return compiler.build(candidates);
}

/** What the compile needs of an esbuild API: node `esbuild` in a test, `esbuild-wasm` in the worker. */
export interface EsbuildApi {
  build(options: Record<string, unknown>): Promise<{ outputFiles?: { text: string }[] }>;
}

/** True for the error of a computed import: the two esbuild warnings, or a glob that found no file. */
function isComputedImport(m: Message): boolean {
  return (COMPUTED_IMPORT_LOG_IDS as readonly string[]).includes(m.id) || /^Could not resolve (?:import|require)\("[^"]*\*/.test(m.text);
}

function problemOf(m: Message, entry: string): CompileProblem {
  const loc = m.location;
  const file = (loc?.file ?? entry).replace(new RegExp(`^(?:${FILE_NS}|${ENTRY_NS}):`), "");
  return { file, line: loc?.line ?? 1, column: (loc?.column ?? 0) + 1, text: isComputedImport(m) ? COMPUTED_IMPORT_TEXT : m.text };
}

/**
 * Compile a screen to one IIFE that mounts its default export through the frame
 * global. The output imports nothing: the runtime gives React and the kit.
 */
export async function compileWithEsbuild(
  esbuild: EsbuildApi,
  files: ScreenFiles,
  entry: string = SCREEN_ENTRY,
  tailwind?: { api: TailwindApi; themeCss: string; kitClasses?: ReadonlySet<string> },
  allowVendors = true,
  /** MAPS-1a D3: the `studio_maps` fact. It opens `maplibre-gl` and `@cc/ui/maps`, with `allowVendors` only. */
  maps = false,
): Promise<CompileResult> {
  const refused = sourceRefusal(files, entry);
  if (refused) return { ok: false, error: refused };
  const used = new Set<string>();
  try {
    const out = await esbuild.build({
      entryPoints: ["entry"],
      bundle: true,
      write: false,
      format: "iife",
      platform: "browser",
      target: ["es2020"],
      jsx: "automatic",
      logLevel: "silent",
      legalComments: "none",
      define: { "process.env.NODE_ENV": '"production"' },
      // A computed `import(m)` or `require(n)` is an error, never a warning.
      logOverride: Object.fromEntries(COMPUTED_IMPORT_LOG_IDS.map((id) => [id, "error"])),
      // Keep each import that has no `type` mark, so an unused import outside the
      // standard set is refused too, and is never left out without a word.
      tsconfigRaw: { compilerOptions: { verbatimModuleSyntax: true } },
      plugins: [screenImportPlugin(files, entry, used, allowVendors, maps)],
    });
    let css = "";
    if (tailwind) {
      try {
        css = await screenTailwindCss(tailwind.api, tailwind.themeCss, files, tailwind.kitClasses);
      } catch {
        // A screen with no CSS of its own still draws with the kit CSS.
        css = "";
      }
    }
    return { ok: true, js: out.outputFiles?.[0]?.text ?? "", vendors: vendorLoadOrder(used), css };
  } catch (err) {
    const errors = (err as Partial<BuildFailure> | null)?.errors;
    const problems = Array.isArray(errors) && errors.length
      ? errors.map((m) => problemOf(m, entry))
      : [{ file: entry, line: 1, column: 1, text: err instanceof Error ? err.message : String(err) }];
    return { ok: false, error: codeError("compile_failed", problems) };
  }
}

// ─── the cache ─────────────────────────────────────────────────────────────

/** The file map as one text: the paths in order, each with its source. */
export function canonicalFiles(files: ScreenFiles): string {
  return JSON.stringify(Object.keys(files).sort().map((p) => [p, files[p]]));
}

/**
 * The cache key (D1): SHA-256 of the canonical files, the compiler, the runtime
 * version and the entry. Two screens of one draft share the files, so the entry
 * keeps their outputs apart (G16b-2).
 */
export async function compileKey(files: ScreenFiles, runtimeVersion: string, entry: string = SCREEN_ENTRY): Promise<string> {
  const text = `${canonicalFiles(files)}\u0000${COMPILER_VERSION}\u0000${runtimeVersion}\u0000${entry}`;
  const hash = await crypto.subtle.digest("SHA-256", new TextEncoder().encode(text));
  return Array.from(new Uint8Array(hash), (b) => b.toString(16).padStart(2, "0")).join("");
}

/** An LRU in memory. A read moves the entry to the newest end. */
export class CompileCache<V> {
  private readonly map = new Map<string, V>();
  constructor(readonly size: number = COMPILE_CACHE_SIZE) {}
  get(key: string): V | undefined {
    if (!this.map.has(key)) return undefined;
    const v = this.map.get(key) as V;
    this.map.delete(key);
    this.map.set(key, v);
    return v;
  }
  set(key: string, value: V): void {
    this.map.delete(key);
    this.map.set(key, value);
    while (this.map.size > this.size) {
      const oldest = this.map.keys().next().value as string;
      this.map.delete(oldest);
    }
  }
  delete(key: string): void {
    this.map.delete(key);
  }
  keys(): string[] {
    return [...this.map.keys()];
  }
}

// ─── the client ────────────────────────────────────────────────────────────

/** What the client needs of a worker. A test gives a fake. */
export interface WorkerLike {
  postMessage(message: unknown): void;
  terminate(): void;
  onmessage: ((ev: { data: unknown }) => void) | null;
  onerror: ((ev: unknown) => void) | null;
}

/** A request to the worker, and its answer. */
export interface WorkerRequest {
  id: number;
  files: ScreenFiles;
  /** The file whose default export is the screen. */
  entry: string;
  /**
   * STU-LAND (task 5554). True for an org on STUDIO_CODE_FIRST_ORGS: the curated libraries and the CSS of the screen's
   * own classes. Absent or false: main's compile, with main's import rule and no CSS asset read.
   */
  codeFirst?: boolean;
  /** MAPS-1a D3. True for an org with the `studio_maps` fact: the two map imports. It does nothing without `codeFirst`. */
  maps?: boolean;
}
export type WorkerAnswer = { id: number } & CompileResult;
/** The worker posts this once, when the compiler has loaded and started. */
export interface WorkerReady {
  ready: true;
}

export interface ScreenCompilerOptions {
  /** Makes the worker. Default: the classic worker of the runtime asset. */
  workerFactory?: () => WorkerLike;
  /** The limit of one compile after `ready`. Default: 10 s (`limits.ts`). */
  timeoutMs?: number;
  /** The limit of the start, until `ready`. Default: {@link COMPILER_START_SECONDS}. */
  startTimeoutMs?: number;
}

export interface ScreenCompiler {
  /**
   * `entry` is the file whose default export is the screen. Default: {@link SCREEN_ENTRY}. `codeFirst` (STU-LAND):
   * the curated libraries and the CSS of the screen's own classes. Default: false, main's compile. `maps` (MAPS-1a D3):
   * the `studio_maps` fact, which opens the two map imports. Default: false.
   */
  compile(files: ScreenFiles, runtimeVersion: string, entry?: string, codeFirst?: boolean, maps?: boolean): Promise<CompileResult>;
  /** The jobs that went to a worker, and the hits of the cache. */
  stats(): { jobs: number; hits: number };
  /** Stop the worker. The next compile starts a new one. */
  dispose(): void;
}

function defaultWorker(): WorkerLike {
  return new Worker(`${SCREEN_ASSET_BASE}/compile-worker.js`, { name: "cc-screen-compile" }) as unknown as WorkerLike;
}

const problemAtEntry = (text: string, entry: string = SCREEN_ENTRY): CompileProblem[] => [{ file: entry, line: 1, column: 1, text }];

/**
 * A compiler with its own cache and one worker. A compile of files that are in
 * the cache, or in flight, starts no worker job.
 *
 * Two limits (L1a fix round, P2-2). The start of the compiler has
 * {@link COMPILER_START_SECONDS}, and past it each job gets `compiler_slow`. A
 * compile has 10 s from `ready`, or from its post when the worker is ready, and
 * past it the worker stops and each job gets `timeout`. Only a success and a fact
 * of the source stay in the cache (P2-1). A load failure, a start failure, a
 * timeout and a busy worker are not kept, so the next compile tries again.
 */
export function createScreenCompiler(opts: ScreenCompilerOptions = {}): ScreenCompiler {
  const timeoutMs = opts.timeoutMs ?? STUDIO_LIMITS.browser.compile_seconds * 1000;
  const startTimeoutMs = opts.startTimeoutMs ?? COMPILER_START_SECONDS * 1000;
  const make = opts.workerFactory ?? defaultWorker;
  const cache = new CompileCache<Promise<CompileResult>>(COMPILE_CACHE_SIZE);
  const pending = new Map<number, { resolve: (r: CompileResult) => void; timer: ReturnType<typeof setTimeout> | null }>();
  let worker: WorkerLike | null = null;
  let ready = false;
  let startTimer: ReturnType<typeof setTimeout> | null = null;
  let seq = 0;
  let jobs = 0;
  let hits = 0;

  const clearStart = () => {
    if (startTimer) clearTimeout(startTimer);
    startTimer = null;
  };
  const settle = (id: number, r: CompileResult) => {
    const p = pending.get(id);
    if (!p) return;
    pending.delete(id);
    if (p.timer) clearTimeout(p.timer);
    // A load that failed answered each job. The next job starts the clock again.
    if (!pending.size && !ready) clearStart();
    p.resolve(r);
  };
  const stopWorker = (r: CompileResult) => {
    worker?.terminate();
    worker = null;
    ready = false;
    clearStart();
    for (const id of [...pending.keys()]) settle(id, r);
  };
  // The worker may hold other jobs. They stop with it, and each gives `timeout`.
  const armCompile = (id: number) => {
    const p = pending.get(id);
    if (p && !p.timer) p.timer = setTimeout(() => stopWorker({ ok: false, error: codeError("timeout") }), timeoutMs);
  };
  const armStart = () => {
    if (ready || startTimer) return;
    startTimer = setTimeout(() => {
      startTimer = null;
      stopWorker({ ok: false, error: codeError("compiler_slow") });
    }, startTimeoutMs);
  };
  const ensureWorker = (): WorkerLike => {
    if (worker) return worker;
    const w = make();
    w.onmessage = (ev) => {
      if (w !== worker) return;
      const a = ev.data as (WorkerAnswer | WorkerReady) | null;
      if (a && (a as WorkerReady).ready === true) {
        ready = true;
        clearStart();
        for (const id of pending.keys()) armCompile(id);
        return;
      }
      const ans = a as WorkerAnswer | null;
      if (ans && typeof ans.id === "number") settle(ans.id, ans.ok ? { ok: true, js: ans.js, vendors: ans.vendors ?? [], css: ans.css ?? "" } : { ok: false, error: ans.error });
    };
    w.onerror = () => {
      if (w === worker) stopWorker({ ok: false, error: codeError("compiler_unavailable", problemAtEntry("The compiler did not start.")) });
    };
    worker = w;
    ready = false;
    return w;
  };
  const run = (files: ScreenFiles, entry: string, codeFirst: boolean, maps: boolean): Promise<CompileResult> =>
    new Promise((resolve) => {
      const id = ++seq;
      pending.set(id, { resolve, timer: null });
      jobs += 1;
      const w = ensureWorker();
      if (ready) armCompile(id);
      else armStart();
      // MAPS-1a: the message off the fact is the message of main.
      w.postMessage((maps ? { id, files, entry, codeFirst, maps } : { id, files, entry, codeFirst }) satisfies WorkerRequest);
    });

  return {
    async compile(files, runtimeVersion, entry = SCREEN_ENTRY, codeFirst = false, mapsFact = false) {
      // The map imports need the curated libraries (MAPS-1a D1: `studio_maps` needs the code-first fact).
      const maps = codeFirst && mapsFact;
      const refused = sourceRefusal(files, entry);
      if (refused) return { ok: false, error: refused };
      // The browser gives SHA-256 only on a secure origin: https, or localhost in development.
      if (!globalThis.crypto?.subtle) {
        return {
          ok: false,
          error: codeError("compile_failed", problemAtEntry("This page is not on a secure origin, so the screen cannot compile. Open the app over https.", entry)),
        };
      }
      // The two compiles of one source differ, so the fact is part of the key.
      const key = await compileKey(files, runtimeVersion, entry) + (codeFirst ? ":cf" : "") + (maps ? ":maps" : "");
      const known = cache.get(key);
      if (known) {
        hits += 1;
        return known;
      }
      const job = run(files, entry, codeFirst, maps);
      cache.set(key, job);
      const r = await job;
      // Keep only a fact of the source. A failure of the time or the network is not kept.
      if (!r.ok && !SOURCE_FACT_ERRORS.has(r.error.code)) cache.delete(key);
      return r;
    },
    stats: () => ({ jobs, hits }),
    dispose: () => stopWorker({ ok: false, error: codeError("timeout") }),
  };
}

let shared: ScreenCompiler | null = null;

/** The one compiler of the page: each cell of each screen shares its cache and its worker. */
export function screenCompiler(): ScreenCompiler {
  shared ??= createScreenCompiler();
  return shared;
}

// ─── the runtime asset ─────────────────────────────────────────────────────

/** What `manifest.json` of the runtime asset holds. */
export interface ScreenRuntimeManifest {
  version: string;
  runtime: string;
  /** The frame stylesheet of the kit closure, for an org on the code-first fact. */
  css: string;
  /**
   * STU-LAND review P0b of PR 4156. Main's frame stylesheet, for an org off the code-first fact. A build from
   * before this field names none, and its `css` is main's sheet.
   */
  mainCss?: string;
}

/** The runtime of the frame, its CSS, and its version. */
export interface ScreenRuntimeAsset {
  version: string;
  js: string;
  css: string;
}

type RuntimeText = (path: string) => Promise<string>;

let runtimeManifest: Promise<{ manifest: ScreenRuntimeManifest; text: RuntimeText }> | null = null;
/** Each file of the runtime that the page read, by its path with the version. */
const runtimeFiles = new Map<string, Promise<string>>();

function runtimeFile(text: RuntimeText, path: string): Promise<string> {
  let file = runtimeFiles.get(path);
  if (!file) {
    file = text(path);
    runtimeFiles.set(path, file);
    file.catch(() => runtimeFiles.delete(path));
  }
  return file;
}

/** The stylesheet of the frame for one arm of the code-first fact. Off, it is main's sheet. */
export function runtimeSheet(manifest: ScreenRuntimeManifest, codeFirst: boolean): string {
  return !codeFirst && typeof manifest.mainCss === "string" && manifest.mainCss ? manifest.mainCss : manifest.css;
}

/**
 * Read the prebuilt runtime asset from the origin of the app (D3), once for each
 * page. The parent puts its text in the srcdoc, because the frame has no network.
 *
 * STU-LAND review P0b of PR 4156: `codeFirst` picks the sheet. Every org shares one runtime, and the kit
 * of the code-first fact adds classes (`grid-cols-3`, `md:hidden`) that change the layout of a live
 * screen. So an org off the fact reads main's sheet (`kit-main.css`), and only that sheet.
 */
export function loadScreenRuntime(fetchImpl: typeof fetch = (...a) => fetch(...a), codeFirst = false): Promise<ScreenRuntimeAsset> {
  runtimeManifest ??= (async () => {
    const text = async (path: string) => {
      const res = await fetchImpl(`${SCREEN_ASSET_BASE}/${path}`, { credentials: "same-origin" });
      if (!res.ok) throw new Error(`The screen runtime ${path} is missing (HTTP ${res.status}). Run npm run build:screen.`);
      return res.text();
    };
    return { manifest: JSON.parse(await text("manifest.json")) as ScreenRuntimeManifest, text };
  })();
  runtimeManifest.catch(() => { runtimeManifest = null; });
  return runtimeManifest.then(async ({ manifest, text }) => {
    const [js, css] = await Promise.all([
      runtimeFile(text, `${manifest.runtime}?v=${manifest.version}`),
      runtimeFile(text, `${runtimeSheet(manifest, codeFirst)}?v=${manifest.version}`),
    ]);
    return { version: manifest.version, js, css };
  });
}

/** Forget the runtime that the page read. Only a test calls it. */
export function __resetScreenRuntimeForTests(): void {
  runtimeManifest = null;
  runtimeFiles.clear();
}

// ─── the vendor files ───────────────────────────────────────────────────────

/** What `vendor/manifest.json` holds for one library. */
export interface ScreenVendorEntry {
  file: string;
  version: string;
  sha256: string;
  bytes: number;
}
export interface ScreenVendorManifest {
  vendors: Record<string, ScreenVendorEntry>;
}

const vendorText = new Map<string, Promise<string>>();
let vendorManifest: Promise<ScreenVendorManifest> | null = null;

/**
 * The script of each library, in the order given. The parent reads each file from its own origin
 * (the frame has no network) and checks its SHA-256 against the manifest. A file is read once for
 * each page. The caller inlines the text before the screen code, as it does the runtime.
 */
export async function loadScreenVendors(specs: readonly string[], fetchImpl: typeof fetch = (...a) => fetch(...a)): Promise<string[]> {
  if (!specs.length) return [];
  const get = async (path: string) => {
    const res = await fetchImpl(`${SCREEN_ASSET_BASE}/vendor/${path}`, { credentials: "same-origin" });
    if (!res.ok) throw new Error(`The screen library file ${path} is missing (HTTP ${res.status}). Run npm run build:screen.`);
    return res.text();
  };
  vendorManifest ??= get("manifest.json").then((t) => JSON.parse(t) as ScreenVendorManifest);
  vendorManifest.catch(() => { vendorManifest = null; });
  const manifest = await vendorManifest;
  return Promise.all(
    specs.map((spec) => {
      const entry = manifest.vendors[spec];
      if (!entry) throw new Error(`The library "${spec}" is not in the vendor manifest.`);
      let p = vendorText.get(spec + entry.sha256);
      if (!p) {
        p = (async () => {
          const text = await get(`${entry.file}?v=${entry.sha256.slice(0, 16)}`);
          if (globalThis.crypto?.subtle) {
            const hash = await crypto.subtle.digest("SHA-256", new TextEncoder().encode(text));
            const hex = Array.from(new Uint8Array(hash), (b) => b.toString(16).padStart(2, "0")).join("");
            if (hex !== entry.sha256) throw new Error(`The library file for "${spec}" does not match its checksum.`);
          }
          return text;
        })();
        vendorText.set(spec + entry.sha256, p);
        p.catch(() => vendorText.delete(spec + entry.sha256));
      }
      return p;
    }),
  );
}
