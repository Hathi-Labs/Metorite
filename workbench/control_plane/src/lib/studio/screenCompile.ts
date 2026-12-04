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
 *    source (256 KiB in at most 100 files, `limits.ts`), the import plugin, and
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

/** The bare imports that a screen may name. Each other bare import is refused. */
export const SCREEN_ALLOWED_IMPORTS: readonly string[] = Object.freeze([
  "react",
  "react/jsx-runtime",
  "react-dom/client",
  "@cc/ui/blocks",
]);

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

export type CompileResult = { ok: true; js: string } | { ok: false; error: ScreenCodeError };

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
 * A refusal of the source before any compile, or null. Over 256 KiB or over 100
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
  | { kind: "refused"; why: string };

export function resolveScreenImport(spec: string, importer: string, files: ScreenFiles): ScreenImport {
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
    }
    return { kind: "refused", why: `The file "${spec}" is not a file of this screen.` };
  }
  if (SCREEN_ALLOWED_IMPORTS.includes(spec)) return { kind: "runtime", spec };
  const hint = spec === "lucide-react" || spec.startsWith("lucide-react/") ? " Draw icons with Icon from @cc/ui/blocks." : "";
  return {
    kind: "refused",
    why: `A screen may not import "${spec}". A screen imports a file of its own, react, react/jsx-runtime, react-dom/client or @cc/ui/blocks.${hint}`,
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
export function screenImportPlugin(files: ScreenFiles, entry: string = SCREEN_ENTRY): Plugin {
  return {
    name: "cc-screen-imports",
    setup(b: PluginBuild) {
      b.onResolve({ filter: /.*/ }, (args) => {
        if (args.kind === "entry-point") return { path: "entry", namespace: ENTRY_NS };
        // The entry stub sits at the root of the map, so its import names the path from the root.
        const importer = args.namespace === FILE_NS ? args.importer : SCREEN_ENTRY;
        const to = resolveScreenImport(args.path, importer, files);
        if (to.kind === "file") return { path: to.path, namespace: FILE_NS };
        if (to.kind === "runtime") return { path: to.spec, namespace: RUNTIME_NS };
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
export async function compileWithEsbuild(esbuild: EsbuildApi, files: ScreenFiles, entry: string = SCREEN_ENTRY): Promise<CompileResult> {
  const refused = sourceRefusal(files, entry);
  if (refused) return { ok: false, error: refused };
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
      plugins: [screenImportPlugin(files, entry)],
    });
    return { ok: true, js: out.outputFiles?.[0]?.text ?? "" };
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
  /** `entry` is the file whose default export is the screen. Default: {@link SCREEN_ENTRY}. */
  compile(files: ScreenFiles, runtimeVersion: string, entry?: string): Promise<CompileResult>;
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
      if (ans && typeof ans.id === "number") settle(ans.id, ans.ok ? { ok: true, js: ans.js } : { ok: false, error: ans.error });
    };
    w.onerror = () => {
      if (w === worker) stopWorker({ ok: false, error: codeError("compiler_unavailable", problemAtEntry("The compiler did not start.")) });
    };
    worker = w;
    ready = false;
    return w;
  };
  const run = (files: ScreenFiles, entry: string): Promise<CompileResult> =>
    new Promise((resolve) => {
      const id = ++seq;
      pending.set(id, { resolve, timer: null });
      jobs += 1;
      const w = ensureWorker();
      if (ready) armCompile(id);
      else armStart();
      w.postMessage({ id, files, entry } satisfies WorkerRequest);
    });

  return {
    async compile(files, runtimeVersion, entry = SCREEN_ENTRY) {
      const refused = sourceRefusal(files, entry);
      if (refused) return { ok: false, error: refused };
      // The browser gives SHA-256 only on a secure origin: https, or localhost in development.
      if (!globalThis.crypto?.subtle) {
        return {
          ok: false,
          error: codeError("compile_failed", problemAtEntry("This page is not on a secure origin, so the screen cannot compile. Open the app over https.", entry)),
        };
      }
      const key = await compileKey(files, runtimeVersion, entry);
      const known = cache.get(key);
      if (known) {
        hits += 1;
        return known;
      }
      const job = run(files, entry);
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
  css: string;
}

/** The runtime of the frame, its CSS, and its version. */
export interface ScreenRuntimeAsset {
  version: string;
  js: string;
  css: string;
}

let runtimeAsset: Promise<ScreenRuntimeAsset> | null = null;

/**
 * Read the prebuilt runtime asset from the origin of the app (D3), once for each
 * page. The parent puts its text in the srcdoc, because the frame has no network.
 */
export function loadScreenRuntime(fetchImpl: typeof fetch = (...a) => fetch(...a)): Promise<ScreenRuntimeAsset> {
  runtimeAsset ??= (async () => {
    const text = async (path: string) => {
      const res = await fetchImpl(`${SCREEN_ASSET_BASE}/${path}`, { credentials: "same-origin" });
      if (!res.ok) throw new Error(`The screen runtime ${path} is missing (HTTP ${res.status}). Run npm run build:screen.`);
      return res.text();
    };
    const manifest = JSON.parse(await text("manifest.json")) as ScreenRuntimeManifest;
    const [js, css] = await Promise.all([text(`${manifest.runtime}?v=${manifest.version}`), text(`${manifest.css}?v=${manifest.version}`)]);
    return { version: manifest.version, js, css };
  })();
  runtimeAsset.catch(() => { runtimeAsset = null; });
  return runtimeAsset;
}
