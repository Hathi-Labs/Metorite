// The rules of the plan card (WS-39 EM-5, `project_management_app.md` §13.10.7).
//
// R7 fences. Each test names the mutation that turns it red. The server half is
// `tests/unit/test_plan_edit_card.py`, which refuses what these tests never send.
import { readFileSync } from "node:fs";
import { fileURLToPath } from "node:url";
import { describe, expect, it } from "vitest";

import {
  CHECK_MAX, MAX_CHECKS, MAX_MILESTONES, MAX_TASKS, NAME_MAX, OUTCOME_MAX, TITLE_MAX,
  planApproval, planEditFromEvent, planProblem, planReceiptLabel, withoutPlanRows,
  type PlanEditForm, type PlanEdits,
} from "@/lib/planEditCard";

const EVENT = {
  kind: "plan",
  project: "Website",
  milestones: [{
    key: "milestone-1", name: "Online booking works", date: "2027-03-01", outcome: "A customer books.",
    checks: ["It books"], fixed: false,
    tasks: [
      { key: "a", title: "Build the page", fixed: false, facts: "Asha · due 2027-02-10" },
      { key: "old-2", title: "Pick the colours", fixed: true, facts: "already here" },
    ],
  }],
  tasks: [{ key: "c", title: "Tell the team", fixed: false, facts: "" }],
};
const form = () => planEditFromEvent(EVENT) as PlanEditForm;
const edited = (change: (e: PlanEdits) => void): PlanEdits => {
  const e = structuredClone(form().values);
  change(e);
  return e;
};
const bodyOf = (answer: string) => JSON.parse(answer.slice("APPROVE ".length));

describe("the form", () => {
  it("reads the event, and an unknown shape is the plain card", () => {
    const f = form();
    expect([...f.fixed]).toEqual(["old-2"]);
    expect(f.facts.get("a")).toBe("Asha · due 2027-02-10");
    for (const bad of [
      null, {}, { ...EVENT, kind: "create_task" }, { ...EVENT, milestones: "x" }, { ...EVENT, tasks: [{ key: "", title: "x", fixed: false, facts: "" }] },
      // A row that does not say if it exists: the card must not offer a field for it.
      { ...EVENT, tasks: [{ key: "c", title: "x", facts: "" }] },
      { ...EVENT, milestones: [{ ...EVENT.milestones[0], date: "tomorrow" }] },
      { ...EVENT, milestones: [{ ...EVENT.milestones[0], checks: [1] }] },
    ]) expect(planEditFromEvent(bad)).toBeNull();
  });

  it("holds the limits of the server", () => {
    const py = readFileSync(fileURLToPath(new URL("../../../../packages/acb_skills/acb_skills/plan_edit_card.py", import.meta.url)), "utf8");
    for (const [name, value] of Object.entries({ MAX_MILESTONES, MAX_TASKS, MAX_CHECKS, NAME_MAX, TITLE_MAX, OUTCOME_MAX, CHECK_MAX })) {
      expect(py, name).toMatch(new RegExp(`^${name} = ${value}\\r?$`, "m"));
    }
  });
});

describe("the answer", () => {
  // Mutation: always send the edit answer → a late press of an untouched card saves nothing → red.
  it("is a plain APPROVE when nothing changed, also with an empty added row", () => {
    expect(planApproval(form(), form().values)).toBe("APPROVE");
    expect(planApproval(form(), edited((e) => { e.tasks.push({ key: "", title: "  " }); e.milestones[0].checks.push(""); }))).toBe("APPROVE");
  });

  // Mutation: spread the form row into the answer → an extra key → the server refuses it → red.
  it("holds the values and the keys of the card, and no fact, no project and no id", () => {
    const answer = planApproval(form(), edited((e) => {
      e.milestones[0].name = "  Booking is\nlive ";
      e.milestones[0].date = "";
      e.milestones[0].tasks.splice(0, 1);
      e.tasks.push({ key: "", title: "One more" });
    }));
    expect(bodyOf(answer)).toEqual({ edit: {
      kind: "plan",
      milestones: [{
        key: "milestone-1", name: "Booking is live", date: "", outcome: "A customer books.", checks: ["It books"],
        tasks: [{ key: "old-2", title: "Pick the colours" }],
      }],
      tasks: [{ key: "c", title: "Tell the team" }, { key: "", title: "One more" }],
    } });
  });
});

describe("the problems, before the press", () => {
  // Mutation: return "" → the server refuses the press with nothing said on the card → red.
  it("names each value that the server would refuse", () => {
    const says = (change: (e: PlanEdits) => void) => planProblem(form(), edited(change));
    expect(says(() => {})).toBe("");
    expect(says((e) => { e.milestones[0].name = " "; })).toContain("name");
    expect(says((e) => { e.milestones[0].tasks[0].title = ""; })).toContain("title");
    expect(says((e) => { e.milestones[0].outcome = "x".repeat(OUTCOME_MAX + 1); })).toContain(String(OUTCOME_MAX));
    expect(says((e) => { e.milestones[0].checks = Array(MAX_CHECKS + 1).fill("c"); })).toContain(String(MAX_CHECKS));
    expect(says((e) => { e.tasks = Array(MAX_TASKS).fill(0).map((_, i) => ({ key: "", title: `t${i}` })); })).toContain(String(MAX_TASKS));
    expect(says((e) => { e.milestones = []; e.tasks = []; })).toContain("empty");
    expect(says((e) => { e.milestones[0].date = "2027-02-31"; })).toContain("date");
  });
});

describe("the card around the form", () => {
  it("keeps the rows that the form does not draw, and hides the plan", () => {
    const keys = ["project", "milestone 1", "milestone 1 outcome", "milestone 2 task 3", "milestone 1 check 1", "task 4",
      "joins the project", "not in the directory", "capacity", "check 1", "dependency warnings"];
    expect(withoutPlanRows(keys.map((key) => ({ key }))).map((f) => f.key)).toEqual(
      ["joins the project", "not in the directory", "capacity", "check 1", "dependency warnings"]);
  });

  it("names the project on the receipt, because the member can rename each row", () => {
    expect(planReceiptLabel(form())).toBe("Plan for Website");
  });
});
