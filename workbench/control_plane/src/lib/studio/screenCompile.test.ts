/**
 * The browser compile of a custom screen (L1a D1 and D2, task 4785).
 *
 * The worker runs `compileWithEsbuild` over `esbuild-wasm`. These tests run the
 * same function over node `esbuild`, the same version (0.28.1), so the policy is
 * tested as it runs. The browser half is `e2e/studio-custom-screen.spec.ts`.
 *
 * Mutations, each turns a named case red:
 *   - allow every bare import in `resolveScreenImport` -> "refuses an import outside the five".
 *   - drop the file count or the byte check of `sourceRefusal` -> "refuses a source over the limits".
 *   - return early from the cache in `compile` without `cache.set` -> "a second compile hits the cache".
 *   - keep a timeout in the cache -> "a compile over the limit gives timeout".
 *   - raise COMPILE_CACHE_SIZE past 8 -> "holds at most 8 entries".
 *   - drop `logOverride` from `compileWithEsbuild` -> "refuses a computed import(m) and require(n)".
 *   - drop `resolveDir: NO_DISK_DIR` from the file loader -> "refuses a template import, and reads no disk".
 */
import { readFileSync } from "node:fs";
import path from "node:path";
import vm from "node:vm";

import * as esbuild from "esbuild";
import { describe, expect, it } from "vitest";

import { STUDIO_CODE_ERRORS } from "./codeErrors";
import { buildScreenCompileWorker } from "./frameBuild";
import { KIT_ICON_NAMES, screenIconNames } from "./frameRuntime";
import { STUDIO_LIMITS } from "./limits";
import {
  COMPILE_CACHE_SIZE,
  COMPUTED_IMPORT_TEXT,
  CompileCache,
  SCREEN_ALLOWED_IMPORTS,
  compileKey,
  compileWithEsbuild,
  createScreenCompiler,
  resolveScreenImport,
  sourceRefusal,
  type ScreenFiles,
  type WorkerLike,
} from "./screenCompile";

const ROOT = path.resolve(__dirname, "../../..");
const FIXTURE = readFileSync(path.join(ROOT, "src", "lib", "studio", "kitScreenFixture.tsx"), "utf8");
const node = esbuild as unknown as Parameters<typeof compileWithEsbuild>[0];

const screen = (index: string, more: Record<string, string> = {}): ScreenFiles => ({ "index.tsx": index, ...more });
const OK = 'export default function S() { return null; }\n';

/** A worker in memory over node esbuild, as the real one runs over esbuild-wasm. */
function memoryWorker(log: { made: number; terminated: number; posted: number }, hang = false): () => WorkerLike {
  return () => {
    log.made += 1;
    const w: WorkerLike = {
      onmessage: null,
      onerror: null,
      postMessage(msg) {
        log.posted += 1;
        if (hang) return;
        const req = msg as { id: number; files: ScreenFiles };
        void compileWithEsbuild(node, req.files).then((r) => w.onmessage?.({ data: { id: req.id, ...r } }));
      },
      terminate() {
        log.terminated += 1;
      },
    };
    return w;
  };
}

describe("the fixture compiles against the frame global", () => {
  it("bundles no React and no kit, and mounts its default export", async () => {
    const r = await compileWithEsbuild(node, screen(FIXTURE));
    expect(r.ok, JSON.stringify(r)).toBe(true);
    if (!r.ok) return;
    expect(r.js).toContain('__ccScreen.modules["react"]');
    expect(r.js).toContain('__ccScreen.modules["@cc/ui/blocks"]');
    expect(r.js).not.toMatch(/react-dom|lucide|useSyncExternalStore/);
    expect(r.js.length).toBeLessThan(20_000);
    // Run it with a stand-in runtime: the bundle reads its imports from the global.
    let mounted: unknown = null;
    const react = await import("react");
    const box: Record<string, unknown> = {};
    box.globalThis = box;
    box.__ccScreen = {
      modules: { react, "react/jsx-runtime": await import("react/jsx-runtime"), "@cc/ui/blocks": {} },
      mount: (s: unknown) => { mounted = s; },
    };
    vm.runInNewContext(r.js, box);
    expect(typeof mounted).toBe("function");
  });

  it("follows a relative import inside the map, and the four allowed imports", async () => {
    const files = screen(
      'import { label } from "./lib/words";\nimport { createRoot } from "react-dom/client";\nimport { jsx } from "react/jsx-runtime";\n' +
        "void createRoot; void jsx;\nexport default function S() { return label; }\n",
      { "lib/words.ts": 'export const label = "Visits";\n' },
    );
    const r = await compileWithEsbuild(node, files);
    expect(r.ok, JSON.stringify(r)).toBe(true);
    if (r.ok) expect(r.js).toContain('"Visits"');
    expect(SCREEN_ALLOWED_IMPORTS).toEqual(["react", "react/jsx-runtime", "react-dom/client", "@cc/ui/blocks"]);
  });
});

