/**
 * SHARE-2c-2. `readersOf` against the table that `studio_sensitivity.readers` reads too, and the names that each
 * JavaScript object has already. Mutations: drop `inputsOf`, `whole` or the `hide` in `needsOf`; use `{}`
 * for a map of `packageLevels`, or read `stored` with no `Object.hasOwn` -> red.
 */
import { readFileSync } from "node:fs";
import { resolve } from "node:path";
import { describe, expect, it } from "vitest";
import { checkDraft } from "./draftProblems";
import { diffLines, diffManifests, MORE_ROLES, NO_ROLE_LOSES } from "./manifestDiff";
import { chatOpenedOf, EVERY, moreRolesOf, packageLevels, readersOf, type Levels } from "./packageLevels";

const CASES: { before?: unknown; objects: unknown; readers: string[][]; more: string[][]; chat: string[][] }[] = JSON.parse(
  readFileSync(resolve(__dirname, "../../../../../tests/fixtures/studio_readers_cases.json"), "utf-8"),
).cases;
const rights = (objects: unknown) => [...readersOf(objects, packageLevels(objects))]
  .flatMap(([o, own]) => own.map((p) => [o, p.role, p.key])).map((r) => r.join(" ")).sort();

describe("who reads a sensitive field", () => {
  it.each(CASES.map((c, i) => [i, c] as const))("equals the server, case %i", (_i, c) => {
    expect(rights(c.objects)).toEqual(c.readers.map((r) => r.join(" ")).sort());
    const now = packageLevels(c.objects);
    expect([...moreRolesOf(c.before, packageLevels(c.before), c.objects, now)].sort()).toEqual(c.more.map((r) => JSON.stringify(r)).sort());
    expect(moreRolesOf(c.objects, now, c.objects, now).size).toBe(0);
    // Task 6886. Mutations: no `chat` in `needsOf`, or no `both` in `chatOpenedOf` -> red.
    const chat = [...chatOpenedOf(c.before, packageLevels(c.before), c.objects, now)].flatMap(([o, own]) => own.map((p) => [o, p.role, p.key].join(" ")));
    expect(chat.sort()).toEqual(c.chat.map((r) => r.join(" ")).sort());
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
    expect(CASES.filter((c) => c.more.length > 0).length).toBeGreaterThan(9);
    expect(CASES.filter((c) => c.before && c.more.length > 0).length).toBeGreaterThan(5);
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
    expect(MORE_ROLES).toBe("a member with more than one role can read more");
    // Mutations: no `more` in `diffOpened`, or no `had` in `moreRolesOf` -> red.
    expect(lines(app({ hr: ["a"], boss: ["b"] }), both).filter((l) => l === MORE_ROLES)).toHaveLength(1);
    expect(lines(null, both)).toContain(MORE_ROLES);
    for (const [before, after] of [[both, both], [both, app({ hr: ["a"], boss: ["b"] })], [null, app({ hr: ["a", "b", "total"], boss: [] })],
      [null, app({ hr: ["a", "total"] })]]) expect(lines(before, after)).not.toContain(MORE_ROLES);
  });
});

describe("an open record type that closes", () => {
  // SHARE-2c-2c, round 2. Mutations: no `closedOf` in `diffOpened`, or no level check in `closedOf` -> red.
  const doc = (access?: unknown, level?: string) => ({ views: [], actions: [], objects: [{ name: "staff", label: "Staff",
    fields: [{ key: "phone", type: "phone", ...(level ? { sensitivity: level } : {}) }], ...(access ? { access } : {}) }] });
  const hr = [{ role: "hr", read: "all", reveal: ["phone"] }];
  const said = (before: unknown, after: unknown, levels?: Levels) => diffLines(diffManifests(before, after, levels), 99);
  const loss = `closes «Staff»: ${NO_ROLE_LOSES}`;

  it("says who loses the records, only for an app with a level", () => {
    expect(NO_ROLE_LOSES).toBe("a person with no role for it no longer sees its records");
    expect(said(doc(undefined, "personal"), doc(hr, "personal"))).toContain(loss);
    expect(said(doc(), doc(hr), { staff: { phone: "personal" } })).toContain(loss);
    for (const [b, a] of [[doc(), doc(hr)], [doc(hr, "personal"), doc(undefined, "personal")], [null, doc(hr, "personal")],
      [doc(hr, "personal"), doc(hr, "personal")]]) expect(said(b, a)).not.toContain(loss);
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
