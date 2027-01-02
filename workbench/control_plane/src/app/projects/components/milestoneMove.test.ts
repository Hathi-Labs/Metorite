/**
 * The drag between milestone groups when the server refuses it (WS-39 EM-7).
 * The card goes back with the next read, and the toast says why.
 */
import { beforeEach, describe, expect, it, vi } from "vitest";

import type { TaskRow } from "../lib/api";
import { UNSET } from "../lib/grouping";
import { useMilestoneMove } from "./milestoneView";
import { mount } from "./testHooks";

const fake = vi.hoisted(() => ({
  toasts: [] as { variant?: string; title?: string }[],
  apply: vi.fn(),
  patch: vi.fn(),
  entries: [] as unknown[],
  task: vi.fn(),
  move: vi.fn(),
  undoEntry: vi.fn(async (_entry: unknown) => {}),
}));

vi.mock("react", async (original) => ({
  ...(await original<typeof import("react")>()),
  ...(await import("./testHooks")).standIns,
}));
vi.mock("@/components/ui/Toast", () => ({
  useToast: () => ({ show: (t: { title?: string }) => fake.toasts.push(t) }),
}));
vi.mock("@/components/UndoProvider", () => ({
  useUndo: () => ({ record: (entry: unknown) => fake.entries.push(entry), undoEntry: fake.undoEntry }),
}));
vi.mock("./usePlanRead", () => ({ usePlanRead: () => ({ data: null }) }));
vi.mock("../lib/api", async (original) => {
  const real = await original<typeof import("../lib/api")>();
  return {
    ...real,
    projectsApi: {
      ...real.projectsApi,
      applyPlan: fake.apply,
      patchTask: fake.patch,
      task: fake.task,
      moveUnder: fake.move,
    },
  };
});

const card = { id: "t1", title: "Paint", project_id: "p", milestone: null } as unknown as TaskRow;
const read = {
  ids: new Set(["m1"]),
  heads: [{ id: "m1", title: "Handover", project_id: "p" }],
} as unknown as Parameters<typeof useMilestoneMove>[0];

describe("a refused drag between milestone groups", () => {
  beforeEach(() => {
    fake.toasts.length = 0;
    fake.apply.mockReset();
    fake.task.mockResolvedValue({ status_id: "s0", parent_task_id: null, updated_at: "u0" });
  });

  it("says why, reads the rows again and reports no move", async () => {
    fake.apply.mockRejectedValue(new Error("You cannot change that milestone."));
    const reload = vi.fn(async () => {});
    const changed = vi.fn();
    const move = mount(() => useMilestoneMove(read, vi.fn(), reload, changed)).now();

    await expect(move(card, "m1")).resolves.toBe(false);
    expect(fake.toasts).toEqual([{ variant: "error", title: "You cannot change that milestone." }]);
    expect(reload).toHaveBeenCalledTimes(1);
    expect(changed).not.toHaveBeenCalled();
  });
});

describe("one drag that changes the milestone and the status", () => {
  beforeEach(() => {
    fake.toasts.length = 0;
    fake.entries.length = 0;
    fake.apply.mockReset();
    fake.patch.mockReset();
  });

  it("gives one message and one step for Ctrl+Z", async () => {
    fake.apply.mockResolvedValue({ plan_id: "pl", moved: [{ id: "t1", moved_from: null }], unchanged: [], hidden: 0 });
    fake.patch.mockResolvedValue({ updated_at: "2026-12-31T00:00:00+00:00" });
    const move = mount(() => useMilestoneMove(read, vi.fn(), vi.fn(async () => {}), vi.fn())).now();

    await expect(move(card, "m1", { status_id: "s1" })).resolves.toBe(true);
    expect(fake.patch).toHaveBeenCalledTimes(1);
    expect(fake.toasts).toHaveLength(1);
    expect(fake.entries).toHaveLength(1);
  });

  it("writes no status after a refused milestone", async () => {
    fake.apply.mockRejectedValue(new Error("You cannot change that milestone."));
    const move = mount(() => useMilestoneMove(read, vi.fn(), vi.fn(async () => {}), vi.fn())).now();

    await expect(move(card, "m1", { status_id: "s1" })).resolves.toBe(false);
    expect(fake.patch).not.toHaveBeenCalled();
  });
});

