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
import { mkdtempSync, mkdirSync, rmSync, writeFileSync } from "node:fs";
import os from "node:os";
import path from "node:path";

import * as esbuild from "esbuild";
import { describe, expect, it } from "vitest";

import { compileWithEsbuild, resolveScreenImport } from "../screenCompile";
import {
  checkFolderScreens, folderScreenPath, KIT_STAMP, NO_STAMP_LINE, readKitStamp, runScreenCheck, storedScreenPath,
} from "./screenCheck";

const node = esbuild as unknown as Parameters<typeof compileWithEsbuild>[0];
const OK = 'import { useState } from "react";\nimport { Button } from "@cc/ui/blocks";\nimport { format } from "date-fns";\n' +
  'export default function Screen() { const [n] = useState(0); return <Button>{format(n, "PP")}</Button>; }\n';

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
      expect(lines).toEqual(["1 screen compiled: pages/visits/index.tsx."]);
      rmSync(path.join(root, KIT_STAMP));
      lines.length = 0;
      expect(await runScreenCheck(node, root, (l) => lines.push(l))).toBe(1);
      expect(lines[0]).toBe(NO_STAMP_LINE);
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
      expect(lines).toEqual(["No screen to compile. A screen is the file pages/<name>/index.tsx."]);
      mkdirSync(path.join(root, "pages", "visits"), { recursive: true });
      writeFileSync(path.join(root, "pages", "visits", "index.tsx"), OK);
      lines.length = 0;
      expect(await runScreenCheck(node, root, (l) => lines.push(l))).toBe(0);
      expect(lines).toEqual(["1 screen compiled: pages/visits/index.tsx."]);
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
