// @vitest-environment node
/// <reference types="vite/client" />
/**
 * Task 5554 (STU-CF-EX) fence: the reference apps of the template registry
 * (`packages/acb_common/acb_common/studio_templates/<id>/`) run their own tests here, and each screen compiles
 * as Studio compiles it.
 *
 * The files live beside the template manifests, outside `src/`, so no other vitest file and no `tsc` reads them.
 * This file closes that gap:
 *
 *   1. It runs each `screens/<name>/tests/*.test.ts` of each reference app. A test file imports no test library.
 *      Its default export takes `{ test, expect }`, and vitest's `it` and `expect` fit.
 *   2. It compiles each screen with the policy of the Studio compile (`checkFolderScreens`, the check of the
 *      outside kit), on a code-first org.
 *   3. It type-checks each file of each reference app against the types of the kit (`@cc/ui/blocks`), as
 *      `npm run check` of the outside kit does: `studio_kit/types/ui-kit.d.ts`, made from `artifactUiBlocks.ts`.
 *
 * Mutations, each turns a case red: break a total in `quote.ts`; import `left-pad` in a screen; pass a number
 * where the kit takes text.
 */
import { readdirSync, readFileSync, statSync } from "node:fs";
import path from "node:path";

import * as esbuild from "esbuild";
import ts from "typescript";
import { describe, expect, it } from "vitest";

import { checkFolderScreens, folderScreenPath } from "./outsideKit/screenCheck";
import type { compileWithEsbuild } from "./screenCompile";

const APP_ROOT = path.resolve(__dirname, "../../..");
const TEMPLATES = path.resolve(APP_ROOT, "../../packages/acb_common/acb_common/studio_templates");
const KIT_TYPES = path.resolve(APP_ROOT, "../../packages/acb_playbook/acb_playbook/studio_kit/types");
const node = esbuild as unknown as Parameters<typeof compileWithEsbuild>[0];

type TestKit = { test: typeof it; expect: typeof expect };
const suites = import.meta.glob<{ default: (kit: TestKit) => void }>(
  "../../../../../packages/acb_common/acb_common/studio_templates/*/screens/*/tests/*.test.ts",
  { eager: true },
);

/** Each reference app: the folder name and its files, at their stored paths. */
function apps(): { name: string; files: Record<string, string> }[] {
  const out: { name: string; files: Record<string, string> }[] = [];
  for (const name of readdirSync(TEMPLATES).sort()) {
    const dir = path.join(TEMPLATES, name);
    if (!statSync(dir).isDirectory() || name === "store" || name.startsWith("_")) continue;
    const files: Record<string, string> = {};
    const walk = (d: string) => {
      for (const entry of readdirSync(d).sort()) {
        const full = path.join(d, entry);
        if (statSync(full).isDirectory()) walk(full);
        else files[path.relative(dir, full).split(path.sep).join("/")] = readFileSync(full, "utf8");
      }
    };
    walk(dir);
    out.push({ name, files });
  }
  return out;
}

const APPS = apps();

describe("the reference apps (task 5554)", () => {
  it("finds the reference apps and a test file in each", () => {
    expect(APPS.map((a) => a.name)).toEqual(expect.arrayContaining(["expenses", "helpdesk", "leave_planner", "purchasing", "quote_builder", "recruiting"]));
    for (const app of APPS) {
      expect(Object.keys(app.files).some((p) => /^screens\/[^/]+\/tests\/[^/]+\.test\.ts$/.test(p)), app.name).toBe(true);
    }
    expect(Object.keys(suites).length).toBeGreaterThanOrEqual(APPS.length);
  });

  for (const [file, mod] of Object.entries(suites)) {
    describe(file.split("studio_templates/")[1], () => {
      mod.default({ test: it, expect });
    });
  }

  for (const app of APPS) {
    it(`${app.name}: each screen compiles as Studio compiles it on a code-first org`, async () => {
      const folder = Object.fromEntries(Object.entries(app.files).map(([p, t]) => [folderScreenPath(p), t]));
      const out = await checkFolderScreens(node, folder, true);
      expect(out.screens.length).toBeGreaterThan(0);
      expect(out.lines).toEqual([]);
    }, 60_000);
  }

  it("each file of each reference app type-checks against the kit", () => {
    const roots = [path.join(KIT_TYPES, "cc.d.ts"), ...APPS.flatMap((app) =>
      Object.keys(app.files).filter((p) => /\.tsx?$/.test(p)).map((p) => path.join(TEMPLATES, app.name, p)))];
    const types = path.join(APP_ROOT, "node_modules/@types");
    const program = ts.createProgram(roots, {
      strict: true, noEmit: true, skipLibCheck: true, isolatedModules: true, esModuleInterop: true,
      target: ts.ScriptTarget.ES2020, module: ts.ModuleKind.ESNext, moduleResolution: ts.ModuleResolutionKind.Bundler,
      jsx: ts.JsxEmit.ReactJSX, lib: ["lib.dom.d.ts", "lib.dom.iterable.d.ts", "lib.esnext.d.ts"], resolveJsonModule: true,
      baseUrl: APP_ROOT, typeRoots: [types], types: [],
      paths: {
        "@cc/ui/blocks": [path.join(KIT_TYPES, "ui-kit.d.ts")],
        react: ["./node_modules/@types/react/index.d.ts"],
        "react/jsx-runtime": ["./node_modules/@types/react/jsx-runtime.d.ts"],
      },
    });
    const ours = (f?: ts.SourceFile) => !!f && path.resolve(f.fileName).startsWith(TEMPLATES);
    const problems = ts.getPreEmitDiagnostics(program).filter((d) => ours(d.file)).map((d) => {
      const at = d.file && d.start !== undefined ? d.file.getLineAndCharacterOfPosition(d.start) : { line: 0, character: 0 };
      return `${path.relative(TEMPLATES, d.file!.fileName)}:${at.line + 1}:${at.character + 1} ${ts.flattenDiagnosticMessageText(d.messageText, "\n")}`;
    });
    expect(problems).toEqual([]);
  }, 120_000);
});
