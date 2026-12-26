/** Fence of task 6781: one picture loads at a time, and a turn that ends or leaves starts the next one. */
import { describe, expect, it } from "vitest";

import { makeTurns } from "./pictureQueue";

describe("makeTurns", () => {
  it("runs at most the given number, in order", () => {
    const ran: string[] = [];
    const t = makeTurns(1);
    const a = t.take(() => ran.push("a"));
    t.take(() => ran.push("b"));
    t.take(() => ran.push("c"));
    expect(ran).toEqual(["a"]);
    a();
    expect(ran).toEqual(["a", "b"]);
  });
  it("gives a turn back once, so a second call starts nothing", () => {
    const ran: string[] = [];
    const t = makeTurns(1);
    const a = t.take(() => ran.push("a"));
    for (const n of ["b", "c"]) t.take(() => ran.push(n));
    a();
    a();
    expect(ran).toEqual(["a", "b"]);
  });
  it("drops a picture that leaves before its turn", () => {
    const ran: string[] = [];
    const t = makeTurns(1);
    const a = t.take(() => ran.push("a"));
    const b = t.take(() => ran.push("b"));
    t.take(() => ran.push("c"));
    b();
    a();
    expect(ran).toEqual(["a", "c"]);
  });
});
