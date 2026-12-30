/**
 * "Group by milestone" (WS-39 EM-7, `project_management_app.md` §13.10.6).
 */
import { describe, expect, it } from "vitest";

import type { PlanMilestone, TaskRow } from "./api";
import { buildCellDropPatch, dropRefusal } from "./board";
import {
  DEFAULT_SHOWN,
} from "./shownFields";
import {
  EMPTY_FILTERS,
  GROUP_OPTIONS,
  NO_LANES,
  UNSET,
  drawnAxis,
  fromConfig,
  groupTasks,
  toConfig,
  viewDivergence,
} from "./grouping";
import {
  HIDDEN_MILESTONE,
  crumbRepeatsHeader,
  labelRows,
  milestoneDropRefusal,
  optimisticMilestone,
  planHeads,
  withoutMilestones,
} from "./milestoneGroups";
import { quickAddPrefill } from "./quickAdd";
import { columnCountTitle, subtaskReadParams, subtaskSections, visibleTasks } from "./subtaskView";
import { buildSwimlanes, visibleLanes } from "./swimlanes";
import { timelineBands } from "./timeline";

const milestone = (id: string, extra: Partial<PlanMilestone> = {}): PlanMilestone =>
  ({
    id,
    title: id.toUpperCase(),
    project_id: "p",
    due_at: null,
    category: "todo",
    state: null,
    ...extra,
  }) as PlanMilestone;

const task = (id: string, extra: Partial<TaskRow> = {}): TaskRow =>
  ({
    id,
    title: id,
    project_id: "p",
    status_id: "s1",
    parent_task_id: null,
    milestone: null,
    ...extra,
  }) as TaskRow;

const of = (id: string, direct = true) => ({ id, title: id.toUpperCase(), direct });
const under = (id: string, m: string) => task(id, { parent_task_id: m, milestone: of(m) });

// The server's order: by date, then no date. A closed one is in the same list.
const plan = [
  milestone("jan", { due_at: "2027-01-10" }),
  milestone("done", { due_at: "2027-01-11", category: "done" }),
  milestone("old", { due_at: "2027-01-12", category: "cancelled" }),
  milestone("feb", { due_at: "2027-02-10" }),
  milestone("someday"),
];
const heads = planHeads(plan);
const ctx = { statuses: [], milestones: heads };

const shape = (tasks: TaskRow[]) =>
  groupTasks(tasks, "milestone", ctx).map((g) => [g.key, g.tasks.map((t) => t.id)]);

describe("the milestone axis", () => {
  it("is one value of the shared seam", () => {
    expect(GROUP_OPTIONS).toContain("milestone");
  });

  it("orders open ones as the Plan tab does, then no date, then none", () => {
    expect(shape([under("a", "feb"), task("loose")])).toEqual([
      ["jan", []],
      ["feb", ["a"]],
      ["someday", []],
      [UNSET, ["loose"]],
    ]);
  });

  it("shows a closed milestone only when it holds a task", () => {
    expect(shape([under("a", "done")]).map((g) => g[0])).toEqual([
      "jan", "feb", "someday", "done", UNSET,
    ]);
  });

  it("never draws a milestone as a row, in its group or in none", () => {
    const rows = [task("jan"), task("done"), task("feb"), under("a", "jan")];
    expect(shape(rows).flatMap((g) => g[1] as string[])).toEqual(["a"]);
  });

  it("puts a deep subtask with its milestone, also when the middle task is absent", () => {
    const deep = task("deep", { parent_task_id: "not-loaded", milestone: of("jan", false) });
    expect(shape([deep])[0]).toEqual(["jan", ["deep"]]);
  });

  it("names a milestone that is on the row but not in the plan read", () => {
    const groups = groupTasks(
      [task("a", { parent_task_id: "far", milestone: of("far") })], "milestone", ctx,
    );
    expect(groups.find((g) => g.key === "far")?.label).toBe("FAR");
  });

  it("gives a hidden milestone no name", () => {
    const hidden = task("a", { parent_task_id: "x", milestone: { hidden: true, direct: true } });
    const group = groupTasks([hidden], "milestone", ctx).find((g) => g.key === HIDDEN_MILESTONE);
    expect(group?.label).toBe("A milestone you cannot see");
    expect(group?.milestone).toBeUndefined();
  });

  it("draws nothing for a project with no milestone and no task", () => {
    expect(groupTasks([], "milestone", { statuses: [] })).toEqual([]);
  });

  it("keeps an empty open group in the list, the table, the timeline and the lanes", () => {
    const groups = groupTasks([under("a", "feb")], "milestone", ctx);
    expect(subtaskSections(groups, "nested", new Set()).map((s) => s.key)).toEqual([
      "jan", "feb", "someday", UNSET,
    ]);
    expect(timelineBands(groups).map((b) => b.key)).toEqual(["jan", "feb", "someday", UNSET]);
    const lanes = buildSwimlanes(
      [{ key: "c", label: "c", tasks: [under("a", "feb")] }], "milestone", ctx,
    );
    expect(visibleLanes(lanes, false).map((l) => l.key)).toEqual(["jan", "feb", "someday", UNSET]);
  });
});

