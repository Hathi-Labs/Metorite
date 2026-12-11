"use client";

/**
 * The tasks of a lead, a deal, a contact or a company (CRX 8a, task 6141,
 * crm_complete.md §14). It shows only for an org on `CRM_TASK_LINKS_ORGS`
 * (`GET /crm/mode` says `task_links`).
 *
 * Interaction: a member opens a deal, presses "Link a task", types a few letters
 * and picks one. The task shows under Tasks on the deal, and the deal shows on the
 * task. "Undo" in the toast takes the link off.
 *
 * ⚠️ It says no count. The gateway gives only the tasks that this member may see,
 * and it says nothing of any other.
 *
 * `RecordTasks` reads and writes. `RecordTasksView` draws from props, so a test
 * needs no DOM.
 */

import { useState } from "react";

import Button from "@/components/ui/Button";
import SearchPicker, { type SearchHit } from "@/components/ui/SearchPicker";
import { useToast } from "@/components/ui/Toast";
import { failureWords } from "@/lib/failureWords";
import { useCachedResource } from "@/lib/useCachedResource";

import { getRecordTasks, TRY_AGAIN } from "../lib/api";
import {
  findTasks,
  linkTask,
  SEARCH_NOTE,
  taskFinished,
  taskHref,
  taskLine,
  TASKS_EMPTY,
  TASKS_FAILED,
  TASKS_MORE,
  unlinkTask,
  type RecordTask,
  type RecordTasksPage,
} from "../lib/recordTasks";
import type { EntitySlug } from "../lib/types";

export default function RecordTasks({ entity, id }: { entity: EntitySlug; id: string }) {
  const toast = useToast();
  const res = useCachedResource<RecordTasksPage>(`crm:tasks:${entity}:${id}`, () => getRecordTasks(entity, id));
  const [picking, setPicking] = useState(false);
  const [busy, setBusy] = useState<string | null>(null);
  const key = `crm-task-link:${id}`;

  /** One write, the new list and the toast with its Undo. */
  const act = async (task: string, work: () => Promise<void>, said: string, undo: () => void) => {
    setBusy(task);
    try {
      await work();
      toast.show({ key, variant: "success", title: said, timeout: 10_000, action: { label: "Undo", onClick: undo } });
    } catch (error) {
      toast.show({ key, variant: "error", title: failureWords(error, TRY_AGAIN) });
    } finally {
      setBusy(null);
      res.refresh();
    }
  };
  const link = (task: { id: string; title: string }): void => {
    let ref = "";
    void act(
      task.id,
      async () => {
        ref = await linkTask(entity, id, task.id);
      },
      `Task linked: ${task.title}`,
      () => unlink({ ...task, ref_id: ref }),
    );
  };
  const unlink = (task: { id: string; title: string; ref_id: string }): void => {
    void act(
      task.id,
      () => unlinkTask(task.id, task.ref_id),
      `Task unlinked: ${task.title}`,
      () => link(task),
    );
  };

  return (
    <RecordTasksView
      page={res.data ?? null}
      failed={!res.data && res.error !== null}
      picking={picking}
      busy={busy}
      onPicking={setPicking}
      onPick={(hit) => {
        setPicking(false);
        link({ id: hit.id, title: hit.name });
      }}
      onUnlink={unlink}
      onRetry={res.refresh}
    />
  );
}

export function RecordTasksView({
  page,
  failed = false,
  picking = false,
  busy = null,
  onPicking,
  onPick,
  onUnlink,
  onRetry,
}: {
  page: RecordTasksPage | null;
  failed?: boolean;
  /** The search box is open. */
  picking?: boolean;
  /** The id of the task that a write runs on. */
  busy?: string | null;
  onPicking: (open: boolean) => void;
  onPick: (hit: SearchHit) => void;
  onUnlink: (task: RecordTask) => void;
  onRetry: () => void;
}) {
  // A member with no Projects has no tasks to show.
  if (page && !page.available) return null;
  const rows = page?.rows ?? [];
  return (
    <section className="border-t border-border px-4 py-3" aria-label="Tasks" data-record-tasks="">
      <div className="mb-2 flex min-h-6 items-center justify-between gap-2">
        <h3 className="text-[10px] uppercase tracking-wide text-muted-foreground">Tasks</h3>
        {page ? (
          <Button variant="ghost" size="sm" icon={picking ? "X" : "Link2"} onClick={() => onPicking(!picking)}>
            {picking ? "Cancel" : "Link a task"}
          </Button>
        ) : null}
      </div>
      {picking ? (
        <div className="mb-2">
          <SearchPicker
            label="Task"
            aria-label="Search for a task"
            placeholder="Search tasks…"
            search={(q) => findTasks(q, rows.map((row) => row.id))}
            icon="CircleCheck"
            value={null}
            onChange={(hit) => hit && onPick(hit)}
            note={SEARCH_NOTE}
            autoFocus
          />
        </div>
      ) : null}
      {failed ? (
        <div className="flex items-center gap-2 text-xs text-muted-foreground">
          <span>{TASKS_FAILED}</span>
          <Button variant="ghost" size="sm" onClick={onRetry}>
            Try again
          </Button>
        </div>
      ) : page === null ? (
        <p className="text-xs text-muted-foreground">Loading…</p>
      ) : rows.length === 0 ? (
        <p className="text-xs text-muted-foreground">{TASKS_EMPTY}</p>
      ) : (
        <ul className="space-y-1">
          {rows.map((task) => (
            <li key={task.id} className="flex min-w-0 items-center gap-1">
              {/* crm-link-external: the task opens in Projects, which is another app. */}
              <a
                href={taskHref(task.id)}
                className="-ml-1 min-w-0 flex-1 rounded-md px-1 py-1 tech-transition hover:bg-secondary/50"
              >
                <span
                  className={`block truncate text-xs ${
                    taskFinished(task) ? "text-muted-foreground line-through" : "text-foreground"
                  }`}
                >
                  {task.title}
                </span>
                <span className="block truncate text-[11px] text-muted-foreground">{taskLine(task)}</span>
              </a>
              <Button
                variant="ghost"
                size="icon-xs"
                icon="X"
                loading={busy === task.id}
                aria-label={`Unlink the task ${task.title}`}
                title="Unlink this task"
                onClick={() => onUnlink(task)}
              />
            </li>
          ))}
        </ul>
      )}
      {page?.has_more ? <p className="mt-1.5 text-[11px] text-muted-foreground">{TASKS_MORE}</p> : null}
    </section>
  );
}
