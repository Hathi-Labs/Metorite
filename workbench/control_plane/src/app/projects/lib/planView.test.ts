/** WS-39 EM-3 and EM-4: the pure rules of the Plan tab and the milestone dialogs. */
import { describe, expect, it } from "vitest";

import type { PlanMilestone, PlanRead } from "./api";
import {
  EMPTY_MILESTONE, draftErrors, eligibleTasks, milestoneBody, miraDraft, movedText, pickable,
  probePlan, progressPercent, progressText, serverField, splitMilestones, subProjectName, undoToast,
} from "./planView";

const milestone = (over: Partial<PlanMilestone>): PlanMilestone =>
  ({ id: "m1", title: "Ship", project_id: "p", project_name: "Kitchen", category: "open",
    slices: { done: 2, total: 3 }, hidden: 0, ...over }) as PlanMilestone;

describe("the flag", () => {
  it("reads the flag-off 404 as off and throws on any other failure", async () => {
    const off = () => Object.assign(new Error("x"), { status: 404, detail: "Not Found" });
    expect(await probePlan(async () => { throw off(); })).toEqual({ on: false });
    await expect(probePlan(async () => { throw Object.assign(new Error("x"), { status: 500 }); })).rejects.toThrow();
    const plan = {} as PlanRead;
    expect(await probePlan(async () => plan)).toEqual({ on: true, plan });
  });
});

describe("the list", () => {
  it("folds done and cancelled milestones", () => {
    const list = [milestone({ id: "a" }), milestone({ id: "b", category: "done" }), milestone({ id: "c", category: "cancelled" })];
    const { open, closed } = splitMilestones(list);
    expect(open.map((m) => m.id)).toEqual(["a"]);
    expect(closed.map((m) => m.id)).toEqual(["b", "c"]);
  });

  it("words the progress with the hidden tasks", () => {
    expect(progressText(milestone({}))).toBe("2 of 3 tasks done");
    expect(progressText(milestone({ hidden: 2 }))).toBe("2 of 3 tasks done and 2 that you cannot see");
    expect(progressText(milestone({ slices: { done: 0, total: 0 } }))).toBe("No tasks");
    expect(progressPercent(milestone({}))).toBe(67);
    expect(progressPercent(milestone({ slices: { done: 0, total: 0 } }))).toBe(0);
  });

  it("names a sub-project only when the milestone is in one", () => {
    expect(subProjectName(milestone({}), "p")).toBeNull();
    expect(subProjectName(milestone({}), "root")).toBe("Kitchen");
  });
});

describe("put in a milestone", () => {
  it("names and leaves out a subtask and a milestone, and keeps a moving task", () => {
    const got = eligibleTasks(
      [
        { id: "a", title: "Loose", parent_task_id: null },
        { id: "b", title: "Sub", parent_task_id: "x", parent: { title: "Fit" } },
        { id: "c", title: "In another", parent_task_id: "m2" },
        { id: "m1", title: "Ship", parent_task_id: null },
      ] as never,
      new Set(["m1", "m2"]),
    );
    expect(got.ids).toEqual(["a", "c"]);
    expect(got.left.map((l) => l.reason)).toEqual([
      "This is a subtask of Fit. Move it out first.",
      "It is a milestone itself.",
    ]);
  });

  it("offers only the open milestones of one project", () => {
    const list = [milestone({ id: "a" }), milestone({ id: "b", category: "done" }), milestone({ id: "c", project_id: "q" })];
    expect(pickable(list, "p").map((m) => m.id)).toEqual(["a"]);
  });

  it("words the move and what an undo left", () => {
    const moved = [{ moved_from: { id: "o", title: "Old" } }] as never;
    expect(movedText({ moved, unchanged: [], hidden: 0 }, "New")).toBe("Put 1 task in “New”. Moved from Old.");
    expect(movedText({ moved: [], unchanged: [], hidden: 0 }, "New")).toBe("Those tasks are in “New” already.");
    expect(undoToast({ left: [], hidden: 0 })).toEqual({ variant: "success", title: "Undone." });
    expect(undoToast({ left: [{ id: "1", title: "A", reason: "r", message: "It moved." }], hidden: 0 })).toEqual({
      variant: "error", title: "Some things stay. A: It moved.",
    });
  });
});

describe("the dialog", () => {
  it("creates with a name only and sends nothing else", () => {
    const body = milestoneBody("p", "k", { ...EMPTY_MILESTONE, name: " Handover " });
    expect(body.milestones[0]).toEqual({ name: "Handover" });
    expect(draftErrors({ ...EMPTY_MILESTONE, name: "H" })).toEqual({});
    expect(draftErrors(EMPTY_MILESTONE).name).toBe("Give it a name.");
  });

  it("sends new titles and existing tasks, and caps the checks", () => {
    const body = milestoneBody("p", "k", { ...EMPTY_MILESTONE, name: "H", tasks: ["One", " "], existing: ["t9"], date: "2027-01-02" });
    expect(body.milestones[0].tasks).toEqual([{ key: "t1", title: "One" }, { task_id: "t9" }]);
    expect(body.milestones[0].date).toBe("2027-01-02");
    expect(draftErrors({ ...EMPTY_MILESTONE, name: "H", checks: Array(8).fill("c") }).checks).toBeTruthy();
  });

  it("puts a server refusal at its field", () => {
    expect(serverField("The date is not valid.")).toBe("date");
    expect(serverField("You cannot write here.")).toBe("form");
  });

  it("drafts words for Mira and sends nothing", () => {
    expect(miraDraft("Kitchen")).toMatch(/^Set up a milestone in Kitchen\./);
  });
});
