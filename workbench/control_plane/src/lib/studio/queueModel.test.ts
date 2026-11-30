/**
 * STU-LY-6 fence: which record the pane of a queue shows, and how a row of the list chooses it.
 *
 * Mutation 1: let `queuePane` fall back to the first row when `selected` names a row. "shows the chosen
 * row" turns red. Mutation 4: drop `e.stopPropagation()` in `takeFrameLink`. "one click does one act" turns red.
 * Mutation 5: stop every link click. "lets a link outside a cell editor go on" turns red. Mutation 2: drop the `error` test of `queueReadFailed`. "never All clear over a failed
 * read" turns red. Mutation 3: keep `rec` in `queueLinkBase`. "a queue link opens no record panel" turns red.
 * Mutation 6: let `queueSteps` wrap round at an end. "stops at the ends" turns red. Mutation 7: drop the
 * `more` word of the position. "says of the first N" turns red.
 */
import { describe, expect, it } from "vitest";

import { parseRecordLink, recordLinkBase } from "./recordPageModel";
import {
  NOT_IN_LIST_SENTENCE, barLayoutsFor, focusDue, isQueue, parseQueueLink, queueLinkBase, queueListNode, queuePane,
  queueReadFailed, queueSteps, takeFrameLink,
} from "./queueModel";

const rows = [{ id: "r1", title: "Laptop" }, { id: "r2", title: "Desk lamp" }];

describe("queuePane", () => {
  it("shows the chosen row when the list holds it", () => {
    expect(queuePane({ data: rows, error: null }, "r2")).toEqual({ kind: "item", row: rows[1], chosen: true });
  });
  it("shows the first row when nothing is chosen", () => {
    expect(queuePane({ data: rows, error: null }, null)).toEqual({ kind: "item", row: rows[0], chosen: false });
  });
  it("shows no other record when the choice is not in the list, and says so", () => {
    expect(queuePane({ data: rows, error: null }, "gone")).toEqual({ kind: "missing" });
    expect(NOT_IN_LIST_SENTENCE).toBe("That item is not in this list.");
  });
  it("loads while the list loads", () => {
    expect(queuePane({ data: undefined, error: null }, "r1")).toEqual({ kind: "loading" });
  });
  it("shows nothing beside All clear or No match: the list is empty", () => {
    expect(queuePane({ data: [], error: null }, "r1")).toEqual({ kind: "none" });
  });
  it("shows nothing while the list shows an error, a 401 or a 403", () => {
    for (const error of ["read failed", "HTTP 401", "HTTP 403"]) {
      expect(queuePane({ data: undefined, error }, "r1")).toEqual({ kind: "none" });
      expect(queuePane({ data: [], error }, null)).toEqual({ kind: "none" });
    }
  });
  it("keeps the item when a reload failed over rows that the list still shows", () => {
    expect(queuePane({ data: rows, error: "read failed" }, "r2")).toMatchObject({ kind: "item", row: rows[1] });
  });
});

describe("queueReadFailed", () => {
  it("never All clear over a failed read, also with an old empty answer", () => {
    expect(queueReadFailed({ data: [], error: "read failed" })).toBe(true);
    expect(queueReadFailed({ data: undefined, error: "read failed" })).toBe(true);
    expect(queueReadFailed({ data: [], error: null })).toBe(false);
    expect(queueReadFailed({ data: rows, error: "read failed" })).toBe(false);
  });
});

describe("the queue link", () => {
  it("chooses a row and keeps the page, the search and the filters", () => {
    const base = queueLinkBase("pkg=p1&page=q&q=lamp&f.status=Open&sel=r1");
    expect(base).toBe("?pkg=p1&page=q&q=lamp&f.status=Open&sel=");
    expect(parseQueueLink(`${base}r2`)).toBe("r2");
  });
  it("a queue link opens no record panel: it drops rec, ro, rtab and full", () => {
    const href = `${queueLinkBase("pkg=p1&ro=job&rec=r9&rtab=files&full=1")}r2`;
    expect(parseRecordLink(href)).toBeNull();
    expect(href).not.toMatch(/rec=|ro=|rtab=|full=/);
  });
  it("is not a record link, and a record link is not a queue link", () => {
    expect(parseQueueLink(`${recordLinkBase("pkg=p1&sel=r1", "job")}r2`)).toBeNull();
    expect(parseQueueLink("/projects?sel=r1")).toBeNull();
    expect(parseQueueLink("?pkg=p1")).toBeNull();
    expect(queueLinkBase("")).toBe("?sel=");
  });
});

