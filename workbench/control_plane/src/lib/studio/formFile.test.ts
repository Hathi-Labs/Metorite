/**
 * Fence of task 6781: a file field of a ready form takes a file, and no id shows.
 *
 * Mutation 1: let `fileWay` give "upload" with `uploads` false. "takes no file" turns red.
 * Mutation 2: throw on the first fault in `sendFiles`. "goes on after a file that failed" turns red.
 * Mutation 3: return the id in `fileWords`. "never shows an id" turns red.
 */
import { describe, expect, it, vi } from "vitest";

import { displayValue, fileLabel } from "./blocks";
import type { StudioDataDoor } from "./dataDoor";
import { FILE_FAILED_LINE, fileWay, fileWords, objectOfAction, sendFiles } from "./formFile";

const ID = (n: number) => `00000000-0000-4000-8000-00000000000${n}`;
const door = (over: Partial<StudioDataDoor>) => ({ scope: "a:live", read: vi.fn(), run: vi.fn(), ...over }) as unknown as StudioDataDoor;
const file = (name: string) => Object.assign(new Blob(["x"], { type: "image/png" }), { name });

describe("fileWay", () => {
  const upload = vi.fn();
  const pickFile = vi.fn();
  it("sends through the page, or asks the parent of a frame", () => {
    expect(fileWay(door({ upload }), true)).toBe("upload");
    expect(fileWay(door({ pickFile }), true)).toBe("pick");
  });
  it("takes no file with the switch off, in the preview, or with a door that has no way", () => {
    expect(fileWay(door({ upload }), false)).toBeNull();
    expect(fileWay(door({ upload, sample: true }), true)).toBeNull();
    expect(fileWay(door({}), true)).toBeNull();
  });
});

describe("sendFiles", () => {
  it("sends one at a time, to the field of the object, in the order of the pick", async () => {
    let open = 0;
    const upload = vi.fn(async (_o: string, _f: string, f: Blob & { name?: string }) => {
      open += 1;
      expect(open).toBe(1);
      await Promise.resolve();
      open -= 1;
      return { id: f.name === "a.png" ? ID(1) : ID(2), name: f.name ?? "", mime: "image/png", size: 1 };
    });
    const seen: string[] = [];
    const out = await sendFiles(door({ upload }), "visit", "photo", [file("a.png"), file("b.png")], (f) => seen.push(f.id));
    expect(upload.mock.calls.map((c) => c.slice(0, 2))).toEqual([["visit", "photo"], ["visit", "photo"]]);
    expect(seen).toEqual([ID(1), ID(2)]);
    expect(out).toEqual({ added: [{ id: ID(1), name: "a.png" }, { id: ID(2), name: "b.png" }], faults: [] });
  });

  it("goes on after a file that failed, and says the sentence of the route with the name", async () => {
    const upload = vi.fn()
      .mockRejectedValueOnce(new Error("The file is larger than 10 MB."))
      .mockResolvedValueOnce({ id: ID(2), name: "b.png", mime: "image/png", size: 1 });
    const out = await sendFiles(door({ upload }), "visit", "photo", [file("a.png"), file("b.png")], () => {});
    expect(out.faults).toEqual(["a.png: The file is larger than 10 MB."]);
    expect(out.added.map((f) => f.id)).toEqual([ID(2)]);
  });

  it("says the general line for a fault with no words", async () => {
    const out = await sendFiles(door({ upload: vi.fn().mockRejectedValue(null) }), "visit", "photo", [file("a.png")], () => {});
    expect(out.faults).toEqual([FILE_FAILED_LINE]);
  });
});

describe("the words of a file", () => {
  it("never shows an id: the name, else a number, else that a file is there", () => {
    expect(fileWords([ID(1)], 0, { [ID(1)]: "gate.jpg" })).toBe("gate.jpg");
    expect(fileWords([ID(1)], 0, {})).toBe("File attached");
    expect(fileWords([ID(1), ID(2)], 1, {})).toBe("File 2");
  });
  it("gives a cell the same words as the record page, for one file and for many", () => {
    const f = { key: "photo", type: "file" as const, label: "Photo" };
    expect(displayValue(f, { id: ID(1) })).toBe("File attached");
    expect(displayValue({ ...f, many: true }, [{ id: ID(1) }, { id: ID(2) }])).toBe("2 files");
    expect(displayValue(f, null)).toBe("");
    expect(fileLabel({ id: ID(1) })).toBe(displayValue(f, { id: ID(1) }));
  });
});

describe("objectOfAction", () => {
  it("reads the object of a create or an update, and of no other action", () => {
    expect(objectOfAction("object:visit.create")).toBe("visit");
    expect(objectOfAction("object:visit.update")).toBe("visit");
    for (const a of ["object:visit.delete", "close_visit", "object:Visit.create"]) expect(objectOfAction(a)).toBeNull();
  });
});
