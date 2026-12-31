// The kit counts the code files as the server counts them (STU-CAP-4, task 7368).
//
// `tests/unit/test_studio_code_size.py` runs the same fixture through the join and the store of the server.
//
// Mutations, each turns a case red:
//   - count raw text in place of JSON text in `filesSize.ts` -> each case of the fixture with a file.
//   - leave the tests of a page out of `storedCodePath` -> "the tests of a page count".
//   - drop a name from `KIT_FOLDERS` -> "reads no file of the kit", and the Python twin.
import { mkdirSync, mkdtempSync, rmSync, writeFileSync } from "node:fs";
import os from "node:os";
import path from "node:path";

import { afterEach, beforeEach, describe, expect, it } from "vitest";

import fixture from "../../../../../../tests/fixtures/studio_code_size_cases.json";
import { filesBytes } from "../filesSize";
import { STUDIO_LIMITS } from "../limits";
import { sourceRefusal, type EsbuildApi } from "../screenCompile";
import { KIT_FOLDERS, codeFiles, readCodeFiles, sizeLines } from "./codeSize";
import { runScreenCheck } from "./screenCheck";

const LIMIT = STUDIO_LIMITS.browser.source_bytes;
/** A folder whose one code file has *bytes* bytes of JSON text. A new line is one byte raw and two in JSON. */
const folderOf = (bytes: number) => {
  const p = "pages/map/data.ts";
  const empty = filesBytes(codeFiles({ [p]: "" }));
  const left = bytes - empty;
  return { [p]: "\n".repeat(Math.floor(left / 2)) + "x".repeat(left % 2) };
};

describe("the size of the code files", () => {
  it.each(fixture.cases.map((c) => [c.name, c] as const))("equals the server: %s", (_name, c) => {
    const files = codeFiles(c.folder as unknown as Record<string, string>);
    expect(files).toEqual(c.stored);
    expect(filesBytes(files)).toBe(c.bytes);
  });

  it("passes at the limit, and names the size, the limit and the largest file one byte over", () => {
    expect(sizeLines(folderOf(LIMIT)).over).toBe(false);
    const { over, lines } = sizeLines(folderOf(LIMIT + 1));
    expect(over).toBe(true);
    expect(lines[0]).toBe("limit_exceeded: Code size: 5,242,881 of 5,242,880 bytes, in 1 of 2,000 files. Studio counts the bytes as JSON text.");
    expect(lines[1]).toMatch(/^The largest files, in bytes: pages\/map\/data\.ts \(2,6\d\d,\d{3}\)\.$/);
    expect(lines[2]).toContain("Not counted: app.json");
    expect(lines[2]).toContain("also the test files of a page");
  });

  it("the compile of a screen counts JSON text too, so raw text under the limit is refused", () => {
    const text = "\n".repeat(LIMIT / 2);
    expect(new TextEncoder().encode(text).length).toBeLessThan(LIMIT);
    expect(sourceRefusal({ "index.tsx": text })?.code).toBe("limit_exceeded");
  });
});

describe("the folder on a disk", () => {
  let root = "";
  const put = (p: string, text: string) => {
    mkdirSync(path.dirname(path.join(root, p)), { recursive: true });
    writeFileSync(path.join(root, p), text);
  };
  beforeEach(() => { root = mkdtempSync(path.join(os.tmpdir(), "kit-size-")); });
  afterEach(() => rmSync(root, { recursive: true, force: true }));

  it("reads no file of the kit, of a package or of a hidden folder", () => {
    for (const dir of [...KIT_FOLDERS, "node_modules", ".git", "pages/visits/node_modules", "logic/tax/__pycache__"]) put(`${dir}/a.ts`, "x");
    for (const p of ["package.json", "tsconfig.json", "CLAUDE.md", "app.json", "data/visit.json", "pages/home.page.json", "pages/visits/notes.md"]) put(p, "x");
    // A folder deeper down may have the name of a kit folder.
    for (const p of ["AGENTS.md", "pages/visits/index.tsx", "pages/visits/types/a.ts", "logic/tax/main.py"]) put(p, "x");
    expect(Object.keys(readCodeFiles(root)).sort()).toEqual(["AGENTS.md", "logic/tax/main.py", "pages/visits/index.tsx", "pages/visits/types/a.ts"]);
  });

  it("npm run check answers 1 for a folder over the limit", async () => {
    // One module file over the limit, and no screen, so no compile runs.
    put("logic/tax/main.py", "\n".repeat(LIMIT / 2));
    const lines: string[] = [];
    expect(await runScreenCheck({} as EsbuildApi, root, (l) => lines.push(l))).toBe(1);
    expect(lines.some((l) => l.startsWith("limit_exceeded: "))).toBe(true);
    put("logic/tax/main.py", "x");
    expect(await runScreenCheck({} as EsbuildApi, root, () => undefined)).toBe(0);
  });
});
