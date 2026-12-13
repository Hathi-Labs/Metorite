/**
 * The compile worker of a custom screen (L1a D2, task 4785).
 *
 * It runs on the origin of the app, never in the frame of the screen. The build
 * step (`scripts/build-screen-runtime.mjs`) bundles this file with `esbuild-wasm`
 * 0.28.1 into `public/studio/screen/compile-worker.js`, and the client of
 * `screenCompile.ts` starts it only when a code block mounts. The compiler and its
 * wasm load on the first job, so a page with no screen never downloads them.
 *
 * The policy is `compileWithEsbuild` of `screenCompile.ts`, the same function
 * that the node tests run. This file only wires the wasm and the messages.
 * It touches no storage: the cache lives in the page, in memory (D1).
 *
 * L1a fix round (P2-1, P2-2). When the compiler has loaded and started, the
 * worker posts `{ ready: true }` once, so the 10 s limit of a compile starts
 * there and not at the download of the wasm. A load that fails is not kept: the
 * next job loads again, and each job of the failed load gets
 * `compiler_unavailable`, which the viewer can try again.
 */
import {
  SCREEN_ASSET_BASE,
  SCREEN_ENTRY,
  SCREEN_TAILWIND_GLOBAL,
  SCREEN_TAILWIND_LIB,
  codeError,
  compileWithEsbuild,
  type EsbuildApi,
  type TailwindApi,
  type WorkerAnswer,
  type WorkerReady,
  type WorkerRequest,
} from "./screenCompile";

interface WorkerScope {
  onmessage: ((ev: { data: unknown }) => void) | null;
  postMessage(message: unknown): void;
  /** A classic worker reads a script of its origin with this. */
  importScripts(...urls: string[]): void;
}

const scope = self as unknown as WorkerScope;

let compiler: Promise<EsbuildApi> | null = null;
/** The Tailwind of the classes of a screen (STU-CF-R1): `compile()` of the package, over the theme asset. */
let tailwind: Promise<{ api: TailwindApi; themeCss: string; kitClasses?: ReadonlySet<string> } | undefined> | null = null;

/**
 * STU-LAND review of PR 4156. The `compile()` of Tailwind, from its own asset (`SCREEN_TAILWIND_LIB`). The worker
 * bundle holds no copy of Tailwind, so an org off the code-first fact never downloads it. Throws when the asset
 * does not load.
 */
function tailwindLib(): TailwindApi {
  const g = scope as unknown as Record<string, unknown>;
  if (!g[SCREEN_TAILWIND_GLOBAL]) scope.importScripts(`${SCREEN_ASSET_BASE}/${SCREEN_TAILWIND_LIB}`);
  const api = g[SCREEN_TAILWIND_GLOBAL] as Partial<TailwindApi> | undefined;
  if (!api || typeof api.compile !== "function") throw new Error(`${SCREEN_TAILWIND_LIB} gave no compile().`);
  return api as TailwindApi;
}

function loadTailwind(): Promise<{ api: TailwindApi; themeCss: string; kitClasses?: ReadonlySet<string> } | undefined> {
  tailwind ??= (async () => {
    try {
      // `importScripts` runs first and blocks. A throw lands in the catch below.
      const api = tailwindLib();
      const [res, kitRes] = await Promise.all([
        fetch(`${SCREEN_ASSET_BASE}/screen-tailwind.css`, { credentials: "same-origin" }),
        fetch(`${SCREEN_ASSET_BASE}/kit-classes.json`, { credentials: "same-origin" }).catch(() => null),
      ]);
      if (!res.ok) return undefined;
      // STU-CF-R3: the classes of the kit stylesheet. Without the list the screen compiles as before.
      let kitClasses: Set<string> | undefined;
      try {
        if (!kitRes || !kitRes.ok) throw new Error("no list");
        const list: unknown = await kitRes.json();
        if (!Array.isArray(list)) throw new Error("not a list");
        kitClasses = new Set(list.filter((c): c is string => typeof c === "string"));
      } catch {
        console.warn("The list of kit classes (kit-classes.json) did not load, so the screen CSS may repeat a kit class.");
      }
      return { api, themeCss: await res.text(), kitClasses };
    } catch (err) {
      // A screen with no CSS of its own still draws. The next job tries again. The warning names the cause,
      // so a missing asset is never silent.
      console.warn(`The CSS of the screen's own classes did not load: ${err instanceof Error ? err.message : String(err)}`);
      tailwind = null;
      return undefined;
    }
  })();
  return tailwind;
}
let announced = false;

function load(): Promise<EsbuildApi> {
  if (compiler) return compiler;
  const p = (async () => {
    const esbuild = await import("esbuild-wasm");
    await esbuild.initialize({ wasmURL: `${SCREEN_ASSET_BASE}/esbuild.wasm`, worker: false });
    return esbuild as unknown as EsbuildApi;
  })();
  compiler = p;
  // Registered before the job's own handlers, so `ready` goes before the first answer.
  p.then(
    () => {
      if (announced) return;
      announced = true;
      scope.postMessage({ ready: true } satisfies WorkerReady);
    },
    () => {
      // Never keep a failed load: the next job tries again.
      if (compiler === p) compiler = null;
    },
  );
  return p;
}

scope.onmessage = (ev) => {
  const req = ev.data as WorkerRequest | null;
  if (!req || typeof req.id !== "number" || !req.files || typeof req.files !== "object") return;
  const answer = (a: WorkerAnswer) => scope.postMessage(a);
  // G16b-2: a draft screen names its entry. An old client names none and gets index.tsx.
  const entry = typeof req.entry === "string" && req.entry ? req.entry : SCREEN_ENTRY;
  load().then(
    async (esbuild) => {
      // STU-LAND (task 5554): the CSS assets and the curated libraries are for a code-first org. Off, the worker
      // reads no CSS asset and keeps main's import rule.
      const codeFirst = req.codeFirst === true;
      // MAPS-1a D3: the `studio_maps` fact opens the two map imports, with the code-first fact only.
      const maps = codeFirst && req.maps === true;
      const tw = codeFirst ? await loadTailwind() : undefined;
      return compileWithEsbuild(esbuild, req.files, entry, tw, codeFirst, maps).then((r) => answer({ id: req.id, ...r }));
    },
    (err: unknown) =>
      answer({
        id: req.id,
        ok: false,
        error: codeError("compiler_unavailable", [
          { file: entry, line: 1, column: 1, text: `The compiler did not load: ${err instanceof Error ? err.message : String(err)}` },
        ]),
      }),
  );
};
