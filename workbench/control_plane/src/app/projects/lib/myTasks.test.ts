/**
 * Projects · My tasks, the roll-up space (WS-64 OP-11, `one_projects_app.md`
 * §9 OP-11).
 *
 * Fences: the old ids open My tasks with a chip, each chip follows the
 * server's rules, the board writes the first status of a stage in the task's
 * OWN project, each row names its project, the phone tab, the page facts,
 * the address, and the rule that My tasks reads no client counter and no
 * whole-list hydrate.
 */
import fs from "node:fs";
import path from "node:path";

import { describe, expect, it } from "vitest";

import type { StatusRow, TaskRow } from "./api";
import { MY_TASKS_FACT, projectsAssistantFacts } from "./assistantFacts";
import { VIEW_MODES } from "./commands";
import {
  BOARD_STAGES,
  LEGACY_CHIP,
  MY_TASKS_CHIPS,
  MY_TASKS_MODES,
  type ChipRow,
  type MyTasksChip,
  asChip,
  chipCount,
  chipForApp,
  chipRows,
  doneThisWeek,
  droppedStage,
  chipRowsWithSet,
  inChip,
  todayIdsOf,
  mineStatuses,
  myTasksHref,
  applyMyTasksUpdate,
  myTasksMode,
  readPickedMode,
  writePickedMode,
  myTasksTrulyEmpty,
  myTasksQuery,
  openCount,
  MY_TASKS_MAX_PAGES,
  MY_TASKS_MAX_ROWS,
  MY_TASKS_EMPTY_TEXT,
  MY_TASKS_PAGE,
  STATUS_READ_FAILED,
  planMineDrop,
  projectChipText,
  addForChip,
  startOfAdd,
  quickAddHome,
  stageDrop,
  stageGroups,
  truncationNotice,
  withoutMyTasks,
} from "./myTasks";
import { dueInstantForDay } from "./quickAdd";
import { projectAppSections, resolveAppChip, resolveAppLink } from "./projectApps";

