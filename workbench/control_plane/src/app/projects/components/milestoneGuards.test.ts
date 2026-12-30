/**
 * WS-39 EM-7: three rules of the Board that no other test draws.
 */
import { createElement } from "react";
import { renderToStaticMarkup } from "react-dom/server";
import { describe, expect, it } from "vitest";
import { readFileSync } from "node:fs";
import { join } from "node:path";

import type { StatusRow, TaskRow } from "../lib/api";
import { EMPTY_FILTERS } from "../lib/grouping";
import { HIDDEN_MILESTONE, drawsAsRow } from "../lib/milestoneGroups";
import { MilestoneViewProvider, type MilestoneView } from "./milestoneView";
import { TaskBoard } from "./TaskBoard";

const STATUS = {
  id: "s1",
  project_id: "p1",
  name: "To do",
  color: "#888888",
  position: 1,
  category: "todo",
  is_default: true,
} as StatusRow;

const card = {
  id: "t1",
  project_id: "p1",
  root_project_id: "p1",
  status_id: "s1",
  title: "Paint",
  milestone: { hidden: true, direct: true },
} as unknown as TaskRow;

const view: MilestoneView = {
  on: true,
  heads: [],
  ids: new Set(),
  isMilestone: () => false,
  error: null,
  retry: () => {},
  open: () => {},
  move: async () => true,
};

function board(groupBy: "status" | "milestone", key: string, lanes: "none" | "milestone") {
  const noop = () => {};
  return renderToStaticMarkup(
    createElement(
      MilestoneViewProvider,
      { value: view },
      createElement(TaskBoard, {
        groups: [{ key, label: "Group", tasks: [card] }],
        groupBy,
        subtasks: "separate",
        filters: EMPTY_FILTERS,
        onClearFilters: noop,
        lanes: { subGroupBy: lanes, collapsedLanes: [], showEmptyLanes: false },
        onToggleLane: noop,
        onShowEmptyLanes: noop,
        statuses: [STATUS],
        projectId: "p1",
        shownFields: [],
        onCreated: noop,
        onSelect: noop,
        onDrop: noop,
      }),
    ),
  );
}

/** The quick add of a column or a cell, by the words of its button. */
const adds = (html: string) => html.match(/Add to [^"<]+/g) ?? [];

describe("no quick add under a milestone that the reader cannot see", () => {
  it("offers one in a normal column", () => {
    expect(adds(board("status", "s1", "none")).length).toBeGreaterThan(0);
  });

  it("offers none in its column", () => {
    expect(adds(board("milestone", HIDDEN_MILESTONE, "none"))).toEqual([]);
  });

  it("offers none in its lane, and one in the lane of no milestone", () => {
    const found = adds(board("status", "s1", "milestone"));
    expect(found).toContain("Add to Group · No milestone");
    expect(found.filter((label) => label.includes("cannot see"))).toEqual([]);
  });
});

describe("the Board draws no card for a milestone", () => {
  const isMilestone = (t: string) => t === "m";

  it("keeps it out of the Board only", () => {
    expect(drawsAsRow("m", "board", isMilestone)).toBe(false);
    expect(drawsAsRow("t", "board", isMilestone)).toBe(true);
    expect(drawsAsRow("m", "list", isMilestone)).toBe(true);
  });

  it("is the rule that the page applies to its rows", () => {
    expect(readFileSync(join(__dirname, "..", "page.tsx"), "utf8")).toContain(
      "drawsAsRow(t, mode, milestoneRead.isMilestone)",
    );
  });
});
