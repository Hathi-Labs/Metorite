// The rules of the plan card (WS-39 EM-5, `project_management_app.md` §13.10.7).
//
// R7 fences. Each test names the mutation that turns it red. The server half is
// `tests/unit/test_plan_edit_card.py`, which refuses what these tests never send.
import { readFileSync } from "node:fs";
import { fileURLToPath } from "node:url";
import { describe, expect, it } from "vitest";

import {
  CHECK_MAX, MAX_CHECKS, MAX_MILESTONES, MAX_TASKS, NAME_MAX, OUTCOME_MAX, TITLE_MAX,
  planApproval, planCardRows, planChecksGone, planEditFromEvent, planFacts, planProblem, planReceiptLabel,
  type PlanEditForm, type PlanEdits,
} from "@/lib/planEditCard";

/** One text to `casefold` of Python. `test_plan_edit_card.py` reads this list. */
const CASEFOLD_PAIRS = [["It books", "it BOOKS"], ["Straße", "STRASSE"], ["Straße", "STRAẞE"], ["K5 is met", "k5 is met"], ["ﬁnal", "FINAL"], ["Οδός", "ΟΔΌΣ"]];

const own = { owner: "", after: [] as string[], description: "" };
const EVENT = {
  kind: "plan",
  project: "Website",
  contract: true,
  milestones: [{
    key: "milestone-1", name: "Online booking works", date: "2027-03-01", outcome: "A customer books.",
    checks: ["It books"], fixed: false,
    tasks: [
      { key: "a", title: "Build the page", fixed: false, facts: "Asha · due 2027-02-10", owner: "Asha@acme.test", after: ["c"], description: "Line one\nLine two" },
      { key: "old-2", title: "Pick the colours", fixed: true, facts: "already here", ...own },
    ],
  }],
  tasks: [{ key: "c", title: "Tell the team", fixed: false, facts: "", ...own, owner: "dan@acme.test" }],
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
    expect(f.shown.get("a")).toEqual({ facts: "Asha · due 2027-02-10", owner: "Asha@acme.test", after: ["c"], description: "Line one\nLine two" });
    for (const bad of [
      null, {}, { ...EVENT, kind: "create_task" }, { ...EVENT, milestones: "x" }, { ...EVENT, tasks: [{ key: "", title: "x", fixed: false, facts: "", ...own }] },
      // A card that cannot say where it writes, or what it saves, is the plain card.
      { ...EVENT, project: "" }, { ...EVENT, contract: undefined }, { ...EVENT, tasks: [{ key: "c", title: "x", fixed: false, facts: "" }] },
      // A row that does not say if it exists: the card must not offer a field for it.
      { ...EVENT, tasks: [{ key: "c", title: "x", facts: "", ...own }] },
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
    // The door takes the years 1900 to 2999. Mutation: check the shape of the date only → red.
    for (const date of ["1899-12-31", "3000-01-01"]) expect(says((e) => { e.milestones[0].date = date; })).toContain("1900 to 2999");
    expect(says((e) => { e.milestones[0].checks = ["It books", "it BOOKS "]; })).toContain("same");
    // The pairs that `casefold` of the server reads as one. `test_plan_edit_card.py` holds the same list.
    // Mutation: compare with `toLowerCase` alone → red.
    for (const [a, b] of CASEFOLD_PAIRS) {
      expect(says((e) => { e.milestones[0].checks = [a, b]; }), `${a} ${b}`).toContain("same");
    }
  });
});

describe("the card around the form", () => {
  const ROWS = [
    ...["project", "milestone 1", "milestone 1 outcome", "milestone 2 task 3", "milestone 1 check 1", "task 4"].map((key) => ({ key, value: "x" })),
    { key: "joins the project", value: "«asha@acme.test, dan@acme.test»" },
    { key: "not in the directory", value: "«dan@acme.test»" },
    ...["capacity", "check 1", "dependency warnings", "note"].map((key) => ({ key, value: "x" })),
  ];
  const now = (change: (e: PlanEdits) => void) => planCardRows(ROWS, form(), edited(change)).map((f) => [f.key, f.value]);

  // The form draws the plan and the project (`planCardForm.test.ts` holds that it draws the project).
  it("keeps the rows that the form does not draw, and draws no plan row twice", () => {
    expect(planCardRows(ROWS, form(), form().values)).toEqual(ROWS.slice(6));
    expect(now((e) => { e.milestones[0].name = "New"; e.tasks.push({ key: "", title: "More" }); }).length).toBe(6);
    expect(planChecksGone(ROWS, form(), form().values)).toBe(false);
  });

  // Mutation: keep the rows of the first draw → a person who left the plan still "joins" → red.
  it("follows the rows that the member removes", () => {
    const noDan = (e: PlanEdits) => { e.tasks = []; };
    expect(now(noDan)).toEqual([["joins the project", "«asha@acme.test»"]]);
    expect(planChecksGone(ROWS, form(), edited(noDan))).toBe(true);
    expect(planChecksGone(ROWS.slice(0, 7), form(), edited(noDan))).toBe(false);
    expect(now((e) => { e.milestones = []; })).toEqual([["joins the project", "«dan@acme.test»"], ["not in the directory", "«dan@acme.test»"]]);
    expect(now((e) => { e.milestones = []; e.tasks = [{ key: "", title: "Mine" }]; })).toEqual([]);
  });

  // Mutation: read the title of the first draw, or keep a blocker that is gone → red.
  it("says what a task waits for now", () => {
    const facts = (change: (e: PlanEdits) => void) => planFacts(form(), edited(change), "a");
    expect(facts(() => {})).toBe("Asha · due 2027-02-10 · waits for Tell the team");
    expect(facts((e) => { e.tasks[0].title = "Tell all"; })).toContain("waits for Tell all");
    expect(facts((e) => { e.tasks = []; })).toBe("Asha · due 2027-02-10");
  });

  it("names the project on the receipt, because the member can rename each row", () => {
    expect(planReceiptLabel(form())).toBe("Plan for Website");
  });
});
