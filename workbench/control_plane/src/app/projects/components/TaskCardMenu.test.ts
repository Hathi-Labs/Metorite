/**
 * Task 7308 — the "…" menus of the task card.
 *
 * The rules of the entries run through the registry. The rest is a source
 * test, because `vitest.config.ts` runs in `node`, with no DOM.
 */
import { isInPopup } from "@/lib/keyboard";
import { readFileSync } from "node:fs";
import { join } from "node:path";
import { fileURLToPath } from "node:url";

import { describe, expect, it } from "vitest";

import type { StatusRow, TaskRow } from "../lib/api";
import { type TaskMenuContext, taskMenuItems } from "../lib/taskMenu";

const SRC = fileURLToPath(new URL("../../..", import.meta.url));
const read = (rel: string) => readFileSync(join(SRC, rel), "utf8").replace(/\r\n/g, "\n");

const menu = read("app/projects/components/TaskCardMenu.tsx");
const panel = read("app/projects/components/TaskPanel.tsx");
const relations = read("app/projects/components/RelationsBlock.tsx");
const page = read("app/projects/page.tsx");

const task = { id: "t1", title: "A task", status_id: "s1" } as TaskRow;
const lanes = [
  { id: "s1", name: "To do" },
  { id: "s2", name: "Done" },
] as StatusRow[];
const labels = (over: Partial<TaskMenuContext>) =>
  taskMenuItems({ task, statuses: [], canSelect: false, selected: false, ...over }).flatMap((e) =>
    e.kind === "item" ? [e.label] : [],
  );

describe("the entries", () => {
  it("the open card offers Copy link, Move and Delete, and no Open", () => {
    expect(labels({ isOpen: true, canMoveToProject: true, canDelete: true })).toEqual([
      "Copy link",
      "Move to project…",
      "Delete",
    ]);
  });
  it("a subtask row offers Open, Copy link, the lanes and Delete last", () => {
    expect(labels({ statuses: lanes, canDelete: true })).toEqual([
      "Open",
      "Copy link",
      "To do",
      "Done",
      "Delete",
    ]);
  });
  it("a member who may not delete sees no Delete", () => {
    expect(labels({ isOpen: true, canDelete: false })).not.toContain("Delete");
    expect(menu).toContain("canDelete: task.can_delete !== false");
    expect(menu).toContain("canDelete: full?.can_delete !== false");
  });
});

describe("one vocabulary and one confirm", () => {
  it("reads the registry and the board's dialog", () => {
    expect(menu).toContain("taskMenuItems(ctx)");
    expect(menu).toContain("<DeleteTaskDialog");
    expect(menu).toContain("afterDeleteTitle(done.cascaded)");
    expect(menu).toContain("{ deleteSubtaskIds, deleteAllSubtasks }");
  });
  it("reports a refusal, and calls the host only after a delete", () => {
    expect(menu).toContain(`title: "Couldn't delete the task"`);
    expect(menu).toMatch(/return;\n\s+}\n\s+await onDeleted\(taskId\);/);
  });
});

describe("where the menus are", () => {
  it("the card's header holds the menu", () => {
    expect(panel).toContain("<TaskCardMenu");
  });
  it("each subtask row holds the button and the right-click", () => {
    expect(relations).toContain("<SubtaskRowMenu");
    expect(menu).toContain("onContextMenu=");
    // Always drawn: a phone cannot hover and cannot right-click.
    expect(menu).not.toContain("reveal-on-hover\"");
  });
  it("a key from the menu or the dialog does not close the card", () => {
    expect(panel).toContain("!event.currentTarget.contains(target)");
  });
  it("a delete of the open task goes back to its parent card, or closes", () => {
    expect(page).toMatch(/if \(lastStep\) void goBack\(id\);\n\s+else setOpenTask\(null\);/);
  });

  it("a delete takes the task out of the address at once", () => {
    // `router.replace` lands later, and the tab hook writes the old id back.
    const act = page.slice(page.indexOf("onTaskDeleted={(id)"), page.indexOf("if (lastStep) void goBack(id)"));
    expect(act).toContain('at.delete("task")');
    expect(act).toContain("window.history.replaceState(");
  });

  it("an Escape inside a menu or a dialog is not the page's", () => {
    expect(isInPopup({ closest: (s: string) => (s.includes('[role="menu"]') ? {} : null) })).toBe(true);
    expect(isInPopup({ closest: () => null })).toBe(false);
    expect(isInPopup(null)).toBe(false);
    expect(page.indexOf("if (isInPopup(event.target")).toBeGreaterThan(0);
    expect(page.indexOf("if (isInPopup(event.target")).toBeLessThan(page.indexOf('if (event.key === "Escape") {'));
  });
});

describe("the repairs of the independent check", () => {
  it("an edit keeps the delete right that the read gave", () => {
    // The answer of a PATCH has no `can_delete`, and a missing flag reads as true.
    expect(panel).toContain("onChanged: hostChanged");
    expect(panel).toContain("{ ...fresh, can_delete: task.can_delete }");
  });
  it("a move to Done from a row asks about the open subtasks first", () => {
    expect(menu).toContain("await subtaskComplete.changeStatus(row, statusId, statuses, onChanged, open)");
    expect(menu).toContain("{subtaskComplete.dialog}");
  });
  it("on My Day, a delete goes one entry back, and leaves no way forward to it", () => {
    const hook = read("lib/shell/useMyDayPeek.tsx");
    const act = hook.slice(hook.indexOf("const removed = useCallback"), hook.indexOf("}, [close]);"));
    expect(act.indexOf("replaceState(")).toBeGreaterThan(0);
    expect(act.indexOf("history.go(-1)")).toBeGreaterThan(act.indexOf("replaceState("));
    expect(read("lib/shell/MyDayPeekPanel.tsx")).toContain("onTaskDeleted={() => {");
  });
  it("a deleted row leaves the calendar and the timeline too", () => {
    const added = page.slice(page.indexOf("onTaskAdded={() => {"), page.indexOf("onTaskDeleted={(id)"));
    expect(added).toContain("refreshRef.current()");
  });
});
