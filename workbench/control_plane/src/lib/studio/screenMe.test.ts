/**
 * STU-CF-R4 (task 5554). `cc.me` is the viewer: `{ email, name }`, from the session or from the sample member of a preview door.
 */
import { afterEach, describe, expect, it } from "vitest";

import { makeDraftDoor, makeRefusingDoor } from "./sampleRows";
import { makeSampleDoor } from "./sampleDoor";
import { SAMPLE_ME, cleanMe, meOf, useMe } from "./screenMe";

describe("meOf", () => {
  it("reads a name from the left half of the address, and lower-cases the address", () => {
    expect(meOf("Asha.Rao@Acme.in")).toEqual({ email: "asha.rao@acme.in", name: "Asha Rao" });
    expect(meOf("ravi@acme.in").name).toBe("Ravi");
    expect(meOf("")).toEqual({ email: "", name: "" });
    expect(meOf(undefined)).toEqual({ email: "", name: "" });
  });
});

describe("cleanMe", () => {
  it("keeps two strings and drops the rest", () => {
    expect(cleanMe({ email: "a@b.in", name: "A", role: "admin", id: 1 })).toEqual({ email: "a@b.in", name: "A" });
    expect(cleanMe(null)).toEqual({ email: "", name: "" });
    expect(cleanMe({ email: 5 })).toEqual({ email: "", name: "" });
  });
});

describe("useMe", () => {
  afterEach(() => {
    delete (globalThis as { window?: unknown }).window;
  });
  it("reads window.cc.me, and gives the sample member with no bridge", () => {
    expect(useMe()).toBe(SAMPLE_ME);
    (globalThis as { window?: unknown }).window = { cc: { me: { email: "x@y.in", name: "X Y", role: "admin" } } };
    const a = useMe();
    expect(a).toEqual({ email: "x@y.in", name: "X Y" });
    expect(useMe()).toBe(a);
  });
});

describe("the preview doors", () => {
  it("on the code-first fact each give the sample member, never a real one", () => {
    const fields = { job: [{ key: "title", type: "text" as const }] };
    expect(makeDraftDoor("p", fields, { codeFirst: true }).me).toBe(SAMPLE_ME);
    expect(makeRefusingDoor("p", fields, { codeFirst: true }).me).toBe(SAMPLE_ME);
    expect(makeSampleDoor(undefined, undefined, undefined, true).me).toBe(SAMPLE_ME);
  });

  // STU-LAND (task 5554): the preview doors are in every Studio org. Off the fact each door is main's, with no `me`.
  it("off the code-first fact give no member, as on main", () => {
    const fields = { job: [{ key: "title", type: "text" as const }] };
    expect(makeDraftDoor("p", fields).me).toBeUndefined();
    expect(makeRefusingDoor("p", fields).me).toBeUndefined();
    expect(makeSampleDoor().me).toBeUndefined();
  });
});
