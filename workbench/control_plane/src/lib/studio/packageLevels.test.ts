/**
 * SHARE-2c-2. `readersOf` against the table that `studio_sensitivity.readers` reads too, and the names that each
 * JavaScript object has already. Mutations: drop `closed`, the roll-up check or the `hide` in `readersOf`; use `{}`
 * for a map of `packageLevels`, or read `stored` with no `Object.hasOwn` -> red.
 */
import { readFileSync } from "node:fs";
import { resolve } from "node:path";
import { describe, expect, it } from "vitest";
import { checkDraft } from "./draftProblems";
import { diffLines, diffManifests } from "./manifestDiff";
import { EVERY, packageLevels, readersOf, type Levels } from "./packageLevels";

const CASES: { objects: unknown; readers: string[][] }[] = JSON.parse(
  readFileSync(resolve(__dirname, "../../../../../tests/fixtures/studio_readers_cases.json"), "utf-8"),
).cases;
const rights = (objects: unknown) => [...readersOf(objects, packageLevels(objects))]
  .flatMap(([o, own]) => own.map((p) => [o, p.role, p.key])).map((r) => r.join(" ")).sort();

describe("who reads a sensitive field", () => {
  it.each(CASES.map((c, i) => [i, c] as const))("equals the server, case %i", (_i, c) => {
    expect(rights(c.objects)).toEqual(c.readers.map((r) => r.join(" ")).sort());
  });
  it("holds a case with a computed field that stays hidden and one that shows", () => {
    expect(CASES.length).toBeGreaterThan(8);
    expect(CASES.some((c) => c.readers.some((r) => r[2] === "total"))).toBe(true);
  });
});

describe("a name that each object has already", () => {
  it.each(["constructor", "__proto__", "toString"])("takes %s as a record type and as a field", (name) => {
    const doc = (level?: string, access?: unknown) => ({ objects: [
      { name, label: "Pay", ...(access ? { access } : {}), fields: [{ key: name, label: "Bank", type: "text", ...(level ? { sensitivity: level } : {}) }] }], views: [], actions: [] });
    const plain = packageLevels(doc().objects);
    expect(Object.entries(plain).map(([o, own]) => [o, Object.entries(own)])).toEqual([[name, [[name, "normal"]]]]);
    expect(diffLines(diffManifests(doc(), doc()), 9)).toEqual([]);
    expect(diffLines(diffManifests(doc(), doc("personal", [{ role: "hr", read: "all" }])), 9).join()).not.toContain("less");
    expect(readersOf(doc("personal").objects, packageLevels(doc("personal").objects)).get(name)).toEqual([{ role: EVERY, key: name }]);
    expect(() => checkDraft(doc("restricted"), {})).not.toThrow();
    // A stored map of the server is a plain JSON value.
    const stored = JSON.parse(`{"${name}":{"${name}":"personal"}}`) as Levels;
    expect(Object.entries(packageLevels(doc().objects, stored)[name])).toEqual([[name, "personal"]]);
  });
});