describe("the Undo of a drag, through the hook", () => {
  type Toasted = { title?: string; action?: { onClick: () => void } };
  const entry = () => fake.entries[0] as { undo: () => Promise<void> };

  beforeEach(() => {
    fake.toasts.length = 0;
    fake.entries.length = 0;
    fake.apply.mockReset();
    fake.patch.mockReset();
    fake.move.mockReset();
    fake.undoEntry.mockReset();
    fake.apply.mockResolvedValue({
      plan_id: "pl",
      moved: [{ id: "t1", moved_from: { id: "m9", title: "Inspection" } }],
      unchanged: [],
      hidden: 0,
    });
    fake.patch.mockResolvedValue({ updated_at: "u1" });
    fake.move.mockResolvedValue({ updated_at: "u2" });
    // The task is in M9. The card on screen says that it is in none.
    fake.task.mockResolvedValue({ status_id: "s2", parent_task_id: "m9", updated_at: "u0" });
  });

  it("puts back the milestone that the plan door names, and the old status", async () => {
    const move = mount(() => useMilestoneMove(read, vi.fn(), vi.fn(async () => {}), vi.fn())).now();
    await move(card, "m1", { status_id: "s1" });
    fake.task.mockResolvedValue({ status_id: "s1", parent_task_id: "m1", updated_at: "u1" });

    await entry().undo();
    expect(fake.patch).toHaveBeenLastCalledWith("t1", { status_id: "s2" }, expect.anything());
    expect(fake.move).toHaveBeenCalledWith("t1", "m9", expect.anything());
  });

  it("ends a step that was refused, so no Ctrl+Z is lost on it", async () => {
    const step = () => fake.entries[0] as { undo: () => Promise<void>; redo: () => Promise<void>; spent: () => boolean };
    const drag = async () => {
      fake.entries.length = 0;
      fake.task.mockResolvedValue({ status_id: "s2", parent_task_id: "m9", updated_at: "u0" });
      const move = mount(() => useMilestoneMove(read, vi.fn(), vi.fn(async () => {}), vi.fn())).now();
      await move(card, "m1");
      fake.task.mockResolvedValue({ status_id: "s2", parent_task_id: "m1", updated_at: "u1" });
    };
    // Another person moved the task: the Undo is refused.
    await drag();
    fake.task.mockResolvedValue({ status_id: "s2", parent_task_id: "m5", updated_at: "u8" });
    expect(step().spent()).toBe(false);
    await step().undo();
    expect(step().spent()).toBe(true);

    // The Undo goes through, and then another person moves the task.
    await drag();
    await step().undo();
    expect(step().spent()).toBe(false);
    fake.task.mockResolvedValue({ status_id: "s2", parent_task_id: "m5", updated_at: "u8" });
    await step().redo();
    expect(step().spent()).toBe(true);
  });

  it("reads the board again after a Redo with no sure answer, and keeps the step", async () => {
    const changed = vi.fn();
    const move = mount(() => useMilestoneMove(read, vi.fn(), vi.fn(async () => {}), changed)).now();
    await move(card, "m1");
    const step = fake.entries[0] as { undo: () => Promise<void>; redo: () => Promise<void>; spent: () => boolean };
    fake.task.mockResolvedValue({ status_id: "s2", parent_task_id: "m1", updated_at: "u1" });
    // The Undo reads the task again after its move, for the Redo.
    fake.move.mockImplementation(async () => {
      fake.task.mockResolvedValue({ status_id: "s2", parent_task_id: "m9", updated_at: "u2" });
      return { updated_at: "u2" };
    });
    await step.undo();
    fake.apply.mockRejectedValue(new TypeError("Failed to fetch"));
    changed.mockClear();
    await expect(step.redo()).rejects.toThrow("The answer did not arrive");
    expect(changed).toHaveBeenCalledTimes(1);
    expect(step.spent()).toBe(false);
  });

  it("says a fault, offers Undo again and keeps the step, on Ctrl+Z too", async () => {
    const move = mount(() => useMilestoneMove(read, vi.fn(), vi.fn(async () => {}), vi.fn())).now();
    await move(card, "m1", { status_id: "s1" });
    fake.task.mockRejectedValue(new Error("Failed to fetch"));

    // Ctrl+Z calls the step itself, with no toast button in front of it.
    await expect(entry().undo()).rejects.toThrow("The connection dropped");
    const after = fake.toasts[1] as Toasted;
    expect(after.title).toBe("Nothing was undone. The connection dropped. Try again.");
    expect(after.action).toBeDefined();
  });

  it("says it one time from the toast button", async () => {
    fake.undoEntry.mockImplementation(async (step) => (step as ReturnType<typeof entry>).undo());
    const move = mount(() => useMilestoneMove(read, vi.fn(), vi.fn(async () => {}), vi.fn())).now();
    await move(card, "m1", { status_id: "s1" });
    fake.task.mockRejectedValue(new Error("Failed to fetch"));

    (fake.toasts[0] as Toasted).action!.onClick();
    await new Promise((resolve) => setTimeout(resolve, 0));
    expect(fake.toasts).toHaveLength(2);
  });
});

