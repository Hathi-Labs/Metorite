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
}));

vi.mock("react", async (original) => ({
  ...(await original<typeof import("react")>()),
  ...(await import("./testHooks")).standIns,
}));
vi.mock("@/components/ui/Toast", () => ({
  useToast: () => ({ show: (t: { title?: string }) => fake.toasts.push(t) }),
}));
vi.mock("./usePlanRead", () => ({ usePlanRead: () => ({ data: null }) }));
vi.mock("../lib/api", async (original) => {
  const real = await original<typeof import("../lib/api")>();
  return { ...real, projectsApi: { ...real.projectsApi, applyPlan: fake.apply } };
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
