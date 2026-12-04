/**
 * STU-LY-2b fence: an edit of the draft leaves no `bulk` id that the validator would refuse.
 *
 * Mutation 1: keep `bulk` in `setPageLayout`. "a layout that is no table workspace" turns red.
 * Mutation 2: drop the `pruneBulk` call of `setRegionViews`. "another main view" turns red.
 * Mutation 3: drop the `pruneBulk` call of `updateView`. "a new object of the main view" turns red.
 * Mutation 4: prune on a title change too. "a title change keeps each id" turns red.
 * Mutation 5: drop the `fit` call of `removeField`. "a field that empties a set" turns red.
 */
import { describe, expect, it } from "vitest";

import { pruneBulk } from "./bulkEdit";
import { removeField, removeObject, removeView, renameObject, updateField, updateView } from "./draftEdit";
import { setPageLayout, setRegionViews } from "./layoutEdit";

const deepFreeze = <T,>(x: T): T => {
  if (x && typeof x === "object" && !Object.isFrozen(x)) { Object.freeze(x); for (const v of Object.values(x as object)) deepFreeze(v); }
  return x;
};

type Page = Record<string, unknown>;
const pageOf = (m: unknown, i = 0) => (m as { pages: Page[] }).pages[i];

const draft = (bulk: string[] = ["close_visit", "remove_visit"]) => deepFreeze({
  studio: 1,
  objects: [
    { name: "visit", fields: [{ key: "name", type: "text" }] },
    { name: "note", fields: [{ key: "name", type: "text" }] },
  ],
  actions: [
    { id: "close_visit", uses: "object:visit.update", set: { name: "closed" } },
    { id: "remove_visit", uses: "object:visit.delete" },
    { id: "remove_note", uses: "object:note.delete" },
  ],
  views: [
    { id: "visits", block: "table", object: "visit" },
    { id: "visits_two", block: "table", source: { object: "visit" } },
    { id: "notes", block: "table", object: "note" },
  ],
  pages: [
    { id: "p", title: "P", layout: "table_workspace", regions: { main: ["visits"] }, bulk },
    { id: "q", title: "Q", layout: "table_workspace", regions: { main: ["notes"] }, bulk: ["remove_note"] },
  ],
});

describe("a change of layout", () => {
  for (const layout of ["list_detail", "board", "dashboard", null] as const) {
    it(`a layout that is no table workspace holds no bulk: ${layout ?? "free grid"}`, () => {
      const m = draft();
      const out = setPageLayout(m, "p", layout);
      expect(out).not.toBe(m);
      expect("bulk" in pageOf(out)).toBe(false);
      expect(pageOf(out, 1).bulk).toEqual(["remove_note"]);
    });
  }
});

describe("a change of the main view", () => {
  it("another main view keeps the ids that fit its object, and drops the others", () => {
    const same = setRegionViews(draft(), "p", "main", ["visits_two"]);
    expect(pageOf(same).bulk).toEqual(["close_visit", "remove_visit"]);
    const other = setRegionViews(draft(["close_visit", "remove_note"]), "p", "main", ["notes"]);
    expect(pageOf(other).bulk).toEqual(["remove_note"]);
    expect("bulk" in pageOf(setRegionViews(draft(), "p", "main", ["notes"]))).toBe(false);
  });

  it("a new object of the main view drops the ids of the old object, on that page only", () => {
    const m = draft();
    const out = updateView(m, "visits", { object: "note" });
    expect("bulk" in pageOf(out)).toBe(false);
    expect(pageOf(out, 1).bulk).toEqual(["remove_note"]);
    expect(pageOf(m).bulk).toEqual(["close_visit", "remove_visit"]);
  });

  it("a title change keeps each id, and so does the object of a view that is no main view", () => {
    // A wrong id that a person wrote stays: an edit that moves no object removes nothing.
    const m = draft(["close_visit", "ghost"]);
    expect(pageOf(updateView(m, "visits", { title: "All" })).bulk).toEqual(["close_visit", "ghost"]);
    expect(pageOf(updateView(m, "visits_two", { object: "note" })).bulk).toEqual(["close_visit", "ghost"]);
  });
});

describe("each other edit of the draft", () => {
  const two = () => {
    const m = draft();
    return deepFreeze({
      ...m,
      objects: [{ name: "visit", fields: [{ key: "name", type: "text" }, { key: "state", type: "text" }] }, m.objects[1]],
      actions: [
        ...m.actions,
        { id: "park_visit", uses: "object:visit.update", set: { name: "parked", state: "parked" } },
      ],
      pages: [{ ...m.pages[0], bulk: ["close_visit", "park_visit", "remove_visit"] }, m.pages[1]],
    });
  };

  it("a field that empties a set takes its action out of bulk", () => {
    const out = removeField(two(), "visit", "name");
    expect(pageOf(out).bulk).toEqual(["park_visit", "remove_visit"]);
    expect(pageOf(out, 1).bulk).toEqual(["remove_note"]);
    // With one action only, the key goes.
    const one = deepFreeze({ ...two(), pages: [{ ...two().pages[0], bulk: ["close_visit"] }] });
    expect("bulk" in pageOf(removeField(one, "visit", "name"))).toBe(false);
  });

  it("a field that leaves a set with a key keeps each id", () => {
    expect(pageOf(removeField(two(), "visit", "state")).bulk).toEqual(["close_visit", "park_visit", "remove_visit"]);
  });

  it("a deleted object takes its actions out of bulk, and its table page goes", () => {
    const out = removeObject(two(), "note") as { pages: Page[] };
    expect(out.pages.map((p) => p.id)).toEqual(["p"]);
    expect(out.pages[0].bulk).toEqual(["close_visit", "park_visit", "remove_visit"]);
  });

  it("a deleted main view takes its page, and the bulk of the page with it", () => {
    const out = removeView(two(), "visits") as { pages: Page[] };
    expect(out.pages.map((p) => p.id)).toEqual(["q"]);
    expect(out.pages[0].bulk).toEqual(["remove_note"]);
  });

  it("a new label or a new field type keeps each id, because no action loses its set", () => {
    const kept = ["close_visit", "park_visit", "remove_visit"];
    expect(pageOf(renameObject(two(), "visit", "Site visit")).bulk).toEqual(kept);
    expect(pageOf(updateField(two(), "visit", "name", { type: "longText", label: "Site" })).bulk).toEqual(kept);
  });
});

describe("pruneBulk", () => {
  it("returns the same object when nothing changes, and when the main view is not declared", () => {
    const m = draft();
    expect(pruneBulk(m, () => true)).toBe(m);
    const lost = deepFreeze({ ...m, views: [] });
    expect(pruneBulk(lost, () => true)).toBe(lost);
    expect(pruneBulk(null, () => true)).toBeNull();
  });
});
