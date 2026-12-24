import { describe, expect, it } from "vitest";

import { BYTES_REASON, BytesInWriteError, holdsBytes, writeBody, writeVerb } from "./writeBody";

describe("writeBody: the server shape of a screen write (STU-CF-R3)", () => {
  it("a create takes a bare row as {data}", () => {
    expect(writeBody("object:ticket.create", { title: "A", status: "Open" })).toEqual({ data: { title: "A", status: "Open" } });
  });
  it("a create drops an id key, bare or beside data", () => {
    expect(writeBody("object:ticket.create", { id: "x", title: "A" })).toEqual({ data: { title: "A" } });
    expect(writeBody("object:ticket.create", { id: "x", data: { title: "A" } })).toEqual({ data: { title: "A" } });
  });
  it("a create of {data} passes through, and a bare create with no args gets an empty row", () => {
    const body = { data: { title: "A" } };
    expect(writeBody("object:ticket.create", body)).toBe(body);
    expect(writeBody("object:ticket.create")).toEqual({ data: {} });
  });
  it("a field named data that is not an object is a field, not the wrapper", () => {
    expect(writeBody("object:note.create", { data: "text" })).toEqual({ data: { data: "text" } });
    expect(writeBody("object:note.update", { id: "n1", data: "text" })).toEqual({ id: "n1", data: { data: "text" } });
  });
  it("an update takes {id, ...fields} as {id, data}", () => {
    expect(writeBody("object:ticket.update", { id: "t1", status: "Done" })).toEqual({ id: "t1", data: { status: "Done" } });
  });
  it("an update of {id, data} passes through", () => {
    const body = { id: "t1", data: { status: "Done" } };
    expect(writeBody("object:ticket.update", body)).toBe(body);
  });
  it("an update with {id, data, extra} folds the extra key into data", () => {
    expect(writeBody("object:ticket.update", { id: "t1", data: { a: 1 }, b: 2 })).toEqual({ id: "t1", data: { b: 2, a: 1 } });
  });
  it("an update with no id keeps no id, so the server refuses it loudly", () => {
    expect(writeBody("object:ticket.update", { status: "Done" })).toEqual({ data: { status: "Done" } });
  });
  it("a delete is {id} only", () => {
    const body = { id: "t1" };
    expect(writeBody("object:ticket.delete", body)).toBe(body);
    expect(writeBody("object:ticket.delete", { id: "t1", why: "x" })).toEqual({ id: "t1" });
  });
  it("leaves a declared action, render and a read alone", () => {
    const args = { title: "A" };
    expect(writeBody("close_ticket", args)).toBe(args);
    expect(writeBody("object:ticket.render", args)).toBe(args);
    expect(writeBody("object:ticket.list", args)).toBe(args);
    expect(writeBody("close_ticket")).toEqual({});
  });
  it("names the verb of a write only", () => {
    expect(writeVerb("object:ticket.create")).toBe("create");
    expect(writeVerb("object:ticket.list")).toBeNull();
    expect(writeVerb(7)).toBeNull();
  });
});

describe("writeBody refuses a file (STU-FILE Q6, task 5774)", () => {
  // Mutation (2026-12-09): drop the `holdsBytes` line of `writeBody` and this test turns red.
  it("throws for a Blob, a File, an ArrayBuffer and a view, at any depth, for every action", () => {
    const blob = new Blob([new Uint8Array([1])]);
    const cases: Record<string, unknown>[] = [
      { photo: blob },
      { data: { photo: new File([blob], "a.png") } },
      { id: "r1", data: { files: [{ id: "x" }, new ArrayBuffer(2)] } },
      { data: { deep: { a: { b: new Uint8Array(2) } } } },
    ];
    for (const args of cases) {
      for (const action of ["object:ticket.create", "object:ticket.update", "close_ticket"]) {
        expect(() => writeBody(action, args)).toThrow(BytesInWriteError);
        expect(() => writeBody(action, args)).toThrow(BYTES_REASON);
      }
    }
  });
  it("takes a file id, which is plain JSON", () => {
    expect(writeBody("object:expense.update", { id: "r1", receipt: { id: "f1" } })).toEqual({ id: "r1", data: { receipt: { id: "f1" } } });
    expect(holdsBytes({ receipt: { id: "f1" }, tags: ["a"], n: 1, none: null })).toBe(false);
    // Review P3-3 of PR 4227: an object that names one child twice, 30 levels deep, is read once at each level.
    // Mutation (2026-12-10): drop the `seen` set -> a billion reads, and this test never ends in its time.
    let deep: unknown = { x: 1 };
    for (let i = 0; i < 30; i += 1) deep = { a: deep, b: deep };
    expect(holdsBytes(deep)).toBe(false);
    expect(holdsBytes({ ok: deep, photo: new Blob([]) })).toBe(true);
  });
});
