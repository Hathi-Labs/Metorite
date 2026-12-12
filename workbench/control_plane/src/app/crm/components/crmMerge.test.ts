/**
 * CRX 6b (task 6131, crm_complete.md §12): duplicates and merge. The flag off draws
 * no section. Nothing here decides who may merge: the server does.
 */

import { readFileSync } from "node:fs";
import { join } from "node:path";

import { createElement, type ComponentProps } from "react";
import { renderToStaticMarkup } from "react-dom/server";
import { describe, expect, it, vi } from "vitest";

import { differing, firstPicks, mergeCopy, mergedLine, type Comparison, type MergeRecord } from "../lib/merge";
import { binLine, type BinRow } from "../lib/recycle";
import { visibleSections } from "../lib/settingsSections";
import { DuplicatesView } from "./DuplicatesCard";
import { RecycleBinView } from "./RecycleBinCard";

const read = (path: string) => readFileSync(join(__dirname, path), "utf-8");
const none = vi.fn();
const record = (id: string, title: string): MergeRecord => ({
  id, title, email: `${id}@x.test`, phone: null, company: "Acme", website: null,
  owner_email: null, created_at: "2026-12-11T00:00:00Z", last_activity_at: null,
});
const pair = { a: record("a", "Asha Rao"), b: record("b", "A. Rao"), why: "Same email" };
const two: Comparison = {
  keep: pair.a, other: pair.b, moves: ["2 deals", "14 timeline entries"],
  notes: ["The stage stays New."], refusal: null, seen: ["1", "2"],
  fields: [
    { key: "email", label: "Email", keep: "a@x.test", other: "b@x.test" },
    { key: "phone", label: "Phone", keep: "", other: "98" },
    { key: "title", label: "Title", keep: "Buyer", other: "Buyer" },
  ],
};
const handlers = {
  onEntity: none, onRetry: none, onMore: none, onCompare: none, onBack: none, onSwap: none,
  onPick: none, onMerge: none, onUndo: none, onOpenRecord: none,
};
const html = (more: Partial<ComponentProps<typeof DuplicatesView>> = {}) =>
  renderToStaticMarkup(
    createElement(DuplicatesView, {
      entity: "leads", error: null, handlers,
      data: { total: 1, page: 1, page_size: 25, capped: false, rows: [pair] }, ...more,
    }),
  );
const ids = (ctx: Parameters<typeof visibleSections>[0]) => visibleSections(ctx).map((s) => s.id);

describe("who sees it", () => {
  it("is a section of an admin of a Native CRM with the flag, and of nobody else", () => {
    const on = { isAdmin: true, mode: "native" as const, merge: true };
    expect(ids(on)).toContain("duplicates");
    expect(ids({ ...on, merge: undefined })).not.toContain("duplicates");
    expect(ids({ ...on, isAdmin: false })).not.toContain("duplicates");
    expect(ids({ ...on, mode: "mirror" })).not.toContain("duplicates");
    expect(read("../lib/useCrmMode.ts")).toContain("?.merge === true");
    expect(read("../page.tsx")).toContain("useMergeFlag(ctx.isAdmin)");
  });
});

describe("the list", () => {
  it("shows the two of each pair, and why", () => {
    const page = html();
    for (const word of ["Asha Rao", "A. Rao", "Same email", 'aria-label="Compare Asha Rao and A. Rao"'])
      expect(page).toContain(word);
  });

  it("says when there is none, when it loads, when it fails, and when there are more", () => {
    const empty = { total: 0, page: 1, page_size: 25, capped: false, rows: [] };
    expect(html({ data: empty })).toContain("No two leads look the same.");
    // The read has a bound, so an empty part is not an empty CRM.
    const part = html({ data: { ...empty, capped: true } });
    expect(part).toContain("There can be more.");
    expect(part).not.toContain("No two leads");
    expect(html({ data: empty, entity: "contacts" })).toContain("No two people look the same.");
    expect(html({ data: undefined })).toContain("Looking for duplicates");
    expect(html({ data: undefined, error: "No connection" })).toContain("Retry");
    expect(html({ data: { total: 26, page: 1, page_size: 25, capped: true, rows: [pair] } }))
      .toMatch(/1 of 26[\s\S]*Show more[\s\S]*more duplicates than one list shows/);
  });
});

describe("the compare", () => {
  it("shows which one stays, each value that differs, what moves and what to know", () => {
    const page = html({ two, picks: new Set(["phone"]) });
    for (const word of ["Stays", "Goes", "Keep the other one", "Pick the value to keep",
      "2 deals · 14 timeline entries", "The stage stays New.", "1 more field is the same."])
      expect(page).toContain(word);
    expect(page).not.toContain("Buyer");
    // A value that the kept record does not hold starts on the other one.
    expect(firstPicks(two.fields)).toEqual(["phone"]);
    expect(differing(two.fields).map((f) => f.key)).toEqual(["email", "phone"]);
    expect(page.match(/aria-checked="true"/g)).toHaveLength(2);
    expect(page).toMatch(/aria-checked="true" aria-label="Phone: 98, from A\. Rao"/);
  });

  it("does not merge two that the server refuses", () => {
    const page = html({ two: { ...two, refusal: "A converted lead cannot merge." } });
    expect(page).toContain("A converted lead cannot merge.");
    expect(page).toMatch(/<button[^>]*disabled=""[^>]*>(?:(?!<\/button>).)*Merge<\/button>|aria-disabled="true"[^>]*>(?:(?!<\/button>).)*Merge/);
  });

  it("asks first, and says where the other one goes", () => {
    expect(mergeCopy("contacts", two)).toMatchObject({
      title: "Merge these two people?",
      body: expect.stringContaining("A. Rao goes to the Recycle bin"),
    });
    expect(read("./DuplicatesCard.tsx")).toContain("onMerge: () => setAsking(true)");
  });
});

describe("the Undo", () => {
  const done = { id: "a", title: "Asha Rao", change_id: "c", moved: 16 };
  it("is in the line above the list, and in the Recycle bin for 30 days", () => {
    expect(mergedLine(done)).toBe("Merged into Asha Rao. 16 rows moved.");
    expect(mergedLine({ ...done, moved: 0 })).toBe("Merged into Asha Rao.");
    expect(html({ done })).toMatch(/16 rows moved\.[\s\S]*Open[\s\S]*Undo/);
    expect(html({ undone: "16 rows went back." })).toContain("16 rows went back.");
    const row: BinRow = {
      id: "1", record_id: "b", entity: "leads", title: "A. Rao", deleted_by: "x@x.test",
      deleted_at: "2026-12-11T00:00:00Z", goes_at: "2027-01-10T00:00:00Z", timeline_count: 0,
      left_out: 0, links_left_out: 0, merge_id: "c",
    };
    expect(binLine(row)).toMatch(/^Lead · Merged by x@x\.test on/);
    const bin = renderToStaticMarkup(createElement(RecycleBinView, {
      data: { total: 1, can_restore: true, page: 1, page_size: 50, rows: [row] }, error: null,
      onSearch: none, onRetry: none, onMore: none, onPutBack: none, onRemove: none,
    }));
    expect(bin).toContain("Undo merge");
    expect(bin).not.toContain("Put back<");
    expect(read("./RecycleBinCard.tsx")).toContain("row.merge_id ? await unmerge(row)");
  });

  it("sends what the screen showed, so a newer change is refused", () => {
    expect(read("../lib/merge.ts")).toContain("seen: two.seen");
  });
});
