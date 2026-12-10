/**
 * The build step of the screen runtime (L1a D3, task 4785):
 * `scripts/build-screen-runtime.mjs`.
 *
 * `npm run build` and `npm run dev` run it first with `--if-flag`. The deploy
 * runs `npm run build`, so while `NEXT_PUBLIC_STUDIO_CODE_SCREENS` is off the
 * step must do nothing. With the flag on it must swap the new folder in whole,
 * or leave the old one as it was.
 *
 * Mutations, each turns a named case red:
 *   - drop the `flagOn` check in `main` -> "flag off: exits 0 at once and touches no file".
 *   - make `flagOn` accept any value -> "only the value 1 is on".
 *   - write straight into `out` in `swapInto` -> "a failure leaves the old folder as it was".
 *   - drop the `rmSync(tmp)` of the failure path -> "a failure leaves the old folder as it was".
 *   - drop `loadEnvConfig` -> "reads the flag from the env files of the app".
 */
import { spawnSync } from "node:child_process";
import { existsSync, mkdirSync, mkdtempSync, readdirSync, readFileSync, rmSync, statSync, writeFileSync } from "node:fs";
import { tmpdir } from "node:os";
import path from "node:path";

import { afterEach, describe, expect, it } from "vitest";

import { FLAG, flagOn, main } from "../../../scripts/build-screen-runtime.mjs";

const ROOT = path.resolve(__dirname, "../../..");
const SCRIPT = path.join(ROOT, "scripts", "build-screen-runtime.mjs");
const STUDIO = path.join(ROOT, "public", "studio");

const temps: string[] = [];
function temp(): string {
  const d = mkdtempSync(path.join(tmpdir(), "cc-screen-test-"));
  temps.push(d);
  return d;
}
afterEach(() => {
  for (const d of temps.splice(0)) rmSync(d, { recursive: true, force: true });
});

/** A build in memory, so a test does not wait the 28 s of the real one. */
const fakeBuild = async () => ({
  runtime: { js: "window.__ccScreen = {};\n", css: ".cc{}\n", mainCss: ".main{}\n", version: "test-1" },
  worker: "self.onmessage = () => {};\n",
});

/** Each name and its time under `public/studio`, to prove that nothing moved. */
function snapshot(dir: string): string[] {
  if (!existsSync(dir)) return ["<none>"];
  return readdirSync(dir, { recursive: true, withFileTypes: true })
    .map((e) => path.join(e.parentPath, e.name))
    .map((p) => `${path.relative(dir, p)} ${statSync(p).mtimeMs}`)
    .sort();
}

describe("the flag gates the build step", () => {
  it("flag off: exits 0 at once and touches no file", async () => {
    const before = snapshot(STUDIO);
    const started = Date.now();
    const run = spawnSync(process.execPath, [SCRIPT, "--if-flag"], {
      cwd: ROOT,
      encoding: "utf8",
      env: { ...process.env, [FLAG]: "0" },
      timeout: 60_000,
    });
    expect(run.status, run.stderr).toBe(0);
    expect(run.stdout).toMatch(/is off, so no build/);
    expect(run.stdout.trim().split("\n")).toHaveLength(1);
    // The real build takes about 28 s. A skip takes well under 5 s.
    expect(Date.now() - started).toBeLessThan(5_000);
    expect(snapshot(STUDIO)).toEqual(before);

    const out = path.join(temp(), "studio", "screen");
    await expect(main(["--if-flag"], {}, { out, loadEnv: false, build: fakeBuild })).resolves.toBeNull();
    expect(existsSync(path.dirname(out))).toBe(false);
  }, 60_000);

  it("only the value 1 is on, as each public flag of the app", () => {
    expect(flagOn({ [FLAG]: "1" })).toBe(true);
    for (const v of [undefined, "", "0", "true", "on", "yes", " 1"]) expect(flagOn({ [FLAG]: v }), String(v)).toBe(false);
  });

  it("reads the flag from the env files of the app, as next build reads them", async () => {
    const root = temp();
    // vitest sets NODE_ENV=test, and then Next skips the local file. `.env` loads in each mode.
    writeFileSync(path.join(root, ".env"), `${FLAG}=1\n`);
    const out = path.join(root, "public", "studio", "screen");
    const saved = process.env[FLAG];
    delete process.env[FLAG];
    try {
      const built = main(["--if-flag"], process.env, {
        root,
        out,
        build: async () => {
          throw new Error("the flag read as on");
        },
      });
      await expect(built).rejects.toThrow("the flag read as on");
    } finally {
      if (saved === undefined) delete process.env[FLAG];
      else process.env[FLAG] = saved;
    }
  });
});

describe("the asset swap", () => {
  it("flag on: the assets appear with the manifest, and no temp folder stays", async () => {
    const parent = temp();
    const out = path.join(parent, "screen");
    const wasm = path.join(parent, "fake.wasm");
    writeFileSync(wasm, Buffer.from([0, 97, 115, 109]));
    const manifest = await main(["--if-flag"], { [FLAG]: "1" }, { out, loadEnv: false, build: fakeBuild, wasm });
    expect(readdirSync(out).sort()).toEqual(["compile-worker.js", "esbuild.wasm", "fixture.json", "kit-classes.json", "kit-main.css", "kit.css", "manifest.json", "runtime.js", "screen-tailwind.css", "screen-tailwind.js", "vendor"]);
    const onDisk = JSON.parse(readFileSync(path.join(out, "manifest.json"), "utf8"));
    expect(onDisk).toEqual(manifest);
    // STU-LAND review P0b of PR 4156: main's sheet, for an org off the code-first fact.
    expect(onDisk).toMatchObject({ version: "test-1", runtime: "runtime.js", css: "kit.css", mainCss: "kit-main.css" });
    expect(readFileSync(path.join(out, "kit-main.css"), "utf8")).toBe(".main{}\n");
    expect(onDisk.sizes["esbuild.wasm"].bytes).toBe(4);
    expect(readdirSync(parent).sort()).toEqual(["fake.wasm", "screen"]);
  });

  it("a second build replaces the old folder whole", async () => {
    const parent = temp();
    const out = path.join(parent, "screen");
    mkdirSync(out);
    writeFileSync(path.join(out, "stale.js"), "old");
    const wasm = path.join(parent, "fake.wasm");
    writeFileSync(wasm, "w");
    await main([], {}, { out, loadEnv: false, build: fakeBuild, wasm });
    expect(existsSync(path.join(out, "stale.js"))).toBe(false);
    expect(existsSync(path.join(out, "manifest.json"))).toBe(true);
    expect(readdirSync(parent).sort()).toEqual(["fake.wasm", "screen"]);
  });

  it("a failure leaves the old folder as it was, and removes its temp folder", async () => {
    for (const [name, opts] of [
      ["the build throws", { build: async () => { throw new Error("esbuild failed"); } }],
      ["a write fails half way", { build: fakeBuild, wasm: "/no/such/esbuild.wasm" }],
    ] as const) {
      const parent = temp();
      const out = path.join(parent, "screen");
      mkdirSync(out);
      writeFileSync(path.join(out, "runtime.js"), "the running runtime");
      const before = snapshot(out);
      await expect(main(["--if-flag"], { [FLAG]: "1" }, { out, loadEnv: false, ...opts }), name).rejects.toThrow();
      expect(snapshot(out), name).toEqual(before);
      expect(readFileSync(path.join(out, "runtime.js"), "utf8"), name).toBe("the running runtime");
      expect(readdirSync(parent), name).toEqual(["screen"]);
    }
  });
});