describe("the bar and the list of a queue", () => {
  it("offers no Table and Board switch on a queue page", () => {
    expect(barLayoutsFor("work_queue", ["table", "board"])).toEqual(["table"]);
    expect(barLayoutsFor("approval_queue", ["table", "board"])).toEqual(["table"]);
    expect(barLayoutsFor("table_workspace", ["table", "board"])).toEqual(["table", "board"]);
    expect(isQueue("board")).toBe(false);
  });
  it("turns off the box that filters rows in the browser, and keeps the rest of the node", () => {
    const node = { type: "template", props: { name: "dataGrid", source: { action: "a" }, data: { title: "T", filterable: true } } };
    const out = queueListNode(node);
    expect(out.props.data).toEqual({ title: "T", filterable: false, sortable: false });
    expect(out.props.source).toBe(node.props.source);
    expect(node.props.data.filterable).toBe(true);
  });
});

describe("focusDue", () => {
  it("moves the focus once for each choice, and only when the pane shows the chosen record", () => {
    const choice = { id: "r2", n: 3 };
    // The URL has not changed yet: the pane still shows the old record, so the focus waits for the new title.
    expect(focusDue(choice, 2, "r1")).toBe(false);
    expect(focusDue(choice, 2, "r2")).toBe(true);
    // Handled: a later filter edit or draw does not move the focus again.
    expect(focusDue(choice, 3, "r2")).toBe(false);
  });
  it("does not move the focus on a return to the page, or with no choice", () => {
    // The pane starts with `handled` at the count of the earlier visit.
    expect(focusDue({ id: "r2", n: 3 }, 3, "r2")).toBe(false);
    expect(focusDue(null, 0, "r1")).toBe(false);
  });
});

describe("takeFrameLink", () => {
  const click = (over: Partial<Record<"button" | "metaKey" | "ctrlKey" | "shiftKey" | "altKey" | "defaultPrevented", unknown>> = {}) => {
    const calls = { prevent: 0, stop: 0 };
    const e = {
      defaultPrevented: false, button: 0, metaKey: false, ctrlKey: false, shiftKey: false, altKey: false, ...over,
      preventDefault: () => { calls.prevent += 1; },
      stopPropagation: () => { calls.stop += 1; },
    } as Parameters<typeof takeFrameLink>[0];
    return { e, calls };
  };
  it("one click does one act: a link click stops, so the cell editor around the link does not start", () => {
    const { e, calls } = click();
    expect(takeFrameLink(e, "?page=q&sel=r2", true, true)).toEqual({ kind: "choose", id: "r2" });
    expect(calls).toEqual({ prevent: 1, stop: 1 });
    const open = click();
    expect(takeFrameLink(open.e, "?page=t&ro=job&rec=r2", false, true)).toEqual({ kind: "open", object: "job", id: "r2" });
    expect(open.calls).toEqual({ prevent: 1, stop: 1 });
  });
  it("lets a link outside a cell editor go on, so a board keeps its own click handlers", () => {
    const { e, calls } = click();
    expect(takeFrameLink(e, "?page=b&ro=job&rec=r2", false)).toEqual({ kind: "open", object: "job", id: "r2" });
    expect(calls).toEqual({ prevent: 1, stop: 0 });
  });
  it("lets a click outside a link go on to the inline edit of the cell", () => {
    const { e, calls } = click();
    expect(takeFrameLink(e, null, true)).toBeNull();
    expect(takeFrameLink(e, "/projects?task=1", false)).toBeNull();
    expect(calls).toEqual({ prevent: 0, stop: 0 });
  });
  it("keeps the browser's act for a modifier key or another button", () => {
    for (const over of [{ metaKey: true }, { ctrlKey: true }, { shiftKey: true }, { altKey: true }, { button: 1 }, { defaultPrevented: true }]) {
      const { e, calls } = click(over);
      expect(takeFrameLink(e, "?sel=r2", true)).toBeNull();
      expect(calls).toEqual({ prevent: 0, stop: 0 });
    }
  });
  it("reads a sel link as a record link off a queue page, so it does nothing there", () => {
    const { e, calls } = click();
    expect(takeFrameLink(e, "?sel=r2", false)).toBeNull();
    expect(calls.stop).toBe(0);
  });
});

describe("queueSteps (STU-LY-6b)", () => {
  const three = [{ id: "a" }, { id: "b" }, { id: "c" }];
  it("steps to the row before and after the shown one, and says its place", () => {
    expect(queueSteps(three, "b")).toEqual({ prev: "a", next: "c", position: "2 of 3" });
  });
  it("stops at the ends, and never wraps", () => {
    expect(queueSteps(three, "a")).toEqual({ prev: null, next: "b", position: "1 of 3" });
    expect(queueSteps(three, "c")).toEqual({ prev: "b", next: null, position: "3 of 3" });
  });
  it("says of the first N when the list holds only the first rows of the store", () => {
    expect(queueSteps(three, "c", true)?.position).toBe("3 of the first 3");
  });
  it("gives nothing with no item, no rows, or an id that the list does not hold", () => {
    expect(queueSteps(three, null)).toBeNull();
    expect(queueSteps(undefined, "a")).toBeNull();
    expect(queueSteps([], "a")).toBeNull();
    expect(queueSteps(three, "zzz")).toBeNull();
  });
});
