import { readFileSync } from "node:fs";
import { join } from "node:path";

import { describe, expect, it } from "vitest";

import {
  assigneeLabel,
  classify,
  normalize,
  parseAssignees,
  withAssignee,
  withoutAssignee,
  describePickerRow,
  ASSIGN_ADD_REFUSED,
  assignedReceipt,
  pickerGroups,
} from "./assignees";
import { candidateLocked } from "./candidates";
import { describeOutcome, soleProject } from "./selection";

describe("normalize", () => {
  it("matches the server: trimmed and lowercased", () => {
    expect(normalize("  Priya@X.com ")).toBe("priya@x.com");
  });
});

describe("classify", () => {
  it("recognises the agent prefix", () => {
    expect(classify("agent:researcher")).toBe("agent");
    expect(classify("Agent:Researcher")).toBe("agent");
  });

  it("does not call a bare prefix an agent", () => {
    // `agent:` names nobody, and treating it as an agent would show a chip for
    // a dispatch target that cannot exist.
    expect(classify("agent:")).toBe("unknown");
  });

  it("recognises an email", () => {
    expect(classify("priya@fracktal.in")).toBe("person");
  });

  it("flags something that is neither, without rejecting it", () => {
    // A hint, not a rule — the server accepts any non-empty string, and the
    // failure worth surfacing is a typo that assigns work to nobody.
    expect(classify("priya")).toBe("unknown");
    expect(classify("priya@fracktal")).toBe("unknown");
  });
});

describe("parseAssignees", () => {
  it("splits on commas, semicolons and newlines", () => {
    expect(parseAssignees("a@x.com, b@x.com; c@x.com\nd@x.com")).toEqual([
      "a@x.com",
      "b@x.com",
      "c@x.com",
      "d@x.com",
    ]);
  });

  it("does NOT split on spaces", () => {
    // A pasted list arrives as `Priya <priya@x.com>` often enough that
    // splitting on whitespace would shred it into tokens assigning nobody.
    expect(parseAssignees("priya <priya@x.com>")).toEqual(["priya <priya@x.com>"]);
  });

  it("drops empties left by trailing separators", () => {
    expect(parseAssignees("a@x.com,,  ,\n")).toEqual(["a@x.com"]);
  });

  it("dedupes after normalising, keeping first-seen order", () => {
    expect(parseAssignees("B@x.com, a@x.com, b@X.com")).toEqual([
      "b@x.com",
      "a@x.com",
    ]);
  });

  it("keeps agent targets alongside people", () => {
    expect(parseAssignees("agent:Researcher, priya@x.com")).toEqual([
      "agent:researcher",
      "priya@x.com",
    ]);
  });
});

describe("withAssignee", () => {
  it("appends a new assignee", () => {
    expect(withAssignee(["a@x.com"], "B@x.com")).toEqual(["a@x.com", "b@x.com"]);
  });

  it("returns the SAME array when the assignee is already there", () => {
    // Identity is the signal a caller uses to skip the PUT — and skipping it
    // is what stops a re-assert emitting pm.task.assigned and re-dispatching
    // an agent run.
    const current = ["a@x.com"];
    expect(withAssignee(current, "A@X.com")).toBe(current);
  });

  it("ignores blank input", () => {
    const current = ["a@x.com"];
    expect(withAssignee(current, "   ")).toBe(current);
  });
});

describe("withoutAssignee", () => {
  it("removes case-insensitively", () => {
    expect(withoutAssignee(["a@x.com", "b@x.com"], "A@X.com")).toEqual(["b@x.com"]);
  });

  it("is a no-op for somebody absent", () => {
    expect(withoutAssignee(["a@x.com"], "z@x.com")).toEqual(["a@x.com"]);
  });
});

describe("assigneeLabel", () => {
  it("shows an agent by name, without the prefix", () => {
    expect(assigneeLabel("agent:Researcher")).toBe("researcher");
  });

  it("shows a person by address", () => {
    expect(assigneeLabel("Priya@x.com")).toBe("priya@x.com");
  });
});

describe("describePickerRow (WS-28e)", () => {
  const base = {
    assignee: "priya@fracktal.in",
    name: "Priya",
    kind: "person" as const,
    has_login: true,
    top_skills: [],
    warnings: [],
  };

  it("says when the task will not notify them — BEFORE assigning", () => {
    // D-PC-12: a contractor can hold the task and cannot sign in to see it.
    // Silence here becomes "why didn't they do it" a week later.
    expect(describePickerRow({ ...base, has_login: false })).toContain(
      "no login — cannot see the task"
    );
  });

  it("an agent without a login line is not called out", () => {
    expect(
      describePickerRow({ ...base, kind: "agent", has_login: false })
    ).toBe("");
  });

  it("reads the load with its unestimated caveat", () => {
    expect(
      describePickerRow({
        ...base,
        load: { open_tasks: 4, estimated_hours: 50, unestimated: 2 },
        contracted_hours: 40,
      })
    ).toBe("4 open · 50h of 40h · 2 unestimated");
  });

  it("carries the warnings verbatim — shown, never enforced", () => {
    expect(
      describePickerRow({ ...base, warnings: ["Away (holiday) until 2026-08-20"] })
    ).toContain("Away (holiday) until 2026-08-20");
  });

  it("is empty when there is nothing to say", () => {
    expect(describePickerRow(base)).toBe("");
  });
});

