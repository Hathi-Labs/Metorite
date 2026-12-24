import { execFileSync } from "node:child_process";
import { mkdirSync, mkdtempSync, rmSync, writeFileSync } from "node:fs";
import path from "node:path";
import { afterEach, beforeEach, describe, expect, it } from "vitest";

// Task 6684: `scripts/typecheck.mjs` replaces `tsc --noEmit` in pr-check, in the
// release gate and in premerge. It checks the files in parts. So it must find
// the errors that tsc finds, in each part, and it must fail when tsc fails.
const APP = process.cwd();
let dir = "";

function run(args: string[]) {
  try {
    const out = execFileSync(process.execPath, args, { cwd: APP, encoding: "utf-8", env: { ...process.env, NODE_OPTIONS: "", GITHUB_ACTIONS: "" } });
    return { code: 0, out };
  } catch (e) {
    const err = e as { status: number; stdout: string };
    return { code: err.status, out: err.stdout };
  }
}
const errorsOf = (out: string) => out.split("\n").filter((l) => /error TS\d+/.test(l)).map((l) => l.trim()).sort();
const both = () => {
  const config = path.join(dir, "tsconfig.json");
  return {
    tsc: run(["node_modules/typescript/bin/tsc", "--noEmit", "--pretty", "false", "-p", config]),
    parts: run(["scripts/typecheck.mjs", config, "--part-nodes=1"]),
  };
};
const write = (name: string, body: string) => writeFileSync(path.join(dir, name), body);

beforeEach(() => {
  mkdirSync(path.join(APP, "node_modules/.cache"), { recursive: true });
  dir = mkdtempSync(path.join(APP, "node_modules/.cache/typecheck-"));
  write("tsconfig.json", JSON.stringify({ compilerOptions: { strict: true, noEmit: true, module: "esnext", moduleResolution: "bundler", target: "es2020", lib: ["es2020"], types: [], skipLibCheck: true }, include: ["*.ts"] }));
  write("a.ts", "export interface A { name: string }\nexport const a: A = { name: 'x' };\n");
  write("b.ts", "import { a } from './a';\nexport const b: string = a.name;\n");
  write("c.ts", "import { b } from './b';\nexport const c: string = b;\n");
});
afterEach(() => rmSync(dir, { recursive: true, force: true }));

describe("scripts/typecheck.mjs", () => {
  it("passes a clean project, and each file is in a part", () => {
    const { tsc, parts } = both();
    expect(tsc.code).toBe(0);
    expect(parts.code).toBe(0);
    expect(parts.out).toContain("part 3 of 3");
    expect(parts.out).toMatch(/0 errors, 3 source files, peak \d+ MB of \d+ MB/);
  });

  it("finds the errors of tsc in the first, the middle and the last part", () => {
    write("a.ts", "export interface A { name: string }\nexport const a: A = { name: 1 };\n");
    write("b.ts", "import { a } from './a';\nexport const b: number = a.name;\n");
    write("c.ts", "import { b } from './b';\nexport const c: string = b;\nexport const d = missing;\n");
    const { tsc, parts } = both();
    expect(errorsOf(tsc.out)).toHaveLength(4);
    expect(errorsOf(parts.out)).toEqual(errorsOf(tsc.out));
    expect(parts.code).toBe(tsc.code);
  });

  it("finds a syntax error, a missing module and a bad option", () => {
    write("a.ts", "export const a = ;\n");
    expect(errorsOf(both().parts.out)).toEqual(errorsOf(both().tsc.out));
    write("a.ts", "import x from './no-such-file';\nexport const a = x;\n");
    expect(both().parts.code).toBe(2);
    write("a.ts", "export const a = { name: 'x' };\n");
    write("tsconfig.json", JSON.stringify({ compilerOptions: { noSuchOption: true, noEmit: true }, include: ["*.ts"] }));
    expect(both().parts.code).not.toBe(0);
  });

  it("checks the TypeScript source of a package, as tsc does", () => {
    mkdirSync(path.join(dir, "node_modules/pkg"), { recursive: true });
    write("node_modules/pkg/package.json", JSON.stringify({ name: "pkg", main: "i.ts" }));
    write("node_modules/pkg/i.ts", "export const p: number = 's';\n");
    write("c.ts", "import { p } from 'pkg';\nexport const c: number = p;\n");
    const { tsc, parts } = both();
    expect(errorsOf(tsc.out)).toHaveLength(1);
    expect(errorsOf(parts.out)).toEqual(errorsOf(tsc.out));
    expect(parts.code).toBe(2);
  });

  it("is red and names the cause when the config matches no file", () => {
    write("tsconfig.json", JSON.stringify({ compilerOptions: { noEmit: true }, include: ["none/*.ts"] }));
    const { tsc, parts } = both();
    expect(errorsOf(parts.out)).toEqual(errorsOf(tsc.out));
    expect(parts.out).toContain("TS18003");
    expect(parts.code).toBe(2);
  });

  it("refuses an option whose errors it cannot give", () => {
    write("tsconfig.json", JSON.stringify({ compilerOptions: { declaration: true }, include: ["*.ts"] }));
    expect(both().parts.code).not.toBe(0);
  });

  it("warns when the memory passes 80% of the limit", () => {
    const config = path.join(dir, "tsconfig.json");
    expect(run(["scripts/typecheck.mjs", config]).out).not.toContain("::warning");
    expect(run(["scripts/typecheck.mjs", config, "--warn-mb=1"]).out).toContain("::warning");
  });
}, 120_000);
