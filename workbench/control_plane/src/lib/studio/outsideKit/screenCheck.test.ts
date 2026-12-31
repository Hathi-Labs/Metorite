// The screen compile of the outside kit (STU-STORE-3, task 5574).
//
// `screenCheck.ts` compiles each screen of an app folder with the policy of the Studio compile
// (`compileWithEsbuild`), over node esbuild. The kit file `check/screen-compile.mjs` is its bundle.
//
// Mutations, each turns a case red:
//   - map no `pages/` path to `screens/` -> "finds each screen of pages/".
//   - drop the folder base of a problem -> "names the folder path, the line and the column".
//   - allow each bare import in `resolveScreenImport` -> "refuses an import outside the list".
//   - pass allowVendors true with no stamp -> "off the code-first fact, refuses a library" (PR 4172 P1-2).
//   - drop the maps argument of `runScreenCheck` -> "a MapView screen passes only with the map stamp" (MAPS-4).
//   - each case of tests/fixtures/studio_screen_import_parity.json -> "esbuild refuses what the fixture says"
//     (PR 4172 P2-1). test_studio_screen_imports.py holds the gateway check to the same rows.
import { cpSync, mkdtempSync, mkdirSync, readFileSync, rmSync, writeFileSync } from "node:fs";
import os from "node:os";
import path from "node:path";

import * as esbuild from "esbuild";
import { describe, expect, it } from "vitest";

import { compileWithEsbuild, resolveScreenImport } from "../screenCompile";
import {
  checkFolderScreens, folderScreenPath, KIT_STAMP, NO_STAMP_LINE, readKitMaps, readKitStamp, runScreenCheck, storedScreenPath,
} from "./screenCheck";

const node = esbuild as unknown as Parameters<typeof compileWithEsbuild>[0];
const OK = 'import { useState } from "react";\nimport { Button } from "@cc/ui/blocks";\nimport { format } from "date-fns";\n' +
  'export default function Screen() { const [n] = useState(0); return <Button>{format(n, "PP")}</Button>; }\n';

// PR 4172 review P2-1: the rows that the gateway import check must agree with. `refused` is what esbuild refuses.
type ParityCase = { name: string; files: Record<string, string>; refused: [string, number, string | null][]; code_first?: boolean; maps?: boolean };
const PARITY = (JSON.parse(
  readFileSync(path.resolve(__dirname, "../../../../../../tests/fixtures/studio_screen_import_parity.json"), "utf-8"),
) as { cases: ParityCase[] }).cases;

/** `[folder path, line, spec]` of a problem line. The spec is null for a computed import. */
function refusedOf(line: string): [string, number, string | null] {
  const m = /^(.+?):(\d+):\d+ (.*)$/.exec(line);
  if (!m) throw new Error(`not a problem line: ${line}`);
  const spec = m[3].startsWith("A screen may not import a computed name") ? null : m[3].split('"')[1];
  return [m[1], Number(m[2]), spec];
}

describe("the parity of the gateway import check with esbuild", () => {
  it("has the two gaps of the review", () => {
    expect(PARITY.map((c) => c.name)).toEqual(expect.arrayContaining([
      "a stray backtick in JSX text hides no later require (review P2-1, fixed)",
      "a JSX text line that starts with an import (review P2-1, pinned)",
    ]));
  });
  for (const c of PARITY) {
    it(`esbuild refuses what the fixture says: ${c.name}`, async () => {
      const folder = Object.fromEntries(Object.entries(c.files).map(([p, t]) => [folderScreenPath(p), t]));
      const out = await checkFolderScreens(node, folder, c.code_first ?? true, c.maps ?? false);
      expect(out.lines.map(refusedOf)).toEqual(c.refused);
    });
  }
});

