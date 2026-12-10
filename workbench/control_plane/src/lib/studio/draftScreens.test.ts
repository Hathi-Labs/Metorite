/**
 * G16b-2 fence (task 5072): the draft screens, their compile map, and the result
 * of each compile (`draftScreens.ts`, `ai_studio_rows/G16.md`).
 *
 * The compile runs `compileWithEsbuild` over node `esbuild`, as the worker runs
 * it over `esbuild-wasm`.
 *
 * Mutations, each turns a named case red:
 *   - keep a file under modules/ in `compileMap` -> "no module file enters a compile map".
 *   - keep AGENTS.md in `compileMap` -> "AGENTS.md of the folder stays out, so the draft still compiles" (L1b-2 D9).
 *   - drop the dot rule of `isScreenSource` -> "a dot file stays out, so the rest of the draft still compiles".
 *   - drop the modules hint of `resolveScreenImport` -> "a screen that imports a module file".
 *   - return `state` unchanged in `checksForRead` -> "a read with a new hash drops each old result".
 *   - drop the hash check of `keepCheck` -> "a result of another read is dropped".
 *   - drop the slice of 20 or the cut at 300 -> "holds at most 20 errors".
 *
 * G16c-2 (task 5162): the body of the check PUT, its gate and the poll.
 *   - drop the strip of `cleanCheckLine` -> "no error line holds a character that the gateway refuses".
 *   - drop the byte loop of `checkBody` -> "fits in 16 KiB".
 *   - send a `timeout` result -> "a failure that is no fact of the source sends nothing".
 *   - drop `loaded.writable` or the refusal check of `mayStoreChecks` -> "code_off and a viewer store nothing".
 *   - drop the visibility or the busy check of `startDraftPoll` -> "reads only while the tab shows".
 *   - drop the clear of the stop function -> "leaves no timer".
 *   - return `next` always in `keptRead` -> "a failed timed read keeps the good read".
 *   - make "failed" final in `answerCheck` -> "a fault is sent again with a backoff".
 *   - drop the stored wait of `dueChecks` -> "a stored result is sent again before the TTL ends".
 *   - send a 403, 409 or 422 again -> "a refusal is final".
 *   - make a pending send due -> "a pending send is never due".
 */
import { readFileSync } from "node:fs";
import path from "node:path";

import * as esbuild from "esbuild";
import { describe, expect, it } from "vitest";

import {
  CHECK_FRAME_BOX, CHECK_ERROR_CHARS, DRAFT_POLL_MS, MAX_CHECK_BODY_BYTES, MAX_CHECK_ERRORS, NO_CHECKS, checkBody, checkBodyBytes, checksForRead,
  cleanCheckLine, compileMap, draftScreenPaths, isUnderModules, keepCheck, keptRead, mayStoreChecks, screenCheck, screenName, sentKey,
  startDraftPoll, CHECK_RESEND_MS, NO_SENDS, answerCheck, dueChecks, offerCheck, retryWait, type CheckBody, type CheckLedger,
  MAX_RUNTIME_LINES, NO_PAINT_LINE, RUNTIME_SETTLE_MS, replaceCheck, screenSource, withRender, withRuntimeErrors,
  PROBE_START, probeBody, probeConsole, reportCheck, type ProbeSeen,
  draftPageState, FLAT_NO_SCREEN_LINE,
} from "./draftScreens";
import { rootPainted } from "./rootPainted";
import { COMPILER_VERSION, codeError, compileWithEsbuild, type ScreenCompileOutcome } from "./screenCompile";
import { screenSource as cellSource } from "./screenFiles";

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
  it("are the files screens/<Name>.tsx, sorted, and nothing deeper or of another kind (the folder screen is below)", () => {
    expect(draftScreenPaths(DRAFT)).toEqual(["screens/Board.tsx", "screens/Visits.tsx"]);
    expect(draftScreenPaths({ "index.tsx": OK, "lib/a.tsx": OK })).toEqual([]);
    expect(screenName("screens/Visits.tsx")).toBe("Visits");
  });
});

