/**
 * The repairs of the review of "Group by milestone" (WS-39 EM-7). Each block
 * names its finding.
 */
import { readFileSync } from "node:fs";
import path from "node:path";

import { createElement } from "react";
import { renderToStaticMarkup } from "react-dom/server";
import { describe, expect, it, vi } from "vitest";

import type { TaskRow } from "../lib/api";
import { currentAxisKey } from "../lib/board";
import { UNSET } from "../lib/grouping";
import {
  HIDDEN_MILESTONE,
  type MilestoneHead,
  milestoneDropRefusal,
  milestoneGroups,
  milestoneKey,
} from "../lib/milestoneGroups";
import {
  columnReadFilter,
  columnSizes,
  countsOf,
  heldInColumn,
  nextTaskPage,
} from "../lib/paging";
import { visibleTasks } from "../lib/subtaskView";
import { MilestoneColumnLine, MilestoneGroupTitle, milestoneDate } from "./MilestoneHeading";
import { MilestoneReadError, useMilestoneRead } from "./milestoneView";
import { find, mount } from "./testHooks";

vi.mock("react", async (original) => ({
  ...(await original<typeof import("react")>()),
  ...(await import("./testHooks")).standIns,
}));
const plan = vi.hoisted(() => ({
  read: { data: null as unknown, error: "The server did not answer.", refresh: () => {} },
}));
vi.mock("./usePlanRead", () => ({ usePlanRead: () => plan.read }));

const read = (...file: string[]) =>
  readFileSync(path.join(__dirname, ...file), "utf8").replace(/\r\n/g, "\n");

const task = (id: string, extra: Record<string, unknown> = {}) =>
  ({
    id,
    title: id,
    project_id: "p",
    parent_task_id: null,
    parent: null,
    milestone: null,
    ...extra,
  }) as unknown as TaskRow;

const head = (id: string, extra: Partial<MilestoneHead> = {}): MilestoneHead => ({
  id,
  title: id,
  due_at: null,
  state: null,
  closed: false,
  project_id: "p",
  ...extra,
});

describe("finding 1: the next page of a column counts the milestone rows", () => {
  const lanes = [{ id: "s1", category: "todo", position: 1, name: "To do" }];
  // 101 rows in the lane. The first page holds 100: a milestone and 99 cards.
  const rows = [
    task("m", { status_id: "s1" }),
    ...Array.from({ length: 99 }, (_, i) => task(`t${i}`, { status_id: "s1" })),
  ];
  const cards = rows.filter((r) => r.id !== "m");

  for (const [axis, key] of [["status", "s1"], ["category", "todo"]] as const) {
    it(`asks for page 2 on the ${axis} axis`, () => {
      const held = heldInColumn(rows, key, (t) => currentAxisKey(t, axis, lanes));
      expect(held).toBe(100);
      expect(nextTaskPage(held)).toBe(2);
      // The count of the cards asks for page 1 again, for ever.
      expect(nextTaskPage(cards.length)).toBe(1);
    });
  }

  it("has no column read on the milestone axis, so the board page is used", () => {
    const counts = { counts: { s1: 101 }, categories: {} };
    expect(columnReadFilter("milestone", "m", lanes, counts)).toBeNull();
    expect(columnSizes("milestone", lanes, counts)).toBeNull();
  });

  it("is what the page does", () => {
    const page = read("..", "page.tsx");
    expect(page).toContain("const held = heldInColumn(tasks, columnKey,");
    expect(page).toContain("onLoadColumn={(key) => void loadMoreInColumn(key)}");
  });
});

describe("finding 2: a task of an archived milestone", () => {
  const archived = task("a", { parent_task_id: "old", milestone: { archived: true, direct: true } });
  const live = head("live");

  it("stays on screen with Subtasks hidden, under No milestone", () => {
    expect(visibleTasks([archived], "hidden")).toEqual([archived]);
    expect(milestoneKey(archived, new Set(["live"]))).toBe(UNSET);
    const groups = milestoneGroups([archived], [live]);
    expect(groups.find((g) => g.key === UNSET)?.tasks).toEqual([archived]);
    expect(groups.map((g) => g.key)).toEqual(["live", UNSET]);
  });

  it("drags into a live milestone", () => {
    expect(milestoneDropRefusal(archived, "live", new Set(["live"]), [live])).toBeNull();
  });
});