describe("refuses an import outside the five", () => {
  it("gives compile_failed with the file and the line", async () => {
    const r = await compileWithEsbuild(node, screen('import { useState } from "react";\nimport { format } from "date-fns";\n' + OK));
    expect(r.ok).toBe(false);
    if (r.ok) return;
    expect(r.error.code).toBe("compile_failed");
    expect(r.error.message).toBe(STUDIO_CODE_ERRORS.compile_failed);
    expect(r.error.problems?.[0]).toMatchObject({ file: "index.tsx", line: 2 });
    expect(r.error.problems?.[0].text).toMatch(/may not import "date-fns"/);
  });

  it("refuses lucide-react, a node module, a URL and a path out of the map, in a second file too", async () => {
    for (const [spec, why] of [
      ["lucide-react", /Icon from @cc\/ui\/blocks/],
      ["fs", /may not import "fs"/],
      ["https://esm.sh/react", /may not import/],
      ["/etc/passwd", /may not import/],
      ["../outside", /not a file of this screen/],
      ["./missing", /not a file of this screen/],
      ["react-dom", /may not import "react-dom"/],
      ["@cc/ui", /may not import "@cc\/ui"/],
    ] as const) {
      const r = await compileWithEsbuild(node, screen('import "./part";\n' + OK, { "part.ts": `import x from ${JSON.stringify(spec)};\nconsole.log(x);\n` }));
      expect(r.ok, spec).toBe(false);
      if (r.ok) continue;
      expect(r.error.code).toBe("compile_failed");
      expect(r.error.problems?.[0], spec).toMatchObject({ file: "part.ts", line: 1 });
      expect(r.error.problems?.[0].text, spec).toMatch(why);
    }
    expect(resolveScreenImport("./a", "x/b.tsx", { "x/a.ts": "" })).toEqual({ kind: "file", path: "x/a.ts" });
    expect(resolveScreenImport("../../a", "x/b.tsx", { "a.ts": "" }).kind).toBe("refused");
  });

  it("refuses a computed import(m) and require(n), with the file, the line and the column", async () => {
    for (const [name, body] of [
      ["import(m)", 'const m = "./part";\nexport async function load() { return import(m); }\n'],
      ["require(n)", 'const n = "./part";\nexport function load() { return require(n); }\n'],
      ["import(m + .tsx)", 'const m = "./part";\nexport async function load() { return import(m + ".tsx"); }\n'],
      ["require(`${n}`)", 'const n = "./part";\nexport function load() { return require(`${n}`); }\n'],
    ] as const) {
      const r = await compileWithEsbuild(node, screen('import "./part";\n' + OK, { "part.ts": body }));
      expect(r.ok, name).toBe(false);
      if (r.ok) continue;
      expect(r.error.code, name).toBe("compile_failed");
      expect(r.error.problems?.[0], name).toMatchObject({ file: "part.ts", line: 2, text: COMPUTED_IMPORT_TEXT });
      expect(r.error.problems?.[0].column, name).toBeGreaterThan(1);
    }
  });

  it("refuses a template import, and reads no disk", async () => {
    for (const [name, call] of [
      ["import(`./${x}`)", "import(`./${x}`)"],
      ["require(`./${x}`)", "require(`./${x}`)"],
      ['import("./" + x)', 'import("./" + x)'],
    ] as const) {
      const started = Date.now();
      const r = await compileWithEsbuild(node, screen(`const x = "words";\nexport async function load() { return ${call}; }\n` + OK, { "words.ts": "export const a = 1;\n" }));
      expect(r.ok, name).toBe(false);
      if (r.ok) continue;
      expect(r.error.code, name).toBe("compile_failed");
      expect(r.error.problems, name).toHaveLength(1);
      expect(r.error.problems?.[0], name).toMatchObject({ file: "index.tsx", line: 2, text: COMPUTED_IMPORT_TEXT });
      // A glob over the folder of the process reads the whole app, and takes seconds.
      expect(Date.now() - started, name).toBeLessThan(2000);
    }
  });

  it("keeps a literal import() and require() of a file of the map", async () => {
    const files = screen(
      'async function load() { return (await import("./lib/words")).label + require("./lib/more").more + (await import(`./lib/words`)).label; }\n' +
        "export default function S() { void load(); return null; }\n",
      { "lib/words.ts": 'export const label = "Visits";\n', "lib/more.ts": 'export const more = "Calls";\n' },
    );
    const r = await compileWithEsbuild(node, files);
    expect(r.ok, JSON.stringify(r)).toBe(true);
    if (r.ok) {
      expect(r.js).toContain('"Visits"');
      expect(r.js).toContain('"Calls"');
    }
  });

  it("names the line and the column of a syntax error", async () => {
    const r = await compileWithEsbuild(node, screen("export default function S() {\n  const x = ;\n  return x;\n}\n"));
    expect(r.ok).toBe(false);
    if (r.ok) return;
    expect(r.error.code).toBe("compile_failed");
    expect(r.error.problems?.[0]).toMatchObject({ file: "index.tsx", line: 2 });
    expect(r.error.problems?.[0].column).toBeGreaterThan(1);
  });
});