describe("Ctrl+Shift+Z after the Undo of a drag, through the hook", () => {
  type Entry = { undo: () => Promise<void>; redo: () => Promise<void> };
  const row = { status_id: "s0", parent_task_id: null as string | null, updated_at: "u0" };

  // A small server: the plan door puts the task in M1, the move door moves it.
  async function undone() {
    let now = { ...row };
    fake.toasts.length = 0;
    fake.entries.length = 0;
    fake.apply.mockReset();
    fake.apply.mockImplementation(async () => {
      now = { ...now, parent_task_id: "m1", updated_at: "u1" };
      const moved = [{ id: "t1", moved_from: null, version: "u1" }];
      return { plan_id: "pl", moved, unchanged: [], hidden: 0 };
    });
    fake.move.mockReset();
    fake.move.mockImplementation(async (_id: string, parent: string | null) => {
      now = { ...now, parent_task_id: parent, updated_at: "u2" };
      return { updated_at: "u2" };
    });
    fake.task.mockReset();
    fake.task.mockImplementation(async () => now);
    const move = mount(() => useMilestoneMove(read, vi.fn(), vi.fn(async () => {}), vi.fn())).now();
    await move(card, "m1");
    const step = fake.entries[0] as Entry;
    await step.undo();
    return step;
  }

  it("sends the drop again with a new key", async () => {
    const step = await undone();
    await step.redo();
    expect(fake.apply).toHaveBeenCalledTimes(2);
    const keys = fake.apply.mock.calls.map((call) => call[0].idempotency_key);
    expect(keys[1]).not.toBe(keys[0]);
  });

  it("writes nothing when somebody wrote on the task", async () => {
    const step = await undone();
    fake.task.mockImplementation(async () => ({ ...row, parent_task_id: "m9", updated_at: "u7" }));
    await step.redo();
    expect(fake.apply).toHaveBeenCalledTimes(1);
    expect(fake.toasts.at(-1)?.title).toBe(
      "“Paint” changed after the Undo, so it was not done again.",
    );
  });
});

describe("a drag in and out before the first answer", () => {
  it("writes the second drop after the first one, so the task ends out", async () => {
    let parent: string | null = null;
    let release = () => {};
    fake.apply.mockReset();
    fake.apply.mockImplementation(async () => {
      await new Promise<void>((resolve) => (release = resolve));
      parent = "m1";
      return { plan_id: "pl", moved: [{ id: "t1", moved_from: null }], unchanged: [], hidden: 0 };
    });
    fake.task.mockReset();
    fake.task.mockImplementation(async () => (
      { status_id: "s0", parent_task_id: parent, updated_at: "u0" }
    ));
    fake.move.mockReset();
    fake.move.mockImplementation(async (_id: string, to: string | null) => {
      parent = to;
      return { updated_at: "u1" };
    });
    const move = mount(() => useMilestoneMove(read, vi.fn(), vi.fn(async () => {}), vi.fn())).now();
    const inside = { ...card, parent_task_id: "m1", milestone: { id: "m1", title: "Handover" } };

    const first = move(card, "m1");
    const second = move(inside as TaskRow, UNSET);
    await new Promise((resolve) => setTimeout(resolve, 0));
    release();
    await Promise.all([first, second]);

    expect(parent).toBeNull();
  });
});

describe("what the hook keeps after a move", () => {
  beforeEach(() => {
    fake.toasts.length = 0;
    fake.entries.length = 0;
    fake.apply.mockReset();
    fake.patch.mockReset();
    fake.move.mockReset();
    fake.move.mockResolvedValue({ updated_at: "u2" });
  });

  it("takes a new plan key after a drag out, when the last answer was lost", async () => {
    fake.task.mockResolvedValue({ status_id: "s0", parent_task_id: "m1", updated_at: "u0" });
    fake.apply.mockRejectedValue(new Error("Failed to fetch"));
    const inside = { ...card, id: "t7", parent_task_id: "m1", milestone: { id: "m1", title: "Handover" } };
    const move = mount(() => useMilestoneMove(read, vi.fn(), vi.fn(async () => {}), vi.fn())).now();
    const loose = { ...card, id: "t7" };
    await move(loose, "m1");
    await move(inside as TaskRow, UNSET);
    await move(loose, "m1");
    const keys = fake.apply.mock.calls.map(([body]) => body.idempotency_key);
    expect(keys[1]).not.toBe(keys[0]);
  });

  it("asks the status write to leave the shared ledger alone", async () => {
    fake.task.mockResolvedValue({ status_id: "s0", parent_task_id: null, updated_at: "u0" });
    fake.apply.mockResolvedValue({ plan_id: "pl", moved: [{ id: "t8", moved_from: null, version: "u1" }], unchanged: [], hidden: 0 });
    fake.patch.mockResolvedValue({ updated_at: "u2" });
    const move = mount(() => useMilestoneMove(read, vi.fn(), vi.fn(async () => {}), vi.fn())).now();
    await move({ ...card, id: "t8" }, "m1", { status_id: "s1" });
    expect(fake.patch).toHaveBeenCalledWith("t8", { status_id: "s1" }, expect.objectContaining({ ledger: false }));
  });
});
