/**
 * One drag, one message, one Undo (WS-39 EM-7). The server half of the same
 * steps is `tests/unit/test_projects_milestone_rows_r8.py`.
 */
import { describe, expect, it, vi } from "vitest";

import { type DropIo, type DropPlan, dropIntoMilestone } from "./milestoneDrop";
import { milestoneDropRefusal } from "./milestoneGroups";
import { eligibleTasks } from "./planView";

const stale = () => Object.assign(new Error("412"), { status: 412 });

function world(over: Partial<DropIo> = {}, row = { status_id: "s0", parent_task_id: "m2" }) {
  const log: string[] = [];
  let version: string | null = null;
  const current = { ...row } as { status_id: string; parent_task_id: string | null };
  const io: DropIo = {
    put: async () => {
      log.push("put");
      current.parent_task_id = "m2";
      return { plan_id: "plan1", text: "1 task is in “Handover”." };
    },
    undoPlan: async (id) => {
      log.push(`undoPlan ${id}`);
      return { variant: "success", title: "Undone." };
    },
    move: async (parent, ifMatch) => {
      log.push(`move ${parent} ${ifMatch}`);
      current.parent_task_id = parent;
      return { updated_at: "v-move" };
    },
    patch: async (payload, ifMatch) => {
      log.push(`patch ${JSON.stringify(payload)} ${ifMatch}`);
      current.status_id = String(payload.status_id);
      return { ...current, updated_at: "v-patch" };
    },
    read: async () => ({ ...current, updated_at: "v-read" }),
    writeStatus: async (id, status) => {
      log.push(`writeStatus ${id} ${status}`);
    },
    version: () => version,
    note: (v) => {
      if (v) version = v;
    },
    ...over,
  };
  return { io, log, current };
}

const names: Record<string, string> = { s0: "Backlog", s1: "In progress" };

function plan(over: Partial<DropPlan> = {}): DropPlan {
  return {
    task: { id: "t1", title: "Paint", status_id: "s0", parent_task_id: null },
    to: { id: "m2", title: "Handover" },
    from: null,
    projectId: "p",
    fromArchived: false,
    patch: { status_id: "s1" },
    statusName: (id) => names[id] ?? null,
    ...over,
  };
}

const outOf: Partial<DropPlan> = {
  task: { id: "t1", title: "Paint", status_id: "s0", parent_task_id: "m1" },
  to: null,
  from: { id: "m1", title: "Site ready", projectId: "p" },
};

describe("a drag into a milestone that also changes the status", () => {
  it("writes the milestone first, and says both in one message", async () => {
    const { io, log } = world({}, { status_id: "s0", parent_task_id: null as never });
    const result = await dropIntoMilestone(plan(), io);
    expect(log).toEqual(["put", 'patch {"status_id":"s1"} null']);
    expect(result.message).toEqual({
      variant: "success",
      title: "1 task is in “Handover”. Status: In progress.",
    });
  });

  it("undoes the status first, then the milestone, and never the plan door", async () => {
    const { io, log, current } = world({}, { status_id: "s0", parent_task_id: null as never });
    const result = await dropIntoMilestone(plan(), io);
    log.length = 0;
    await expect(result.undo?.()).resolves.toEqual({
      variant: "success",
      title: "Undone. “Paint” is back with no milestone.",
      done: true,
    });
    expect(log).toEqual(['patch {"status_id":"s0"} v-patch', "move null v-patch"]);
    expect(current).toEqual({ status_id: "s0", parent_task_id: null });
  });
});

describe("a drag out of a milestone that also changes the status", () => {
  it("puts both back, in the reverse order", async () => {
    const { io, log, current } = world({}, { status_id: "s0", parent_task_id: "m1" });
    const result = await dropIntoMilestone(plan(outOf), io);
    expect(log).toEqual(["move null null", 'patch {"status_id":"s1"} null']);
    expect(result.message.title).toBe("Took “Paint” out of “Site ready”. Status: In progress.");
    log.length = 0;
    await expect(result.undo?.()).resolves.toMatchObject({
      title: "Undone. “Paint” is back in “Site ready”.",
      done: true,
    });
    expect(log).toEqual(['patch {"status_id":"s0"} v-patch', "move m1 v-patch"]);
    expect(current).toEqual({ status_id: "s0", parent_task_id: "m1" });
  });
});

