/**
 * WS-39 LOG-7: the words and the query of the section "Deleted work".
 * Spec: project-docs/specs/project_management_app.md §3.8a.9 and §3.8a.10.
 */
import { createElement } from "react";
import { renderToStaticMarkup } from "react-dom/server";
import { describe, expect, it, vi } from "vitest";

import { DeletedItemView, DeletedListView } from "../components/DeletedWork";
import {
  asHistoryRows,
  DELETED_ADMIN_ONLY,
  DELETED_EMPTY,
  DELETED_FAILED,
  DELETED_NO_MATCH,
  deletedLine,
  deletedName,
  deletedQuery,
  type DeletedRow,
  filterCount,
  NO_FILTERS,
  valueWords,
} from "./deletedWork";

const NOW = new Date("2026-12-31T10:00:00Z");
const row = (over: Partial<DeletedRow> = {}): DeletedRow => ({
  kind: "task", id: "t1", name: "Steel order", ref: "#12", project_name: "Yard",
  deleted_at: "2026-12-30T09:05:00+00:00", deleted_by: { address: "priya@acme.test", name: "Priya Rao" },
  on_behalf_of: null, channel: "app", deleted_with: null, ...over,
});

describe("the query", () => {
  it("is empty with no filter, and trims the words", () => {
    expect(deletedQuery(NO_FILTERS)).toBe("");
    expect(deletedQuery({ ...NO_FILTERS, q: "  steel & co " })).toBe("?q=steel+%26+co");
  });
  it("sends the whole last day of the reader, because the route leaves `until` out", () => {
    const got = new URLSearchParams(deletedQuery({ ...NO_FILTERS, from: "2026-12-30", to: "2026-12-31" }));
    expect(got.get("since")).toBe(new Date(2026, 11, 30).toISOString());
    expect(got.get("until")).toBe(new Date(2027, 0, 1).toISOString());
  });
  it("leaves a half-typed day out", () => {
    for (const from of ["0002-01-01", "2026-12", "soon"]) expect(deletedQuery({ ...NO_FILTERS, from })).toBe("");
  });
  it("carries each filter and the cursor", () => {
    expect(deletedQuery({ ...NO_FILTERS, kind: "task", by: "a@x.test" }, "abc")).toBe("?kind=task&by=a%40x.test&before=abc");
  });
  it("counts a range as one filter, and not the words", () => {
    expect(filterCount({ q: "x", kind: "task", by: "a@x.test", from: "2026-01-01", to: "2026-01-02" })).toBe(3);
    expect(filterCount({ ...NO_FILTERS, q: "x" })).toBe(0);
  });
});

describe("the words of a row", () => {
  it("say who, when and how, and nothing for the app", () => {
    expect(deletedLine(row(), NOW, "UTC")).toBe("Deleted by Priya Rao · 30 December at 09:05");
    expect(deletedLine(row({ channel: "agent", on_behalf_of: { address: "sam@acme.test", name: null } }), NOW, "UTC"))
      .toBe("Deleted by Priya Rao for sam · 30 December at 09:05 · by an agent");
    expect(deletedLine(row({ channel: "direct", deleted_by: null }), NOW, "UTC"))
      .toBe("Deleted by Someone · 30 December at 09:05 · directly in the database");
  });
  it("say what went with it", () => {
    expect(deletedLine(row({ kind: "project", tasks: 3 }), NOW, "UTC")).toMatch(/ · with 3 tasks$/);
    expect(deletedLine(row({ kind: "project", tasks: 1 }), NOW, "UTC")).toMatch(/ · with 1 task$/);
    expect(deletedLine(row({ kind: "project", tasks: 0 }), NOW, "UTC")).not.toMatch(/task/);
    expect(deletedLine(row({ deleted_with: "Yard" }), NOW, "UTC")).toMatch(/ · with its project$/);
  });
  it("read a time and a day, and leave a title alone", () => {
    expect(valueWords("Due date", "2027-01-15T06:30:00+00:00", NOW, "Asia/Kolkata")).toBe("15 January 2027");
    expect(valueWords("Completed", "2026-12-15T18:30:00+00:00", NOW, "UTC")).toBe("15 December at 18:30");
    expect(valueWords("Start date", "2026-12-15", NOW, "America/New_York")).toBe("15 December");
    expect(valueWords("Title", "2027-01-15", NOW, "UTC")).toBe("2027-01-15");
    expect(valueWords("Created", "soon", NOW, "UTC")).toBe("soon");
  });
  it("name an item with no name", () => {
    expect(deletedName({ name: " ", kind: "task" })).toBe("A task with no name");
  });
  it("become rows of the history list", () => {
    const [one] = asHistoryRows([{
      at: "x", by: null, on_behalf_of: { address: "sam@acme.test", name: "Sam Lee" }, channel: "app",
      text: "Renamed the task", changes: [],
    }]);
    expect([one.text, one.via]).toEqual(["Renamed the task for Sam Lee", null]);
  });
});

describe("the screen", () => {
  const draw = (props: Partial<Parameters<typeof DeletedListView>[0]>) =>
    renderToStaticMarkup(createElement(DeletedListView, {
      filtered: false, error: null, onRetry: vi.fn(), onOpen: vi.fn(), ...props,
    }));
  it("tells a member who is no admin so, and shows no list", () => {
    const html = draw({ refused: true, rows: [row()] });
    expect(html).toContain(DELETED_ADMIN_ONLY);
    expect(html).not.toContain("Steel order");
  });
  it("tells an empty log from a search with no hit, and a failure from both", () => {
    expect(draw({ rows: [] })).toContain(DELETED_EMPTY);
    expect(draw({ rows: [], filtered: true })).toContain(DELETED_NO_MATCH);
    expect(draw({ error: "x" })).toContain(DELETED_FAILED);
  });
  it("draws a row with its kind, its number, its name and its project", () => {
    const html = draw({ rows: [row()] });
    for (const word of ["Task", "#12", "Steel order", "in Yard", "Deleted by Priya Rao"]) expect(html).toContain(word);
  });
  it("offers no restore", () => {
    const html = draw({ rows: [row()], onMore: vi.fn() }) + renderToStaticMarkup(createElement(DeletedItemView, {
      item: { ...row(), fields: [{ label: "Status", value: "To do" }], changes: [], next: null },
    }));
    expect(html).toContain("To do");
    expect(html).not.toMatch(/restore/i);
  });
});