describe("finding 3: the chip in My tasks", () => {
  it("has a provider around My tasks, and no chip with none", () => {
    expect(read("..", "page.tsx")).toMatch(
      /<MilestoneViewProvider value=\{myTasksMilestones\}>\n\s*<MyTasksSpace/,
    );
    expect(read("TaskBoard.tsx")).toContain(
      '{milestoneView.on && groupBy !== "milestone" && subBy !== "milestone" && task.milestone?.id ? (',
    );
  });
});

describe("finding 5: a drag out of a milestone that the reader cannot see", () => {
  it("is refused with a reason, because nothing could undo it", () => {
    const hidden = task("a", { parent_task_id: "x", milestone: { hidden: true, direct: true } });
    const ids = new Set(["live"]);
    for (const target of ["live", UNSET]) {
      expect(milestoneDropRefusal(hidden, target, ids)).toContain("a milestone that you cannot see");
    }
    expect(milestoneDropRefusal(hidden, HIDDEN_MILESTONE, ids)).toBeNull();
  });
});

describe("finding 6: the Plan read fails", () => {
  it("keeps the reason and a way to read again", () => {
    const view = mount(() => useMilestoneRead(true, "p", [])).now();
    expect(view.error).toBe("The server did not answer.");
    const press = vi.fn();
    const drawn = MilestoneReadError({ error: view.error!, onRetry: press });
    const [button] = find(drawn, (el) => el.props.icon === "RefreshCw");
    button.props.onClick();
    expect(press).toHaveBeenCalled();
    expect(read("..", "page.tsx")).toContain("<MilestoneReadError error={milestoneRead.error}");
  });

  it("draws no date for a head that only a row named", () => {
    const [stray] = milestoneGroups(
      [task("a", { milestone: { id: "far", title: "Far", direct: true } })], [],
    );
    expect(stray.milestone?.stray).toBe(true);
    expect(milestoneDate(stray.milestone!)).toBeNull();
    const words = (tree: unknown) => JSON.stringify(tree);
    expect(words(MilestoneColumnLine({ head: stray.milestone!, onOpen: () => {} })))
      .not.toContain("No date");
    expect(renderToStaticMarkup(createElement(MilestoneGroupTitle, {
      head: stray.milestone!, count: 1, onOpen: () => {},
    }))).not.toContain("No date");
    expect(milestoneDate(head("x"))).toBe("No date");
  });

  it("gives a refused drop a reason", () => {
    expect(milestoneDropRefusal(task("a"), "far", new Set(["far"]), []))
      .toBe("The app did not read this milestone. Try again, then move the task.");
    expect(read("TaskBoard.tsx")).toContain(
      "milestoneDropRefusal(dragging, target, milestoneView.ids, milestoneView.heads)",
    );
  });
});

describe("finding 7: a milestone of another project", () => {
  it("is refused on the target", () => {
    const heads = [head("there", { project_id: "other" }), head("here")];
    const ids = new Set(["there", "here"]);
    expect(milestoneDropRefusal(task("a"), "there", ids, heads)).toContain("another project");
    expect(milestoneDropRefusal(task("a"), "here", ids, heads)).toBeNull();
  });
});

describe("finding 8: the lane sizes", () => {
  it("take out the milestones that the server counted, loaded or not", () => {
    const counts = countsOf({
      status_counts: { s1: 150, s2: 1 },
      milestone_status_counts: { s1: 3, s2: 1 },
    });
    expect(counts?.counts).toEqual({ s1: 147, s2: 0 });
    expect(countsOf({ status_counts: { s1: 4 } })?.counts).toEqual({ s1: 4 });
    expect(countsOf({})).toBeNull();
  });
});

describe("finding 10: the doc comment of createTask", () => {
  it("sits on createTask", () => {
    expect(read("..", "lib", "api.ts")).toMatch(
      /The one add seam\.[^\n]*\*\/\n\s*createTask:/,
    );
  });
});
