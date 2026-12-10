/**
 * The path rules of a draft file equal the server rules (G8c). The cases are the file that
 * `tests/unit/test_studio_file_path_cases.py` checks against `check_file_paths`.
 *
 * Mutation: change one sentence or one rule in `filePaths.ts` (for example, raise
 * `MAX_FILE_PATH_DEPTH` to 9). The matching case turns red.
 */
import { readFileSync } from "node:fs";
import { join, resolve } from "node:path";
import { describe, expect, it } from "vitest";

import { isScreenSource } from "./draftScreens";
import { checkFilePaths, isSourceFile } from "./filePaths";
import { sourceRefusal } from "./screenCompile";

const ROOT = resolve(__dirname, "../../../../..");
const cases = (JSON.parse(readFileSync(join(ROOT, "tests/fixtures/studio_file_path_cases.json"), "utf-8")) as {
  cases: { name: string; paths: string[]; message: string | null }[];
}).cases;

describe("checkFilePaths", () => {
  it("has cases for each outcome", () => {
    expect(cases.length).toBeGreaterThan(30);
    expect(cases.some((c) => c.message === null)).toBe(true);
  });
  for (const c of cases) {
    it(`gives the server sentence: ${c.name}`, () => {
      expect(checkFilePaths(c.paths)).toBe(c.message);
    });
  }
});

// L1b-2 D9 (task 5543): the path rule of a screen. The rows are the file that
// `tests/unit/test_studio_screen_source_cases.py` checks against `is_source_file` and
// `is_screen_source`. Mutation: drop the dot rule of `isScreenSource`, or a path rule of
// `onePathRefusal` -> the matching rows turn red.
const sourceCases = (JSON.parse(readFileSync(join(ROOT, "tests/fixtures/studio_screen_source_cases.json"), "utf-8")) as {
  cases: { name: string; path: unknown; source: boolean; screen: boolean }[];
}).cases;

describe("isSourceFile and isScreenSource", () => {
  it("has rows for each outcome", () => {
    const outcomes = new Set(sourceCases.map((c) => `${c.source}/${c.screen}`));
    expect([...outcomes].sort()).toEqual(["false/false", "true/false", "true/true"]);
  });
  for (const c of sourceCases) {
    it(`gives the gateway answer: ${c.name}`, () => {
      expect(isSourceFile(c.path)).toBe(c.source);
      expect(isScreenSource(c.path)).toBe(c.screen);
    });
  }
  it("the compiler takes each screen file as the entry of a map", () => {
    for (const c of sourceCases.filter((r) => r.screen)) {
      const p = c.path as string;
      expect(sourceRefusal({ [p]: "export default () => null" }, p), c.name).toBeNull();
    }
  });
});
