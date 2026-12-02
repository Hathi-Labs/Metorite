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
 */
import { SCREEN_ASSET_BASE, codeError, compileWithEsbuild, type EsbuildApi, type WorkerAnswer, type WorkerRequest } from "./screenCompile";

interface WorkerScope {
  onmessage: ((ev: { data: unknown }) => void) | null;
  postMessage(message: unknown): void;
}

const scope = self as unknown as WorkerScope;

let compiler: Promise<EsbuildApi> | null = null;

function load(): Promise<EsbuildApi> {
  compiler ??= (async () => {
    const esbuild = await import("esbuild-wasm");
    await esbuild.initialize({ wasmURL: `${SCREEN_ASSET_BASE}/esbuild.wasm`, worker: false });
    return esbuild as unknown as EsbuildApi;
  })();
  return compiler;
}

scope.onmessage = (ev) => {
  const req = ev.data as WorkerRequest | null;
  if (!req || typeof req.id !== "number" || !req.files || typeof req.files !== "object") return;
  load()
    .then((esbuild) => compileWithEsbuild(esbuild, req.files))
    .then(
      (r) => scope.postMessage({ id: req.id, ...r } satisfies WorkerAnswer),
      (err: unknown) =>
        scope.postMessage({
          id: req.id,
          ok: false,
          error: codeError("compile_failed", [{ file: "index.tsx", line: 1, column: 1, text: err instanceof Error ? err.message : String(err) }]),
        } satisfies WorkerAnswer),
    );
};
