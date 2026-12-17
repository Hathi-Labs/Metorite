// R7 fence `studio-plan-card-reader`: the browser reads the `plan` of a card event with no trust. A
// text loses its « » marks, a bad shape is dropped, and a card with no readable plan is the card of before.

import { describe, expect, it } from "vitest";

import { cardFromEvent } from "@/lib/confirmationQueue";
import { planFromEvent } from "@/lib/studio/planCard";

const plan = {
  name: "STL Cost Calculator", icon: "Calculator", purpose: "Price a print job.",
  screens: [{ name: "Home", line: "Shows All estimates" }], screens_more: 0,
  data: [{ name: "Estimate", fields: ["Weight (number)"], more: 2 }],
  actions: ["Estimate aggregate"], connections: ["Gmail"], audience: "The print shop",
  custom: [{ kind: "screen", need: "A price screen", gap: "No ready-made screen prices a job by weight." }],
  ready_made: ["A table"], files: [{ path: "screens/price.tsx", lines: 3 }], notes: ["Added actions."],
  runtime: "It runs in the browser.", cost: "Build cost: not priced yet.", approve: "Approve saves the app.", held: false,
};

describe("planFromEvent", () => {
  it("reads the sections", () => {
    const p = planFromEvent(plan);
    expect(p?.name).toBe("STL Cost Calculator");
    expect(p?.data[0]).toEqual({ name: "Estimate", fields: ["Weight (number)"], more: 2 });
    expect(p?.custom[0].gap).toBe("No ready-made screen prices a job by weight.");
    expect(p?.files).toEqual([{ path: "screens/price.tsx", lines: 3 }]);
  });
  it("strips the marks and drops a bad shape", () => {
    const p = planFromEvent({ ...plan, name: "«Mine»", actions: ["«a_b»", 5, null], icon: "<script>" });
    expect(p?.name).toBe("Mine");
    expect(p?.actions).toEqual(["a_b"]);
    expect(p?.icon).toBeNull();
    expect(planFromEvent("x")).toBeUndefined();
    expect(planFromEvent({})).toBeUndefined();
  });
  it("keeps a custom gap whole, not cut at an ellipsis", () => {
    const gap = "w ".repeat(150).trim();
    expect(planFromEvent({ ...plan, custom: [{ kind: "screen", need: "n", gap }] })?.custom[0].gap).toBe(gap);
  });
});

describe("cardFromEvent with a plan", () => {
  it("carries the plan beside the text", () => {
    const c = cardFromEvent({ title: "Build «X»?", context: "App «x»: «X»", fenced: true, request_id: "r", plan });
    expect(c?.plan?.name).toBe("STL Cost Calculator");
    expect(c?.context).toBe("App «x»: «X»");
  });
  it("is the card of before when the plan is unreadable", () => {
    const c = cardFromEvent({ title: "T", context: "c", plan: { nope: 1 } });
    expect(c?.plan).toBeUndefined();
  });
});

describe("planFromEvent first flag (STU-PLAN-CARD)", () => {
  it("reads first only when it is true", () => {
    expect(planFromEvent({ name: "A", first: true })!.first).toBe(true);
    expect(planFromEvent({ name: "A", first: "yes" })!.first).toBe(false);
    expect(planFromEvent({ name: "A" })!.first).toBe(false);
  });
});
