/**
 * The drag between milestone groups when the server refuses it (WS-39 EM-7).
 * The card goes back with the next read, and the toast says why.
 */
import { beforeEach, describe, expect, it, vi } from "vitest";

import type { TaskRow } from "../lib/api";
import { useMilestoneMove } from "./milestoneView";
import { mount } from "./testHooks";

const fake = vi.hoisted(() => ({
  toasts: [] as { variant?: string; title?: string }[],
  apply: vi.fn(),
  patch: vi.fn(),
  entries: [] as unknown[],
}));

vi.mock("react", async (original) => ({
  ...(await original<typeof import("react")>()),
  ...(await import("./testHooks")).standIns,
}));
vi.mock("@/components/ui/Toast", () => ({
  useToast: () => ({ show: (t: { title?: string }) => fake.toasts.push(t) }),
}));
vi.mock("@/components/UndoProvider", () => ({
  useUndo: () => ({ record: (entry: unknown) => fake.entries.push(entry), undoEntry: async () => {} }),
}));
vi.mock("./usePlanRead", () => ({ usePlanRead: () => ({ data: null }) }));
vi.mock("../lib/api", async (original) => {
  const real = await original<typeof import("../lib/api")>();
  return {
    ...real,
    projectsApi: { ...real.projectsApi, applyPlan: fake.apply, patchTask: fake.patch },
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
    fake.apply.mockResolvedValue({ plan_id: "pl", moved: [{}], unchanged: [], hidden: 0 });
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
