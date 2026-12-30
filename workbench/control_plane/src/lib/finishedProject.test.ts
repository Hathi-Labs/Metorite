/**
 * Task 7122 (`project_management_app.md` §9.8.5): what the app says about a
 * finished project, and the one refresh of the lists.
 */
import { afterEach, describe, expect, it, vi } from "vitest";

import { projectsApi } from "@/app/projects/lib/api";
import { lensAddSubtasks, lensMoveTask, lensOrganize } from "@/app/tasks/lib/lens";
import {
  type FinishedHome,
  addedNotice,
  announceFinishedHome,
  finishedOnPath,
  finishedReceipt,
  isFinished,
  notFinishedLine,
  onFinishedHome,
  onRunStateChange,
  reopenProjects,
  runStateChanged,
} from "./finishedProject";

const HOME: FinishedHome = { name: "Website redesign", state: "done", reopen: ["p1"] };

afterEach(() => vi.unstubAllGlobals());

describe("the message of the act", () => {
  it("says the state, and the count of the tasks that left the lists", () => {
    expect(finishedReceipt("Website redesign", "done", 3)).toBe(
      "Website redesign is done. 3 open tasks left people's lists.",
    );
    expect(finishedReceipt("Website redesign", "stopped", 1)).toBe(
      "Website redesign is stopped. 1 open task left people's lists.",
    );
  });

  it("says only the state when no open task left", () => {
    expect(finishedReceipt("Website redesign", "done", 0)).toBe("Website redesign is done.");
  });
});

describe("the message of an add", () => {
  it("names the project", () => {
    expect(addedNotice(HOME)).toBe(
      "Website redesign is done, so this task shows only there.",
    );
    expect(addedNotice({ ...HOME, state: "stopped" })).toContain("is stopped, so");
  });

  it("names no project that the member cannot see", () => {
    expect(addedNotice({ name: null, state: null, reopen: [] })).toBe(
      "This task shows only in its project.",
    );
  });

  it("does not call an active project done when a hidden parent is", () => {
    const home = { name: "Open child", state: null, reopen: [] };
    expect(addedNotice(home)).toBe("This task shows only in Open child.");
    expect(addedNotice(home, 2)).toBe("These tasks show only in Open child.");
  });

  it("speaks of several tasks after a move or after several steps", () => {
    const said: number[] = [];
    const stop = onFinishedHome((_home, count) => void said.push(count));
    announceFinishedHome({ finished_project: HOME, moved: 2, subtasks_moved: 1 });
    announceFinishedHome({ finished_project: HOME, created: ["a", "b"] });
    announceFinishedHome({ finished_project: HOME, id: "t1" });
    stop();
    expect(said).toEqual([3, 2, 1]);
    expect(addedNotice(HOME, 3)).toBe("Website redesign is done, so these tasks show only there.");
  });

  const DOORS: Record<string, () => Promise<unknown>> = {
    "the add row of the board": () => projectsApi.createTask({ project_id: "p1", title: "T" }),
    "the move of a selection": () =>
      projectsApi.moveTasks({ task_ids: ["t1"], destination_project_id: "p1" } as never),
    "a move from My tasks": () => lensMoveTask("t1", { projectId: "p1" }),
    "the sort of a captured task": () => lensOrganize("t1", { kind: "next" } as never),
    "the steps of a task": () => lensAddSubtasks("t1", ["A step"]),
  };

  it.each(Object.keys(DOORS))("%s says it, one time, and only then", async (door) => {
    const said: FinishedHome[] = [];
    const stop = onFinishedHome((home) => void said.push(home));
    const answer = (extra: object) =>
      vi.stubGlobal("fetch", vi.fn(async (_url: string, init?: RequestInit) =>
        new Response(
          JSON.stringify(
            init?.method === "POST" ? { id: "t1", title: "T", ...extra } : { rows: [], total: 0 },
          ),
          { status: 200, headers: { "Content-Type": "application/json" } },
        )));
    answer({ finished_project: HOME });
    await DOORS[door]();
    expect(said).toEqual([HOME]);
    answer({});
    await DOORS[door]();
    expect(said).toHaveLength(1);
    stop();
  });

  it("gives the answer back unchanged", () => {
    const row = { id: "t1" };
    expect(announceFinishedHome(row)).toBe(row);
    expect(announceFinishedHome(null)).toBeNull();
  });
});

