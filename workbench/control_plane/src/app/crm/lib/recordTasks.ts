// ── The tasks that name a record (CRX 8a, task 6141) ──────────────────────
//
// The link is a reference of the task (`task_references.md`). So the page of a
// record adds and removes it through the one client of those routes, `refsApi`.
// The gateway says which tasks this member may see. Nothing here counts them.

import { projectsApi, refsApi } from "@/app/projects/lib/api";
import { MIN_QUERY } from "@/app/projects/lib/search";
import type { SearchHit } from "@/components/ui/SearchPicker";

import type { EntitySlug } from "./types";
import { SHEET_ENTITY, SHEET_PARAMS } from "./urlState";

/** One task that names the record (`routes/crm/task_links.py`, `RecordTask`). */
export type RecordTask = {
  id: string;
  /** The id of the link, for the unlink. */
  ref_id: string;
  title: string;
  number: number | null;
  project: string;
  status: string;
  category: string;
  due_at: string | null;
};

export type RecordTasksPage = {
  /** False when this member has no Projects. The page then draws no section. */
  available: boolean;
  rows: RecordTask[];
  has_more: boolean;
};

/** The link that opens a record: `/crm?tab=deals&deal=<id>`, as the gateway writes it. */
export function recordHref(entity: EntitySlug, id: string): string {
  const param = SHEET_PARAMS.find((p) => SHEET_ENTITY[p] === entity);
  return `/crm?tab=${entity}&${param}=${encodeURIComponent(id)}`;
}

/** The link that opens a task. */
export function taskHref(id: string): string {
  return `/projects?task=${encodeURIComponent(id)}`;
}

/** Link a task to a record. Gives the id of the link, for the Undo. */
export async function linkTask(entity: EntitySlug, id: string, taskId: string): Promise<string> {
  return (await refsApi.add(taskId, recordHref(entity, id))).id;
}

export async function unlinkTask(taskId: string, refId: string): Promise<void> {
  await refsApi.remove(taskId, refId);
}

/** The tasks that a search finds, with no task that the record already has. */
export async function findTasks(query: string, linked: readonly string[]): Promise<SearchHit[]> {
  const q = query.trim();
  // The route refuses a shorter text. A number finds the task with that number.
  if (q.length < MIN_QUERY && !/^#?\d+$/.test(q)) return [];
  const found = await projectsApi.search(q);
  return found.rows
    .filter((hit) => !linked.includes(hit.id))
    .map((hit) => ({
      id: hit.id,
      name: hit.title,
      hint: [hit.task_number ? `#${hit.task_number}` : "", hit.project_name, hit.status_name]
        .filter(Boolean)
        .join(" · "),
    }));
}

/** "#12 · Website · In progress": the muted line of one task. */
export function taskLine(task: RecordTask): string {
  return [task.number ? `#${task.number}` : "", task.project, task.status].filter(Boolean).join(" · ");
}

/** True when the task is done or cancelled, so its title reads as finished. */
export function taskFinished(task: RecordTask): boolean {
  return task.category === "done" || task.category === "cancelled";
}

// ── The words ──────────────────────────────────────────────────────────────

export const TASKS_EMPTY = "No tasks yet. Link a task, and the team sees the work for this customer here.";
export const TASKS_FAILED = "Could not load the tasks.";
export const TASKS_MORE = "Only the first tasks show here.";
export const SEARCH_NOTE = "Type three letters, or the number of the task.";
