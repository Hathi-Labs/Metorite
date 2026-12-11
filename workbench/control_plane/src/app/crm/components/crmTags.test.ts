/**
 * The tags of the CRM (CRX 6e, task 6132): the filter of a list, the box, the
 * chips, and the places that show nothing with the flag off.
 * Spec: `project-docs/specs/crm_complete.md` §12 6e.
 */
import { readFileSync } from "node:fs";
import { join } from "node:path";

import { createElement } from "react";
import { renderToStaticMarkup } from "react-dom/server";
import { describe, expect, it, vi } from "vitest";

import { ACCENT_HUES, statusAccent } from "@/lib/statusAccent";

import { customFilters, pruneFilters } from "../lib/filterBar";
import { visibleSections } from "../lib/settingsSections";
import * as tg from "../lib/tags";
import { DEFAULT_VIEW, type CrmView } from "../lib/urlState";
import { BulkBar } from "./BulkEdit";
import { TagChips } from "./RecordTags";
import { TagsView } from "./TagsCard";

const read = (path: string) => readFileSync(join(__dirname, path), "utf-8");
const expo = { id: "t1", name: "Expo 2026", color: "blue", records: 3 };
const vip = { id: "t2", name: "VIP", color: "amber", records: 1 };
const none = vi.fn();

describe("the filter of a list", () => {
  const view = (ids: string[]): CrmView => ({ ...DEFAULT_VIEW, custom: ids.length ? { [tg.TAG]: ids } : {} });

  it("offers each tag by its id, under the name", () => {
    const [found] = tg.tagFilters(true, [expo, vip], view([]));
    expect(found.def.label).toBe("Tag");
    expect(found.def.options).toEqual([
      { value: "t1", label: "Expo 2026" },
      { value: "t2", label: "VIP" },
    ]);
  });

  it("shows nothing off the flag, or with no tag and no filter", () => {
    expect(tg.tagFilters(false, [expo], view(["t1"]))).toEqual([]);
    expect(tg.tagFilters(true, [], view([]))).toEqual([]);
  });

  it("never hides a filter in force: a deleted tag and a read on its way have a name", () => {
    expect(tg.tagFilters(true, [expo], view(["gone"]))[0].def.options).toContainEqual({ value: "gone", label: "A deleted tag" });
    expect(tg.tagFilters(true, null, view(["t1"]))[0].def.options).toEqual([{ value: "t1", label: "Loading…" }]);
  });

  it("stays in the view while tags are on, and goes by the name Tag when they are off", () => {
    const on = pruneFilters(view(["t1"]), tg.withTags([], true), false);
    expect(on.view.custom[tg.TAG]).toEqual(["t1"]);
    const off = pruneFilters(view(["t1"]), tg.withTags([], false), false);
    expect(off.view.custom).toEqual({});
    expect(off.removed).toEqual(["Tag"]);
    expect(tg.withTags(null, true)).toBeNull();
    expect(customFilters([], true)).toEqual([]);
  });
});

describe("the box that finds or makes a tag", () => {
  it("offers a new tag only for a name that no tag has", () => {
    expect(tg.tagHits([expo, vip], "  expo   2026 ").map((h) => h.id)).toEqual(["t1"]);
    const hits = tg.tagHits([expo, vip], " Fair  day");
    expect(hits.map((h) => h.name)).toEqual(["New tag: Fair day"]);
    expect(tg.newName(hits[0].id)).toBe("Fair day");
    expect(tg.newName("t1")).toBeNull();
  });

  it("leaves out the tags on the record, and makes none with a comma", () => {
    expect(tg.tagHits([expo, vip], "", [expo]).map((h) => h.id)).toEqual(["t2"]);
    // It is on the record already, so a second one is not offered.
    expect(tg.tagHits([expo, vip], "expo 2026", [expo])).toEqual([]);
    expect(tg.tagHits([], "a, b")).toEqual([]);
  });
});

describe("the colours", () => {
  it("come from the one vocabulary", () => {
    for (const color of ACCENT_HUES) expect(tg.tagChip(color)).toBe(statusAccent({ color }).chip);
    for (const file of ["RecordTags.tsx", "TagsCard.tsx", "../lib/tags.ts"]) {
      expect(read(file)).not.toMatch(/#[0-9a-f]{6}\b|(bg|text)-(red|blue|green|amber|violet)-\d/i);
    }
  });
});

describe("what a member sees", () => {
  it("draws a chip with a way to take it off", () => {
    const html = renderToStaticMarkup(createElement(TagChips, { tags: [expo], busy: false, onRemove: none }));
    expect(html).toContain("Expo 2026");
    expect(html).toContain('aria-label="Take off the tag Expo 2026"');
  });

  it("gives an admin the rename, the colour and the delete, with the records", () => {
    const html = renderToStaticMarkup(
      createElement(TagsView, {
        tags: [expo, vip], busy: false, error: null, onRetry: none,
        handlers: { onRename: async () => true, onColor: none, onDelete: none },
      }),
    );
    for (const words of ["3 records", "1 record<", "Rename", "Delete", "Colour of VIP"]) expect(html).toContain(words);
    expect(tg.deleteText(expo)).toContain("It comes off 3 records. No record is deleted.");
  });

  it("keeps the new name in the box until it is saved", () => {
    const card = read("TagsCard.tsx");
    expect(card).toContain("(await handlers.onRename(tag, name))) setDraft(null)");
    expect(card).toMatch(/await doing\(\);\s+return true;\s+} catch \(exc\) {[^}]+return false;/);
  });

  it("shows the settings section and the bulk button with tags only", () => {
    const ids = (tags?: boolean, isAdmin = true) =>
      visibleSections({ isAdmin, mode: "native", tags }).map((s) => s.id);
    expect(ids(true)).toContain("tags");
    expect(ids()).not.toContain("tags");
    expect(ids(true, false)).not.toContain("tags");
    const bar = (tags: boolean) =>
      renderToStaticMarkup(
        createElement(BulkBar, {
          entity: "leads", picked: { all: false, ids: ["a"] }, total: 3, filtered: false, tags,
          onAll: none, onClear: none, onEdit: none,
        }),
      );
    expect(bar(true)).toContain("Tags");
    expect(bar(false)).not.toContain("Tags");
  });

  it("the page draws tags only while the server says that they are on", () => {
    const page = read("../page.tsx");
    expect(page).toMatch(/tags=\{\s*tags\.on \? \(\s*<RecordTags/);
    expect(read("../lib/useTags.ts")).toContain("mode.body?.tags === true");
    expect(read("../lib/useTags.ts")).toMatch(/on \? \(counts/);
  });
});