describe("the folder screen of a code view (STU-CF-R2)", () => {
  const FOLDER = { ...DRAFT, "screens/calc/index.tsx": OK, "screens/calc/util.ts": "export const k = 1;", "screens/calc/deep/x.tsx": OK };

  it("is screens/<name>/index.tsx beside the flat screen, and nothing else deeper", () => {
    expect(draftScreenPaths(FOLDER)).toEqual(["screens/Board.tsx", "screens/Visits.tsx", "screens/calc/index.tsx"]);
    expect(screenName("screens/calc/index.tsx")).toBe("calc");
    expect(screenName("screens/my-screen/index.tsx")).toBe("my-screen");
  });

  it("compiles its own folder with the entry index.tsx, as the cell of the app does", () => {
    const src = screenSource(FOLDER, "screens/calc/index.tsx");
    expect(src.entry).toBe("index.tsx");
    expect(Object.keys(src.files).sort()).toEqual(["deep/x.tsx", "index.tsx", "util.ts"]);
    const flat = screenSource(FOLDER, "screens/Visits.tsx");
    expect(flat.entry).toBe("screens/Visits.tsx");
    expect(Object.keys(flat.files).some(isUnderModules)).toBe(false);
  });

  // STU-LAND (task 5554): the cell of the app compiles the whole map (L1b-2 D9). A folder screen that the
  // check compiles also compiles in the cell, and the check is the stricter one. Mutation: compile the
  // cell with no helper of the folder -> the first compile of the cell fails -> red.
  it("a folder screen that the check compiles also compiles in the cell of the app", async () => {
    const draft = {
      "screens/calc/index.tsx": 'import { k } from "./util";\nexport default function S() { return k; }\n',
      "screens/calc/util.ts": "export const k = null;\n",
      "lib/rate.ts": "export const r = 2;\n",
    };
    const check = screenSource(draft, "screens/calc/index.tsx");
    const cell = cellSource(draft, "calc");
    expect(cell?.entry).toBe("screens/calc/index.tsx");
    expect((await compileWithEsbuild(node, check.files, check.entry)).ok).toBe(true);
    expect((await compileWithEsbuild(node, cell!.files, cell!.entry)).ok).toBe(true);
    const wide = { ...draft, "screens/calc/index.tsx": 'import { r } from "../../lib/rate";\nexport default function S() { return r; }\n' };
    const strict = screenSource(wide, "screens/calc/index.tsx");
    expect((await compileWithEsbuild(node, strict.files, strict.entry)).ok).toBe(false);
    const drawn = cellSource(wide, "calc");
    expect((await compileWithEsbuild(node, drawn!.files, drawn!.entry)).ok).toBe(true);
  });

  it("gives a check body for the path of the draft", () => {
    const body = checkBody("screens/calc/index.tsx", "a".repeat(64), outcome({ entry: "screens/calc/index.tsx" }));
    expect(body?.entry).toBe("screens/calc/index.tsx");
    expect(checkBody("screens/calc/other.tsx", "a".repeat(64), outcome())).toBeNull();
  });
});

