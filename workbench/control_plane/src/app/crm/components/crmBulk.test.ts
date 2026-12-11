/**
 * CRX 6c (task 6130, crm_complete.md §12): the bulk edit of a list. No flag, no
 * checkbox. The ticks, the count of the filter, and what the dialog says before
 * and after. Nothing here writes: the server does.
 */

import { readFileSync } from "node:fs";
import { join } from "node:path";

import { createElement } from "react";
import { renderToStaticMarkup } from "react-dom/server";
import { describe, expect, it, vi } from "vitest";

import * as be from "../lib/bulkEdit";
import type { BulkRun } from "../lib/bulkEdit";
import { BulkBar, BulkSteps } from "./BulkEdit";
import { RecordCards, type RowPick } from "./RecordList";

const read = (path: string) => readFileSync(join(__dirname, path), "utf-8");
const none = vi.fn();

const run = (more: Partial<BulkRun> = {}): BulkRun => ({
  id: "1", entity: "leads", title: "Owner set to Asha Rao", state: "draft", paused: false,
  total: 6, done: 0, counts: { change: 3, same: 2, gone: 1 }, can_undo: false, left_out: [], ...more,
});
const steps = (more: Partial<BulkRun> = {}) =>
  renderToStaticMarkup(createElement(BulkSteps, { run: run(more), busy: false, onAct: none, onBack: none, onClose: none }));

describe("the ticks", () => {
  it("ticks one row, and the same one again", () => {
    const one = be.togglePick(be.NO_PICK, "a", ["a", "b"]);
    expect(one).toEqual({ all: false, ids: ["a"] });
    expect(be.togglePick(one, "a", ["a", "b"])).toEqual(be.NO_PICK);
  });
  it("keeps the rows on screen when one of 'all' goes", () => {
    expect(be.togglePick({ all: true, ids: [] }, "b", ["a", "b", "c"])).toEqual({ all: false, ids: ["a", "c"] });
  });
  it("ticks each row on screen, up to the cap of the server", () => {
    const many = Array.from({ length: 1200 }, (_, i) => String(i));
    expect(be.pickScreen(true, many).ids).toHaveLength(be.MAX_TICKED);
    expect(be.pickScreen(false, many)).toEqual(be.NO_PICK);
  });
  it("sends the filter for 'all', and no filter for ticked rows", () => {
    expect(be.bulkPath("leads", { all: true, ids: [] }, "?q=steel&custom.x.in=a%2Cb")).toBe(
      "/bulk?q=steel&custom.x.in=a%2Cb&entity=leads",
    );
    expect(be.bulkPath("deals", { all: false, ids: ["a"] }, "?q=steel")).toBe("/bulk?entity=deals");
  });
});

describe("the words", () => {
  it("counts the filter, and says when it is one", () => {
    expect(be.selectAllText(1214, "leads", true)).toBe("Select all 1,214 leads of this filter");
    expect(be.selectAllText(1, "contacts", false)).toBe("Select all 1 person");
    expect(be.selectedText({ all: true, ids: [] }, 214, "deals")).toBe("All 214 deals selected");
  });
  it("says each record that does not change", () => {
    const html = steps();
    expect(html).toContain("3 leads will change.");
    expect(html).toContain("2 leads already have this value.");
    expect(html).toContain("1 lead cannot change: deleted since you selected.");
    expect(html).toContain("Change 3 leads");
    expect(html).toContain("Nobody gets a message.");
  });
  it("offers no start when nothing would change", () => {
    expect(steps({ counts: { change: 0, same: 6, gone: 0 } })).toMatch(/<button[^>]*disabled[^>]*>[^]*?Change 0 leads/);
  });
  it("offers one Undo after the end, and names what a rule refused", () => {
    const html = steps({
      state: "done", counts: { changed: 3, skipped: 2, bad: 60 }, can_undo: true,
      left_out: [{ name: "Ben Roy", why: "A rule says no." }],
    });
    expect(html).toContain("3 leads changed, 2 had the value already, 60 did not change.");
    expect(html).toContain("Ben Roy");
    expect(html).toContain("And 59 more.");
    expect(html).toContain("Undo");
    expect(steps({ state: "undone", counts: { back: 2, kept: 1, gone: 1 } })).toContain(
      "2 leads put back, 1 kept, because somebody changed the value since, 1 deleted since.",
    );
  });
});

describe("the list", () => {
  const cards = (pick?: RowPick) =>
    renderToStaticMarkup(
      createElement(RecordCards, {
        rows: [{ id: "1", first_name: "Asha", last_name: "Rao" }], columns: [{ key: "first_name", label: "Name" }],
        extra: [], ctx: { statuses: [], mode: "native" }, onOpen: none, pick,
      }),
    );
  it("draws no checkbox with no ticks to hold", () => {
    expect(cards()).not.toContain("checkbox");
  });
  it("draws a real, named checkbox beside the button of the row, and not in it", () => {
    const html = cards({ has: () => true, onToggle: none, onAll: none });
    expect(html).toMatch(/<label[^>]*><input[^>]*aria-label="Select Asha Rao"[^>]*type="checkbox"|<input[^>]*type="checkbox"[^>]*aria-label="Select Asha Rao"/);
    expect(html.indexOf("</label>")).toBeLessThan(html.indexOf("<button"));
  });
  it("offers the whole filter until it is picked", () => {
    const bar = (all: boolean) =>
      renderToStaticMarkup(
        createElement(BulkBar, {
          entity: "leads", picked: { all, ids: all ? [] : ["1"] }, total: 9, filtered: true, onAll: none, onClear: none, onEdit: none,
        }),
      );
    expect(bar(false)).toContain("Select all 9 leads of this filter");
    expect(bar(true)).not.toContain("Select all");
  });
  it("is behind the flag and the admin, and reads the query of the list", () => {
    const page = read("../page.tsx");
    expect(page).toContain('const bulkFlag = useBulkFlag(ctx.mode === "native") && ctx.isAdmin;');
    expect(page).toMatch(/pick=\{\s*bulkFlag\s*\?/);
    expect(page).toContain("const picked = bulkFlag && bulkPick.on === bulkOn ? bulkPick.picked : NO_PICK;");
    expect(page).toContain("exportQuery(listEntity, loadView)");
  });
});
