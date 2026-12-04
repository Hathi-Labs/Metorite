/**
 * The Projects Home, as data (AH-3, task 5130, `navigation_shell.md` §4.6.7).
 *
 * The fence of the page's figures: each number on the Home is a field of the
 * portfolio summary, or a count or a sum of its `project_rows`. Need attention
 * is the chat's rule, and the share done is the rule of `NodeDashboard`.
 *
 * Mutations, each turns a case red:
 *   - count every row as active (drop the `status === "active"` test) ->
 *     "the figures are fields of the read, or counts of its rows".
 *   - add a due date reason to `attentionOf` -> "Need attention states facts".
 *   - label the tile "Due this week" -> "the due tile names the read's rule".
 *   - read the flag as on before the shell answers -> "the gate".
 */
import { describe, expect, it } from "vitest";

import type { NodeSummary, NotificationRow, PortfolioProjectRow } from "./api";
import { completionPercent } from "./progressWheel";
import {
  ATTENTION_HREF,
  DUE_SOON_LABEL,
  MY_TASKS_HREF,
  attentionOf,
  attentionRows,
  homeFigures,
  homeGate,
  homeNumbers,
  homeSentence,
  needAttention,
  needsRows,
  needsTasksQuery,
  recentRows,
  spaceTiles,
} from "./projectsHome";

const row = (over: Partial<PortfolioProjectRow> & { id: string }): PortfolioProjectRow => ({
  name: `Project ${over.id}`,
  space_id: "s1",
  parent_id: "s1",
  status: "active",
  lead: null,
  tasks: 10,
  overdue: 0,
  due_next_7d: 0,
  by_category: { todo: 10 },
  ...over,
});

function summary(rows: PortfolioProjectRow[] | undefined, over: Partial<NodeSummary> = {}): NodeSummary {
  return {
    id: "portfolio",
    name: "All spaces",
    level: "portfolio",
    tasks: 137,
    overdue: 23,
    by_category: { todo: 100, done: 37 },
    projects: rows?.length ?? 0,
    children: [
      { id: "s1", name: "Engineering", tasks: 80, overdue: 11, by_category: { todo: 40, done: 30, cancelled: 10 } },
      { id: "s2", name: "Sales", tasks: 0, overdue: 0, by_category: {} },
    ],
    project_rows: rows,
    ...over,
  };
}

const ROWS: PortfolioProjectRow[] = [
  row({ id: "a", name: "Website", overdue: 4, due_next_7d: 3, lead: "ana@kite.test" }),
  row({ id: "b", name: "Hiring", latest_update: { health: "off_track", posted_at: "2026-12-03T10:00:00Z" } }),
  row({ id: "c", name: "Brand", latest_update: { health: "on_track", posted_at: "2026-12-04T09:00:00Z" }, due_next_7d: 5 }),
  row({ id: "d", name: "Old site", status: "done", space_id: "s2" }),
  row({ id: "e", name: "Paused", status: "on_hold", latest_update: { health: "at_risk", posted_at: "2026-12-01T09:00:00Z" }, overdue: 1 }),
];

describe("the figures are fields of the read, or counts of its rows (§4.6.3 rule 1)", () => {
  it("counts the active rows, sums due_next_7d, and takes the overdue total from the read", () => {
    expect(homeFigures(summary(ROWS))).toEqual({ active: 3, attention: 3, overdue: 23, dueSoon: 8 });
  });

  it("an older gateway sends no rows: no tile claims a figure it cannot know", () => {
    expect(homeFigures(summary(undefined))).toEqual({ active: null, attention: null, overdue: 23, dueSoon: null });
    expect(homeNumbers(summary(undefined)).map((n) => n.key)).toEqual(["overdue"]);
  });

  it("each number tile draws a value of the read, and opens its list", () => {
    const tiles = homeNumbers(summary(ROWS));
    expect(tiles.map((t) => [t.label, t.value])).toEqual([
      ["Active projects", 3],
      ["Need attention", 3],
      ["Overdue tasks", 23],
      [DUE_SOON_LABEL, 8],
    ]);
    expect(tiles.find((t) => t.key === "attention")?.href).toBe(ATTENTION_HREF);
    for (const t of tiles) expect(t.href.startsWith("/projects")).toBe(true);
  });

  it("the due tile names the read's rule: seven days from today, never 'this week'", () => {
    expect(DUE_SOON_LABEL).toBe("Due in 7 days");
    expect(DUE_SOON_LABEL.toLowerCase()).not.toContain("week");
  });

  it("the sentence repeats the two tile values, and says no other number", () => {
    expect(homeSentence(summary(ROWS))).toBe("3 active projects. 3 need attention.");
    expect(homeSentence(summary([row({ id: "x" })]))).toBe("1 active project. Nothing needs attention.");
    expect(homeSentence(summary([row({ id: "x", overdue: 2 })]))).toBe("1 active project. 1 needs attention.");
  });

  it("a new organization sees one next act, never a row of zeros (§4.6.3 rule 7)", () => {
    const empty = summary([], { tasks: 0, overdue: 0, children: [], by_category: {} });
    expect(homeNumbers(empty)).toEqual([]);
    expect(homeSentence(empty)).toBe("No projects yet. Start one, and its state shows here.");
    expect(spaceTiles(empty)).toEqual([]);
  });
});

