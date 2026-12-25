/**
 * SHARE-2c-2. `readersOf` against the table that `studio_sensitivity.readers` reads too, and the names that each
 * JavaScript object has already. Mutations: drop `closed`, the roll-up check or the `hide` in `hiddenFrom`; use `{}`
 * for a map of `packageLevels`, or read `stored` with no `Object.hasOwn` -> red.
 */
import { readFileSync } from "node:fs";
import { resolve } from "node:path";
import { describe, expect, it } from "vitest";
import { checkDraft } from "./draftProblems";
import { diffLines, diffManifests, MORE_ROLES } from "./manifestDiff";
import { EVERY, joinedOf, packageLevels, readersOf, type Levels } from "./packageLevels";

const CASES: { objects: unknown; readers: string[][]; joined: string[][] }[] = JSON.parse(
  readFileSync(resolve(__dirname, "../../../../../tests/fixtures/studio_readers_cases.json"), "utf-8"),
).cases;
const rights = (objects: unknown) => [...readersOf(objects, packageLevels(objects))]
  .flatMap(([o, own]) => own.map((p) => [o, p.role, p.key])).map((r) => r.join(" ")).sort();

describe("who reads a sensitive field", () => {
  it.each(CASES.map((c, i) => [i, c] as const))("equals the server, case %i", (_i, c) => {
    expect(rights(c.objects)).toEqual(c.readers.map((r) => r.join(" ")).sort());
    expect([...joinedOf(c.objects, packageLevels(c.objects))].sort()).toEqual(c.joined.map((r) => JSON.stringify(r)).sort());
  });
  it("reads no grant of an app with no level", () => {
    // SHARE-2c-2c. Mutation: drop the early return of `readersOf` -> red.
    const access = [{ get role() { throw new Error("read"); } }];
    const objects = [{ name: "pay", fields: [{ key: "note", type: "text" }], access }];
    expect([...readersOf(objects, packageLevels(objects))]).toEqual([["pay", []]]);
  });
  it("holds a case with a computed field that stays hidden and one that shows", () => {
    expect(CASES.length).toBeGreaterThan(8);
    expect(CASES.some((c) => c.readers.some((r) => r[2] === "total"))).toBe(true);
    expect(CASES.filter((c) => c.joined.length > 0).length).toBeGreaterThan(5);
  });
});

describe("a member with more than one role", () => {
  const app = (reveal: Record<string, string[]>) => ({ views: [], actions: [], objects: [{
    name: "pay", fields: [{ key: "a", type: "number", sensitivity: "personal" }, { key: "b", type: "number", sensitivity: "personal" },
      { key: "total", type: "number" }],
    rules: [{ name: "t", kind: "formula", target: "total", expr: { fn: "add", args: [{ ref: "a" }, { ref: "b" }] } }],
    access: Object.entries(reveal).map(([role, keys]) => ({ role, read: "all", reveal: keys })) }] });
  const both = app({ hr: ["a", "total"], boss: ["b"] });
  const lines = (before: unknown, after: unknown) => diffLines(diffManifests(before, after), 99);

  it("gets one honest line in the publish dialog, for a new right only", () => {
    expect(MORE_ROLES).toBe("A member with more than one role can read more.");
    // Mutations: no `more` in `diffOpened`, or no `joint.has` -> red.
    expect(lines(app({ hr: ["a"], boss: ["b"] }), both).filter((l) => l === MORE_ROLES)).toHaveLength(1);
    expect(lines(null, both)).toContain(MORE_ROLES);
    for (const [before, after] of [[both, both], [both, app({ hr: ["a"], boss: ["b"] })], [null, app({ hr: ["a", "b", "total"], boss: [] })],
      [null, app({ hr: ["a", "total"] })]]) expect(lines(before, after)).not.toContain(MORE_ROLES);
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