const ON = { NEXT_PUBLIC_PROJECTS_MY_WORK: "1" };
const ROOT = path.join(__dirname, "..");
const read = (rel: string) => fs.readFileSync(path.join(ROOT, rel), "utf8");
const code = (rel: string) => read(rel).replace(/\/\*[\s\S]*?\*\//g, "").replace(/^\s*\/\/.*$/gm, "");

describe("the old ids open My tasks with a chip", () => {
  const sections = projectAppSections(ON);
  const CASES: [string, MyTasksChip][] = [
    ["my-today", "today"],
    ["my-next", "next"],
    ["my-waiting", "waiting"],
    ["my-someday", "someday"],
    ["my-done", "done"],
  ];

  it("names the five ids, and no other", () => {
    expect(Object.entries(LEGACY_CHIP)).toEqual(CASES);
  });

  it.each(CASES)("%s opens my-tasks on the %s chip", (id, chip) => {
    expect(resolveAppLink(id, sections)).toBe("my-tasks");
    expect(resolveAppChip(id)).toBe(chip);
    expect(chipForApp(id.toUpperCase())).toBe(chip);
  });

  it("my-tasks takes its chip from the link, and an unknown chip is All", () => {
    expect(resolveAppChip("my-tasks", "waiting")).toBe("waiting");
    expect(resolveAppChip("my-tasks", "bogus")).toBe("all");
    expect(resolveAppChip("my-tasks", null)).toBeNull();
    expect(resolveAppChip("reports", "next")).toBeNull();
    expect(asChip(undefined)).toBe("all");
    expect(asChip(" Next ")).toBe("next");
  });

  it("the chips are All, New, Today, Next, Waiting, Maybe later, Done and Archive", () => {
    expect(MY_TASKS_CHIPS.map((c) => c.label)).toEqual([
      "All", "New", "Today", "Next", "Waiting", "Maybe later", "Done", "Archive",
    ]);
  });
});

// ── The chip rules, case by case, against `mine.fold_dispositions` ─────────

const TODAY = "2026-10-27";
const row = (over: Partial<ChipRow>): ChipRow => ({
  disposition: "NEXT",
  is_mine: true,
  completed_at: null,
  archived_at: null,
  defer_until: null,
  start_date: null,
  due_at: null,
  ...over,
});

/**
 * The table of the server's rules. Each case names the chips a row is in,
 * with the rule of `mine.fold_dispositions` that puts it there. "all" holds
 * every row but TRASH. INBOX is the inbox badge's, so no chip of My tasks
 * holds it but All.
 */
const RULES: [string, ChipRow, MyTasksChip[]][] = [
  ["NEXT and mine, no date", row({}), ["all", "next"]],
  ["NEXT and mine, due today", row({ due_at: "2026-10-27" }), ["all", "next", "today"]],
  ["NEXT and mine, overdue", row({ due_at: "2026-10-01" }), ["all", "next", "today"]],
  ["NEXT and mine, started today", row({ start_date: "2026-10-27" }), ["all", "next", "today"]],
  ["NEXT and mine, starts tomorrow", row({ start_date: "2026-10-28", due_at: "2026-10-01" }), ["all", "next"]],
  ["NEXT and mine, deferred to tomorrow", row({ defer_until: "2026-10-28", due_at: "2026-10-27" }), ["all", "next"]],
  ["NEXT and mine, due next week", row({ due_at: "2026-11-03" }), ["all", "next"]],
  ["NEXT and not mine", row({ is_mine: false, due_at: "2026-10-27" }), ["all"]],
  ["WAITING", row({ disposition: "WAITING", is_mine: false }), ["all", "waiting"]],
  ["SOMEDAY", row({ disposition: "SOMEDAY" }), ["all", "someday"]],
  ["DONE, due today", row({ disposition: "DONE", due_at: "2026-10-27", completed_at: "2026-10-26T10:00:00Z" }), ["all", "done"]],
  ["INBOX", row({ disposition: "INBOX", is_mine: false }), ["all"]],
  // D170 (INB-1): assigned, untriaged work shows as New. The server's `is_new` decides.
  ["NEXT and mine, New (no disposition of mine yet)", row({ is_new: true }), ["all", "new", "next"]],
  ["SOMEDAY by derivation, New", row({ disposition: "SOMEDAY", is_new: true }), ["all", "new", "someday"]],
  ["TRASH", row({ disposition: "TRASH" }), []],
];

describe("each chip is the server's rule", () => {
  const ids = MY_TASKS_CHIPS.map((c) => c.id);

  it.each(RULES)("%s", (_name, given, chips) => {
    const got = ids.filter((chip) => inChip(given, chip, TODAY, "UTC"));
    expect(got.sort()).toEqual([...chips].sort());
  });

  it("chipRows keeps the order the rows came in", () => {
    const rows = RULES.map(([name, r]) => ({ ...r, id: name }));
    expect(chipRows(rows, "next", TODAY, "UTC").map((r) => r.id)).toEqual(
      RULES.filter(([, , chips]) => chips.includes("next")).map(([name]) => name),
    );
  });

  it("the Today chip lists each task that it counts, also a task of another member (CC-2 fix round 1)", () => {
    // The shared fixture: my mark, my block and my One Thing on tasks of
    // another member. The mine list does not hold them. The Today read does.
    const fixture = JSON.parse(
      fs.readFileSync(path.join(ROOT, "..", "..", "..", "..", "..", "tests", "fixtures", "today_rule_cases.json"), "utf8"),
    ) as {
      today: string;
      cases: { name: string; task: { assignee: string | null; effective: string }; why: string[] }[];
    };
    const others = fixture.cases.filter((c) => c.task.assignee === "other" && c.why.length > 0);
    const arms = new Set(others.flatMap((c) => c.why));
    expect([...arms].sort()).toEqual(["focus", "one_thing", "scheduled"]);
    const mineRow = { ...row({ due_at: fixture.today }), id: "mine-due" };
    const otherRows = others.map((c, i) => ({
      ...row({ disposition: c.task.effective, is_mine: false }),
      id: `other-${i}`,
    }));
    const ids = todayIdsOf({ today_rule: true, today_ids: ["mine-due", ...otherRows.map((r) => r.id)] });
    // The flag off: no set, so the chip is the old rule over the list.
    expect(chipRowsWithSet([mineRow], "today", fixture.today, "UTC", null, otherRows).map((r) => r.id)).toEqual([
      "mine-due",
    ]);
    // The flag on: the list rows of the set, then each set row the list lacks.
    const got = chipRowsWithSet([mineRow], "today", fixture.today, "UTC", ids, otherRows).map((r) => r.id);
    expect(got).toEqual(["mine-due", ...otherRows.map((r) => r.id)]);
    expect(got.length).toBe(ids?.size);
    // A row of the set that the list also holds shows once.
    expect(chipRowsWithSet([mineRow, ...otherRows], "today", fixture.today, "UTC", ids, otherRows)).toHaveLength(
      ids?.size ?? 0,
    );
    // Another chip never takes rows of the set.
    expect(chipRowsWithSet([mineRow], "next", fixture.today, "UTC", ids, otherRows).map((r) => r.id)).toEqual([
      "mine-due",
    ]);
  });

  it("a filtered Today chip shows the filtered list and adds no row of the set", () => {
    const listed = { ...row({ due_at: TODAY }), id: "match" };
    const other = { ...row({ disposition: "NEXT", is_mine: false }), id: "other" };
    const ids = new Set(["match", "other"]);
    const chip = (filtered: boolean) =>
      chipRowsWithSet([listed], "today", TODAY, "UTC", ids, [listed, other], filtered).map((r) => r.id);
    expect(chip(false)).toEqual(["match", "other"]);
    expect(chip(true)).toEqual(["match"]);
  });

  it("the Today chip lists the server set only when the summary sends it (WS-MDC CC-2)", () => {
    const rows = RULES.map(([name, r]) => ({ ...r, id: name }));
    const old = chipRows(rows, "today", TODAY, "UTC").map((r) => r.id);
    // The flag off: no `today_ids`, so the old rule and nothing new.
    expect(todayIdsOf({ by_disposition: {} } as never)).toBeNull();
    expect(todayIdsOf({ today_rule: false, today_ids: ["NEXT and mine, no date"] })).toBeNull();
    expect(chipRows(rows, "today", TODAY, "UTC", null).map((r) => r.id)).toEqual(old);
    // The flag on: an open row of the set joins, and a closed or trashed row never does.
    const ids = todayIdsOf({
      today_rule: true,
      today_ids: ["NEXT and mine, no date", "TRASH", "DONE, due today"],
    });
    const got = chipRows(rows, "today", TODAY, "UTC", ids).map((r) => r.id);
    expect(got).toEqual(rows.filter((r) => r.id === "NEXT and mine, no date" || old.includes(r.id)).map((r) => r.id));
  });

  it("the server's fold counts the same five keys, by the same rules", () => {
    // The table above mirrors these lines. A change on either side fails here.
    const mine = fs.readFileSync(
      path.join(ROOT, "..", "..", "..", "..", "..", "apps", "services", "gateway", "gateway", "routes", "projects", "mine.py"),
      "utf8",
    );
    expect(mine).toMatch(
      /DISPOSITION_KEYS: tuple\[str, \.\.\.\] = \(\s*"inbox", "today", "next", "waiting", "someday", "done", "new",?\s*\)/,
    );
    expect(mine).toContain("counts[\"new\"] += 1");
    expect(mine).toContain('elif effective == "NEXT" and mine:');
    expect(mine).toContain('elif effective == "WAITING":');
    expect(mine).toContain('elif effective == "SOMEDAY":');
    expect(mine).toContain('elif effective == "DONE":');
    expect(mine).toMatch(/if completed_at is not None or effective != "NEXT" or not is_mine:/);
    // "archive" is not a fold key: the Archive chip reads its own rows (ARC-1).
    for (const chip of ids.filter((c) => c !== "all" && c !== "archive")) expect(mine).toContain(`"${chip}"`);
  });

  it("the Today chip calls the one Today rule", () => {
    // WS-MDC CC-2: through `inTodayChip`, whose old-rule branch is `isInToday`.
    expect(code("lib/myTasks.ts")).toContain("inTodayChip(");
    expect(code("../../lib/shell/todayRule.ts")).toContain(
      "if (!serverIds) return isInToday(item, ctx.today, ctx.timeZone);",
    );
  });

  it("the chip counts come from the server summary, and All shows none", () => {
    const summary = { by_disposition: { today: 2, next: 5, waiting: 0 } };
    expect(chipCount(summary, "next")).toBe(5);
    expect(chipCount(summary, "waiting")).toBe(0);
    expect(chipCount(summary, "someday")).toBeNull();
    expect(chipCount(summary, "all")).toBeNull();
    expect(chipCount(null, "next")).toBeNull();
  });
});

// ── The board ───────────────────────────────────────────────────────────────

const status = (id: string, project: string, category: string, position: number): StatusRow => ({
  id,
  project_id: project,
  name: id,
  color: "",
  position,
  category,
  is_default: false,
});

/** Two projects with their own lanes. Project B's "todo" sorts first in a merged set. */
const A = [status("a-back", "pa", "backlog", 10), status("a-todo", "pa", "todo", 20), status("a-doing", "pa", "in_progress", 30), status("a-review", "pa", "in_progress", 40), status("a-done", "pa", "done", 50)];
const B = [status("b-todo", "pb", "todo", 1), status("b-done", "pb", "done", 2)];

const task = (over: Partial<TaskRow>): TaskRow =>
  ({ id: "t1", project_id: "pa", root_project_id: "pa", status_id: "a-todo", title: "T", ...over }) as TaskRow;

describe("a board drop writes the first status of the stage in the task's OWN project", () => {
  it("picks the task's own project's lane, not the merged set's", () => {
    const t = task({ status_id: "a-todo", status_category: "todo" });
    const plan = stageDrop(t, "in_progress", A);
    expect(plan).toEqual({ kind: "write", patch: { status_id: "a-doing" }, stage: "in_progress" });
    // The first `todo` of the merged set is B's. The drop never takes it.
    const merged = [...B, ...A];
    expect(stageDrop(task({ status_id: "a-done", status_category: "done" }), "todo", A)).toEqual({
      kind: "write",
      patch: { status_id: "a-todo" },
      stage: "todo",
    });
    expect(merged[0].id).toBe("b-todo");
  });

  it("writes nothing inside the task's own stage", () => {
    expect(stageDrop(task({ status_id: "a-review", status_category: "in_progress" }), "in_progress", A)).toEqual({
      kind: "none",
    });
    expect(stageDrop(task({}), null, A)).toEqual({ kind: "none" });
  });

  it("refuses a stage the project has no status in, and says so", () => {
    const plan = stageDrop(task({ project_id: "pb", status_id: "b-todo", status_category: "todo" }), "backlog", B);
    expect(plan.kind).toBe("refuse");
    if (plan.kind === "refuse") expect(plan.reason).toMatch(/Backlog/);
  });

  it("reads the stage from the dragged task's position write", () => {
    expect(droppedStage("t1", [{ task_id: "t0", position: 1, group_key: "todo" }, { task_id: "t1", position: 2, group_key: "done" }])).toBe("done");
    expect(droppedStage("t1", [])).toBeNull();
  });

  it("calls the one lane rule of `lib/statusCategory.ts`", () => {
    const source = code("lib/myTasks.ts");
    expect(source).toContain("landingLane(ownStatuses, stage)");
  });

  it("draws the four stages always, and Cancelled only while a row sits there", () => {
    const rows = [task({ id: "1", status_category: "todo" }), task({ id: "2", status_category: "done" })];
    expect(stageGroups(rows).map((g) => g.key)).toEqual(BOARD_STAGES);
    const withCancelled = [...rows, task({ id: "3", status_category: "cancelled" })];
    expect(stageGroups(withCancelled).map((g) => g.key)).toEqual([...BOARD_STAGES, "cancelled"]);
    expect(stageGroups(rows).find((g) => g.key === "todo")?.tasks.map((t) => t.id)).toEqual(["1"]);
  });

  it("gives a row of an unknown project a status in its stage", () => {
    const rows = [task({ id: "x", project_id: "hidden", status_id: "s-x", status_category: "in_progress" })];
    const merged = mineStatuses(rows, A);
    expect(merged).toHaveLength(1);
    expect(merged[0]).toMatchObject({ id: "s-x", category: "in_progress", name: "In progress" });
    // A status the client holds keeps its own name.
    expect(mineStatuses([task({ status_id: "a-review" })], A)[0].name).toBe("a-review");
  });
});

// ── The project chip ────────────────────────────────────────────────────────

describe("each row names its project", () => {
  it("shows two levels whole, and keeps both ends of a deeper path", () => {
    expect(projectChipText(["Ops"])).toEqual({ label: "Ops", title: "Ops" });
    expect(projectChipText(["Ops", "Hiring"])).toEqual({ label: "Ops › Hiring", title: "Ops › Hiring" });
    expect(projectChipText(["Ops", "People", "Hiring"])).toEqual({
      label: "Ops › … › Hiring",
      title: "Ops › People › Hiring",
    });
    expect(projectChipText([])).toBeNull();
    expect(projectChipText(["  "])).toBeNull();
  });

  it("the list, the board and the table draw the chip from the same prop", () => {
    for (const file of ["components/TaskList.tsx", "components/TaskBoard.tsx", "components/TableView.tsx"]) {
      const source = code(file);
      expect(source, file).toContain("projectPath?: (task: TaskRow) => readonly string[] | null;");
      expect(source, file).toMatch(/projectPath \? \([\s\S]{0,80}<ProjectPathChip path=\{projectPath\(task\)\}|projectPath \? <ProjectPathChip path=\{projectPath\(task\)\}/);
    }
    expect(code("components/MyTasksSpace.tsx").match(/projectPath=\{pathOf\}/g)).toHaveLength(3);
  });

  it("the chip wears the muted meta tone and no colour of its own", () => {
    const source = code("components/ProjectPathChip.tsx");
    expect(source).toContain("text-muted-foreground");
    expect(source).toContain("truncate");
    expect(source).not.toMatch(/bg-|border-/);
  });
});

describe("the task panel keeps a disposition control", () => {
  it("writes it to the server when the store does not hold the task", () => {
    const panel = code("components/TaskPanel.tsx");
    expect(panel).toContain("above={strip ?? serverStrip}");
    expect(panel).toMatch(/!strip && enabled && myWork && mine \?/);
    expect(panel).toContain("lensPatchItem(task.id, { disposition: next })");
    const strip = code("components/MineDispositionStrip.tsx");
    expect(strip).toContain("STRIP_DISPOSITIONS");
    expect(strip).not.toMatch(/useTaskStore/);
  });
});

// ── The tabs, the phone, the facts and the address ─────────────────────────

describe("the tabs", () => {
  it("are a project's canvases with the same ids and icons, less the Timeline, the Plan, the Backlog and the Agents map", () => {
    // WS-39 SP-3a: the Backlog plans the sprints of one Sprints node. My tasks
    // is a lens across nodes, so it has none.
    const notMine = new Set(["timeline", "plan", "backlog", "agents"]);
    expect(MY_TASKS_MODES).toEqual(
      VIEW_MODES.filter((m) => !notMine.has(m.id)).map((m) => ({ id: m.id, icon: m.icon })),
    );
  });
});

describe("the page facts", () => {
  it("say My tasks is the member's roll-up and not a project", () => {
    const facts = projectsAssistantFacts({
      app: "my-tasks",
      chip: "next",
      view: "board",
      node: { id: "p1", name: "Last project", level: "project", archived: false, personal: false },
    });
    expect(facts.facts[0]).toBe(MY_TASKS_FACT);
    expect(MY_TASKS_FACT).toContain("My tasks roll-up (everything assigned to them), not a project");
    expect(MY_TASKS_FACT).toContain("goes to To sort, their task inbox, unless they name a project");
    expect(facts.facts.join(" ")).toContain("board view of My tasks");
    expect(facts.facts.join(" ")).toContain("next chip");
    // The project still held by the page is not "here".
    expect(facts.facts.join(" ")).not.toContain("Last project");
    expect(facts.label).toBe("My tasks");
  });

  it("change nothing on a project", () => {
    const facts = projectsAssistantFacts({
      node: { id: "p1", name: "Ops", level: "project", archived: false, personal: false },
      view: "board",
    });
    expect(facts.facts.join(" ")).not.toContain(MY_TASKS_FACT);
    expect(facts.facts[0]).toContain("Ops");
  });
});

describe("the address", () => {
  it("writes the chip after the app, keeps the other keys, and omits All", () => {
    expect(myTasksHref("", "next")).toBe("/projects?app=my-tasks&chip=next");
    expect(myTasksHref("?app=my-today", "today")).toBe("/projects?app=my-tasks&chip=today");
    expect(myTasksHref("?task=t1&chip=done", "all")).toBe("/projects?app=my-tasks&task=t1");
  });

  it("takes My tasks out when the member leaves it", () => {
    expect(withoutMyTasks("?app=my-tasks&chip=next")).toBe("/projects");
    expect(withoutMyTasks("?app=my-tasks&chip=next&task=t1")).toBe("/projects?task=t1");
    expect(withoutMyTasks("?app=reports")).toBe("/projects?app=reports");
  });

  it("the page keeps the address in step with the chip", () => {
    const page = code("page.tsx");
    expect(page).toContain("myTasksHref(search, myTasks.chip)");
    expect(page).toContain("withoutMyTasks(search)");
    expect(page).toContain('resolveAppChip(appLink, searchParams.get("chip"))');
  });
});

// ── The reads ───────────────────────────────────────────────────────────────

describe("the reads", () => {
  it("one page of the list is scope=mine with the overlay", () => {
    expect(myTasksQuery({ q: "x" }, 2)).toEqual({ q: "x", scope: "mine", with_overlay: 1, page: 2, page_size: 100 });
  });

  it("My tasks reads no client counter of /tasks and runs no whole-list hydrate", () => {
    for (const file of ["components/MyTasksSpace.tsx", "lib/myTasks.ts", "lib/myWork.ts"]) {
      const source = code(file);
      expect(source, file).not.toMatch(/viewCounts|inboxCount|myWorkCounts/);
      expect(source, file).not.toMatch(/useTaskStore|taskStore|hydrate\(/);
    }
    const page = code("page.tsx");
    expect(page).not.toMatch(/viewCounts|myWorkCounts/);
  });

  it("the Overview asks Analytics with subject=me, and never the Outlook", () => {
    const source = code("components/MyTasksSpace.tsx");
    for (const read of ["stuck(undefined, \"me\")", "load(undefined, \"me\")", "throughput(undefined, undefined, \"me\")", "finished(undefined, undefined, \"me\")"]) {
      expect(source).toContain(read);
    }
    expect(source).not.toMatch(/outlook\(/);
    expect(source).toContain("attentionApi");
    expect(source).toContain('scope: "mine"');
  });

  it("the Overview figures come from the server", () => {
    expect(openCount({ tasks: 10, by_category: { done: 3, cancelled: 1, todo: 6 } })).toBe(6);
    expect(doneThisWeek({ series: [{ week_start: "a", completed: 1 }, { week_start: "b", completed: 4 }], current_week_partial: true })).toBe(4);
    expect(doneThisWeek({ series: [], current_week_partial: false })).toBeNull();
    expect(doneThisWeek(null)).toBeNull();
  });
});

// ── OP-11 fix round ─────────────────────────────────────────────────────────

describe("one write of the My tasks board (items 1 to 3)", () => {
  const own = { rows: A, failed: false };
  const t = task({ status_id: "a-todo", status_category: "todo" });

  it("the Mark-done tick and the Status menu write their patch (item 1)", () => {
    // TaskBoard sends a tick and a menu pick with NO position writes. The old
    // drop read only the stage of a position write, so it sent nothing.
    expect(planMineDrop(t, [], { status_id: "a-done" }, "category", own)).toEqual({
      kind: "write",
      patch: { status_id: "a-done" },
      stage: "done",
    });
    expect(planMineDrop(t, [], { status_id: "a-todo" }, "category", own)).toEqual({ kind: "none" });
  });

  it("a drag sends the stage half from the task's OWN project and the lane half, in one patch (item 3)", () => {
    const writes = [{ task_id: "t1", position: 1, group_key: "in_progress" }];
    // The board's own status_id came from the merged set: B's, so wrong here.
    const plan = planMineDrop(t, writes, { status_id: "b-todo", type_id: "ty2" }, "category", own);
    expect(plan).toEqual({
      kind: "write",
      patch: { status_id: "a-doing", type_id: "ty2" },
      stage: "in_progress",
    });
  });

  it("a drag inside the same stage still sends the lane half (item 3)", () => {
    const writes = [{ task_id: "t1", position: 1, group_key: "todo" }];
    expect(planMineDrop(t, writes, { type_id: "ty2" }, "category", own)).toEqual({
      kind: "write",
      patch: { type_id: "ty2" },
      stage: null,
    });
    expect(planMineDrop(t, writes, null, "category", own)).toEqual({ kind: "none" });
  });

  it("says a failed status read failed, not that the status is missing (item 7)", () => {
    const writes = [{ task_id: "t1", position: 1, group_key: "in_progress" }];
    const plan = planMineDrop(t, writes, null, "category", { rows: [], failed: true });
    expect(plan).toEqual({ kind: "refuse", reason: STATUS_READ_FAILED });
    expect(STATUS_READ_FAILED).not.toMatch(/has no/);
  });

  it("another axis sends the board's patch as a project board does", () => {
    expect(planMineDrop(t, [], { project_id: "pb" }, "project", own)).toEqual({
      kind: "write",
      patch: { project_id: "pb" },
      stage: null,
    });
  });

  it("the space routes a status write through the subtask question (item 2)", () => {
    const space = code("components/MyTasksSpace.tsx");
    expect(space).toContain("planMineDrop(");
    expect(space).toContain("subtaskComplete.changeStatus(task, status, own.rows");
    expect(space).toContain("{subtaskComplete.dialog}");
    // The board's menu and tick read the card's own statuses.
    expect(space).toMatch(/<TaskBoard[\s\S]*statusesFor=\{statusesFor\}/);
    const table = code("components/TableView.tsx");
    expect(table).toContain("statusesFor?.(task) ?? statuses, () => onReload?.()");
  });
});

describe("the cap of a chip read (item 5)", () => {
  it("is one constant", () => {
    expect(MY_TASKS_MAX_ROWS).toBe(MY_TASKS_PAGE * MY_TASKS_MAX_PAGES);
    expect(MY_TASKS_MAX_ROWS).toBe(2000);
  });

  it("says so past the cap, and says nothing for a whole read", () => {
    expect(truncationNotice(2000, 2500)).toBe("Showing the first 2,000 of 2,500. Narrow the filter or use All.");
    expect(truncationNotice(300, 300)).toBeNull();
    expect(truncationNotice(0, null)).toBeNull();
  });
});

describe("a quick add of My tasks (item 10)", () => {
  it("files to the personal root, never to an id no server row has", () => {
    expect(quickAddHome("root-1")).toBe("root-1");
    for (const bad of ["", "  ", "mine", "my-tasks", null, undefined]) {
      expect(quickAddHome(bad)).toBeNull();
    }
  });

  it("draws no per-group add on List, Board or Table, and a day add only where an add can land", () => {
    const space = code("components/MyTasksSpace.tsx");
    expect(space.match(/canQuickAdd=\{false\}/g)).toHaveLength(3);
    expect(space).toContain("canQuickAdd={adds !== null}");
    expect(space).not.toContain('personalRootId ?? ""');
  });

  // WS-64 MW-2, §9d.3 item 2 and Q-MW-3.
  it("a Calendar day that is past starts on that day, never after its due date", () => {
    const add = addForChip("today", "2026-12-27")!;
    expect(startOfAdd(add, "2026-12-20")).toBe("2026-12-20");
    expect(startOfAdd(add, "2026-12-30")).toBe("2026-12-27");
    expect(startOfAdd(add)).toBe("2026-12-27");
    expect(startOfAdd(addForChip("next", "2026-12-27")!, "2026-12-20")).toBeUndefined();
  });

  it("reads the due instant as a day of the browser, also east of UTC+12", () => {
    const zone = process.env.TZ;
    process.env.TZ = "Pacific/Auckland";
    try {
      const add = addForChip("today", "2026-12-27")!;
      const today = dueInstantForDay("2026-12-27");
      expect(today.slice(0, 10)).toBe("2026-12-26");
      expect(startOfAdd(add, today)).toBe("2026-12-27");
      expect(startOfAdd(add, dueInstantForDay("2026-12-20"))).toBe("2026-12-20");
    } finally {
      if (zone === undefined) delete process.env.TZ;
      else process.env.TZ = zone;
    }
  });

  it("takes the chip on the screen, and never makes a capture", () => {
    const today = "2026-12-27";
    const where = (chip: MyTasksChip) => {
      const add = addForChip(chip, today);
      return add && [add.disposition, add.start_date, add.lands];
    };
    expect(where("today")).toEqual(["NEXT", today, "today"]);
    expect(where("next")).toEqual(["NEXT", undefined, "next"]);
    expect(where("waiting")).toEqual(["WAITING", undefined, "waiting"]);
    expect(where("someday")).toEqual(["SOMEDAY", undefined, "someday"]);
    expect(where("all")).toEqual(["NEXT", undefined, "all"]);
    expect(where("new")).toEqual(["NEXT", undefined, "next"]);
    expect(where("done")).toBeNull();
    expect(where("archive")).toBeNull();
  });

  it("shows the new task in the chip that it names", () => {
    const today = "2026-12-27";
    for (const { id } of MY_TASKS_CHIPS) {
      const add = addForChip(id, today);
      if (!add) continue;
      const row = { id: "t1", disposition: add.disposition, is_mine: true, is_new: false, start_date: add.start_date ?? null };
      expect(inChip(row as never, add.lands, today)).toBe(true);
    }
  });

  it("draws no project chip for a task in the personal root", () => {
    expect(code("components/MyTasksSpace.tsx")).toContain("task.project_id === personalRootId ? [] : projectPath(task.project_id)");
    expect(code("page.tsx")).toContain('label: "No project"');
  });
});

describe("Today in the member's stored zone (item 8)", () => {
  // Stored zone IST, browser UTC. Due 2026-10-27T20:00Z is 28 October
  // 01:30 in IST, so on the server's 27 October it is NOT in Today. The UTC
  // day of the same instant is the 27th, which said it was.
  const r = row({ disposition: "NEXT", is_mine: true, due_at: "2026-10-27T20:00:00Z" });

  it("the chip agrees with the server when the browser sits in another zone", () => {
    expect(inChip(r, "today", TODAY, "Asia/Kolkata")).toBe(false);
    expect(inChip(r, "today", TODAY, "UTC")).toBe(true);
    expect(chipRows([r], "today", TODAY, "Asia/Kolkata")).toEqual([]);
  });

  it("the space passes the summary's zone to every chip filter", () => {
    const space = code("components/MyTasksSpace.tsx");
    expect(space).toContain("summary.data?.time_zone");
    expect(space).toContain("chipRowsWithSet(list.rows, chip, today, zone, todayIds, setRows, filtered)");
    expect(space).toContain("chipRowsWithSet(month.rows, chip, today, zone, todayIds, setRows, filtered)");
    expect(space).toContain('useMyTodaySet(Boolean(todayIds) && chip === "today")');
    expect(space).toContain("todayIdsOf(summary.data)");
  });
});

describe("errors of My tasks (items 6 and 7)", () => {
  const space = code("components/MyTasksSpace.tsx");

  it("a successful read clears only a READ error", () => {
    expect(space).not.toMatch(/setError\(/);
    expect(space).toContain("setReadError(null)");
    // The write error clears at the start of a write, or on Dismiss.
    expect(space).toContain("setWriteError(null)");
  });

  it("the Overview offers Retry when the summary read failed", () => {
    expect(space).toContain("!summary.data && summary.error");
    expect(space).toContain("onClick: summary.refresh");
  });
});

describe("PJP-13 — the tab My tasks opens on", () => {
  it("a desktop opens the Board and a phone opens the List", () => {
    expect(myTasksMode(null, false)).toBe("board");
    expect(myTasksMode(null, true)).toBe("list");
  });

  it("a picked tab wins on both, so it survives a resize", () => {
    expect(myTasksMode("calendar", false)).toBe("calendar");
    expect(myTasksMode("calendar", true)).toBe("calendar");
    expect(myTasksMode("list", false)).toBe("list");
    expect(myTasksMode("board", true)).toBe("board");
  });

  it("the page waits for the viewport and sends every update through applyMyTasksUpdate", () => {
    const page = code("page.tsx");
    expect(page).toMatch(/myTasksMode\(myTasksRaw\.chosen, isMobile \|\| !viewMounted\)/);
    expect(page).toMatch(/applyMyTasksUpdate\(raw, isMobile \|\| !viewMounted, update, pick\)/);
  });

  // The page REMOUNTS when the viewport crosses the phone line (the shell
  // returns another tree), so its state is lost. A pick survives in
  // sessionStorage. The vitest setup has no DOM, so this plays the page's
  // own steps against the same pure functions and a fake store.
  function session() {
    const data = new Map<string, string>();
    return { getItem: (k: string) => data.get(k) ?? null, setItem: (k: string, v: string) => void data.set(k, v) };
  }
  type Raw = ReturnType<typeof applyMyTasksUpdate>;
  /** A page life: mount from the store, apply updates, write the pick, and shown mode. */
  function page(store: ReturnType<typeof session>, isMobile: boolean) {
    let raw: Raw = { attention: false, chip: "all", chosen: readPickedMode(store) };
    const shown = () => myTasksMode(raw.chosen, isMobile);
    const update = (u: Parameters<typeof applyMyTasksUpdate>[2], pick: boolean) => {
      raw = applyMyTasksUpdate(raw, isMobile, u, pick);
      if (raw.chosen) writePickedMode(store, raw.chosen);
    };
    return { shown, update, view: () => ({ mode: shown(), attention: raw.attention, chip: raw.chip }) };
  }

  it("a picked tab survives a resize and the remount it causes", () => {
    for (const picked of ["table", "list", "calendar"] as const) {
      const store = session();
      let p = page(store, false);
      expect(p.shown()).toBe("board");
      p.update({ ...p.view(), mode: picked }, true);
      expect(p.shown()).toBe(picked);
      p = page(store, true); // 390 px: the page remounts
      expect(p.shown()).toBe(picked);
      p = page(store, false); // back to 1440 px
      expect(p.shown()).toBe(picked);
    }
  });

  it("a pick equal to the default still counts (List on a phone, then wide)", () => {
    const store = session();
    let p = page(store, true);
    p.update({ ...p.view(), mode: "list" }, true);
    p = page(store, false);
    expect(p.shown()).toBe("list");
  });

  it("a chip change or an echo of the shown view never records a pick", () => {
    const store = session();
    let p = page(store, false);
    p.update({ ...p.view(), chip: "today" }, false);
    p.update((v) => ({ ...v }), false);
    expect(readPickedMode(store)).toBeNull();
    p = page(store, true);
    expect(p.shown()).toBe("list");
    p = page(store, false);
    expect(p.shown()).toBe("board");
  });

  it("a broken store never throws", () => {
    const broken = {
      getItem: () => {
        throw new Error("off");
      },
      setItem: () => {
        throw new Error("off");
      },
    };
    expect(readPickedMode(broken)).toBeNull();
    expect(() => writePickedMode(broken, "table")).not.toThrow();
    expect(readPickedMode(null)).toBeNull();
    expect(readPickedMode({ getItem: () => "nonsense", setItem: () => {} })).toBeNull();
  });

  it("each explicit tab path passes pick true", () => {
    const space = code("components/MyTasksSpace.tsx");
    expect(space).toMatch(/onPick=\{\(mode\) => onView\(\{ \.\.\.view, mode, attention: false \}, true\)\}/);
    expect(space).toMatch(/onMode=\{\(next\) => onView\(\{ \.\.\.view, mode: next as MyTasksMode \}, true\)\}/);
    const page = code("page.tsx");
    expect(page).toMatch(/mode: tab, attention: false \}\), true\)/);
    expect(page).toMatch(/legacy,\s*\);/);
  });

  it("the old ?app=my-today link still opens the List", () => {
    expect(code("page.tsx")).toMatch(/legacy \? \{ \.\.\.v, chip, mode: "list", attention: false \}/);
  });
});

describe("PJP-12a — an empty My tasks", () => {
  const base = { chip: "all", loaded: true, total: 0, filtered: false } as const;

  it("says so only on chip All, after the read, with no row and no filter", () => {
    expect(myTasksTrulyEmpty(base)).toBe(true);
    expect(myTasksTrulyEmpty({ ...base, chip: "today" })).toBe(false);
    expect(myTasksTrulyEmpty({ ...base, loaded: false })).toBe(false);
    expect(myTasksTrulyEmpty({ ...base, total: 3 })).toBe(false);
    expect(myTasksTrulyEmpty({ ...base, filtered: true })).toBe(false);
  });

  it("uses the owner's words", () => {
    expect(MY_TASKS_EMPTY_TEXT).toBe("It's empty. Go to Projects and pick up tasks.");
  });

  it("draws the shared EmptyState for every tab, and its action opens the project tree", () => {
    const space = code("components/MyTasksSpace.tsx");
    expect(space).toMatch(/message=\{MY_TASKS_EMPTY_TEXT\}/);
    expect(space).toMatch(/onClick: onOpenProjects/);
    // One branch before the tab switch, so List, Board and Table all show it.
    expect(space.indexOf(") : emptyChip ? (")).toBeLessThan(space.indexOf(': mode === "table" ? ('));
    expect(code("page.tsx")).toMatch(/if \(isMobile\) setSheet\("tree"\);\s*else setRailOpen\(true\);\s*\}\}\s*phone=/);
  });
});