describe("Need attention states facts, and computes no score (§4.6.7)", () => {
  it("a project is on it for overdue tasks, or a latest update at risk or off track", () => {
    expect(attentionOf(row({ id: "x", overdue: 2 }))).toEqual({ overdue: 2, health: null });
    expect(attentionOf(row({ id: "x", latest_update: { health: "at_risk", posted_at: "x" } }))).toEqual({ overdue: 0, health: "at_risk" });
    expect(attentionOf(row({ id: "x", latest_update: { health: "on_track", posted_at: "x" } }))).toBeNull();
    expect(attentionOf(row({ id: "x" }))).toBeNull();
  });

  it("most urgent first: off track, then at risk, then the most overdue", () => {
    expect(needAttention(ROWS).map((x) => x.row.id)).toEqual(["b", "e", "a"]);
  });

  it("each row says which reason holds, with its space and its lead", () => {
    const rows = attentionRows(summary(ROWS));
    expect(rows.map((r) => [r.title, r.meta])).toEqual([
      ["Hiring", "Off track"],
      ["Paused", "1 overdue task · At risk"],
      ["Website", "4 overdue tasks"],
    ]);
    expect(rows[2].sub).toBe("Engineering · Lead ana");
    expect(rows[2].href).toBe("/projects?project=a");
  });
});

describe("Places: one tile per space (§4.6.7)", () => {
  it("states the project count, the overdue count and the share done of the roll-up", () => {
    const [eng, sales] = spaceTiles(summary(ROWS));
    const share = completionPercent({ tasks: 80, done: 30, cancelled: 10 });
    expect(eng.line).toBe(`4 projects · 11 overdue · ${share}% done`);
    expect(eng.href).toBe("/projects?project=s1");
    expect(sales.line).toBe("1 project · No tasks yet");
  });

  it("an older gateway: the tile states only what the space row holds", () => {
    expect(spaceTiles(summary(undefined))[1].line).toBe("No tasks yet");
  });
});

describe("Recent and Needs me (§4.6.7)", () => {
  it("Recent: the newest updates first, then the completed projects, with no claimed time", () => {
    const rows = recentRows(summary(ROWS), Date.parse("2026-12-04T12:00:00Z"));
    expect(rows.map((r) => r.title)).toEqual(["Brand: On track", "Hiring: Off track", "Paused: At risk", "Old site is complete"]);
    expect(rows[3].meta).toBeUndefined();
  });

  it("Needs me: my overdue and due-today tasks, then my unread notifications, newest first", () => {
    const now = new Date(2026, 11, 4, 12, 0, 0).getTime();
    const notes: NotificationRow[] = [
      { id: "n1", kind: "comment", task_id: "t9", actor: "ben@kite.test", created_at: "2026-12-04T08:00:00Z", task_title: "Plan" },
      { id: "n2", kind: "mention", task_id: "t8", actor: "ana@kite.test", created_at: "2026-12-04T10:00:00Z", task_title: "Launch" },
      { id: "n3", kind: "assigned", task_id: "t7", actor: "ana@kite.test", created_at: "2026-12-04T11:00:00Z", read_at: "2026-12-04T11:30:00Z" },
    ];
    const rows = needsRows(
      [
        { id: "t1", title: "Send the quote", due_at: new Date(2026, 11, 2).toISOString() },
        { id: "t2", title: "Review the plan", due_at: new Date(2026, 11, 4, 17).toISOString() },
      ],
      notes,
      now,
    );
    expect(rows.map((r) => [r.title, r.meta?.startsWith("Overdue") || r.meta?.startsWith("Due") ? r.meta : "time"])).toEqual([
      ["Send the quote", "Overdue"],
      ["Review the plan", "Due today"],
      ["ana mentioned you on Launch", "time"],
      ["ben commented on Plan", "time"],
    ]);
    expect(rows[0].href).toBe("/projects?task=t1");
    expect(MY_TASKS_HREF).toBe("/projects?app=my-tasks");
  });

  it("the tasks read asks for my open work due before the end of my day", () => {
    const q = needsTasksQuery(new Date(2026, 11, 4, 12).getTime());
    expect(q.scope).toBe("mine");
    expect(q.due_before).toBe(new Date(2026, 11, 5).toISOString());
    expect(String(q.status_category).split(",")).not.toContain("done");
  });
});

describe("the gate (§4.6.6)", () => {
  it("draws only when the shell read says the flag holds the org", () => {
    expect(homeGate({ enabled: true, answered: false, appHome: false, settling: false })).toBe("wait");
    expect(homeGate({ enabled: true, answered: true, appHome: false, settling: false })).toBe("off");
    expect(homeGate({ enabled: true, answered: true, appHome: true, settling: false })).toBe("on");
    expect(homeGate({ enabled: false, answered: false, appHome: false, settling: true })).toBe("wait");
    expect(homeGate({ enabled: false, answered: false, appHome: false, settling: false })).toBe("off");
  });
});
