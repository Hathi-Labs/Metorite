// The made files of the outside kit equal a fresh build (ONE-6, task 5278).
//
// `scripts/build-studio-kit.mjs` makes `types/cc.d.ts`, `types/ui-kit.d.ts` and `mock/door.ts` in
// `packages/acb_playbook/acb_playbook/studio_kit/` from the source of this app. A hand edit of a
// made file, or a change of the kit source with no new build, turns this test red.
//
// Mutations, each turns a case red:
//   - add an export to `lib/artifactUiBlocks.ts` and do not run the script -> "equal a fresh build".
//   - drop `Icon` from the kit -> "the UI kit types hold each block".
//   - add a library to `SCREEN_VENDOR_IMPORTS` and do not run the script -> "equal a fresh build" and
//     "screen_imports.json holds the policy" (STU-STORE-3, task 5574).
//   - break `outsideKit/screenCheck.ts` -> "the bundled check compiles a folder".
import { spawnSync } from "node:child_process";
import { mkdirSync, mkdtempSync, rmSync, writeFileSync } from "node:fs";
import os from "node:os";
import path from "node:path";

import { describe, expect, it } from "vitest";

import { kitFiles, staleFiles } from "../../../../scripts/build-studio-kit.mjs";
import { COMPILER_VERSION, SCREEN_ALLOWED_IMPORTS, SCREEN_VENDOR_IMPORTS, resolveScreenImport } from "../screenCompile";

const APP = path.resolve(__dirname, "../../../..");

describe("the made files of the outside kit", () => {
  const files = kitFiles();

  it("equal a fresh build. Run: node scripts/build-studio-kit.mjs", () => {
    expect(staleFiles(files)).toEqual([]);
  });

  it("the UI kit types hold each block and the door", () => {
    const ui = files["types/ui-kit.d.ts"];
    for (const name of ["StudioTable", "StudioBoard", "StudioForm", "StudioDetail", "StudioStat", "Tabs", "Button", "Icon", "useToast"]) {
      expect(ui).toMatch(new RegExp(`export declare (function|const) ${name}\\b`));
    }
    expect(ui).toMatch(/export interface StudioDataDoor\b/);
    expect(ui).not.toMatch(/import\("/);
  });

  it("the cc types declare window.cc with the door only", () => {
    const cc = files["types/cc.d.ts"];
    expect(cc).toMatch(/interface Window \{\n\s+cc: ScreenSdk;/);
    expect(cc).toMatch(/read\(source: StudioSource\)/);
    expect(cc).not.toMatch(/storage|tools|import\(/);
  });

  it("screen_imports.json holds the policy of screenCompile.ts and pins each library", () => {
    const json = JSON.parse(files["screen_imports.json"]);
    expect(json.runtime).toEqual([...SCREEN_ALLOWED_IMPORTS]);
    // STU-MAPS MAPS-1a D3 and done-when 9: a dark entry stays out, so the outside kit does not change until MAPS-4.
    // Mutation: drop the `!v.dark` filter of `screenImports` -> red.
    const open = SCREEN_VENDOR_IMPORTS.filter((v) => !v.dark);
    expect(open.length).toBe(SCREEN_VENDOR_IMPORTS.length - 2);
    expect(json.vendors).toEqual(open.map((v) => ({ spec: v.spec, version: v.version, needs: [...v.needs] })));
    expect(json.compiler).toBe(COMPILER_VERSION);
    const dev = json.kit.devDependencies;
    for (const v of open) expect(dev[v.spec]).toBe(v.version);
    for (const spec of ["maplibre-gl", "@cc/ui/maps"]) {
      expect(dev[spec], spec).toBeUndefined();
      // Done-when 11: the gateway check words a map import as the browser does for an org off the fact.
      const refusal = (json.refusals as { spec: string; text: string }[]).find((r) => r.spec === spec);
      expect(refusal?.text, spec).toBe(resolveScreenImport(spec, "index.tsx", { "index.tsx": "" }, true, false).kind === "refused"
        ? (resolveScreenImport(spec, "index.tsx", { "index.tsx": "" }, true, false) as { why: string }).why : "no refusal");
    }
    expect(dev.esbuild).toBe(COMPILER_VERSION.split("@").pop());
    expect(Object.keys(dev)).toEqual(expect.arrayContaining(["@types/three", "@types/papaparse", "@types/react", "typescript"]));
  });

  it("the bundled check compiles a folder, and prints file:line:column", () => {
    // The bundle imports node esbuild. Under node_modules of this app, it finds the one of this app.
    const dir = path.join(APP, "node_modules", ".cache", "studio-kit-check");
    const folder = mkdtempSync(path.join(os.tmpdir(), "kit-folder-"));
    try {
      mkdirSync(dir, { recursive: true });
      writeFileSync(path.join(dir, "screen-compile.mjs"), files["check/screen-compile.mjs"]);
      mkdirSync(path.join(folder, "pages", "visits"), { recursive: true });
      writeFileSync(path.join(folder, "pages", "visits", "index.tsx"), 'import { Button } from "@cc/ui/blocks";\nimport pad from "left-pad";\nexport default () => <Button>{pad}</Button>;\n');
      const run = spawnSync(process.execPath, [path.join(dir, "screen-compile.mjs")], { cwd: folder, encoding: "utf-8" });
      expect(run.status).toBe(1);
      expect(run.stdout).toMatch(/^pages\/visits\/index\.tsx:2:17 A screen may not import "left-pad"\./m);
      expect(run.stdout).toMatch(/^1 problem\. 1 screen checked\.$/m);
    } finally {
      rmSync(folder, { recursive: true, force: true });
      rmSync(dir, { recursive: true, force: true });
    }
  });
}, 120_000);