describe("the runtime errors of the frame (STU-CF-R2)", () => {
  const HASH = "b".repeat(64);
  const okBody = (): CheckBody => checkBody("screens/calc/index.tsx", HASH, outcome({ entry: "screens/calc/index.tsx" })) as CheckBody;

  it("make a screen that compiles not ok, with the six keys of the body", () => {
    const body = withRuntimeErrors(okBody(), ["TypeError: x is undefined", "Unhandled rejection: boom"]);
    expect(body.ok).toBe(false);
    expect(Object.keys(body).sort()).toEqual(["based_on", "compiler", "entry", "errors", "ok", "rendered", "runtime"]);
    expect(body.errors).toEqual([
      "screens/calc/index.tsx:1:1 runtime error: TypeError: x is undefined",
      "screens/calc/index.tsx:1:1 runtime error: Unhandled rejection: boom",
    ]);
  });

  it("keeps the view name of a line of the view walk, and fails the check for any view (task 5761)", () => {
    const body = withRuntimeErrors(okBody(), ['View "Calendar": Cannot read properties of undefined', 'View "Board" drew nothing. Show a list, a table or an empty state in it.']);
    expect(body.ok).toBe(false);
    expect(body.errors[0]).toBe('screens/calc/index.tsx:1:1 runtime error: View "Calendar": Cannot read properties of undefined');
    expect(body.errors[1]).toContain('View "Board" drew nothing');
  });

  it("leave a quiet frame as it is, and cap the lines and clean the text", () => {
    const quiet = okBody();
    expect(withRuntimeErrors(quiet, [])).toBe(quiet);
    const many = withRuntimeErrors(quiet, Array.from({ length: 20 }, (_, i) => `e${i}`));
    expect(many.errors).toHaveLength(MAX_RUNTIME_LINES);
    expect(MAX_RUNTIME_LINES).toBeGreaterThanOrEqual(12);
    const hidden = withRuntimeErrors(quiet, ["bad" + String.fromCharCode(0x202e) + "text" + String.fromCharCode(10) + "second line"]);
    expect(hidden.errors[0]).toBe("screens/calc/index.tsx:1:1 runtime error: badtext second line");
    expect(hidden.errors[0].length).toBeLessThanOrEqual(CHECK_ERROR_CHARS);
  });

  it("keep a compile error and add the lines of the frame after it", () => {
    const failed = checkBody("screens/calc/index.tsx", HASH, outcome({ entry: "screens/calc/index.tsx", error: codeError("compile_failed", [{ file: "index.tsx", line: 2, column: 3, text: "No." }]) })) as CheckBody;
    expect(withRuntimeErrors(failed, ["late"]).errors).toHaveLength(2);
  });

  it("replace a sent ok in the ledger, so the later error is the one that goes again", () => {
    const ok = okBody();
    const sent = offerCheck(NO_SENDS, ok).ledger;
    const bad = withRuntimeErrors(ok, ["late"]);
    expect(offerCheck(sent, bad).send).toBe(false);
    const next = replaceCheck(sent, bad);
    expect(next.get(sentKey(bad))).toMatchObject({ state: "pending", body: { ok: false } });
  });

  it("waits a short quiet window after the frame loads", () => {
    expect(RUNTIME_SETTLE_MS).toBeGreaterThanOrEqual(1_000);
    expect(RUNTIME_SETTLE_MS).toBeLessThanOrEqual(5_000);
  });

  it("lets the poll take its own period", () => {
    const periods: number[] = [];
    const stop = startDraftPoll({
      read: () => undefined, busy: () => false, doc: { visibilityState: "visible" }, ms: 3_000,
      setIntervalFn: (_fn, ms) => { periods.push(ms); return 0 as unknown as ReturnType<typeof setInterval>; },
      clearIntervalFn: () => undefined,
    });
    stop();
    expect(periods).toEqual([3_000]);
  });
});

