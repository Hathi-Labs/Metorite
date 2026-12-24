// @vitest-environment node
/**
 * STU-LAND review of PR 4156. The compile worker is the download of every org that opens a custom screen.
 * Tailwind is for a code-first org only, so it is its own asset (`screen-tailwind.js`). The worker reads it
 * with `importScripts` when the fact is on, and the worker bundle holds no copy of it.
 *
 * Mutations, each turns a named case red:
 *   - put `import("tailwindcss")` back in the worker -> "the worker bundle holds no copy of Tailwind" (the build
 *     refuses it).
 *   - drop the `importScripts` of `tailwindLib` -> "the worker reads the Tailwind asset only on the fact".
 *   - drop the global of the Tailwind asset -> "the Tailwind asset gives compile() on its global".
 */
import { readFileSync } from "node:fs";
import path from "node:path";
import { runInNewContext } from "node:vm";
import { brotliCompressSync, constants } from "node:zlib";

import { describe, expect, it } from "vitest";

import { buildScreenCompileWorker, buildScreenTailwind, screenTailwindInput } from "./frameBuild";
import { SCREEN_TAILWIND_GLOBAL, SCREEN_TAILWIND_LIB, type TailwindApi } from "./screenCompile";

const ROOT = path.resolve(__dirname, "../../..");

const brotli = (text: string) => brotliCompressSync(Buffer.from(text), { params: { [constants.BROTLI_PARAM_QUALITY]: 11 } }).length;

/** A line of the Tailwind bundle. It is in each build of the package. */
const TAILWIND_MARK = "MIT License | https://tailwindcss.com";

describe("the compile worker", () => {
  it("the worker bundle holds no copy of Tailwind, and stays under 30 KB with brotli", async () => {
    const js = await buildScreenCompileWorker(ROOT);
    expect(js).not.toContain(TAILWIND_MARK);
    expect(brotli(js), `compile-worker.js is ${brotli(js)} bytes with brotli`).toBeLessThan(30_000);
  }, 120_000);

  it("the worker reads the Tailwind asset only on the fact", () => {
    const src = readFileSync(path.join(ROOT, "src", "lib", "studio", "screenCompile.worker.ts"), "utf8");
    expect(src).not.toMatch(/import\(\s*["']tailwindcss["']\s*\)/);
    expect(src).toContain("scope.importScripts(`${SCREEN_ASSET_BASE}/${SCREEN_TAILWIND_LIB}`)");
    expect(src).toContain("const tw = codeFirst ? await loadTailwind() : undefined;");
  });
});

describe("the Tailwind asset", () => {
  it("gives compile() on its global, and the compile makes the CSS of a screen class", async () => {
    const js = await buildScreenTailwind(ROOT);
    expect(js).toContain(TAILWIND_MARK);
    expect(SCREEN_TAILWIND_LIB).toBe("screen-tailwind.js");
    const self: Record<string, unknown> = {};
    runInNewContext(js, { self, console });
    const api = self[SCREEN_TAILWIND_GLOBAL] as TailwindApi;
    expect(typeof api.compile).toBe("function");
    const compiler = await api.compile(screenTailwindInput(ROOT), {
      loadStylesheet: async (id: string) => {
        throw new Error(`no file ${id}`);
      },
    });
    expect(compiler.build(["grid-cols-3"])).toMatch(/\.grid-cols-3\s*\{/);
  }, 120_000);
});
