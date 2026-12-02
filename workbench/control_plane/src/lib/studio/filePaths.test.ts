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

import { checkFilePaths } from "./filePaths";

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