describe("the flag off", () => {
  it("draws the default axis and keeps the stored one", () => {
    expect(drawnAxis("milestone", false)).toBe("status");
    expect(drawnAxis("milestone", false, "none")).toBe("none");
    expect(drawnAxis("milestone", true)).toBe("milestone");
    expect(drawnAxis("tag", false)).toBe("tag");
  });

  it("sends no new read parameter", () => {
    expect(subtaskReadParams("hidden", false)).toEqual({ top_level: true });
    expect(subtaskReadParams("hidden", true)).toEqual({ top_level: true, milestone_children: true });
    expect(subtaskReadParams("nested", true)).toEqual({});
  });
});

describe("a saved view", () => {
  it("stores the axis and reads it back", () => {
    const config = toConfig(EMPTY_FILTERS, "milestone", NO_LANES);
    expect(config.group_by).toBe("milestone");
    expect(fromConfig(config).groupBy).toBe("milestone");
    expect(
      viewDivergence(
        { filters: EMPTY_FILTERS, groupBy: "milestone", lanes: NO_LANES, shownFields: DEFAULT_SHOWN },
        config,
      ).dirty,
    ).toBe(false);
  });

  it("does not change an older view", () => {
    expect(fromConfig({ filters: {} }).groupBy).toBe("status");
  });
});

describe("Hidden subtasks", () => {
  it("keeps a task whose parent is a milestone", () => {
    const rows = [
      under("direct", "jan"),
      task("sub", { parent_task_id: "direct", milestone: of("jan", false) }),
      task("normal", { parent_task_id: "loose" }),
    ];
    expect(visibleTasks(rows, "hidden").map((t) => t.id)).toEqual(["direct"]);
    expect(columnCountTitle(rows, "To do")).toBe("3 tasks (2 subtasks) in To do");
  });
});

describe("quick add", () => {
  it("makes the task in the milestone, and in its project", () => {
    expect(quickAddPrefill("milestone", "jan", "sub")).toEqual({
      create: { parent_task_id: "jan", project_id: "sub" },
    });
    expect(quickAddPrefill("milestone", UNSET)).toEqual({ create: {} });
    expect(quickAddPrefill("milestone", HIDDEN_MILESTONE)).toEqual({ create: {} });
  });
});

describe("a drag between groups", () => {
  const ids = new Set(heads.map((h) => h.id));

  it("patches no field for the milestone, and keeps the status patch", () => {
    expect(dropRefusal("milestone", "status")).toBeNull();
    expect(buildCellDropPatch(under("a", "jan"), "milestone", "feb", "status", "s2")).toEqual({
      status_id: "s2",
    });
  });

  it("refuses a subtask of a normal task, and says why", () => {
    const sub = task("s", {
      parent_task_id: "t",
      parent: { id: "t", title: "Wire the till" },
      milestone: of("jan", false),
    });
    expect(milestoneDropRefusal(sub, "feb", ids)).toContain("subtask of Wire the till. Move it out first.");
    expect(milestoneDropRefusal(sub, "jan", ids)).toBeNull();
  });

  it("allows a task of a milestone and a loose task", () => {
    expect(milestoneDropRefusal(under("a", "jan"), "feb", ids)).toBeNull();
    expect(milestoneDropRefusal(under("a", "jan"), UNSET, ids)).toBeNull();
    expect(milestoneDropRefusal(task("loose"), "feb", ids)).toBeNull();
    expect(milestoneDropRefusal(task("loose"), HIDDEN_MILESTONE, ids)).toContain("cannot see");
  });

  it("moves the row at once", () => {
    const [moved] = optimisticMilestone([task("a")], "a", { id: "feb", title: "FEB" });
    expect(moved.parent_task_id).toBe("feb");
    expect(moved.milestone).toEqual({ id: "feb", title: "FEB", direct: true });
    const [out] = optimisticMilestone([under("a", "jan")], "a", null);
    expect([out.parent_task_id, out.milestone]).toEqual([null, null]);
  });
});

describe("the parent line", () => {
  it("is dropped only under the header of the same milestone", () => {
    expect(crumbRepeatsHeader("milestone", under("a", "jan"))).toBe(true);
    expect(crumbRepeatsHeader("status", under("a", "jan"))).toBe(false);
    expect(
      crumbRepeatsHeader("milestone", task("a", { milestone: { hidden: true, direct: true } })),
    ).toBe(false);
  });
});

describe("the board counts", () => {
  it("takes the loaded milestones out of the count of their lane", () => {
    const totals = new Map([["s1", 3], ["s2", 1]]);
    expect([...withoutMilestones(totals, ["s1", null, "s9"])!]).toEqual([["s1", 2], ["s2", 1]]);
    expect(withoutMilestones(null, ["s1"])).toBeNull();
  });
});

describe("the names above the timeline lines", () => {
  it("never puts two names on one place", () => {
    const rows = labelRows(
      [
        { id: "a", px: 0, width: 100 },
        { id: "b", px: 40, width: 100 },
        { id: "c", px: 80, width: 100 },
        { id: "d", px: 90, width: 100 },
        { id: "e", px: 300, width: 100 },
      ],
      3,
    );
    expect([rows.get("a"), rows.get("b"), rows.get("c"), rows.get("d"), rows.get("e")]).toEqual([
      0, 1, 2, null, 0,
    ]);
  });
});