describe("refuses a source over the limits", () => {
  const lim = STUDIO_LIMITS.browser;

  it("over 100 files gives limit_exceeded, and 100 files pass the check", async () => {
    const many: Record<string, string> = { "index.tsx": OK };
    for (let i = 1; i < lim.source_files; i++) many[`f${i}.ts`] = "export {};\n";
    expect(Object.keys(many)).toHaveLength(100);
    expect(sourceRefusal(many)).toBeNull();
    const over = { ...many, "f100.ts": "export {};\n" };
    expect(sourceRefusal(over)?.code).toBe("limit_exceeded");
    const r = await compileWithEsbuild(node, over);
    expect(r.ok ? null : r.error).toEqual({ code: "limit_exceeded", message: STUDIO_CODE_ERRORS.limit_exceeded });
  });

  it("over 256 KiB gives limit_exceeded", () => {
    expect(lim.source_bytes).toBe(262_144);
    const big = screen(OK + "// " + "x".repeat(lim.source_bytes));
    expect(sourceRefusal(big)?.code).toBe("limit_exceeded");
    expect(sourceRefusal(screen(OK + "// " + "x".repeat(200_000)))).toBeNull();
  });

  it("refuses a path that is not relative and posix, and a map with no index.tsx", () => {
    for (const p of ["/abs.tsx", "../up.tsx", "a/../b.tsx", "a\\b.tsx", "x.css", "a//b.tsx"]) {
      expect(sourceRefusal({ "index.tsx": OK, [p]: "" })?.code, p).toBe("compile_failed");
    }
    expect(sourceRefusal({ "main.tsx": OK })?.problems?.[0].text).toMatch(/index\.tsx/);
  });
});