describe("pickerGroups — the crash that blanked the whole panel", () => {
  const row = (name: string) =>
    ({ assignee: `${name}@x.io`, name, kind: "person", has_login: true,
       top_skills: [], warnings: [] }) as never;

  it("groups people and agents", () => {
    const groups = pickerGroups({
      people: [row("Ana")], agents: [row("triage")],
    } as never);
    expect(groups.map((g) => g.heading)).toEqual(["People", "Agents"]);
  });

  it("drops an empty group rather than drawing an empty heading", () => {
    const groups = pickerGroups({ people: [row("Ana")], agents: [] } as never);
    expect(groups.map((g) => g.heading)).toEqual(["People"]);
  });

  it("🔴 survives a response missing its keys entirely", () => {
    // The measured crash: the component read `res.people.length`, a response
    // of the wrong shape threw, and the throw escaped to the layout boundary
    // so the ENTIRE task panel rendered empty. An older server, a proxied
    // error page or a shape change all produce this.
    expect(pickerGroups({} as never)).toEqual([]);
    expect(pickerGroups({ people: null, agents: undefined } as never)).toEqual([]);
  });

  it("survives a response whose groups are not arrays", () => {
    expect(pickerGroups({ people: "nope", agents: 7 } as never)).toEqual([]);
  });

  it("returns nothing before anything has loaded", () => {
    expect(pickerGroups(null)).toEqual([]);
  });
});

// PJM-4 (one_projects_app.md §9g rule 10). Mutations: ignore `may_add`; lock
// the group for an admin; read a missing `member` as "other".
describe("pickerGroups in a members-only project", () => {
  const row = (name: string, member?: boolean) =>
    ({ assignee: `${name}@x.io`, name, kind: "person", has_login: true,
       top_skills: [], warnings: [], member }) as never;
  const res = (may_add: boolean | null) =>
    ({ people: [row("ana", true), row("bo", false)], agents: [row("triage")],
       hr_visible: false, may_add }) as never;

  it("draws Members, Other people and Agents, in that order", () => {
    const groups = pickerGroups(res(true));
    expect(groups.map((g) => g.heading)).toEqual(["Members", "Other people", "Agents"]);
    expect(groups.map((g) => g.rows.map((r) => r.name))).toEqual([["ana"], ["bo"], ["triage"]]);
    expect(groups.every((g) => !g.locked)).toBe(true);
    expect(groups[1].note).toBe("Assigning adds them to the project");
  });

  it("greys only Other people for a plain member, and says why", () => {
    const groups = pickerGroups(res(false));
    expect(groups.map((g) => g.locked)).toEqual([false, true, false]);
    expect(groups[1].note).toBe(ASSIGN_ADD_REFUSED);
  });

  it("keeps People and Agents when nobody has to be added", () => {
    expect(pickerGroups(res(null)).map((g) => g.heading)).toEqual(["People", "Agents"]);
  });

  it("names the people who came in, once each, on the toast", () => {
    const one = { grant_id: "g", subject: "bo@x.io", project_id: "p" };
    const named = { ...one, name: "Bo Rao" };
    expect(assignedReceipt([named, named])).toBe("Assigned, and added Bo Rao to the project");
    // No name, or an address that poses as one: the left half, never the address.
    expect(assignedReceipt([one])).toBe("Assigned, and added bo to the project");
    expect(assignedReceipt([{ ...one, name: "bo@x.io" }])).not.toContain("@");
    expect(assignedReceipt([])).toBe("Assignees changed");
  });
});

describe("a locked suggestion and the bulk refusal", () => {
  it("locks only a person who is not a member, when the caller may not add", () => {
    const c = (member?: boolean) => ({ member }) as never;
    expect(candidateLocked({ may_add: false } as never, c(false))).toBe(true);
    expect(candidateLocked({ may_add: false } as never, c(true))).toBe(false);
    expect(candidateLocked({ may_add: true } as never, c(false))).toBe(false);
    expect(candidateLocked({} as never, c())).toBe(false);
  });

  it("says why a bulk assign failed, and names one project only", () => {
    const failed = [{ task_id: "t", reason: `403: Not in this project: bo. ${ASSIGN_ADD_REFUSED}.` }];
    expect(describeOutcome({ requested: 1, applied: 0, skipped: [], failed }))
      .toBe(`0 of 1 updated, 1 failed. ${ASSIGN_ADD_REFUSED}.`);
    expect(soleProject([{ project_id: "a" }, { project_id: "a" }])).toBe("a");
    expect(soleProject([{ project_id: "a" }, { project_id: "b" }])).toBeNull();
    expect(soleProject([])).toBeNull();
  });
});

describe("the picker component", () => {
  const src = readFileSync(join(__dirname, "../components/AssigneePicker.tsx"), "utf8");
  it("takes no pick on a locked row", () => {
    expect(src).toContain("if (group.locked) return;");
    expect(src).toContain("if (locked) return;");
  });
  it.each([
    ["TaskBody", "projectId={task.project_id}"],
    ["PromoteFields", "projectId={destinationId}"],
    ["BulkBar", "projectId={projectId}"],
  ])("%s tells the picker the project", (name, prop) => {
    expect(readFileSync(join(__dirname, `../components/${name}.tsx`), "utf8")).toContain(prop);
  });
});