// STU-LAND (task 5554). The check frame of DraftScreenChecker: a console error of the frame fails the stored check.
// Mutations, each turns a case red:
//   - drop `resend: seen.sent` from probeConsole -> "an error after the ok goes out again and replaces it".
//   - send an `again` body through offerCheck in reportCheck -> the same case (offerCheck refuses a held key).
//   - drop `seen.runtime` from probeBody -> "an error before the paint settles fails the first body".
//   - wire onConsoleEvent to anything but probeConsole and emit -> "the checker wires the frame console".
describe("the check frame: a console error fails the stored check (STU-LAND)", () => {
  const HASH = "c".repeat(64);
  const ENTRY = "screens/calc/index.tsx";
  const painted = (): ProbeSeen => ({ ...PROBE_START, outcome: outcome({ entry: "index.tsx" }), render: { painted: true, note: "" } });

  it("an error after the ok goes out again and replaces it", () => {
    const first = probeBody(painted(), ENTRY, HASH, []) as CheckBody;
    expect(first).toMatchObject({ entry: ENTRY, based_on: HASH, ok: true, rendered: true, errors: [] });
    const sent = reportCheck(NO_SENDS, first, false);
    expect(sent.send).toBe(true);
    const err = probeConsole({ ...painted(), sent: true }, { level: "error", message: "TypeError: rows.map is not a function" });
    expect(err.resend).toBe(true);
    const second = probeBody(err.seen, ENTRY, HASH, []) as CheckBody;
    expect(second.ok).toBe(false);
    expect(second.errors).toEqual([`${ENTRY}:1:1 runtime error: TypeError: rows.map is not a function`]);
    const again = reportCheck(sent.ledger, second, true);
    expect(again.send).toBe(true);
    // One key, and the stored body is now the failing one.
    expect([...again.ledger.keys()]).toEqual([sentKey(first)]);
    expect(again.ledger.get(sentKey(first))).toMatchObject({ state: "pending", body: { ok: false } });
  });

  it("an error before the paint settles fails the first body, and waits for the timer", () => {
    const err = probeConsole(painted(), { level: "error", message: "Unhandled rejection: boom" });
    expect(err.resend).toBe(false);
    const body = probeBody(err.seen, ENTRY, HASH, []) as CheckBody;
    expect(body.ok).toBe(false);
    expect(body.errors).toEqual([`${ENTRY}:1:1 runtime error: Unhandled rejection: boom`]);
  });

  it("a warning or a log changes nothing, and the errors stop at the cap", () => {
    const quiet = painted();
    for (const level of ["warn", "log", "info"]) expect(probeConsole(quiet, { level, message: "x" })).toEqual({ seen: quiet, resend: false });
    let seen: ProbeSeen = { ...quiet, sent: true };
    for (let i = 0; i < MAX_RUNTIME_LINES; i++) seen = probeConsole(seen, { level: "error", message: `e${i}` }).seen;
    expect(probeConsole(seen, { level: "error", message: "one more" })).toEqual({ seen, resend: false });
  });

  it("a frame that never painted is not ok, and no compile answer sends nothing", () => {
    expect(probeBody(PROBE_START, ENTRY, HASH, [])).toBeNull();
    const blank = probeBody({ ...PROBE_START, outcome: outcome({ entry: "index.tsx" }) }, ENTRY, HASH, []) as CheckBody;
    expect(blank).toMatchObject({ ok: false, rendered: false });
  });

  it("the checker wires the frame console and the ledger through these parts", () => {
    const src = readFileSync(path.resolve(__dirname, "../../components/studio/DraftScreenChecker.tsx"), "utf8").replace(/\r\n/g, "\n");
    expect(src).toMatch(/onConsoleEvent=\{\(e\) => \{[\s\S]*?const next = probeConsole\(seen\.current, e\);\s*seen\.current = next\.seen;\s*if \(next\.resend\) emit\(\);/);
    expect(src).toContain("const body = probeBody(seen.current, entry, basedOn, notes);");
    expect(src).toContain("const move = reportCheck(sends.current, body, again);");
    expect(src).toContain("codeFirst: true,");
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

  it("AGENTS.md of the folder stays out, so the draft still compiles (L1b-2 D9)", async () => {
    const map = compileMap({ ...DRAFT, "AGENTS.md": "# Rules for a coding agent\n" });
    expect(Object.hasOwn(map, "AGENTS.md")).toBe(false);
    const r = await compileWithEsbuild(node, map, "screens/Visits.tsx");
    expect(r.ok, JSON.stringify(r)).toBe(true);
  });

  it("a dot file stays out, so the rest of the draft still compiles (L1b-2 D9 reading 7)", async () => {
    const map = compileMap({ ...DRAFT, "lib/.helpers.ts": "export const x = 1;\n", ".hidden/A.tsx": OK });
    expect(Object.keys(map).some((p) => p.split("/").some((s) => s.startsWith(".")))).toBe(false);
    const r = await compileWithEsbuild(node, map, "screens/Visits.tsx");
    expect(r.ok, JSON.stringify(r)).toBe(true);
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

// ─── G16c-2: the check channel ─────────────────────────────────────────────

const SHA = "a".repeat(64);
const CASES = JSON.parse(
  readFileSync(path.resolve(__dirname, "../../../../../tests/fixtures/hidden_text_cases.json"), "utf8"),
) as { kept: { text: string }[]; refused: { id: string; text: string; hits: [number, string][] }[] };
const failed = (text: string) => outcome({ error: codeError("compile_failed", [{ file: "screens/Visits.tsx", line: 3, column: 9, text }]) });

describe("the body of the check PUT (G16c-2)", () => {
  it("has the seven keys of the gateway, and nothing else", () => {
    const b = checkBody("screens/Visits.tsx", SHA, outcome());
    expect(b).toEqual({ based_on: SHA, entry: "screens/Visits.tsx", compiler: COMPILER_VERSION, runtime: "rt1", ok: true, rendered: false, errors: [] });
    expect(Object.keys(b ?? {}).sort()).toEqual(["based_on", "compiler", "entry", "errors", "ok", "rendered", "runtime"]);
    expect(checkBody("screens/Visits.tsx", SHA, failed("No."))).toMatchObject({ ok: false, errors: ["screens/Visits.tsx:3:9 No."] });
    expect(sentKey(b!)).toBe(`${SHA}\nscreens/Visits.tsx`);
  });

  it("sends nothing for a hash, an entry or a compiler that the gateway refuses", () => {
    expect(checkBody("screens/Visits.tsx", null, outcome())).toBeNull();
    expect(checkBody("screens/Visits.tsx", "h1", outcome())).toBeNull();
    expect(checkBody("screens/Visits.tsx", "A".repeat(64), outcome())).toBeNull();
    expect(checkBody("screens/nested/Deep.tsx", SHA, outcome())).toBeNull();
    expect(checkBody("index.tsx", SHA, outcome())).toBeNull();
    expect(checkBody("screens/Visits.tsx", SHA, outcome({ compiler: "esbuild wasm" }))).toBeNull();
    expect(checkBody("screens/Visits.tsx", SHA, outcome({ compiler: "x".repeat(65) }))).toBeNull();
    // A runtime that is no version token goes as null, the value of a runtime that did not load.
    expect(checkBody("screens/Visits.tsx", SHA, outcome({ runtime: "rt 1" }))?.runtime).toBeNull();
    expect(checkBody("screens/Visits.tsx", SHA, outcome({ runtime: null }))?.runtime).toBeNull();
  });

  it("a failure that is no fact of the source sends nothing", () => {
    for (const code of ["timeout", "runtime_busy", "compiler_slow", "compiler_unavailable", "frame_left"] as const) {
      expect(checkBody("screens/Visits.tsx", SHA, outcome({ error: codeError(code) })), code).toBeNull();
    }
    expect(checkBody("screens/Visits.tsx", SHA, outcome({ error: codeError("limit_exceeded") }))?.ok).toBe(false);
  });

  it("no error line holds a character that the gateway refuses (the strict rule)", () => {
    for (const c of CASES.refused) {
      const line = cleanCheckLine(c.text);
      const points = Array.from(line).map((ch) => `U+${ch.codePointAt(0)!.toString(16).toUpperCase().padStart(4, "0")}`);
      for (const [, code] of c.hits) expect(points, c.id).not.toContain(code);
    }
    // A joiner beside ASCII is refused in strict mode, and each joiner goes.
    expect(cleanCheckLine("a‍b‌c⁠d﻿e")).toBe("abcde");
    // A new line, a tab and a carriage return stay. A lone surrogate goes.
    expect(cleanCheckLine("a\nb\tc\rd\ud800e")).toBe("a\nb\tc\rde");
    const b = checkBody("screens/Visits.tsx", SHA, failed("x‮y\u{e0041}z"));
    expect(b?.errors).toEqual(["screens/Visits.tsx:3:9 xyz"]);
  });

  it("cuts each line at 300 code points, and never leaves half a pair", () => {
    const line = cleanCheckLine("\u{1F600}".repeat(400));
    expect(Array.from(line)).toHaveLength(CHECK_ERROR_CHARS);
    expect(line.length).toBe(CHECK_ERROR_CHARS * 2);
    // screenCheck cuts at 300 UTF-16 units, so a pair can split there. The body drops the half.
    const b = checkBody("screens/Visits.tsx", SHA, failed("\u{1F600}".repeat(400)))!;
    expect(b.errors[0]).not.toMatch(/[\ud800-\udbff]$/);
  });

  it("fits in 16 KiB, with at least one error", () => {
    const problems = Array.from({ length: 20 }, (_, i) => ({ file: "screens/Visits.tsx", line: i + 1, column: 1, text: "\u4e00".repeat(400) }));
    const b = checkBody("screens/Visits.tsx", SHA, outcome({ error: codeError("compile_failed", problems) }))!;
    expect(checkBodyBytes(b)).toBeLessThanOrEqual(MAX_CHECK_BODY_BYTES);
    expect(MAX_CHECK_BODY_BYTES).toBe(16 * 1024);
    expect(b.errors.length).toBeGreaterThan(0);
    expect(b.errors.length).toBeLessThan(20);
  });

  it("a failure whose lines strip to nothing still names the entry", () => {
    const b = checkBody("screens/Visits.tsx", SHA, outcome({ error: { code: "compile_failed", message: "x", problems: [] } }));
    expect(b?.ok).toBe(false);
    expect(b?.errors.length).toBe(1);
  });
});

describe("code_off and a viewer store nothing (G16c-2)", () => {
  const loaded = (writable: boolean, refusal: "code_off" | "code_paused" | null, sha: string | null = SHA) => ({ files: {}, sha, writable, refusal });
  it("stores only a writable read with no refusal and a hash", () => {
    expect(mayStoreChecks(loaded(true, null))).toBe(true);
    expect(mayStoreChecks(loaded(false, "code_off"))).toBe(false);
    expect(mayStoreChecks(loaded(true, "code_off"))).toBe(false);
    expect(mayStoreChecks(loaded(false, null))).toBe(false);
    expect(mayStoreChecks(loaded(true, null, null))).toBe(false);
    expect(mayStoreChecks(null)).toBe(false);
  });
});

describe("the read each 10 s (G16c-2 decision B)", () => {
  function parts(visible = "visible", busy = false) {
    const timers = new Map<number, () => void>();
    let next = 1;
    const state = { visible, busy, reads: 0, ms: 0 };
    const p = {
      read: () => { state.reads += 1; },
      busy: () => state.busy,
      doc: { get visibilityState() { return state.visible; } },
      setIntervalFn: (fn: () => void, ms: number) => { state.ms = ms; timers.set(next, fn); return next++ as unknown as ReturnType<typeof setInterval>; },
      clearIntervalFn: (h: ReturnType<typeof setInterval>) => { timers.delete(h as unknown as number); },
    };
    const tick = () => { for (const fn of timers.values()) fn(); };
    return { p, state, timers, tick };
  }

  it("reads only while the tab shows, each 10 s, and never over a read in flight", () => {
    const { p, state, tick } = parts();
    startDraftPoll(p);
    expect(state.ms).toBe(DRAFT_POLL_MS);
    expect(DRAFT_POLL_MS).toBe(10_000);
    expect(state.reads).toBe(0);
    tick();
    expect(state.reads).toBe(1);
    state.visible = "hidden";
    tick();
    expect(state.reads).toBe(1);
    state.visible = "visible";
    state.busy = true;
    tick();
    expect(state.reads).toBe(1);
    state.busy = false;
    tick();
    expect(state.reads).toBe(2);
  });

  it("a failed timed read keeps the good read, and a 404 or a new read wins", () => {
    const good = { kind: "ok" as const, loaded: { files: {}, sha: SHA, writable: true, refusal: null } };
    const lost = { kind: "failed" as const, message: "x" };
    expect(keptRead(good, lost)).toBe(good);
    expect(keptRead(undefined, lost)).toBe(lost);
    expect(keptRead(lost, lost)).toBe(lost);
    expect(keptRead(good, { kind: "off" })).toEqual({ kind: "off" });
    const next = { kind: "ok" as const, loaded: { files: {}, sha: "b".repeat(64), writable: true, refusal: null } };
    expect(keptRead(good, next)).toBe(next);
  });

  it("leaves no timer after the stop", () => {
    const { p, timers } = parts();
    const stop = startDraftPoll(p);
    expect(timers.size).toBe(1);
    stop();
    expect(timers.size).toBe(0);
  });
});

describe("a manifest-only change replaces the stored check (PR 4171 review P1)", () => {
  const mk = (ok: boolean): CheckBody => ({ based_on: "a".repeat(64), entry: "screens/A.tsx", compiler: "c1", runtime: null, ok, errors: ok ? [] : ["bad sample row"] });
  it("turns a stored fail into ok and sends it", () => {
    const stored = answerCheck(reportCheck(NO_SENDS, mk(false), false).ledger, sentKey(mk(false)), "stored", 1);
    const move = reportCheck(stored, mk(true), false);
    expect(move.send).toBe(true);
    expect(move.ledger.get(sentKey(mk(true)))).toMatchObject({ state: "pending", body: { ok: true } });
  });
  it("turns a stored ok into fail and sends it", () => {
    const stored = answerCheck(reportCheck(NO_SENDS, mk(true), false).ledger, sentKey(mk(true)), "stored", 1);
    const move = reportCheck(stored, mk(false), false);
    expect(move.send).toBe(true);
    expect(move.ledger.get(sentKey(mk(false)))).toMatchObject({ state: "pending", body: { ok: false } });
  });
  it("does not resend the same body for the same key", () => {
    const first = reportCheck(NO_SENDS, mk(true), false);
    expect(first.send).toBe(true);
    expect(reportCheck(first.ledger, mk(true), false).send).toBe(false);
  });
});

describe("the send ledger (G16c-2 review P1)", () => {
  const body = (entry = "screens/A.tsx", sha = SHA): CheckBody => ({ based_on: sha, entry, compiler: "c1", runtime: null, ok: true, errors: [] });
  const key = (b: CheckBody) => sentKey(b);
  /** Offer and send one body, and give its answer at `at`. */
  function sentOnce(answer: Parameters<typeof answerCheck>[2], at: number, b = body()): CheckLedger {
    const o = offerCheck(NO_SENDS, b);
    expect(o.send).toBe(true);
    return answerCheck(o.ledger, key(b), answer, at);
  }

  it("sends a result once per entry and hash, and never over a pending send", () => {
    const o = offerCheck(NO_SENDS, body());
    expect(o.send).toBe(true);
    expect(offerCheck(o.ledger, body()).send).toBe(false);
    expect(offerCheck(o.ledger, body("screens/B.tsx")).send).toBe(true);
    expect(offerCheck(o.ledger, body("screens/A.tsx", "b".repeat(64))).send).toBe(true);
  });

  it("a pending send is never due", () => {
    const o = offerCheck(NO_SENDS, body());
    expect(dueChecks(o.ledger, SHA, 10 ** 12).due).toEqual([]);
  });

  it("a fault is sent again with a backoff, and never in a tight loop", () => {
    let l = sentOnce("failed", 1_000);
    expect(dueChecks(l, SHA, 1_000 + 9_999).due).toEqual([]);
    let d = dueChecks(l, SHA, 1_000 + 10_000);
    expect(d.due).toEqual([body()]);
    // Due again only after the answer, and after a longer wait.
    expect(dueChecks(d.ledger, SHA, 1_000 + 20_000).due).toEqual([]);
    l = answerCheck(d.ledger, key(body()), "failed", 20_000);
    expect(dueChecks(l, SHA, 20_000 + 29_999).due).toEqual([]);
    d = dueChecks(l, SHA, 20_000 + 30_000);
    expect(d.due).toHaveLength(1);
    expect([1, 2, 3, 4, 5, 9].map(retryWait)).toEqual([10_000, 30_000, 60_000, 120_000, 300_000, 300_000]);
    // A success after the fault resets the count.
    l = answerCheck(d.ledger, key(body()), "stored", 60_000);
    expect(l.get(key(body()))).toMatchObject({ state: "stored", fails: 0 });
  });

  it("a stored result is sent again before the TTL of the gateway ends", () => {
    expect(CHECK_RESEND_MS).toBe(90 * 60_000);
    expect(CHECK_RESEND_MS).toBeLessThan(7200 * 1000);
    const l = sentOnce("stored", 5_000);
    expect(dueChecks(l, SHA, 5_000 + CHECK_RESEND_MS - 1).due).toEqual([]);
    const d = dueChecks(l, SHA, 5_000 + CHECK_RESEND_MS);
    expect(d.due).toEqual([body()]);
    expect(d.ledger.get(key(body()))?.state).toBe("pending");
  });

  it("a refusal is final: a 403, a 404, a 409 and a 422 are never sent again", () => {
    for (const answer of ["refused", "off", "stale", "invalid"] as const) {
      const l = sentOnce(answer, 0);
      expect(l.get(key(body()))?.state, answer).toBe("final");
      expect(dueChecks(l, SHA, 10 ** 12).due, answer).toEqual([]);
      expect(offerCheck(l, body()).send, answer).toBe(false);
    }
  });

  it("a send of another hash leaves the ledger, and its late answer changes nothing", () => {
    const l = sentOnce("failed", 0);
    const d = dueChecks(l, "b".repeat(64), 10 ** 9);
    expect(d.due).toEqual([]);
    expect(d.ledger.size).toBe(0);
    expect(answerCheck(d.ledger, key(body()), "stored", 1)).toBe(d.ledger);
  });

  it("the poll tick runs while the tab shows, also over a read in flight, and never while it is hidden", () => {
    let ticks = 0;
    let fn: () => void = () => {};
    const state = { visible: "visible", busy: true };
    startDraftPoll({
      read: () => {}, tick: () => { ticks += 1; }, busy: () => state.busy,
      doc: { get visibilityState() { return state.visible; } },
      setIntervalFn: (f) => { fn = f; return 1 as unknown as ReturnType<typeof setInterval>; }, clearIntervalFn: () => {},
    });
    fn();
    expect(ticks).toBe(1);
    state.visible = "hidden";
    fn();
    expect(ticks).toBe(1);
  });
});

describe("the render verdict (STU-CF-R3)", () => {
  const base: CheckBody = {
    based_on: "a".repeat(64), entry: "screens/Pay.tsx", compiler: "esbuild-wasm@0.28.1", runtime: "r1",
    ok: true, rendered: false, errors: [],
  };
  it("keeps ok only for a screen that painted", () => {
    expect(withRender(base, true)).toMatchObject({ ok: true, rendered: true, errors: [] });
  });
  it("turns a blank screen into a not ok result with one line", () => {
    const b = withRender(base, false, "The screen threw while it drew.");
    expect(b.ok).toBe(false);
    expect(b.rendered).toBe(false);
    expect(b.errors).toEqual(["screens/Pay.tsx:1:1 render error: The screen threw while it drew."]);
    expect(withRender(base, false).errors[0]).toContain(NO_PAINT_LINE);
  });
  it("leaves a body that did not compile as it is", () => {
    const bad = { ...base, ok: false, errors: ["x"] };
    expect(withRender(bad, true)).toBe(bad);
  });
  it("lets a runtime error undo a render", () => {
    const b = withRuntimeErrors(withRender(base, true), ["boom"]);
    expect(b.ok).toBe(false);
    expect(b.rendered).toBe(false);
  });
  it("calls a root with text painted, and an empty root blank", () => {
    expect(rootPainted({ childElementCount: 1, textContent: " Hello " })).toBe(true);
    expect(rootPainted({ childElementCount: 0, textContent: "" })).toBe(false);
    expect(rootPainted({ childElementCount: 2, textContent: "  " })).toBe(false);
  });
});

describe("CHECK_FRAME_BOX (task 5554, round 2)", () => {
  // Chrome does not draw an off-screen cross-origin frame, so its paint report never came and every
  // screen read as blank. The box must stay inside the window and must not hide the frame from layout.
  const tokens = CHECK_FRAME_BOX.split(/\s+/);
  it("keeps the check frame inside the window", () => {
    expect(tokens.filter((t) => /^-(left|top|right|bottom|inset)-/.test(t))).toEqual([]);
    expect(tokens).toEqual(expect.arrayContaining(["fixed", "opacity-0", "pointer-events-none"]));
  });
  it("never removes the frame from layout", () => {
    expect(tokens.filter((t) => t === "hidden" || t === "invisible" || t === "w-0" || t === "h-0")).toEqual([]);
  });
});

describe("the draft screens off STUDIO_CODE_FIRST_ORGS keep main's one shape (STU-LAND)", () => {
  it("lists only screens/<Name>.tsx and says main's line", () => {
    // Mutation: list a folder screen, or say the folder shape, with the fact off -> red.
    const files = { "screens/Visits.tsx": "x", "screens/stock/index.tsx": "y" };
    expect(draftScreenPaths(files, false)).toEqual(["screens/Visits.tsx"]);
    expect(draftScreenPaths(files, true)).toEqual(["screens/Visits.tsx", "screens/stock/index.tsx"]);
    expect(FLAT_NO_SCREEN_LINE).toBe("This draft has no screen. A screen is a file screens/<Name>.tsx of the draft files.");
    const owner = { access: "owner", failed: false } as const;
    const only = { kind: "ok", loaded: { files: { "screens/stock/index.tsx": "y" }, sha: "a".repeat(64), writable: true, refusal: null } };
    expect(draftPageState(owner, only as never, false)).toEqual({ kind: "no_screens", message: FLAT_NO_SCREEN_LINE });
  });
});
