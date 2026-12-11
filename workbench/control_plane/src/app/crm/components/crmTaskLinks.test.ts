/**
 * CRX 8a (task 6141, crm_complete.md §14): the tasks of a CRM record. The flag off draws no
 * section. Nothing here decides who may see a task: the server does.
 */

import { readFileSync } from "node:fs";
import { join } from "node:path";

import { createElement, type ComponentProps } from "react";
import { renderToStaticMarkup } from "react-dom/server";
import { beforeEach, describe, expect, it, vi } from "vitest";

import { hitHref, PICK_TARGETS, searchRecords } from "@/app/projects/lib/crmRecordPick";
import { refIcon, refNames } from "@/app/projects/lib/taskLinks";

import { findTasks, linkTask, recordHref, TASKS_EMPTY, TASKS_MORE, type RecordTask } from "../lib/recordTasks";
import { RecordTasksView } from "./RecordTasks";

const read = (path: string) => readFileSync(join(__dirname, path), "utf-8");
const ID = "11111111-0000-4000-8000-000000000001";
const task: RecordTask = {
  id: "t1", ref_id: "r1", title: "Send the quote", number: 12, project: "Website", status: "To do",
  category: "todo", due_at: null,
};
const none = vi.fn();
const html = (more: Partial<ComponentProps<typeof RecordTasksView>> = {}) =>
  renderToStaticMarkup(
    createElement(RecordTasksView, {
      page: { available: true, rows: [task], has_more: false }, onPicking: none, onPick: none,
      onUnlink: none, onRetry: none, ...more,
    }),
  );

describe("the section", () => {
  it("lists each task with its project and status, and opens it", () => {
    const out = html();
    expect(out).toContain("Send the quote");
    expect(out).toContain("#12 · Website · To do");
    expect(out).toContain('href="/projects?task=t1"');
    expect(out).toContain('aria-label="Unlink the task Send the quote"');
    expect(out).not.toContain("line-through");
    expect(html({ page: { available: true, rows: [{ ...task, category: "done" }], has_more: false } })).toContain("line-through");
  });

  it("says no count, and never a word about a hidden task", () => {
    expect(html({ page: { available: true, rows: [], has_more: false } })).toContain(TASKS_EMPTY);
    expect(html({ page: { available: true, rows: [task], has_more: true } })).toContain(TASKS_MORE);
    expect(html()).not.toMatch(/cannot see|hidden task/i);
  });

  it("draws nothing for a member with no Projects, and for a CRM off the flag", () => {
    expect(html({ page: { available: false, rows: [], has_more: false } })).toBe("");
    expect(read("../lib/useCrmMode.ts")).toContain("?.task_links === true");
    expect(read("../page.tsx")).toContain("tasks={taskLinksFlag}");
    expect(read("./RecordSheet.tsx")).toContain("tasks={tasks ? <RecordTasks");
  });

  it("offers a retry when the read fails", () => {
    expect(html({ page: null, failed: true })).toContain("Try again");
    expect(html({ page: null })).toContain("Loading…");
  });
});

describe("the link", () => {
  const fetched = vi.fn();
  beforeEach(() => {
    fetched.mockReset();
    vi.stubGlobal("fetch", fetched);
  });
  const answer = (body: unknown) => new Response(JSON.stringify(body), { status: 200 });

  it("opens each kind of record", () => {
    expect(recordHref("deals", ID)).toBe(`/crm?tab=deals&deal=${ID}`);
    expect(recordHref("organizations", ID)).toBe(`/crm?tab=organizations&organization=${ID}`);
    expect(hitHref(`leads:${ID}`)).toBe(`/crm?tab=leads&lead=${ID}`);
  });

  it("is a reference of the task, and gives its id for the Undo", async () => {
    fetched.mockResolvedValue(answer({ id: "r9" }));
    expect(await linkTask("contacts", ID, "t1")).toBe("r9");
    const [url, init] = fetched.mock.calls[0];
    expect(String(url)).toContain("/api/projects/tasks/t1/refs");
    expect(JSON.parse(init.body)).toEqual({ url: `/crm?tab=contacts&contact=${ID}` });
  });

  it("finds a task by three letters or by its number, and drops a linked one", async () => {
    expect(await findTasks("pu", [])).toEqual([]);
    expect(fetched).not.toHaveBeenCalled();
    fetched.mockImplementation(async () =>
      answer({ rows: [
        { id: "t1", title: "Pump", task_number: 1, project_name: "Web", status_name: "To do" },
        { id: "t2", title: "Pump 2", task_number: 2, project_name: "Web", status_name: "Done" },
      ] }),
    );
    expect(await findTasks("#2", ["t1"])).toEqual([{ id: "t2", name: "Pump 2", hint: "#2 · Web · Done" }]);
    expect(await findTasks("pump", [])).toHaveLength(2);
  });

  it("on a task, one box finds the four kinds, also when one read fails", async () => {
    fetched.mockImplementation(async (url: string) =>
      String(url).includes("/leads") ? new Response("{}", { status: 500 })
        : answer({ rows: [{ id: ID, name: "Pump order", first_name: "Ravi" }], total: 1 }),
    );
    const hits = await searchRecords("pump");
    expect(hits.map((h) => h.hint)).toEqual(["Deal", "Contact", "Company"]);
    expect(hits[0].id).toBe(`deals:${ID}`);
    expect(PICK_TARGETS).toHaveLength(4);
    fetched.mockImplementation(async () => new Response("{}", { status: 403 }));
    await expect(searchRecords("pump")).rejects.toBeTruthy();
  });

  it("draws a record as a customer, with its name when the member may read it", () => {
    expect(refIcon({ kind: "crm_record", provider: "other", state: null })).toBe("Handshake");
    expect(refNames({ title: "Pump order", label: "CRM deal" })).toEqual({ main: "Pump order", aside: "CRM deal" });
    expect(refNames({ title: null, label: "CRM deal" })).toEqual({ main: "CRM deal", aside: null });
    const source = readFileSync(join(__dirname, "../../projects/components/TaskLinks.tsx"), "utf-8");
    expect(source).toContain("setCrm(res.crm === true)");
    expect(source).toContain("{crm ? (");
    // The Undo of an unlink is its own write with its own error, and a member with
    // no CRM gets no X on a CRM link (review of 8a, P2-1 and P2-2).
    expect(source).toContain('onClick: () => void relink(row)');
    expect(source).toMatch(/async function relink[\s\S]*refsApi\.add\(taskId, row\.url\)[\s\S]*variant: "error"/);
    expect(source).toContain('row.kind === "crm_record" && !crm ? null');
  });
});
