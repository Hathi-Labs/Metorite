/**
 * STU-CF-R3 (task 5554): the sample rows and the action ids that a draft manifest carries, for the preview doors.
 * Mutation: read `samples` of the manifest without the cap of 8 -> "keeps at most 8 rows" turns red.
 */
import { describe, expect, it } from "vitest";

import { readFileSync } from "node:fs";
import path from "node:path";

import type { StudioDataDoor } from "./dataDoor";
import { DRAFT_PAGE_LINE, frameDoorActions, frameDoorSamples, pageDoorFor } from "./draftFrame";
import { manifestDetail } from "./realDoor";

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

// STU-CF-R3 (task 5554). The app page of a draft reads the app's own samples. A live app keeps the real door.
// Mutation: make `pageDoorFor` return `real()` for a draft -> the first case turns red.
describe("pageDoorFor (the app page of /studio/package-preview)", () => {
  const manifest = {
    objects: [{ name: "survey", fields: [{ key: "site", type: "text", label: "Site" }], samples: [{ site: "North" }, { site: "South" }] }],
  };
  const real = (): StudioDataDoor => ({ scope: "real", read: async () => { throw new Error("refused"); }, run: async () => ({ ok: false }) });

  it("gives a draft the preview door with the samples of the app, and never builds the real door", async () => {
    const detail = { ...manifestDetail("p1", "Site survey", "owner", manifest, []), draft: true, manifest };
    let built = 0;
    const door = pageDoorFor("p1", detail, () => { built += 1; return real(); });
    expect(built).toBe(0);
    expect(door.scope.startsWith("sample-frame:")).toBe(true);
    const rows = await door.read({ action: "object:survey.list" });
    expect(rows.slice(0, 2).map((r) => r.site)).toEqual(["North", "South"]);
    expect((await door.run("object:survey.create", {})).ok).toBe(false);
  });

  it("gives a live app the real door", () => {
    const detail = { ...manifestDetail("p1", "Site survey", "owner", manifest, []), manifest };
    expect(pageDoorFor("p1", detail, real).scope).toBe("real");
  });

  it("is what the page uses, and the page says the one draft line", () => {
    const src = readFileSync(path.join(__dirname, "../../app/studio/package-preview/page.tsx"), "utf8");
    expect(src).toMatch(/pageDoorFor\(pkg, d, \(\) => keeper\(/);
    expect(src).toContain("{DRAFT_PAGE_LINE}");
    expect(DRAFT_PAGE_LINE).toBe("Draft. This shows sample data. Publish the app to use real records.");
  });
});
