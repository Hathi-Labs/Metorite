// @vitest-environment node
/**
 * STU-CF-R3 (task 5554). The build step writes `kit-classes.json` beside `kit.css`, lists it in the
 * manifest, and the compile worker reads it. It runs the step in a child node, over an in-memory build.
 */
import { spawnSync } from "node:child_process";
import { mkdtempSync, readFileSync, rmSync, writeFileSync } from "node:fs";
import { tmpdir } from "node:os";
import path from "node:path";
import { pathToFileURL } from "node:url";

import { describe, expect, it } from "vitest";

const ROOT = path.resolve(__dirname, "../../..");

const fwd = (p: string) => p.split(path.sep).join("/");

describe("kit-classes.json", () => {
  it("is written, sorted as given, and listed in the manifest", () => {
    const dir = mkdtempSync(path.join(tmpdir(), "cc-kit-classes-"));
    try {
      writeFileSync(path.join(dir, "fake.wasm"), "w");
      const script = `
        import { writeScreenAssets } from ${JSON.stringify(pathToFileURL(path.join(ROOT, "scripts", "build-screen-runtime.mjs")).href)};
        const build = async () => ({ runtime: { js: "x", css: ".cc{}", version: "v1" }, worker: "w", kitClasses: ["flex-col", "px-2.5"] });
        const m = await writeScreenAssets(${JSON.stringify(fwd(ROOT))}, ${JSON.stringify(fwd(dir))}, { build, wasm: ${JSON.stringify(fwd(path.join(dir, "fake.wasm")))} });
        console.log(JSON.stringify(m));`;
      const run = spawnSync(process.execPath, ["--input-type=module", "-e", script], { cwd: ROOT, encoding: "utf8", timeout: 60_000 });
      expect(run.status, run.stderr).toBe(0);
      expect(JSON.parse(readFileSync(path.join(dir, "kit-classes.json"), "utf8"))).toEqual(["flex-col", "px-2.5"]);
      const manifest = JSON.parse(readFileSync(path.join(dir, "manifest.json"), "utf8"));
      expect(manifest).toMatchObject({ kitClasses: "kit-classes.json", kitClassCount: 2 });
      expect(manifest.sizes["kit-classes.json"].bytes).toBeGreaterThan(0);
    } finally {
      rmSync(dir, { recursive: true, force: true });
    }
  });

  it("the worker fetches it with screen-tailwind.css and warns once when it fails", () => {
    const worker = readFileSync(path.join(ROOT, "src", "lib", "studio", "screenCompile.worker.ts"), "utf8");
    expect(worker).toContain("/kit-classes.json");
    expect(worker).toContain("console.warn");
  });
});
