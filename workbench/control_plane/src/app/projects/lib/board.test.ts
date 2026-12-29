/**
 * Projects · board maths — the arithmetic a drag depends on.
 *
 * Spec: `project-docs/specs/project_management_app.md` §3.10 · D-PM-5 ·
 * ticket WS-27d done-when 2.
 */
import { describe, expect, it } from "vitest";

import {
  POSITION_MAX,
  SAVED_VIEW_POSITION,
  buildCellDropPatch,
  buildColumnDropUpdate,
  currentAxisKey,
  dropBoardView,
  dropRefusal,
  openBoardId,
  optimisticDrop,
  orderBearingView,
  planDrop,
  positionBetween,
  sortForView,
} from "./board";
import { UNSET } from "./grouping";

describe("positionBetween", () => {
  it("halves the gap between two neighbours", () => {
    expect(positionBetween(100, 200)).toBe(150);
  });

  it("appends above the last card without reaching the ceiling", () => {
    const appended = positionBetween(100, null);
    expect(appended).toBeGreaterThan(100);
    expect(appended).toBeLessThan(POSITION_MAX);
  });

  it("prepends below the first card without reaching zero", () => {
    const prepended = positionBetween(null, 100);
    expect(prepended).toBeGreaterThan(0);
    expect(prepended).toBeLessThan(100);
  });

  it("never produces a negative position", () => {
    // The property that makes the bounds structural rather than validated.
    let position = positionBetween(null, 100);
    for (let i = 0; i < 40; i += 1) position = positionBetween(null, position);
    expect(position).toBeGreaterThan(0);
  });

  it("puts a lone card in the middle so both directions stay open", () => {
    expect(positionBetween(null, null)).toBe(POSITION_MAX / 2);
  });
});

describe("sortForView", () => {
  it("orders positioned cards by position", () => {
    const sorted = sortForView([
      { id: "b", view_position: 200 },
      { id: "a", view_position: 100 },
    ]);
    expect(sorted.map((t) => t.id)).toEqual(["a", "b"]);
  });

  it("sorts unpositioned cards to the BOTTOM, by age", () => {
    // Not the top: a new task appearing above a hand-arranged column would
    // look like the board reordered itself.
    const sorted = sortForView([
      { id: "new", created_at: "2026-08-06T10:00:00Z" },
      { id: "older", created_at: "2026-08-01T10:00:00Z" },
      { id: "placed", view_position: 500 },
    ]);
    expect(sorted.map((t) => t.id)).toEqual(["placed", "older", "new"]);
  });
});

describe("planDrop", () => {
  const ordered = [
    { id: "a", view_position: 100 },
    { id: "b", view_position: 200 },
    { id: "c", view_position: 300 },
  ];

  it("writes exactly ONE row for a normal drop", () => {
    const writes = planDrop(ordered, "c", 1);
    expect(writes).toHaveLength(1);
    expect(writes[0].task_id).toBe("c");
    expect(writes[0].position).toBe(150);
  });

  it("carries the destination group so a cross-column drag is still one write", () => {
    const writes = planDrop(ordered, "c", 0, "status-2");
    expect(writes).toHaveLength(1);
    expect(writes[0].group_key).toBe("status-2");
  });

  it("materialises the whole group on the first drag into an unordered one", () => {
    // As N requests this would leave the order half-applied if one failed —
    // which is why the bulk endpoint is the preferred shape, not a convenience.
    const unordered = [{ id: "x" }, { id: "y" }, { id: "z" }];
    const writes = planDrop(unordered, "z", 0);

    expect(writes).toHaveLength(3);
    expect(writes.map((w) => w.task_id)).toEqual(["z", "x", "y"]);
    const positions = writes.map((w) => w.position);
    expect([...positions].sort((p, q) => p - q)).toEqual(positions);
    expect(positions.every((p) => p > 0 && p < POSITION_MAX)).toBe(true);
  });

  it("clamps an out-of-range index instead of producing NaN", () => {
    expect(planDrop(ordered, "a", 99)[0].position).toBeGreaterThan(300);
    expect(planDrop(ordered, "c", -5)[0].position).toBeLessThan(100);
  });
});

