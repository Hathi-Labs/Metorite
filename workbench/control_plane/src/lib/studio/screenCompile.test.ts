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
 *   L1a fix round (P2-1, P2-2):
 *   - arm the 10 s timer at the post, not at `ready` -> "the 10 s of a compile starts at ready".
 *   - drop the start timer -> "a start past its limit gives compiler_slow".
 *   - keep every failure in the cache -> "a failed load is not kept" and "a worker that does not start".
 *   - keep `compiler ??=` in the worker -> "the worker loads again after a failed load".
 */
import { readFileSync } from "node:fs";
import path from "node:path";
import vm from "node:vm";

import * as esbuild from "esbuild";
import { describe, expect, it } from "vitest";

import { STUDIO_CODE_ERRORS } from "./codeErrors";
import { SCREEN_ERRORS } from "./screenErrors";
import { buildScreenCompileWorker } from "./frameBuild";
import { KIT_ICON_NAMES, screenIconNames } from "./frameRuntime";
import { STUDIO_LIMITS } from "./limits";
import {
  COMPILE_CACHE_SIZE,
  COMPILER_START_SECONDS,
  COMPUTED_IMPORT_TEXT,
  CompileCache,
  SCREEN_ALLOWED_IMPORTS,
  compileKey,
  codeError,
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

/** A worker in memory over node esbuild, as the real one runs over esbuild-wasm. It says `ready` first. */
function memoryWorker(log: { made: number; terminated: number; posted: number }, hang = false): () => WorkerLike {
  return () => {
    log.made += 1;
    let announced = false;
    const w: WorkerLike = {
      onmessage: null,
      onerror: null,
      postMessage(msg) {
        log.posted += 1;
        if (!announced) {
          announced = true;
          queueMicrotask(() => w.onmessage?.({ data: { ready: true } }));
        }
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
    const r = await compileWithEsbuild(node, screen('import { useState } from "react";\nimport _ from "lodash";\n' + OK));
    expect(r.ok).toBe(false);
    if (r.ok) return;
    expect(r.error.code).toBe("compile_failed");
    expect(r.error.message).toBe(STUDIO_CODE_ERRORS.compile_failed);
    expect(r.error.problems?.[0]).toMatchObject({ file: "index.tsx", line: 2 });
    expect(r.error.problems?.[0].text).toMatch(/may not import "lodash"/);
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

  it("names the dot rule and the rename for an import of a file whose name starts with a dot (task 5566)", () => {
    // Mutation: drop the dotted branch, and the answer is the vague "is not a file of this screen" -> red.
    // The compile map never holds a dotted file (`isScreenSource`), so the import finds none.
    const out = resolveScreenImport("./lib/.helpers", "index.tsx", { "index.tsx": "" });
    expect(out).toEqual({
      kind: "refused",
      why: 'The file "./lib/.helpers" has a name that starts with a dot (".helpers"). A screen never runs such a file. '
        + 'Rename it without the dot, such as "lib/helpers", and import the new name.',
    });
    // A file that is only missing keeps the plain words.
    expect(resolveScreenImport("./lib/helpers", "index.tsx", { "index.tsx": "" })).toEqual({
      kind: "refused", why: 'The file "./lib/helpers" is not a file of this screen.',
    });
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

// STU-MAPS MAPS-1a done-when 1 (task 6291). Mutations: drop `codeFirst &&` from the map fact of the client, or send
// `maps` off the fact -> red.
describe("the map imports need the studio_maps fact", () => {
  const MAP = screen('import { MapView } from "@cc/ui/maps";\nimport * as ml from "maplibre-gl";\nvoid [MapView, ml];\n' + OK);

  it("off the fact, the compile refuses maplibre-gl and @cc/ui/maps", async () => {
    for (const [codeFirst, maps] of [[true, false], [false, true], [false, false]] as const) {
      const r = await compileWithEsbuild(node, MAP, "index.tsx", undefined, codeFirst, maps);
      expect(r.ok, `${codeFirst} ${maps}`).toBe(false);
      if (!r.ok) expect(r.error.problems?.map((p) => p.text).join(" ")).toMatch(/may not import "(@cc\/ui\/maps|maplibre-gl)"/);
    }
    const on = await compileWithEsbuild(node, MAP, "index.tsx", undefined, true, true);
    expect(on.ok && on.vendors).toEqual(["maplibre-gl", "@cc/ui/maps"]);
  });

  it("the client sends the fact to the worker only with the code-first fact, and keys the cache on it", async () => {
    const sent: Record<string, unknown>[] = [];
    const factory = (): WorkerLike => {
      const w: WorkerLike = {
        onmessage: null,
        onerror: null,
        postMessage(msg) {
          sent.push(msg as Record<string, unknown>);
          queueMicrotask(() => w.onmessage?.({ data: { ready: true } }));
          const req = msg as { id: number; files: ScreenFiles; codeFirst?: boolean; maps?: boolean };
          void compileWithEsbuild(node, req.files, "index.tsx", undefined, req.codeFirst === true, req.maps === true)
            .then((r) => w.onmessage?.({ data: { id: req.id, ...r } }));
        },
        terminate() {},
      };
      return w;
    };
    const c = createScreenCompiler({ workerFactory: factory });
    expect((await c.compile(MAP, "v1", "index.tsx", false, true)).ok).toBe(false);
    expect((await c.compile(MAP, "v1", "index.tsx", true, false)).ok).toBe(false);
    expect((await c.compile(MAP, "v1", "index.tsx", true, true)).ok).toBe(true);
    // Off the fact, the message is main's: no `maps` key. Each arm is its own job, so the cache never mixes them.
    expect(sent.map((m) => Object.hasOwn(m, "maps"))).toEqual([false, false, true]);
    expect(c.stats().jobs).toBe(3);
  });
});

describe("refuses a source over the limits", () => {
  const lim = STUDIO_LIMITS.browser;

  it("over 2,000 files gives limit_exceeded, and 2,000 files pass the check", async () => {
    const many: Record<string, string> = { "index.tsx": OK };
    for (let i = 1; i < lim.source_files; i++) many[`f${i}.ts`] = "export {};\n";
    expect(Object.keys(many)).toHaveLength(2000);
    expect(sourceRefusal(many)).toBeNull();
    const over = { ...many, "f2000.ts": "export {};\n" };
    expect(sourceRefusal(over)?.code).toBe("limit_exceeded");
    const r = await compileWithEsbuild(node, over);
    expect(r.ok ? null : r.error).toEqual({ code: "limit_exceeded", message: STUDIO_CODE_ERRORS.limit_exceeded });
  });

  it("over 5 MiB gives limit_exceeded", () => {
    expect(lim.source_bytes).toBe(5_242_880);
    const big = screen(OK + "// " + "x".repeat(lim.source_bytes));
    expect(sourceRefusal(big)?.code).toBe("limit_exceeded");
    expect(sourceRefusal(screen(OK + "// " + "x".repeat(5_000_000)))).toBeNull();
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

/** A worker that the test drives: it says ready, answers, fails or stays still on command. */
function scriptedWorker(log: { made: number; terminated: number; posted: number }, plan: (w: WorkerLike, req: { id: number }) => void): () => WorkerLike {
  return () => {
    log.made += 1;
    const w: WorkerLike = {
      onmessage: null,
      onerror: null,
      postMessage(msg) {
        log.posted += 1;
        plan(w, msg as { id: number });
      },
      terminate() {
        log.terminated += 1;
      },
    };
    return w;
  };
}

const wait = (ms: number) => new Promise((r) => setTimeout(r, ms));

describe("the start of the compiler and its limits (L1a fix round, P2-1, P2-2)", () => {
  it("the 10 s of a compile starts at ready, so a slow first download still compiles", async () => {
    const log = { made: 0, terminated: 0, posted: 0 };
    const c = createScreenCompiler({
      timeoutMs: 30,
      startTimeoutMs: 2000,
      workerFactory: scriptedWorker(log, (w, req) => {
        // The wasm takes 120 ms to arrive and start: four times the compile limit.
        setTimeout(() => {
          w.onmessage?.({ data: { ready: true } });
          setTimeout(() => w.onmessage?.({ data: { id: req.id, ok: true, js: "x" } }), 5);
        }, 120);
      }),
    });
    expect(await c.compile(screen(OK), "rt")).toEqual({ ok: true, js: "x", vendors: [], css: "" });
    expect(log.terminated).toBe(0);
    expect(COMPILER_START_SECONDS).toBe(60);
  });

  it("a compile past its limit after ready still gives timeout", async () => {
    const log = { made: 0, terminated: 0, posted: 0 };
    const c = createScreenCompiler({
      timeoutMs: 30,
      startTimeoutMs: 2000,
      workerFactory: scriptedWorker(log, (w) => { setTimeout(() => w.onmessage?.({ data: { ready: true } }), 5); }),
    });
    expect(await c.compile(screen(OK), "rt")).toEqual({ ok: false, error: codeError("timeout") });
    expect(log.terminated).toBe(1);
  });

  it("a start past its limit gives compiler_slow, stops the worker, is not kept, and offers a second try", async () => {
    const log = { made: 0, terminated: 0, posted: 0 };
    const c = createScreenCompiler({ timeoutMs: 10, startTimeoutMs: 40, workerFactory: scriptedWorker(log, () => undefined) });
    const r = await c.compile(screen(OK), "rt");
    expect(r).toEqual({ ok: false, error: { code: "compiler_slow", message: SCREEN_ERRORS.compiler_slow } });
    expect(log.terminated).toBe(1);
    await c.compile(screen(OK), "rt");
    expect(log.made).toBe(2);
    expect(c.stats()).toEqual({ jobs: 2, hits: 0 });
  });

  it("a failed load is not kept, gives compiler_unavailable, and the next compile asks the worker again", async () => {
    const log = { made: 0, terminated: 0, posted: 0 };
    const c = createScreenCompiler({
      timeoutMs: 10,
      startTimeoutMs: 40,
      workerFactory: scriptedWorker(log, (w, req) => {
        queueMicrotask(() => w.onmessage?.({ data: { id: req.id, ...{ ok: false, error: codeError("compiler_unavailable", [{ file: "index.tsx", line: 1, column: 1, text: "The compiler did not load: offline" }]) } } }));
      }),
    });
    const r = await c.compile(screen(OK), "rt");
    expect(r.ok ? null : r.error.code).toBe("compiler_unavailable");
    expect(r.ok ? null : r.error.message).not.toMatch(/console/);
    // The start clock stopped with the last job: no compiler_slow kills the worker later.
    await wait(80);
    expect(log.terminated).toBe(0);
    await c.compile(screen(OK), "rt");
    expect(log.posted).toBe(2);
    expect(c.stats()).toEqual({ jobs: 2, hits: 0 });
  });

  it("a worker that does not start gives compiler_unavailable, and is not kept", async () => {
    const log = { made: 0, terminated: 0, posted: 0 };
    const c = createScreenCompiler({
      workerFactory: scriptedWorker(log, (w) => { queueMicrotask(() => w.onerror?.(new Event("error"))); }),
    });
    const r = await c.compile(screen(OK), "rt");
    expect(r.ok ? null : r.error.code).toBe("compiler_unavailable");
    await c.compile(screen(OK), "rt");
    expect(c.stats()).toEqual({ jobs: 2, hits: 0 });
    expect(log.made).toBe(2);
  });

  it("a compile error of the source stays in the cache", async () => {
    const log = { made: 0, terminated: 0, posted: 0 };
    const c = createScreenCompiler({ workerFactory: memoryWorker(log) });
    const bad = screen('import x from "lodash";\nexport default function S() { return x; }\n');
    const r = await c.compile(bad, "rt");
    expect(r.ok ? null : r.error.code).toBe("compile_failed");
    await c.compile(bad, "rt");
    expect(c.stats()).toEqual({ jobs: 1, hits: 1 });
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

  it("the worker loads again after a failed load, and each job of the failed load gets compiler_unavailable", async () => {
    const js = await buildScreenCompileWorker(ROOT);
    const posted: Record<string, unknown>[] = [];
    let fetches = 0;
    const box: Record<string, unknown> = {
      postMessage: (m: Record<string, unknown>) => posted.push(m),
      fetch: async () => {
        fetches += 1;
        throw new TypeError("Failed to fetch");
      },
      setTimeout,
      clearTimeout,
      hostEncode: (t: string) => Array.from(new TextEncoder().encode(t)),
      TextDecoder,
      URL,
      location: { href: "https://app.example/studio/screen/compile-worker.js" },
      performance,
      crypto: globalThis.crypto,
      console: { log: () => undefined, error: () => undefined, warn: () => undefined },
    };
    box.self = box;
    const ctx = vm.createContext(box);
    // esbuild checks that the bytes of TextEncoder are a Uint8Array of its own realm.
    vm.runInContext("globalThis.TextEncoder = class { encode(t) { return new Uint8Array(hostEncode(String(t))); } };", ctx);
    vm.runInContext(js, ctx);
    const onmessage = box.onmessage as (ev: { data: unknown }) => void;
    const answer = async (id: number) => {
      onmessage({ data: { id, files: { "index.tsx": OK } } });
      for (let i = 0; i < 200 && !posted.some((m) => m.id === id); i++) await wait(5);
      return posted.find((m) => m.id === id) as { ok: boolean; error: { code: string; message: string } };
    };
    const first = await answer(1);
    expect(first.ok).toBe(false);
    expect(first.error.code, JSON.stringify(first)).toBe("compiler_unavailable");
    expect(first.error.message).toBe(SCREEN_ERRORS.compiler_unavailable);
    const second = await answer(2);
    expect(second.error.code).toBe("compiler_unavailable");
    // The second job loaded again. A kept failure would fetch once.
    expect(fetches).toBe(2);
    expect(posted.some((m) => m.ready === true)).toBe(false);
  }, 60_000);
});

/**
 * G16b-2 (task 5072): a draft screen names its entry, and the draft text stays in
 * the memory of the page. Mutations, each turns a case red:
 *   - drop `entry` from `compileKey` -> "the entry is part of the cache key".
 *   - post no `entry` to the worker -> "the worker gets the entry".
 *   - write the result or the files to a storage API or the console -> "no draft text leaves memory".
 */
describe("the entry of a draft screen (G16b-2)", () => {
  const DRAFT: ScreenFiles = {
    "screens/A.tsx": 'export default function A() { return "draft-secret-a"; }\n',
    "screens/B.tsx": 'export default function B() { return "draft-secret-b"; }\n',
  };

  /** A worker over node esbuild that compiles the entry of each request. */
  function entryWorker(seen: { entry: unknown }[]): () => WorkerLike {
    return () => {
      let announced = false;
      const w: WorkerLike = {
        onmessage: null,
        onerror: null,
        postMessage(msg) {
          const req = msg as { id: number; files: ScreenFiles; entry: string };
          seen.push({ entry: req.entry });
          if (!announced) {
            announced = true;
            queueMicrotask(() => w.onmessage?.({ data: { ready: true } }));
          }
          void compileWithEsbuild(node, req.files, req.entry).then((r) => w.onmessage?.({ data: { id: req.id, ...r } }));
        },
        terminate() {},
      };
      return w;
    };
  }

  it("the entry is part of the cache key, and the fixture keeps index.tsx", async () => {
    const a = await compileKey(DRAFT, "v1", "screens/A.tsx");
    expect(await compileKey(DRAFT, "v1", "screens/B.tsx")).not.toBe(a);
    expect(await compileKey(DRAFT, "v1", "screens/A.tsx")).toBe(a);
    expect(await compileKey(screen(OK), "v1")).toBe(await compileKey(screen(OK), "v1", "index.tsx"));
    expect(sourceRefusal(DRAFT)?.problems?.[0].file).toBe("index.tsx");
    expect(sourceRefusal(DRAFT, "screens/A.tsx")).toBeNull();
  });

  it("the worker gets the entry, and two screens of one draft are two jobs", async () => {
    const seen: { entry: unknown }[] = [];
    const c = createScreenCompiler({ workerFactory: entryWorker(seen) });
    const [a, b] = await Promise.all([c.compile(DRAFT, "rt", "screens/A.tsx"), c.compile(DRAFT, "rt", "screens/B.tsx")]);
    // Each compile hashes its key before it posts, so either one can reach the worker first.
    expect(seen.map((s) => s.entry).sort()).toEqual(["screens/A.tsx", "screens/B.tsx"]);
    expect(a.ok && a.js.includes("draft-secret-a") && !a.js.includes("draft-secret-b")).toBe(true);
    expect(b.ok && b.js.includes("draft-secret-b")).toBe(true);
    await c.compile(DRAFT, "rt", "screens/A.tsx");
    expect(c.stats()).toEqual({ jobs: 2, hits: 1 });
  });

  it("no draft text leaves memory: no storage API and no console line", async () => {
    const touched: string[] = [];
    const store = (name: string) =>
      new Proxy({}, { get: (_t, k) => { touched.push(`${name}.${String(k)}`); return () => null; } });
    const g = globalThis as Record<string, unknown>;
    const saved = { localStorage: g.localStorage, sessionStorage: g.sessionStorage, indexedDB: g.indexedDB };
    g.localStorage = store("localStorage");
    g.sessionStorage = store("sessionStorage");
    g.indexedDB = store("indexedDB");
    const lines: unknown[][] = [];
    const methods = ["log", "info", "warn", "error", "debug"] as const;
    const real = methods.map((m) => console[m]);
    methods.forEach((m) => { console[m] = (...a: unknown[]) => { lines.push(a); }; });
    try {
      const c = createScreenCompiler({ workerFactory: entryWorker([]) });
      expect((await c.compile(DRAFT, "rt", "screens/A.tsx")).ok).toBe(true);
      const bad = await c.compile({ ...DRAFT, "screens/C.tsx": 'import x from "left-pad";\nexport default () => x;\n' }, "rt", "screens/C.tsx");
      expect(bad.ok).toBe(false);
    } finally {
      methods.forEach((m, i) => { console[m] = real[i]; });
      Object.assign(g, saved);
    }
    expect(touched).toEqual([]);
    expect(JSON.stringify(lines)).not.toMatch(/draft-secret/);
    expect(lines).toEqual([]);
    // The source holds no storage API and no console line either.
    for (const f of ["screenCompile.ts", "draftScreens.ts"]) {
      const src = readFileSync(path.join(__dirname, f), "utf8").replace(/^\s*(\*|\/\/).*$/gm, "");
      expect(src, f).not.toMatch(/localStorage|sessionStorage|indexedDB|console\./);
    }
    const page = readFileSync(path.join(ROOT, "src", "app", "studio", "screen-preview", "page.tsx"), "utf8");
    expect(page).not.toMatch(/localStorage|sessionStorage|indexedDB|console\.|router\.(push|replace)\(`[^`]*\$\{(map|loaded|held)/);
  });
});