describe("what was saved, when a write fails", () => {
  it("writes nothing after a refused milestone", async () => {
    const patch = vi.fn();
    const { io } = world({
      put: async () => {
        throw new Error("You cannot change that milestone.");
      },
      patch,
    });
    const result = await dropIntoMilestone(plan(), io);
    expect(result).toMatchObject({ moved: false, undo: null });
    expect(patch).not.toHaveBeenCalled();
  });

  it("says that the milestone is saved and the status is not", async () => {
    const { io, log } = world({
      patch: async () => {
        throw new Error("The status is gone.");
      },
    });
    const result = await dropIntoMilestone(plan(), io);
    expect(result.message).toEqual({
      variant: "error",
      title: "“Paint” is now in “Handover”. The status did not change: The status is gone.",
    });
    // Nothing but the plan wrote the task, so the plan door takes it back.
    log.length = 0;
    await result.undo?.();
    expect(log).toEqual(["undoPlan plan1"]);
  });
});

describe("another person wrote on the task", () => {
  it("leaves a task that somebody moved, and says where it stays", async () => {
    const { io, log, current } = world();
    const result = await dropIntoMilestone(plan(), io);
    current.parent_task_id = "m9";
    log.length = 0;
    await expect(result.undo?.()).resolves.toEqual({
      variant: "error",
      title:
        "Somebody changed “Paint” after your move, so nothing was undone. "
        + "It stays where it is now, with status In progress.",
      done: false,
    });
    expect(log).toEqual([]);
  });

  it("moves nothing when the server refuses the status write", async () => {
    let calls = 0;
    const { io, log } = world({
      patch: async () => {
        calls += 1;
        if (calls > 1) throw stale();
        return { status_id: "s1", updated_at: "v-patch" };
      },
    });
    const result = await dropIntoMilestone(plan(), io);
    log.length = 0;
    await expect(result.undo?.()).resolves.toMatchObject({ done: false });
    expect(log.filter((line) => line.startsWith("move"))).toEqual([]);
  });

  it("says what is back when only the milestone is refused", async () => {
    const { io } = world({
      move: async () => {
        throw stale();
      },
    });
    const result = await dropIntoMilestone(plan(), io);
    await expect(result.undo?.()).resolves.toMatchObject({
      title: "The status is back. Somebody changed “Paint” after your move, so it stays in “Handover”.",
      done: false,
    });
  });
});

describe("a drop with no other field", () => {
  it("keeps the Undo of the plan door", async () => {
    const { io, log } = world();
    const result = await dropIntoMilestone(plan({ patch: null }), io);
    log.length = 0;
    await result.undo?.();
    expect(log).toEqual(["undoPlan plan1"]);
  });

  it("offers no Undo from an archived milestone", async () => {
    const { io } = world();
    const result = await dropIntoMilestone(plan({ fromArchived: true }), io);
    expect(result.undo).toBeNull();
    expect(result.message.title).toContain("The old milestone is archived, so there is no Undo.");
  });

  it("gives back a milestone of another project through the move door", async () => {
    const { io, log } = world({}, { status_id: "s0", parent_task_id: "far" });
    const result = await dropIntoMilestone(
      plan({
        ...outOf,
        patch: null,
        task: { id: "t1", title: "Paint", status_id: "s0", parent_task_id: "far" },
        from: { id: "far", title: "Far", projectId: null },
      }),
      io,
    );
    log.length = 0;
    await expect(result.undo?.()).resolves.toMatchObject({ done: true });
    expect(log).toEqual(["move far v-move"]);
  });
});

describe("a task of an archived milestone", () => {
  const task = {
    id: "t1",
    title: "Paint",
    project_id: "p",
    parent_task_id: "old",
    milestone: { archived: true, direct: true },
  } as never;

  it("goes into a live milestone, by the dialog and by the drag", () => {
    const live = new Set(["m1"]);
    expect(eligibleTasks([task], live).ids).toEqual(["t1"]);
    expect(milestoneDropRefusal(task, "m1", live)).toBeNull();
  });
});
