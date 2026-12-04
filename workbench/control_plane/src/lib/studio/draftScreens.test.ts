/**
 * G16b-2 fence (task 5072): the draft screens, their compile map, and the result
 * of each compile (`draftScreens.ts`, `ai_studio_rows/G16.md`).
 *
 * The compile runs `compileWithEsbuild` over node `esbuild`, as the worker runs
 * it over `esbuild-wasm`.
 *
 * Mutations, each turns a named case red:
 *   - keep a file under modules/ in `compileMap` -> "no module file enters a compile map".
 *   - drop the modules hint of `resolveScreenImport` -> "a screen that imports a module file".
 *   - return `state` unchanged in `checksForRead` -> "a read with a new hash drops each old result".
 *   - drop the hash check of `keepCheck` -> "a result of another read is dropped".
 *   - drop the slice of 20 or the cut at 300 -> "holds at most 20 errors".
 */
import * as esbuild from "esbuild";
import { describe, expect, it } from "vitest";

import {
  CHECK_ERROR_CHARS, MAX_CHECK_ERRORS, NO_CHECKS, checksForRead, compileMap, draftScreenPaths, isUnderModules,
  keepCheck, screenCheck, screenName,
} from "./draftScreens";
import { COMPILER_VERSION, codeError, compileWithEsbuild, type ScreenCompileOutcome } from "./screenCompile";

const node = esbuild as unknown as Parameters<typeof compileWithEsbuild>[0];
const OK = "export default function S() { return null; }\n";

const DRAFT = {
  "screens/Visits.tsx": 'import { label } from "../lib/words";\nexport default function Visits() { return label; }\n',
  "screens/Board.tsx": OK,
  "screens/nested/Deep.tsx": OK,
  "screens/Visits.ts": OK,
  "lib/words.ts": 'export const label = "Visits";\n',
  "modules/billing/run.ts": "export const secret = 1;\n",
  "Modules/other/run.ts": "export const x = 1;\n",
};

const outcome = (over: Partial<ScreenCompileOutcome> = {}): ScreenCompileOutcome => ({
  entry: "screens/Visits.tsx", compiler: COMPILER_VERSION, runtime: "rt1", error: null, ...over,
});

describe("the screens of a draft", () => {
  it("are the files screens/<Name>.tsx, sorted, and nothing deeper or of another kind", () => {
    expect(draftScreenPaths(DRAFT)).toEqual(["screens/Board.tsx", "screens/Visits.tsx"]);
    expect(draftScreenPaths({ "index.tsx": OK, "lib/a.tsx": OK })).toEqual([]);
    expect(screenName("screens/Visits.tsx")).toBe("Visits");
  });
});

describe("no module file enters a compile map", () => {
  it("drops each path under modules/, in any case, and keeps each other file", () => {
    const map = compileMap(DRAFT);
    expect(Object.keys(map).some(isUnderModules)).toBe(false);
    expect(Object.keys(map).sort()).toEqual(
      ["lib/words.ts", "screens/Board.tsx", "screens/Visits.ts", "screens/Visits.tsx", "screens/nested/Deep.tsx"].sort(),
    );
    expect(Object.isFrozen(map)).toBe(true);
  });

  it("compiles a screen with its own file as the entry", async () => {
    const r = await compileWithEsbuild(node, compileMap(DRAFT), "screens/Visits.tsx");
    expect(r.ok, JSON.stringify(r)).toBe(true);
    if (r.ok) expect(r.js).toContain('"Visits"');
  });

  it("a screen that imports a module file gets compile_failed with the file and the line", async () => {
    const files = compileMap({
      ...DRAFT,
      "screens/Pay.tsx": 'import { useState } from "react";\nimport { secret } from "../modules/billing/run";\nexport default function Pay() { void useState; return secret; }\n',
    });
    const r = await compileWithEsbuild(node, files, "screens/Pay.tsx");
    expect(r.ok).toBe(false);
    if (r.ok) return;
    expect(r.error.code).toBe("compile_failed");
    expect(r.error.problems?.[0]).toMatchObject({ file: "screens/Pay.tsx", line: 2 });
    expect(r.error.problems?.[0].text).toMatch(/modules\/ runs on the server/);
  });
});

describe("the result of a compile (decision F)", () => {
  it("has the five keys, and a success has no error", () => {
    const c = screenCheck("h1", outcome());
    expect(Object.keys(c).sort()).toEqual(["based_on", "compiler", "errors", "ok", "runtime"]);
    expect(c).toEqual({ based_on: "h1", compiler: COMPILER_VERSION, runtime: "rt1", ok: true, errors: [] });
  });

  it("a failure names the file, the line and the column", () => {
    const err = codeError("compile_failed", [{ file: "screens/Visits.tsx", line: 3, column: 8, text: "No." }]);
    expect(screenCheck("h1", outcome({ error: err })).errors).toEqual(["screens/Visits.tsx:3:8 No."]);
    expect(screenCheck("h1", outcome({ error: codeError("timeout") })).errors[0]).toMatch(/^screens\/Visits\.tsx:1:1 timeout: /);
  });

  it("holds at most 20 errors, each cut at 300 characters", () => {
    const problems = Array.from({ length: 30 }, (_, i) => ({ file: "screens/Visits.tsx", line: i + 1, column: 1, text: "x".repeat(500) }));
    const c = screenCheck("h1", outcome({ error: codeError("compile_failed", problems) }));
    expect(c.ok).toBe(false);
    expect(c.errors).toHaveLength(MAX_CHECK_ERRORS);
    expect(MAX_CHECK_ERRORS).toBe(20);
    expect(CHECK_ERROR_CHARS).toBe(300);
    for (const e of c.errors) expect(e.length).toBe(300);
  });
});

describe("each result holds the hash of its read", () => {
  it("a read with a new hash drops each old result, and the same hash keeps them", () => {
    let s = checksForRead(NO_CHECKS, "h1");
    s = keepCheck(s, "screens/Visits.tsx", screenCheck("h1", outcome()));
    expect(checksForRead(s, "h1")).toBe(s);
    const next = checksForRead(s, "h2");
    expect(next).toEqual({ based_on: "h2", results: {} });
  });

  it("a result of another read is dropped", () => {
    const s = checksForRead(NO_CHECKS, "h2");
    expect(keepCheck(s, "screens/Visits.tsx", screenCheck("h1", outcome()))).toBe(s);
    const kept = keepCheck(s, "screens/Visits.tsx", screenCheck("h2", outcome()));
    expect(kept.results["screens/Visits.tsx"].based_on).toBe("h2");
  });
});
