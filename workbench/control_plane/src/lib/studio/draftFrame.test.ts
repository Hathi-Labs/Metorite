/**
 * STU-CF-R3 (task 5554): the sample rows and the action ids that a draft manifest carries, for the preview doors.
 * Mutation: read `samples` of the manifest without the cap of 8 -> "keeps at most 8 rows" turns red.
 */
import { describe, expect, it } from "vitest";

import { frameDoorActions, frameDoorSamples } from "./draftFrame";

describe("frameDoorSamples", () => {
  it("reads the samples of each object, keeps at most 8 rows and drops a row that is no object", () => {
    const manifest = {
      objects: [
        { name: "ticket", samples: [{ title: "A" }, "bad", null, { title: "B" }] },
        { name: "customer", samples: Array.from({ length: 12 }, (_, i) => ({ name: `C${i}` })) },
        { name: "empty", samples: [] },
        { name: "none" },
      ],
    };
    const out = frameDoorSamples(manifest);
    expect(out.ticket).toEqual([{ title: "A" }, { title: "B" }]);
    expect(out.customer).toHaveLength(8);
    expect(Object.keys(out)).toEqual(["ticket", "customer"]);
  });
  it("gives nothing for a manifest that is no manifest", () => {
    for (const m of [undefined, null, 3, {}, { objects: "x" }]) expect(frameDoorSamples(m)).toEqual({});
  });
});

describe("frameDoorActions", () => {
  it("lists the ids of the declared actions", () => {
    expect(frameDoorActions({ actions: [{ id: "close", uses: "object:t.update" }, { id: 4 }, null] })).toEqual(["close"]);
    expect(frameDoorActions(undefined)).toEqual([]);
  });
});
