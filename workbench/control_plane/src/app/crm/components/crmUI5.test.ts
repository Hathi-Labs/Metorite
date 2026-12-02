// CRM-UI-5 (task 3709): the timeline takes a task state filter, and a
// filtered stream says what it hides.
//
// The type filter is CRM-X4 (`timeline.test.ts`). The missing filter is the
// state of a task: a member who opens a deal asks "what is still open?".
// Every entry is already on the page, so the filter needs no gateway change.
//
// The runner has no DOM, so the decisions are pure functions. A source check
// holds the wires in `Timeline.tsx`.
import { readFileSync } from "node:fs";
import { createElement } from "react";
import { renderToStaticMarkup } from "react-dom/server";
import { describe, expect, it } from "vitest";

import {
  filteredEmptyLine,
  hiddenLine,
  narrowTimeline,
  taskStateCounts,
} from "../lib/timeline";
import type { TimelineEntry } from "../lib/types";
import Timeline from "./Timeline";

function task(id: string, done: boolean): TimelineEntry {
  return {
    kind: "activity",
    origin: "own",
    activity: { id, type: "task", subject: `Task ${id}`, completed_at: done ? "2026-11-01T00:00:00Z" : null },
  };
}
const note = (id: string): TimelineEntry => ({
  kind: "activity",
  origin: "own",
  activity: { id, type: "note", body: `Note ${id}` },
});
const mail: TimelineEntry = {
  kind: "email_thread",
  origin: "own",
  email_thread: { thread_id: "t1", subject: "Hello", received_at: "2026-11-02T00:00:00Z" } as TimelineEntry["email_thread"],
};

const entries = [task("a", false), task("b", true), task("c", false), note("n"), mail];
const ids = (list: TimelineEntry[]) => list.map((e) => e.activity?.id ?? "mail");

describe("narrowTimeline", () => {
  it("keeps only the open tasks, and counts the rest as hidden", () => {
    const { shown, hidden } = narrowTimeline(entries, "task", "open");
    expect(ids(shown)).toEqual(["a", "c"]);
    expect(hidden).toBe(3);
  });
  it("keeps only the done tasks", () => {
    expect(ids(narrowTimeline(entries, "task", "done").shown)).toEqual(["b"]);
  });
  it("hides nothing for any state, and the type filter alone still works", () => {
    expect(narrowTimeline(entries, "task", "any")).toMatchObject({ hidden: 2 });
    expect(narrowTimeline(entries, "all", "any")).toEqual({ shown: entries, hidden: 0 });
  });
  it("ignores the task state when the type filter is not Tasks", () => {
    expect(narrowTimeline(entries, "all", "open").hidden).toBe(0);
    expect(ids(narrowTimeline(entries, "note", "done").shown)).toEqual(["n"]);
  });
});

describe("what a filtered stream says", () => {
  it("counts the tasks in each state", () => {
    expect(taskStateCounts(entries)).toEqual({ any: 3, open: 2, done: 1 });
  });
  it("names the hidden rows, and says nothing when none are hidden", () => {
    expect(hiddenLine(3, 5)).toBe("3 of 5 entries hidden by the filter");
    expect(hiddenLine(1, 1)).toBe("1 of 1 entry hidden by the filter");
    expect(hiddenLine(0, 5)).toBeNull();
  });
  it("never reads an empty filtered list as nothing logged", () => {
    expect(filteredEmptyLine("task", "open")).toBe("No open tasks on this record.");
    expect(filteredEmptyLine("call", "any")).toBe("No calls on this record.");
    expect(filteredEmptyLine("task", "any")).not.toMatch(/yet/);
  });
});

describe("the Timeline component", () => {
  it("starts unfiltered, with no hidden line and no state pills", () => {
    const html = renderToStaticMarkup(createElement(Timeline, { entries }));
    expect(html).not.toContain("hidden by the filter");
    expect(html).not.toContain("Any state");
  });
  it("wires the state pills and the way out", () => {
    const src = readFileSync(new URL("./Timeline.tsx", import.meta.url), "utf-8");
    expect(src).toContain("narrowTimeline(entries, filter, taskState)");
    expect(src).toContain('filter === "task"');
    expect(src).toContain("Clear filter");
    expect(src).toContain("filteredEmptyLine(filter, taskState)");
  });
  it("moves focus to the All pill before the clear button leaves the screen", () => {
    const src = readFileSync(new URL("./Timeline.tsx", import.meta.url), "utf-8");
    const start = src.indexOf("const clearFilters = () => {");
    expect(start).toBeGreaterThan(-1);
    const body = src.slice(start, src.indexOf("};", start));
    expect(body).toContain('typeRow.current?.querySelector("button")?.focus()');
    expect(body.indexOf(".focus()")).toBeLessThan(body.indexOf('setFilter("all")'));
    expect(src).toContain("ref={typeRow}");
  });
});