describe("buildColumnDropUpdate", () => {
  it("patches whatever field the view groups by", () => {
    // Hard-coding status is what makes a board that can only group by status.
    expect(buildColumnDropUpdate("status", "s-1")).toEqual({ status_id: "s-1" });
    expect(buildColumnDropUpdate("type", "t-1")).toEqual({ type_id: "t-1" });
    expect(buildColumnDropUpdate("project", "p-1")).toEqual({ project_id: "p-1" });
  });

  it("patches nothing for an unknown grouping, and does not throw", () => {
    // The drop still reorders within the column; it simply moves no field.
    expect(buildColumnDropUpdate("assignee", "someone")).toBeNull();
    expect(buildColumnDropUpdate(undefined, null)).toBeNull();
  });

  it("patches nothing for a priority level (D78)", () => {
    // A level is computed from Important, Leveraged and the due date.
    // A drop cannot write it, so the drop moves no field.
    expect(buildColumnDropUpdate("importance", "critical")).toBeNull();
    expect(buildColumnDropUpdate("importance", "low-priority")).toBeNull();
    expect(buildColumnDropUpdate("importance", UNSET)).toBeNull();
  });
});

describe("dropRefusal (WS-27y)", () => {
  it("allows the single-valued plain-PATCH axes", () => {
    expect(dropRefusal("status")).toBeNull();
    expect(dropRefusal("category")).toBeNull();
    expect(dropRefusal("type")).toBeNull();
    expect(dropRefusal("none")).toBeNull();
    expect(dropRefusal(undefined)).toBeNull();
  });

  it("refuses many-valued axes, and says why", () => {
    expect(dropRefusal("assignee")).toMatch(/many-valued/i);
    expect(dropRefusal("tag")).toMatch(/many-valued/i);
  });

  it("refuses a drop onto a priority level, and names the inputs (D78)", () => {
    const reason = dropRefusal("importance");
    expect(reason).toMatch(/Important/);
    expect(reason).toMatch(/Leveraged/);
    expect(reason).toMatch(/due date/);
  });

  it("refuses a project move with the grant boundary named", () => {
    expect(dropRefusal("project")).toMatch(/grant boundary/i);
  });

  it("refuses a lane cell when EITHER axis is unwritable", () => {
    // Writing half of what the cell means would file the card somewhere it
    // is not.
    expect(dropRefusal("status", "assignee")).toMatch(/many-valued/i);
    expect(dropRefusal("assignee", "status")).toMatch(/many-valued/i);
    expect(dropRefusal("status", "type")).toBeNull();
    expect(dropRefusal("status", "importance")).toMatch(/priority level/i);
  });

  it("refuses an axis it has never heard of, naming it", () => {
    expect(dropRefusal("phase")).toMatch(/phase/);
  });

  it("refuses to move an archived task at all", () => {
    expect(dropRefusal("status", null, { id: "t", archived_at: "2026-08-01" })).toMatch(
      /archived/i
    );
  });
});

describe("currentAxisKey", () => {
  const task = {
    status_id: "s-1",
    project_id: "p-1",
    importance: 0,
  };

  it("reads the bucket a task sits in per axis", () => {
    expect(currentAxisKey(task, "status")).toBe("s-1");
    expect(currentAxisKey(task, "project")).toBe("p-1");
  });

  it("reads the matrix level on the importance axis (D78)", () => {
    // Every task has a level. An unflagged task is Low Priority, never UNSET.
    expect(currentAxisKey(task, "importance")).toBe("low-priority");
    expect(currentAxisKey({ importance: null }, "importance")).toBe("low-priority");
    expect(currentAxisKey({}, "importance")).toBe("low-priority");
    expect(currentAxisKey({ importance: 2 }, "importance")).toBe("important");
    expect(currentAxisKey({ importance: 3, leveraged: true }, "importance")).toBe(
      "high-leverage"
    );
    expect(currentAxisKey({ leveraged: true }, "importance")).toBe("speculative-bet");
  });

  it("has no single answer for many-valued or unknown axes", () => {
    expect(currentAxisKey(task, "assignee")).toBeNull();
    expect(currentAxisKey(task, undefined)).toBeNull();
  });
});