describe("the line above the open work", () => {
  const web = { id: "web", name: "Website redesign", status: "done" };
  const sub = { id: "sub", name: "Launch checklist", status: "active" };

  it("is there for the project and for one below it", () => {
    expect(notFinishedLine(finishedOnPath([web]), web, true)).toBe(
      "Not finished. This project is done, so open work shows only here.",
    );
    expect(notFinishedLine(finishedOnPath([web, sub]), sub, true)).toBe(
      "Not finished. Website redesign is done, so open work shows only here.",
    );
  });

  it("is absent for an active project, and when no open task shows", () => {
    expect(notFinishedLine(finishedOnPath([sub]), sub, true)).toBeNull();
    expect(notFinishedLine(finishedOnPath([web]), web, false)).toBeNull();
  });

  it("finds a done child below a paused parent", () => {
    const paused = { id: "p", name: "P", status: "on_hold" };
    expect(finishedOnPath([paused, web])).toBe(web);
    expect(["queued", "active", "on_hold", undefined].some((s) => isFinished(s))).toBe(false);
  });
});

describe("the refresh of the lists", () => {
  const store = (selectedView = "inbox") => ({
    selectedView,
    reloadItems: vi.fn(async () => {}),
    loadDone: vi.fn(async () => {}),
    loadAreas: vi.fn(async () => {}),
    loadLedProjects: vi.fn(async () => {}),
  });

  it("tells the page, and reads the task store again", async () => {
    const page = vi.fn();
    const stop = onRunStateChange(page);
    const lists = store();
    await runStateChanged(async () => lists);
    expect(page).toHaveBeenCalledTimes(1);
    expect(lists.reloadItems).toHaveBeenCalledTimes(1);
    expect(lists.loadAreas).toHaveBeenCalledTimes(1);
    expect(lists.loadLedProjects).toHaveBeenCalledTimes(1);
    expect(lists.loadDone).not.toHaveBeenCalled();
    stop();
    await runStateChanged(async () => lists);
    expect(page).toHaveBeenCalledTimes(1);
  });

  it("reads the Done view again while it is open", async () => {
    const lists = store("done");
    await runStateChanged(async () => lists);
    expect(lists.loadDone).toHaveBeenCalledTimes(1);
  });

  it("a reopen writes each project of the path, then reads again", async () => {
    const order: string[] = [];
    await reopenProjects(
      ["sub", "web"],
      async (id) => void order.push(id),
      async () => void order.push("refresh"),
    );
    expect(order).toEqual(["sub", "web", "refresh"]);
  });

  it("a reopen that fails half way still reads again, and says it failed", async () => {
    const refresh = vi.fn(async () => {});
    await expect(
      reopenProjects(["a"], async () => Promise.reject(new Error("no")), refresh),
    ).rejects.toThrow("no");
    expect(refresh).toHaveBeenCalledTimes(1);
  });
});

describe("the page and the layout wire it", () => {
  const read = async (rel: string) => {
    const { readFileSync } = await import("node:fs");
    const { join } = await import("node:path");
    return readFileSync(join(__dirname, "..", rel), "utf-8");
  };

  it("the act, its Undo and its redo go through the one write and refresh", async () => {
    const page = await read("app/projects/page.tsx");
    const act = page.slice(page.indexOf("onSetState: (project, state)"), page.indexOf("onArchive: (project)"));
    expect(act.match(/projectsApi\.patchProject/g)).toHaveLength(1);
    expect(act).toContain("await runStateChanged();");
    expect(act).toContain("revert: () => write(previous)");
    expect(act).toContain("reapply: () => write(state)");
    expect(act).toContain('res.finished.previous_status ?? "active"');
    // A stale row of the tree: the act changed nothing, so it offers no Undo.
    expect(act.indexOf("if (!res.finished) return;")).toBeGreaterThan(0);
    expect(act.indexOf("if (!res.finished) return;")).toBeLessThan(act.indexOf("registerUndoStep("));
    expect(page).toContain("onRunStateChange(() => {");
  });

  it("the add message is mounted once, for every app", async () => {
    expect((await read("app/layout.tsx")).match(/<FinishedProjectToast \/>/g)).toHaveLength(1);
    // The row of the task leaves the open lists with the message.
    expect(await read("components/FinishedProjectToast.tsx")).toContain("void runStateChanged()");
  });
});