describe("the compile cache (D1)", () => {
  it("a second compile hits the cache and starts no worker job", async () => {
    const log = { made: 0, terminated: 0, posted: 0 };
    const c = createScreenCompiler({ workerFactory: memoryWorker(log) });
    const files = screen(FIXTURE);
    const [a, b] = await Promise.all([c.compile(files, "rt1"), c.compile(files, "rt1")]);
    expect(a.ok && b.ok).toBe(true);
    const third = await c.compile({ ...files }, "rt1");
    expect(third).toEqual(a);
    expect(c.stats()).toEqual({ jobs: 1, hits: 2 });
    expect(log).toMatchObject({ made: 1, posted: 1 });
    // A new runtime version is a new key.
    await c.compile(files, "rt2");
    expect(c.stats().jobs).toBe(2);
  });

  it("keys on the canonical files, the compiler and the runtime", async () => {
    const k1 = await compileKey({ "index.tsx": OK, "a.ts": "1" }, "v1");
    expect(await compileKey({ "a.ts": "1", "index.tsx": OK }, "v1")).toBe(k1);
    expect(await compileKey({ "index.tsx": OK, "a.ts": "2" }, "v1")).not.toBe(k1);
    expect(await compileKey({ "index.tsx": OK, "a.ts": "1" }, "v2")).not.toBe(k1);
    expect(k1).toMatch(/^[0-9a-f]{64}$/);
  });

  it("holds at most 8 entries, and a read keeps an entry", () => {
    expect(COMPILE_CACHE_SIZE).toBe(8);
    const cache = new CompileCache<number>();
    for (let i = 0; i < 8; i++) cache.set(`k${i}`, i);
    expect(cache.get("k0")).toBe(0);
    cache.set("k8", 8);
    expect(cache.keys()).toHaveLength(8);
    expect(cache.get("k1")).toBeUndefined();
    expect(cache.get("k0")).toBe(0);
  });

  it("a compile over the limit gives timeout, stops the worker, and is not kept", async () => {
    const log = { made: 0, terminated: 0, posted: 0 };
    const c = createScreenCompiler({ workerFactory: memoryWorker(log, true), timeoutMs: 30 });
    const r = await c.compile(screen(OK), "rt");
    expect(r).toEqual({ ok: false, error: { code: "timeout", message: STUDIO_CODE_ERRORS.timeout } });
    expect(log.terminated).toBe(1);
    await c.compile(screen(OK), "rt");
    expect(log.made).toBe(2);
    expect(c.stats()).toEqual({ jobs: 2, hits: 0 });
    expect(STUDIO_LIMITS.browser.compile_seconds).toBe(10);
  });

  it("a refused source starts no worker", async () => {
    const log = { made: 0, terminated: 0, posted: 0 };
    const c = createScreenCompiler({ workerFactory: memoryWorker(log) });
    const r = await c.compile({ "main.tsx": OK }, "rt");
    expect(r.ok).toBe(false);
    expect(log.made).toBe(0);
  });
});

describe("the compile writes nothing to the device and asks no server", () => {
  const read = (rel: string) => readFileSync(path.join(ROOT, rel), "utf8").replace(/\/\*[\s\S]*?\*\//g, "").replace(/(^|[^:"'`\\])\/\/[^\n]*/g, "$1");
  const FILES = [
    "src/lib/studio/screenCompile.ts",
    "src/lib/studio/screenCompile.worker.ts",
    "src/lib/studio/screenRuntime.ts",
    "src/components/studio/CustomScreen.tsx",
  ];

  it("names no storage API", () => {
    for (const f of FILES) expect(read(f), f).not.toMatch(/localStorage|sessionStorage|indexedDB|IDBFactory|caches\.open|document\.cookie/);
  });

  it("names no API route, and never the artifact compile route", () => {
    for (const f of FILES) {
      expect(read(f), f).not.toMatch(/\/api\//);
      expect(read(f), f).not.toMatch(/compileArtifact/);
    }
  });
});

describe("the icon names of a screen", () => {
  it("reads the literal names of the source, then the names of the kit", () => {
    const names = screenIconNames(screen(FIXTURE + '\nconst x = <Icon name="Rocket" />;\n'));
    for (const n of ["MapPin", "Wallet", "RefreshCw", "Rocket", ...KIT_ICON_NAMES]) expect(names).toContain(n);
    expect(names.indexOf("Rocket")).toBeLessThan(names.indexOf("Loader2"));
  });
});

// Mutation: import `frameRuntime.ts` (and so the theme tokens and the brand) into
// screenCompile.ts -> "loads in a bare worker scope" fails on the `--cc-*` text.
// With the `process.env` define of `buildScreenCompileWorker` dropped too, it
// fails on `process` as well.
describe("the worker bundle", () => {
  it("loads in a bare worker scope, with no window, no document and no process", async () => {
    const js = await buildScreenCompileWorker(ROOT);
    const box: Record<string, unknown> = {};
    box.self = box;
    vm.runInNewContext(js, box);
    expect(typeof box.onmessage).toBe("function");
    expect(js).not.toMatch(/localStorage|sessionStorage|indexedDB/);
    // The worker holds the compile only: no theme tokens, no brand, no React.
    expect(js).not.toMatch(/--cc-|NEXT_PUBLIC_BRAND|useSyncExternalStore/);
    expect(js).toContain("esbuild.wasm");
  }, 60_000);
});