describe("buildCellDropPatch (WS-27y)", () => {
  const task = { status_id: "s-todo", type_id: "t-bug", importance: null };

  it("sets BOTH axes when a card lands in a foreign cell", () => {
    expect(buildCellDropPatch(task, "status", "s-doing", "type", "t-feature")).toEqual({
      status_id: "s-doing",
      type_id: "t-feature",
    });
  });

  it("patches only the axis that actually moved", () => {
    // Dropped elsewhere in its own column: the lane changed, status did not.
    // Patching status anyway would write an activity row about a non-move.
    expect(buildCellDropPatch(task, "status", "s-todo", "type", "t-feature")).toEqual({
      type_id: "t-feature",
    });
  });

  it("patches nothing for a drop into the cell it came from", () => {
    expect(buildCellDropPatch(task, "status", "s-todo", "type", "t-bug")).toBeNull();
    expect(
      buildCellDropPatch(task, "status", "s-todo", "importance", "low-priority")
    ).toBeNull();
  });

  it("works without a lane axis — the flat board's column drop", () => {
    expect(buildCellDropPatch(task, "status", "s-doing")).toEqual({
      status_id: "s-doing",
    });
    expect(buildCellDropPatch(task, "status", "s-todo")).toBeNull();
  });

  it("never writes the priority from a level lane (D78)", () => {
    // The UI refuses this drop first (dropRefusal). This is the second line.
    expect(
      buildCellDropPatch(
        { status_id: "s-todo", importance: 2 },
        "status",
        "s-todo",
        "importance",
        "low-priority"
      )
    ).toBeNull();
    expect(
      buildCellDropPatch(task, "status", "s-doing", "importance", "critical")
    ).toEqual({ status_id: "s-doing" });
  });
});

describe("orderBearingView", () => {
  /**
   * The views a project is seeded with, in the order the server returns them
   * (`ORDER BY position NULLS LAST, name` — see `views.list_views`).
   */
  const seeded = [
    { id: "v-list", name: "All tasks", view_type: "list", position: 100 },
    { id: "v-board", name: "Board", view_type: "board", position: 200 },
  ];

  it("is the project's seeded board", () => {
    expect(orderBearingView(seeded)?.id).toBe("v-board");
  });

  it("ignores list views however they are ordered", () => {
    expect(orderBearingView([...seeded].reverse())?.id).toBe("v-board");
  });

  it("is not stolen by a board view somebody saved later", () => {
    // The one that matters: every drag writes its positions here, so if a
    // saved filter could become it, arranging the board would silently
    // reorder a *filtered* subset and the real board would look shuffled.
    const withSaved = [
      ...seeded,
      { id: "v-mine", name: "Mine", view_type: "board", position: SAVED_VIEW_POSITION },
    ];
    expect(orderBearingView(withSaved)?.id).toBe("v-board");
  });

  it("saves above the seeded pair, which is what keeps that true", () => {
    // The claim above is only true because the server orders by position. If
    // a saved view were allowed below 200 it would sort first and win.
    for (const view of seeded) {
      expect(SAVED_VIEW_POSITION).toBeGreaterThan(view.position);
    }
  });

  it("is null for a project with no board at all, rather than throwing", () => {
    expect(orderBearingView([])).toBeNull();
    expect(orderBearingView([seeded[0]])).toBeNull();
  });
});

