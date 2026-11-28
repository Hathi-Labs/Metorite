/**
 * STU-LY-6 fence: which record the pane of a queue shows, and how a row of the list chooses it.
 *
 * Mutation 1: let `queuePane` fall back to the first row when `selected` names a row. "shows the chosen
 * row" turns red. Mutation 2: drop the `error` test of `queueReadFailed`. "never All clear over a failed
 * read" turns red. Mutation 3: keep `rec` in `queueLinkBase`. "a queue link opens no record panel" turns red.
 */
import { describe, expect, it } from "vitest";

import { parseRecordLink, recordLinkBase } from "./recordPageModel";
import {
  barLayoutsFor, isQueue, parseQueueLink, queueLinkBase, queueListNode, queuePane, queueReadFailed,
} from "./queueModel";

const rows = [{ id: "r1", title: "Laptop" }, { id: "r2", title: "Desk lamp" }];

describe("queuePane", () => {
  it("shows the chosen row when the list holds it", () => {
    expect(queuePane({ data: rows, error: null }, "r2")).toEqual({ kind: "item", row: rows[1], chosen: true });
  });
  it("shows the first row when nothing is chosen, or the choice left the list", () => {
    expect(queuePane({ data: rows, error: null }, null)).toEqual({ kind: "item", row: rows[0], chosen: false });
    expect(queuePane({ data: rows, error: null }, "gone")).toEqual({ kind: "item", row: rows[0], chosen: false });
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
    expect(out.props.data).toEqual({ title: "T", filterable: false });
    expect(out.props.source).toBe(node.props.source);
    expect(node.props.data.filterable).toBe(true);
  });
});
