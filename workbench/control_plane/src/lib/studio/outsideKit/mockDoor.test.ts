// The mock door of the outside kit (ONE-6, task 5278).
//
// Mutations, each turns a case red:
//   - return the stored rows, not copies -> "a change to a read row changes no sample".
//   - accept any action in `read` -> "reads only the grammar of the real door".
//   - share one store between two doors -> "each door keeps its own rows".
import { describe, expect, it } from "vitest";

import { createMockDoor, installMockDoor, type MockRow } from "./mockDoor";

const VISITS: MockRow[] = [
  { id: "v1", title: "Install the press", status: "Planned" },
  { id: "v2", title: "Calibrate the line", status: "Closed" },
];

describe("the mock door", () => {
  it("lists and gets rows of an object", async () => {
    const door = createMockDoor({ visit: VISITS });
    expect(await door.read({ action: "object:visit.list" })).toEqual(VISITS);
    expect(await door.read({ action: "object:visit.get", args: { id: "v2" } })).toEqual([VISITS[1]]);
    expect(await door.read({ action: "object:customer.list" })).toEqual([]);
  });

  it("reads only the grammar of the real door", async () => {
    const door = createMockDoor({ visit: VISITS });
    for (const action of ["visit.list", "object:Visit.list", "object:visit.list;drop", "", "https://x.test"]) {
      expect(await door.read({ action })).toEqual([]);
    }
  });

  it("a change to a read row changes no sample", async () => {
    const door = createMockDoor({ visit: VISITS });
    const [row] = await door.read({ action: "object:visit.list" });
    row.title = "Changed";
    expect((await door.read({ action: "object:visit.list" }))[0].title).toBe("Install the press");
    expect(VISITS[0].title).toBe("Install the press");
  });

  it("creates, updates and deletes in memory", async () => {
    const door = createMockDoor({ visit: VISITS });
    const made = await door.run("object:visit.create", { title: "New" });
    expect(made.ok).toBe(true);
    expect((made.data as MockRow).id).toBe("mock-1");
    expect((await door.run("object:visit.update", { id: "v1", status: "Closed" })).ok).toBe(true);
    expect((await door.read({ action: "object:visit.get", args: { id: "v1" } }))[0].status).toBe("Closed");
    expect((await door.run("object:visit.delete", { id: "v2" })).ok).toBe(true);
    expect((await door.read({ action: "object:visit.list" })).map((r) => r.id)).toEqual(["v1", "mock-1"]);
    expect((await door.run("object:visit.update", { id: "nope" })).ok).toBe(false);
    expect((await door.run("fetch", {})).ok).toBe(false);
  });

  it("each door keeps its own rows", async () => {
    const one = createMockDoor({ visit: VISITS });
    const two = createMockDoor({ visit: VISITS });
    await one.run("object:visit.delete", { id: "v1" });
    expect(await two.read({ action: "object:visit.list" })).toHaveLength(2);
  });

  it("installs itself on window.cc", async () => {
    const target: { cc?: unknown } = {};
    const door = installMockDoor({ visit: VISITS }, target);
    expect(target.cc).toEqual({ door });
  });

  it("imports nothing, so the copy in the kit runs alone", async () => {
    const { readFileSync } = await import("node:fs");
    const src = readFileSync(new URL("./mockDoor.ts", import.meta.url), "utf-8");
    expect(src).not.toMatch(/^import /m);
    expect(src).not.toMatch(/\bfetch\(/);
  });
});
