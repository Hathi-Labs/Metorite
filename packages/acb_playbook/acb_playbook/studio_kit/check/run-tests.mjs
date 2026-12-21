// npm test runs this file. It runs each test file under pages/<name>/tests/.
// A test file imports no test library. Its default export takes { test, expect }.
// This runner gives expect(value).toBe and expect(value).toEqual, the two calls of the TestKit of the examples.
// Studio keeps the test files. It does not run them.
import { existsSync, readdirSync, statSync } from "node:fs";
import path from "node:path";
import { inspect, isDeepStrictEqual } from "node:util";

import * as esbuild from "esbuild";

const TEST_FILE = /^pages\/.+\/tests\/.+\.test\.(?:ts|tsx)$/;

function testFiles(dir) {
  if (!existsSync(dir)) return [];
  return readdirSync(dir)
    .sort()
    .flatMap((name) => {
      const child = `${dir}/${name}`;
      if (statSync(child).isDirectory()) return testFiles(child);
      return TEST_FILE.test(child) ? [child] : [];
    });
}

/** A copy with no undefined key, so toEqual reads { a: 1, b: undefined } as { a: 1 }, as vitest does. */
function defined(value) {
  if (Array.isArray(value)) return value.map(defined);
  if (!value || Object.getPrototypeOf(value) !== Object.prototype) return value;
  return Object.fromEntries(Object.entries(value).filter(([, v]) => v !== undefined).map(([k, v]) => [k, defined(v)]));
}

function expect(value) {
  const check = (ok, expected) => {
    if (!ok) throw new Error(`Expected ${inspect(expected, { depth: 6 })}, got ${inspect(value, { depth: 6 })}`);
  };
  return {
    toBe: (expected) => check(Object.is(value, expected), expected),
    toEqual: (expected) => check(isDeepStrictEqual(defined(value), defined(expected)), expected),
  };
}

async function load(file) {
  const out = await esbuild.build({
    entryPoints: [path.resolve(file)],
    bundle: true,
    write: false,
    format: "esm",
    platform: "node",
    jsx: "automatic",
    logLevel: "silent",
  });
  const code = Buffer.from(out.outputFiles[0].text).toString("base64");
  return import(`data:text/javascript;base64,${code}`);
}

const files = testFiles("pages");
let passed = 0;
let failed = 0;
const fail = (where, err) => {
  failed += 1;
  console.log(`FAIL ${where}\n  ${err instanceof Error ? err.message : String(err)}`);
};

for (const file of files) {
  const cases = [];
  try {
    const run = (await load(file)).default;
    if (typeof run !== "function") throw new Error("The test file has no default export of a function.");
    await run({ test: (name, body) => cases.push([name, body]), expect });
  } catch (err) {
    fail(file, err);
    continue;
  }
  for (const [name, body] of cases) {
    try {
      await body();
      passed += 1;
    } catch (err) {
      fail(`${file}: ${name}`, err);
    }
  }
}

console.log(
  files.length
    ? `${passed} passed, ${failed} failed, in ${files.length} test file(s).`
    : "No test file. A test is a file pages/<name>/tests/<name>.test.ts.",
);
process.exitCode = failed ? 1 : 0;