describe("dropBoardView (tasks 6656 and 6725)", () => {
  const board = (id: string) => ({ id, view_type: "board" });
  const asked: string[] = [];
  const read = async (id: string) => {
    asked.push(id);
    if (id === "locked") throw new Error("404");
    return { rows: [board(`board-of-${id}`)] };
  };
  const drop = async (root: string | null, open: string | null, project = "p") => {
    asked.length = 0;
    return (await dropBoardView({ project_id: project, root_project_id: root }, open, read))?.id ?? null;
  };

  it("writes into the open board, also when the member sees the space", async () => {
    // Mutation: read `task.root_project_id` first. The page then reads one
    // board and writes to another, and the card jumps back.
    expect(await drop("space", "child")).toBe("board-of-child");
    expect(asked).toEqual(["child"]);
    expect(await drop(null, "child")).toBe("board-of-child");
  });

  it("uses the space, then the task's project, with no open board", async () => {
    expect(await drop("space", null)).toBe("board-of-space");
    expect(await drop(null, null)).toBe("board-of-p");
    expect(asked).toEqual(["p"]);
  });

  it("answers null when the open node has no board, and reads no other", async () => {
    // Mutation: fall through to the space. The page never reads that order.
    const views = async (id: string) => ({ rows: id === "space" ? [board("b")] : [] });
    const task = { project_id: "p", root_project_id: "space" };
    expect(await dropBoardView(task, "child", views)).toBeNull();
  });

  it("the seeded board of a child wins over a saved board (task 6725)", () => {
    // The server sends the views in order of position: 200, 300, then none.
    const rows = [board("seeded"), board("saved"), board("chat")];
    expect(orderBearingView(rows)?.id).toBe("seeded");
  });

  it("answers null, not an error, when no board can be read", async () => {
    expect(await drop(null, "locked")).toBeNull();
    // A task whose space the member can see keeps its error.
    await expect(drop("space", "locked")).rejects.toThrow("404");
  });

  it("no path of the page reads a root id with no fallback", async () => {
    const { readFileSync } = await import("node:fs");
    const { join } = await import("node:path");
    const page = readFileSync(join(__dirname, "..", "page.tsx"), "utf-8");
    expect(page).not.toMatch(/projectsApi\.\w+\([^)]*root_project_id/);
    expect(page.match(/dropBoardView\(task, selected\?\.id \?\? null/g)).toHaveLength(2);
  });
});

describe("openBoardId (task 6725)", () => {
  const view = (id: string, project_id: string, view_type = "board") => ({ id, project_id, view_type });

  it("takes the first board of the open project", () => {
    expect(openBoardId([view("l", "a", "list"), view("b", "a"), view("mine", "a")], "a", {})).toBe("b");
  });

  it("never takes the board of the project that was open before", () => {
    // Mutation: read `orderBearingView(views)`. The cards then jump on a switch.
    expect(openBoardId([view("b-of-a", "a")], "b", {})).toBeNull();
    expect(openBoardId([view("b-of-a", "a")], "b", { b: "b-of-b" })).toBe("b-of-b");
  });

  it("knows nothing with no open project, and a fresh read wins over an old id", () => {
    expect(openBoardId([view("b", "a")], null, { a: "b" })).toBeNull();
    expect(openBoardId([view("new", "a")], "a", { a: "old" })).toBe("new");
  });

  it("the page reads the open board only, and a late reload asks what the page asks now", async () => {
    const { readFileSync } = await import("node:fs");
    const { join } = await import("node:path");
    const page = readFileSync(join(__dirname, "..", "page.tsx"), "utf-8").replace(/\r\n/g, "\n");
    const load = page.slice(page.indexOf("const loadProject = useCallback("), page.indexOf("const onMyTasks ="));
    // The three wires of `openBoardId`.
    expect(page).toContain("openBoardId(views, selected?.id, knownBoards)");
    expect(page).toMatch(/setKnownBoards\(\(known\) =>[^;]*\[selected\.id\]: board/);
    // A write reloads through `reloadBoard`, which runs the read of the newest
    // render. A direct call after a write asks the old project and filter, and
    // its answer wins. So only the effect, `reloadBoard` and `refreshSurface`
    // may call `loadProject`.
    expect(page.match(/\bloadProject\(/g)).toHaveLength(3);
    // Each render sets the ref, with no condition before it.
    expect(page).toMatch(
      /\n  const reloadRef = [^\n]+\n  reloadRef\.current = async \(\) => \{\s*if \(selected\) await loadProject\(selected\);\s*\};/
    );
    expect(page.match(/reloadRef\.current = /g)).toHaveLength(1);
    // `refreshSurface` from a closure asks the old question too: only its ref.
    expect(page.match(/\brefreshSurface\b(?=\(|;)/g)).toEqual(["refreshSurface"]);
    expect(page).toContain("refreshRef.current = refreshSurface;");
    expect(page).toContain("const reloadBoard = useCallback(() => reloadRef.current(), []);");
    const [held, landed] = load.split("await Promise.all([");
    expect(held).toContain("const gen = readGen.current;");
    expect(landed.split("setStatuses(")[0]).toContain("if (gen !== readGen.current) return;");
    expect(landed.split("} catch (err) {")[1].split("setError(")[0]).toContain(
      "if (gen !== readGen.current) return;"
    );
  });
});

describe("after a drop (task 6789)", () => {
  it("the reason comes after the reload, and an Undo reads the canvas on screen", async () => {
    const { readFileSync } = await import("node:fs");
    const { join } = await import("node:path");
    const page = readFileSync(join(__dirname, "..", "page.tsx"), "utf-8").replace(/\r\n/g, "\n");
    // `loadProject` clears the error line first. So words set before a reload
    // never draw. Browser test: `e2e/projects-drop-reason.spec.ts`.
    expect(page).not.toMatch(/setError\([^\n]*\);\n\s*(\/\/[^\n]*\n\s*)*await reloadBoard\(\)/);
    const drop = page.slice(page.indexOf("async function handleDrop("), page.indexOf("const chatScopes ="));
    expect(drop.match(/await reloadBoard\(\);\n\s*setError\(/g)).toHaveLength(2);
    expect(drop.match(/afterDropRef\.current\(\)/g)).toHaveLength(2);
    expect(page).toContain("await Promise.all([reloadBoard(), month ? loadMonth() : undefined]);");
  });
});

describe("dropping on a STAGE column (§9.12.3)", () => {
  const lane = (id: string, name: string, category: string, position: number) => ({
    id,
    name,
    category,
    position,
  });
  // Three in-progress lanes, so "which one" has a real answer to get wrong.
  const LANES = [
    lane("l-back", "Backlog", "backlog", 0),
    lane("l-prog", "In progress", "in_progress", 1),
    lane("l-block", "Blocked", "in_progress", 2),
    lane("l-review", "In review", "in_progress", 3),
    lane("l-done", "Done", "done", 4),
  ];

  it("lands on the FIRST lane of the stage, by position", () => {
    expect(buildColumnDropUpdate("category", "in_progress", LANES)).toEqual({
      status_id: "l-prog",
    });
  });

  it("does NOT use is_default, which the owner retired", () => {
    // ⚠️ The spec still says "the project's DEFAULT status in that category".
    // Owner directive 2026-09-06 retired that flag because it sat on `backlog`
    // for every space, leaving three of four stages with no answer. Position
    // order always has one. A lane marked default and sitting second must lose.
    const flagged = [
      { ...lane("l-prog", "In progress", "in_progress", 1) },
      { ...lane("l-block", "Blocked", "in_progress", 2), is_default: true },
    ];
    expect(buildColumnDropUpdate("category", "in_progress", flagged)).toEqual({
      status_id: "l-prog",
    });
  });

  it("patches NOTHING for a stage with no lane, rather than inventing one", () => {
    expect(buildColumnDropUpdate("category", "cancelled", LANES)).toBeNull();
  });

  it("patches nothing when no lanes were handed to it", () => {
    // Every pre-existing caller passes two arguments. Silently choosing a lane
    // from an empty list would be worse than doing nothing.
    expect(buildColumnDropUpdate("category", "in_progress")).toBeNull();
  });

  it("a drop INSIDE its own stage writes no status at all", () => {
    // ⚠️ The one that protects real work. Without a stage-aware
    // `currentAxisKey`, dragging a "Blocked" card one inch inside the
    // In-progress column patches it onto that stage's FIRST lane — silently
    // demoting it to "In progress". A reorder must stay a reorder.
    const blocked = { id: "t1", status_id: "l-block" };
    expect(
      buildCellDropPatch(blocked, "category", "in_progress", null, null, LANES)
    ).toBeNull();
  });

  it("a drop into a DIFFERENT stage does write", () => {
    const blocked = { id: "t1", status_id: "l-block" };
    expect(
      buildCellDropPatch(blocked, "category", "done", null, null, LANES)
    ).toEqual({ status_id: "l-done" });
  });

  it("is not refused — a stage is a writable axis", () => {
    expect(dropRefusal("category")).toBeNull();
    expect(dropRefusal("status", "category")).toBeNull();
  });
});

// ── D-PM-38 (S3): a drag changes only the dragged subtask ──────────────────

describe("a drag changes only the dragged subtask", () => {
  // Separate mode draws each subtask as its own card, so a subtask can be
  // dragged on its own. The drop must move THAT card and nothing else.
  const board = [
    { id: "parent", status_id: "todo", parent_task_id: null },
    { id: "sub-a", status_id: "todo", parent_task_id: "parent" },
    { id: "sub-b", status_id: "todo", parent_task_id: "parent" },
  ];

  it("the patch names the status only, never the parent", () => {
    const patch = buildCellDropPatch(board[1], "status", "done", null, null);
    expect(patch).toEqual({ status_id: "done" });
  });

  it("the optimistic move changes the dragged subtask and no other row", () => {
    const patch = buildCellDropPatch(board[1], "status", "done", null, null);
    const after = optimisticDrop(board, "sub-a", patch);
    expect(after.map((t) => [t.id, t.status_id])).toEqual([
      ["parent", "todo"],
      ["sub-a", "done"],
      ["sub-b", "todo"],
    ]);
    // Same objects for the rows it did not touch, so nothing else re-renders.
    expect(after[0]).toBe(board[0]);
    expect(after[2]).toBe(board[2]);
  });

  it("a drop that changes nothing leaves every row as it was", () => {
    expect(optimisticDrop(board, "sub-a", null)).toEqual(board);
  });
});
