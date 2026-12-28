import { describe, expect, it } from "vitest";

import {
  arriveAt,
  backLabel,
  EMPTY_TRAIL,
  pushStep,
  stepBack,
  TRAIL_LIMIT,
  type Trail,
  type TrailStep,
} from "./taskTrail";

const step = (id: string): TrailStep => ({ id, ref: `#${id}`, title: `Task ${id}` });
const load = (gone: string[] = []) => async (id: string) => (gone.includes(id) ? null : { id });
const ids = (trail: Trail) => trail.map((s) => s.id);

describe("the trail of the task panel", () => {
  it("A to B to C walks back to B, then A, then nothing", async () => {
    const trail = pushStep(pushStep(EMPTY_TRAIL, step("a")), step("b"));
    const toB = await stepBack(trail, "c", load());
    expect(toB.task).toEqual({ id: "b" });
    expect(ids(toB.rest)).toEqual(["a"]);
    const toA = await stepBack(toB.rest, "b", load());
    expect(toA.task).toEqual({ id: "a" });
    expect(toA.rest).toEqual([]);
  });

  it("skips a task that is gone", async () => {
    const trail = [step("a"), step("b")];
    const back = await stepBack(trail, "c", load(["b"]));
    expect(back.task).toEqual({ id: "a" });
    expect(back.rest).toEqual([]);
  });

  it("clears the trail when every step is gone", async () => {
    const back = await stepBack([step("a"), step("b")], "c", load(["a", "b"]));
    expect(back).toEqual({ task: null, rest: [] });
  });

  it("skips a step that now leads to the open task (merged into it)", async () => {
    const merged = async (id: string) => ({ id: id === "b" ? "c" : id });
    const back = await stepBack([step("a"), step("b")], "c", merged);
    expect(back.task).toEqual({ id: "a" });
  });

  it("throws on a failure that is not a missing task", async () => {
    const down = async () => {
      throw new Error("offline");
    };
    await expect(stepBack([step("a")], "b", down)).rejects.toThrow("offline");
  });

  it("drops a last step that is the task now open", () => {
    expect(ids(arriveAt([step("a"), step("b")], "b"))).toEqual(["a"]);
    const same = [step("a")];
    expect(arriveAt(same, "c")).toBe(same);
  });

  it("keeps the newest steps of a long walk", () => {
    let trail = EMPTY_TRAIL;
    for (let i = 0; i <= TRAIL_LIMIT; i += 1) trail = pushStep(trail, step(String(i)));
    expect(trail).toHaveLength(TRAIL_LIMIT);
    expect(trail[0].id).toBe("1");
  });

  it("names the task the arrow returns to", () => {
    expect(backLabel(step("7"))).toBe("Back to #7 Task 7");
    expect(backLabel({ id: "x", ref: null, title: "Plan" })).toBe("Back to Plan");
  });
});
