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
//   - put a dark library in `vendors` of the JSON -> "screen_imports.json holds the policy" (MAPS-4, task 6252).
//   - drop `types/maps.d.ts` from `kitFiles`, or rename a prop of `MapView` -> "the map types ..." and "the map example ...".
//   - break `outsideKit/screenCheck.ts` -> "the bundled check compiles a folder".
import { spawnSync } from "node:child_process";
import { mkdirSync, mkdtempSync, readdirSync, rmSync, writeFileSync } from "node:fs";
import os from "node:os";
import path from "node:path";

import ts from "typescript";
import { describe, expect, it } from "vitest";

import { kitFiles, staleFiles } from "../../../../scripts/build-studio-kit.mjs";
import { LIBRARY_HINT } from "../libraryHints";
import { COMPILER_VERSION, SCREEN_ALLOWED_IMPORTS, SCREEN_VENDOR_IMPORTS, resolveScreenImport } from "../screenCompile";

const APP = path.resolve(__dirname, "../../../..");
const PLAYBOOK = path.resolve(APP, "../../packages/acb_playbook/acb_playbook");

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
    // STU-MAPS MAPS-4: a dark entry goes to `dark_vendors` with its fact, never to `vendors`. So a reader that does not
    // ask the fact never opens it. Mutation: drop the `!v.dark` filter of `screenImports` -> red.
    const open = SCREEN_VENDOR_IMPORTS.filter((v) => !v.dark);
    expect(open.length).toBe(SCREEN_VENDOR_IMPORTS.length - 2);
    // STU-LIB-2: each row holds the one line of use of `libraryHints.ts` too.
    expect(json.vendors).toEqual(
      open.map((v) => ({ spec: v.spec, version: v.version, needs: [...v.needs], use: LIBRARY_HINT[v.spec] })),
    );
    expect(json.dark_vendors).toEqual([
      { spec: "maplibre-gl", version: "6.22.0", needs: [], dark: "maps" },
      { spec: "@cc/ui/maps", version: "kit", needs: ["maplibre-gl"], dark: "maps", source: "kit" },
    ]);
    // The map source of the repo is no package, so only the engine gets a pin, apart from the open libraries.
    expect(json.kit.darkDevDependencies).toEqual({ maps: { "maplibre-gl": "6.22.0" } });
    expect(json.compiler).toBe(COMPILER_VERSION);
    const dev = json.kit.devDependencies;
    for (const v of open) expect(dev[v.spec.split("/").slice(0, v.spec.startsWith("@") ? 2 : 1).join("/")]).toBe(v.version);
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

  it("the map types hold MapView, the route parts and the lane of window.cc (MAPS-4)", () => {
    const maps = files["types/maps.d.ts"];
    for (const name of ["MapView", "useRoute", "RouteSummary", "formatDistance", "formatDuration", "decodeLine"]) {
      expect(maps).toMatch(new RegExp(`export declare (function|const) ${name}\\b`));
    }
    expect(maps).toMatch(/^export default MapView;$/m);
    expect(maps).not.toMatch(/import\("|from "maplibre-gl"/);
    const cc = files["types/cc.d.ts"];
    expect(cc).toMatch(/interface ScreenSdk \{[\s\S]*\n\s+maps\?: MapLane;/);
    expect(cc).toMatch(/interface MapLane \{\n\s+tile\(request: MapRequest\)[^\n]*\n\s+openCredit\(name: string\)[^\n]*\n\s+route\?\(request: RouteRequest\)/);
    // The door of the kit gets no route: a screen asks `cc.maps.route`, and the page around it asks its own door.
    expect(cc.slice(cc.indexOf("    door: {"), cc.indexOf("    me?:"))).not.toMatch(/route/i);
  });

  it("the map example and the mock type-check against the kit, as `tsc -p .` of the zip does (MAPS-4)", () => {
    const kit = path.join(PLAYBOOK, "studio_kit");
    const example = path.join(PLAYBOOK, "studio_examples/site-routes/screens/routes");
    const program = ts.createProgram(
      [...["types/cc.d.ts", "types/ui-kit.d.ts", "types/maps.d.ts", "mock/door.ts"].map((p) => path.join(kit, p)),
        ...readdirSync(example).map((n) => path.join(example, n))],
      {
        strict: true, noEmit: true, skipLibCheck: false, jsx: ts.JsxEmit.ReactJSX, resolveJsonModule: true,
        target: ts.ScriptTarget.ES2022, module: ts.ModuleKind.ESNext, moduleResolution: ts.ModuleResolutionKind.Bundler,
        lib: ["lib.dom.d.ts", "lib.es2022.d.ts"], baseUrl: APP, types: [],
        paths: {
          "@cc/ui/blocks": [path.join(kit, "types/ui-kit.d.ts")],
          "@cc/ui/maps": [path.join(kit, "types/maps.d.ts")],
          react: ["./node_modules/@types/react/index.d.ts"],
          "react/jsx-runtime": ["./node_modules/@types/react/jsx-runtime.d.ts"],
        },
      },
    );
    const problems = ts.getPreEmitDiagnostics(program).filter((d) => d.file && path.resolve(d.file.fileName).startsWith(PLAYBOOK))
      .map((d) => `${path.relative(PLAYBOOK, d.file!.fileName)}: ${ts.flattenDiagnosticMessageText(d.messageText, "\n")}`);
    expect(problems).toEqual([]);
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
