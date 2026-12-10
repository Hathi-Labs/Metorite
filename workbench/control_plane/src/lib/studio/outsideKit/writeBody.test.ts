import { describe, expect, it } from "vitest";

import { writeBody, writeVerb } from "./writeBody";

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
