/**
 * STU-L4c-2 (task 5076). The Table and the Board in the frame of a custom screen only show rows.
 *
 * The kit build puts `kitGridWrites.ts` in the place of `components/studio/gridWrites.ts`. This
 * file does the same swap for the REAL `StudioTable` and `StudioBoard`, with `vi.mock`. So the
 * markup here is the markup of the frame. `studioKitClosure.test.ts` holds that the build does the
 * swap, and `e2e/studio-kit-frame.spec.ts` holds the same blocks in the browser.
 *
 * Mutation: drop `BLOCK_WRITES &&` from `update` or from the mover, or drop its branch from
 * `rowActions` or from `bulkActions` -> red.
 */
import { createElement } from "react";
import { renderToStaticMarkup } from "react-dom/server";
import { describe, expect, it, vi } from "vitest";

vi.mock("@/components/studio/gridWrites", () => import("@/lib/studio/kitGridWrites"));

import StudioBoard from "@/components/studio/StudioBoard";
import StudioTable from "@/components/studio/StudioTable";
import { parseBoard } from "./boardModel";
import { createBulkStore, parseBulkActions } from "./bulkAction";
import type { Row, StudioDataDoor } from "./dataDoor";
import { parseRowActions } from "./rowAction";
import { SAMPLE_FIELDS, SAMPLE_ROWS } from "./sampleDoor";

const KEYS = ["title", "status", "owner", "visit_date", "tags", "done"];
const FIELDS = SAMPLE_FIELDS.filter((f) => KEYS.includes(f.key));
const ROWS = SAMPLE_ROWS as unknown as Row[];
const run = vi.fn(async () => ({ ok: true }));
const door: StudioDataDoor = { scope: "screen:frame", read: async () => [], run };

/** Each prop that makes the app Table write: edit, a row action of each kind and a bulk action. */
const TABLE = {
  fields: FIELDS, editable: true, filterable: true, bulkScope: "p",
  rowActions: [
    { action: "mark_done", label: "Mark done", args: { id: "row.id" } },
    { action: "peek", label: "Peek", args: { id: "row.id" }, confirm: false },
  ],
  bulk: [{ action: "mark_done", label: "Mark all done", remove: false }],
};
const BOARD = {
  fields: FIELDS, groupBy: "status", titleField: "title", cardFields: ["owner", "tags"],
  update: "object:visit.update", phone: "switch",
};

describe("the write switch of the frame", () => {
  it("has the names of the app module, and only the frame value is false", async () => {
    const app = await vi.importActual<typeof import("@/components/studio/gridWrites")>("@/components/studio/gridWrites");
    const frame = await vi.importActual<typeof import("./kitGridWrites")>("./kitGridWrites");
    expect(Object.keys(frame).sort()).toEqual(Object.keys(app).sort());
    expect(app.BLOCK_WRITES).toBe(true);
    expect(frame.BLOCK_WRITES).toBe(false);
  });

  it("reads each write prop of these cases, so the frame leaves them out by the switch only", () => {
    expect(parseRowActions(TABLE.rowActions)).toHaveLength(2);
    expect(parseBulkActions(TABLE.bulk)).toHaveLength(1);
    const board = parseBoard(BOARD);
    expect(board.ok && board.config.update).toBe("object:visit.update");
  });
});

describe("StudioTable in the frame only shows rows", () => {
  it("draws no edit button, row action, select box or bulk bar, with each write prop set", () => {
    // A store with a ticked row would draw the bar at once, if the Table had a bulk action.
    const bulkStore = createBulkStore(door, "p");
    bulkStore.toggle(String(ROWS[0].id));
    const html = renderToStaticMarkup(createElement(StudioTable, {
      data: TABLE, rows: ROWS, door, source: { action: "object:visit.list" }, bulkStore,
    }));
    expect(html).toContain(String(ROWS[0].title));
    for (const mark of ["data-cell-edit", "data-edit-mark", "data-row-action", "data-row-end", "data-row-select",
      "data-bulk-bar", 'type="checkbox"', "Mark done", "Peek", "Mark all done", "Edit "]) {
      expect(html, mark).not.toContain(mark);
    }
    // No button at all: a header sorts on a press, and the filter is a text box.
    expect(html).not.toContain("<button");
    expect(html).toContain('aria-label="Filter rows"');
    expect(run).not.toHaveBeenCalled();
  });
});

describe("StudioBoard in the frame only shows rows", () => {
  it("draws no draggable card and no move button, with an update action set", () => {
    const html = renderToStaticMarkup(createElement(StudioBoard, { data: BOARD, rows: ROWS, door }));
    expect(html).toContain(String(ROWS[0].title));
    expect(html).not.toContain('draggable="true"');
    expect(html).not.toContain("another lane");
    expect(html).not.toContain('role="menu"');
    // The lane tabs of a phone stay: they only change what shows.
    expect(html).toContain("data-lane-switcher");
    expect(run).not.toHaveBeenCalled();
  });
});
