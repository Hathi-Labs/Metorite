"use client";

/**
 * Next actions — My Tasks' Home card (`navigation_shell.md` §4.5, NS-3).
 *
 * The member's first five next actions (`GET /projects/my/inbox?disposition=
 * NEXT`, through the lens), minus any task the Needs you card already shows.
 * One task in two cards teaches the eye to skip both (`nextActions` in
 * `lib/shell/myDay.ts`).
 *
 * Each row has one quiet complete control, and its title opens the task. The
 * completion is My Tasks' own gesture (`markDoneFromHome`): a parent with
 * open subtasks asks first (D-PM-38), and Undo is the store's toast (D79).
 * Lists, fields and capture stay in My Tasks (§4.3), so the footer links
 * there.
 */
import Link from "next/link";
import { useCallback, useState } from "react";

import { projectsKey } from "@/app/projects/lib/api";
import { taskDeepLink } from "@/app/projects/lib/card";
import { lensFetchNext } from "@/app/tasks/lib/lens";
import type { MyTask } from "@/app/tasks/lib/types";
import Button from "@/components/ui/Button";
import { SkeletonRows } from "@/components/ui/Skeleton";
import { isSecondPress } from "@/lib/repeatPress";
import { CardError, FooterLink, HomeCard, keepRemoved, rowMover } from "@/lib/shell/HomeCard";
import { NEXT_SHOWN, nextActions } from "@/lib/shell/myDay";
import { markDoneFromHome } from "@/app/tasks/lib/completeFromHome";
import type { NeedsItem } from "@/lib/shell/needs";
import { accentForHue } from "@/lib/statusAccent";
import { useCachedResource } from "@/lib/useCachedResource";

/** One page, wide enough that the dedupe still leaves five. */
const NEXT_FETCH = 20;

export default function NextActionsCard({
  enabled,
  needs,
  needsSettled,
  className = "",
}: {
  enabled: boolean;
  /** The rows Needs you shows. Next actions leaves their tasks out. */
  needs: readonly NeedsItem[];
  /** Whether the needs feed has answered (or failed). Until then, wait. */
  needsSettled: boolean;
  className?: string;
}) {
  const next = useCachedResource<MyTask[]>(
    enabled ? projectsKey("my/inbox", { disposition: "NEXT", limit: NEXT_FETCH }) : null,
    () => lensFetchNext(NEXT_FETCH),
  );
  const [removed, setRemoved] = useState<ReadonlySet<string>>(() => new Set());
  const [errors, setErrors] = useState<Readonly<Record<string, string>>>({});

  // A new list forgets each removed task it no longer holds, so a task that
  // is reopened later shows again (the rule of `useNeedsYou`).
  const [seen, setSeen] = useState(next.data);
  if (next.data !== seen) {
    setSeen(next.data);
    if (next.data && removed.size > 0) {
      const kept = keepRemoved(removed, next.data.map((t) => t.id));
      if (kept !== removed) setRemoved(kept);
    }
  }

  const mark = useCallback((id: string, gone: boolean) => {
    setRemoved((prev) => {
      const s = new Set(prev);
      if (gone) s.add(id);
      else s.delete(id);
      return s;
    });
  }, []);

  const setError = useCallback((id: string, message: string | null) => {
    setErrors((prev) => {
      const e = { ...prev };
      if (message) e[id] = message;
      else delete e[id];
      return e;
    });
  }, []);

  // My Tasks' own gesture (`markDoneFromHome`): it asks first for a parent
  // with open subtasks (D-PM-38), the row stays while it asks, and Undo is
  // the store's toast (D79).
  const complete = useCallback(
    (task: MyTask, from: HTMLElement | null) => {
      void markDoneFromHome(task.id, rowMover(task.id, mark, setError, from));
    },
    [mark, setError],
  );

  let body: React.ReactNode;
  if (next.data === undefined || !needsSettled) {
    body =
      next.data === undefined && !next.loading ? (
        <CardError message="Your tasks could not load." onRetry={next.refresh} />
      ) : (
        <SkeletonRows count={3} className="px-2 py-1" />
      );
  } else {
    const rows = nextActions(
      next.data.filter((t) => !removed.has(t.id)),
      needs,
      NEXT_SHOWN,
    );
    body =
      rows.length === 0 ? (
        <p className="px-2 py-4 text-sm text-muted-foreground">No tasks. Your list is clear.</p>
      ) : (
        <ul className="flex flex-col">
          {rows.map((task) => (
            <li key={task.id}>
              <div className="flex min-h-11 items-center gap-1 rounded-lg pl-0.5 pr-2 hover:bg-secondary/60 tech-transition">
                <Button
                  variant="ghost"
                  size="icon-sm"
                  icon="Circle"
                  aria-label={`Complete ${task.title}`}
                  title="Mark done"
                  data-row-act=""
                  onClick={(e) => { if (!isSecondPress(e)) complete(task, e.currentTarget); }}
                  className="h-9 w-9 shrink-0"
                />
                <Link href={taskDeepLink(task)} className="flex min-w-0 flex-1 flex-col py-1.5">
                  <span className="truncate text-sm text-foreground">{task.title}</span>
                  {task.projectName && !task.isMine ? (
                    <span className="truncate text-xs text-muted-foreground">{task.projectName}</span>
                  ) : null}
                </Link>
              </div>
              {errors[task.id] ? (
                <p role="alert" className={`pb-1 pl-11 text-xs ${accentForHue("red").text}`}>
                  {errors[task.id]}
                </p>
              ) : null}
            </li>
          ))}
        </ul>
      );
  }

  return (
    <HomeCard
      title="My tasks"
      icon="ListChecks"
      source="My work"
      testId="next-actions"
      className={className}
      footer={
        <>
          <FooterLink href="/tasks" icon="CheckSquare">
            Open My work
          </FooterLink>
          <FooterLink href="/tasks?do=capture" icon="Plus">
            New task
          </FooterLink>
        </>
      }
    >
      {body}
    </HomeCard>
  );
}