describe("the screen compile of the outside kit", () => {
  it("maps the folder paths to the stored paths and back", () => {
    expect(storedScreenPath("pages/visits/index.tsx")).toBe("screens/visits/index.tsx");
    expect(storedScreenPath("pages/visits.page.json")).toBeNull();
    expect(storedScreenPath("logic/tax/main.ts")).toBeNull();
    expect(folderScreenPath("screens/visits/part.ts")).toBe("pages/visits/part.ts");
  });

  it("finds each screen of pages/ and compiles a good one", async () => {
    const out = await checkFolderScreens(node, { "pages/visits/index.tsx": OK, "pages/home.page.json": "{}", "notes/readme.md": "" }, true);
    expect(out).toEqual({ screens: ["pages/visits/index.tsx"], lines: [] });
  });

  it("refuses an import outside the list, and names the folder path, the line and the column", async () => {
    const src = 'import { useState } from "react";\nimport pad from "left-pad";\nexport default () => pad;\n';
    const out = await checkFolderScreens(node, { "pages/visits/index.tsx": src }, true);
    const why = resolveScreenImport("left-pad", "index.tsx", { "index.tsx": "" });
    expect(why.kind).toBe("refused");
    expect(out.lines).toEqual([`pages/visits/index.tsx:2:17 ${(why as { why: string }).why}`]);
  });

  it("refuses a relative import that leaves the folder of the screen", async () => {
    const out = await checkFolderScreens(node, {
      "pages/visits/index.tsx": 'import x from "../shared/x";\nexport default () => x;\n',
      "pages/shared/x.ts": "export default 1;\n",
    }, true);
    expect(out.lines).toEqual(['pages/visits/index.tsx:1:15 The file "../shared/x" is not a file of this screen.']);
  });

  it("names a second file of the screen by its folder path", async () => {
    const out = await checkFolderScreens(node, {
      "pages/visits/index.tsx": 'import part from "./part";\nexport default () => part;\n',
      "pages/visits/part.ts": "const name = \"left-pad\";\nexport default import(name);\n",
    }, true);
    expect(out.lines).toHaveLength(1);
    expect(out.lines[0]).toMatch(/^pages\/visits\/part\.ts:2:\d+ A screen may not import a computed name\./);
  });

  it("off the code-first fact, refuses a library with the words of main (PR 4172 P1-2)", async () => {
    const out = await checkFolderScreens(node, { "pages/visits/index.tsx": OK }, false);
    const why = resolveScreenImport("date-fns", "index.tsx", { "index.tsx": "" }, false);
    expect(why).toEqual({
      kind: "refused",
      why: 'A screen may not import "date-fns". A screen imports a file of its own, react, react/jsx-runtime, react-dom/client or @cc/ui/blocks.',
    });
    expect(out.lines).toEqual([`pages/visits/index.tsx:3:24 ${(why as { why: string }).why}`]);
  });

  it("reads the stamp of kit.json, and a missing or bad stamp reads as off", async () => {
    const root = mkdtempSync(path.join(os.tmpdir(), "kit-stamp-"));
    try {
      expect(readKitStamp(root)).toBeNull();
      writeFileSync(path.join(root, KIT_STAMP), "{ not json");
      expect(readKitStamp(root)).toBeNull();
      writeFileSync(path.join(root, KIT_STAMP), '{"codeFirst": "yes"}');
      expect(readKitStamp(root)).toBeNull();
      writeFileSync(path.join(root, KIT_STAMP), '{"codeFirst": false}');
      expect(readKitStamp(root)).toBe(false);
      mkdirSync(path.join(root, "pages", "visits"), { recursive: true });
      writeFileSync(path.join(root, "pages", "visits", "index.tsx"), OK);
      const lines: string[] = [];
      expect(await runScreenCheck(node, root, (l) => lines.push(l))).toBe(1);
      expect(lines[0]).toMatch(/^pages\/visits\/index\.tsx:3:24 A screen may not import "date-fns"\. .*react-dom\/client or @cc\/ui\/blocks\.$/);
      writeFileSync(path.join(root, KIT_STAMP), '{"codeFirst": true}');
      lines.length = 0;
      expect(await runScreenCheck(node, root, (l) => lines.push(l))).toBe(0);
      expect(lines.slice(0, -2)).toEqual(["1 screen compiled: pages/visits/index.tsx."]);
      rmSync(path.join(root, KIT_STAMP));
      lines.length = 0;
      expect(await runScreenCheck(node, root, (l) => lines.push(l))).toBe(1);
      expect(lines[0]).toBe(NO_STAMP_LINE);
    } finally {
      rmSync(root, { recursive: true, force: true });
    }
  });

  it("a MapView screen passes only with the map stamp of the org (MAPS-4, task 6252)", async () => {
    const example = path.resolve(__dirname, "../../../../../../packages/acb_playbook/acb_playbook/studio_examples/site-routes/screens/routes");
    const root = mkdtempSync(path.join(os.tmpdir(), "kit-maps-"));
    try {
      cpSync(example, path.join(root, "pages", "routes"), { recursive: true });
      const run = async (stamp: string) => {
        writeFileSync(path.join(root, KIT_STAMP), stamp);
        const lines: string[] = [];
        const code = await runScreenCheck(node, root, (l) => lines.push(l));
        // The last two lines are the code size (STU-CAP-4, `codeSize.test.ts`).
        return { code, lines: lines.slice(0, -2) };
      };
      expect(await run('{"codeFirst": true, "maps": true}')).toEqual({ code: 0, lines: ["1 screen compiled: pages/routes/index.tsx."] });
      // Off, missing, not a boolean, or with no code first: the import is refused, and the words name no map library.
      for (const stamp of ['{"codeFirst": true, "maps": false}', '{"codeFirst": true}', '{"codeFirst": true, "maps": "yes"}', '{"codeFirst": false, "maps": true}']) {
        const off = await run(stamp);
        expect(off.code, stamp).toBe(1);
        expect(off.lines[0], stamp).toMatch(/^pages\/routes\/index\.tsx:\d+:\d+ A screen may not import "@cc\/ui\/maps"\./);
        expect(off.lines[0].slice(off.lines[0].indexOf(" A screen imports")), stamp).not.toContain("maplibre-gl");
      }
      expect(readKitMaps(path.join(root, "nowhere"))).toBe(false);
      // A map script from a URL is refused with the fact too.
      writeFileSync(path.join(root, "pages", "routes", "trip.ts"), 'import "https://unpkg.com/leaflet@1.9.4/dist/leaflet.js";\nexport const endsOf = () => [];\nexport const nextPick = () => [];\n');
      const url = await run('{"codeFirst": true, "maps": true}');
      expect(url.lines[0]).toMatch(/^pages\/routes\/trip\.ts:1:8 A screen may not import "https:\/\/unpkg\.com/);
    } finally {
      rmSync(root, { recursive: true, force: true });
    }
  });

  it("runs over a folder on disk, and answers 1 for a problem", async () => {
    const root = mkdtempSync(path.join(os.tmpdir(), "kit-check-"));
    try {
      writeFileSync(path.join(root, KIT_STAMP), '{"codeFirst": true}');
      const lines: string[] = [];
      expect(await runScreenCheck(node, root, (l) => lines.push(l))).toBe(0);
      expect(lines.slice(0, -2)).toEqual(["No screen to compile. A screen is the file pages/<name>/index.tsx."]);
      mkdirSync(path.join(root, "pages", "visits"), { recursive: true });
      writeFileSync(path.join(root, "pages", "visits", "index.tsx"), OK);
      lines.length = 0;
      expect(await runScreenCheck(node, root, (l) => lines.push(l))).toBe(0);
      expect(lines.slice(0, -2)).toEqual(["1 screen compiled: pages/visits/index.tsx."]);
      writeFileSync(path.join(root, "pages", "visits", "index.tsx"), 'import "left-pad";\nexport default () => null;\n');
      lines.length = 0;
      expect(await runScreenCheck(node, root, (l) => lines.push(l))).toBe(1);
      expect(lines[0]).toMatch(/^pages\/visits\/index\.tsx:1:8 A screen may not import "left-pad"\./);
      expect(lines[1]).toBe("1 problem. 1 screen checked.");
    } finally {
      rmSync(root, { recursive: true, force: true });
    }
  });
}, 60_000);
