"use client";

/**
 * Projects · the history of one project (WS-39 LOG-1, task 7213).
 *
 * Spec: `project-docs/specs/project_management_app.md` §3.8a.10. Two parts:
 *
 * - `ProjectHistoryLine`, one line in the body of the Overview: "Created by
 *   Priya on 3 November · Lead: Sam · History".
 * - `ProjectHistoryDialog`, the changes, newest first. The line opens it, and
 *   so does the row menu of a project, a folder and a space.
 *
 * Both read the same first page from the cache, so the dialog opens at once.
 * `HistoryLineView` and `HistoryView` draw one state from props and call
 * nothing, so a test draws each state. The words are in
 * `lib/projectHistory.ts`. A row follows `crm/components/ChangeHistory.tsx`.
 */

import { useEffect, useRef, useState } from "react";

import { PersonName } from "@/components/PersonName";
import Button from "@/components/ui/Button";
import Modal, { focusLandmark } from "@/components/ui/Modal";
import { Skeleton, SkeletonRows } from "@/components/ui/Skeleton";
import { useCachedResource } from "@/lib/useCachedResource";

import { projectsApi, projectsKey } from "../lib/api";
import {
  didWhat,
  HISTORY_EMPTY,
  HISTORY_FAILED,
  HISTORY_LABEL,
  historyDay,
  historyName,
  type HistoryPerson,
  type HistoryRow,
  historyTime,
  type MorePages,
  NO_LEAD,
  type ProjectHistory,
  shownPages,
  sideWords,
  viaWords,
} from "../lib/projectHistory";

/** The first page. One key, so the line and the dialog share one read. */
function useHistory(projectId: string) {
  return useCachedResource<ProjectHistory>(projectsKey(`nodes/${projectId}/history`), () =>
    projectsApi.history(projectId),
  );
}

/** A member with the tip of the product, or the plain name of a job. */
function Who({ person, className = "" }: { person: HistoryPerson; className?: string }) {
  return person.address === "system" ? (
    <span className={className}>{historyName(person)}</span>
  ) : (
    <PersonName email={person.address} name={person.name} className={className} />
  );
}

export function HistoryLineView({
  data,
  error,
  onRetry,
  onOpen,
}: {
  data?: ProjectHistory;
  error: string | null;
  onRetry: () => void;
  onOpen: () => void;
}) {
  const day = historyDay(data?.created_at);
  // It ends its part, so a wrapped line never starts with it.
  const dot = (
    <span aria-hidden className="shrink-0">
      ·
    </span>
  );
  return (
    // The height holds in each state, so nothing below moves (M1).
    <div
      data-project-history-line
      className="mb-3 flex min-h-6 min-w-0 flex-wrap items-center gap-x-1.5 text-xs text-muted-foreground"
    >
      {data ? (
        <>
          <span className="flex min-w-0 max-w-full items-center gap-1">
            {data.created_by ? (
              <>
                <span className="shrink-0">Created by</span>
                <Who person={data.created_by} className="max-w-48 text-foreground" />
              </>
            ) : (
              <span className="shrink-0">Created</span>
            )}
            {day ? <span className="shrink-0">on {day}</span> : null}
            {dot}
          </span>
          {data.lead ? (
            <span className="flex min-w-0 max-w-full items-center gap-1">
              <span className="shrink-0">Lead:</span>
              <Who person={data.lead} className="max-w-48 text-foreground" />
              {dot}
            </span>
          ) : (
            <span className="flex items-center gap-1">
              {NO_LEAD}
              {dot}
            </span>
          )}
          <Button variant="text" size="none" className="min-h-6 underline underline-offset-2" onClick={onOpen}>
            {HISTORY_LABEL}
          </Button>
        </>
      ) : error ? (
        <span role="alert" className="flex flex-wrap items-center gap-x-1.5">
          {HISTORY_FAILED}
          <Button variant="text" size="none" className="min-h-6 underline underline-offset-2" onClick={onRetry}>
            Try again
          </Button>
        </span>
      ) : (
        <Skeleton className="h-3 w-64 max-w-full" />
      )}
    </div>
  );
}

export function ProjectHistoryLine({
  projectId,
  onOpen,
}: {
  projectId: string;
  onOpen: () => void;
}) {
  const res = useHistory(projectId);
  return (
    <HistoryLineView data={res.data} error={res.error} onRetry={res.refresh} onOpen={onOpen} />
  );
}

function HistoryItem({ row }: { row: HistoryRow }) {
  const via = viaWords(row.via);
  // One change repeats the words of the row, so its label shows for two or more.
  const labels = row.changes.length > 1;
  return (
    <li className="px-4 py-3 focus-visible:outline-2 focus-visible:-outline-offset-2 focus-visible:outline-primary">
      <p className="break-words text-sm text-foreground">
        <span className="font-medium">{historyName(row.by)}</span> {didWhat(row.text)}
      </p>
      {row.changes.length > 0 ? (
        <dl className="mt-1 space-y-0.5 text-xs">
          {row.changes.map((change) => (
            <div key={change.label} className="min-w-0 break-words">
              <dt className={labels ? "inline text-muted-foreground" : "sr-only"}>
                {change.label}:{" "}
              </dt>
              <dd className="inline text-foreground">
                <span className="text-muted-foreground">{sideWords(change.old)}</span>
                <span aria-hidden> → </span>
                <span className="sr-only"> changed to </span>
                {sideWords(change.new)}
              </dd>
            </div>
          ))}
        </dl>
      ) : null}
      <p className="mt-1 text-[11px] text-muted-foreground">
        <time dateTime={row.at}>{historyTime(row.at)}</time>
        {via ? ` · ${via}` : null}
      </p>
    </li>
  );
}

export function HistoryView({
  rows,
  error,
  onRetry,
  onMore,
  loadingMore = false,
  moreFailed = false,
}: {
  /** Undefined until the first answer. */
  rows?: HistoryRow[];
  error: string | null;
  onRetry: () => void;
  /** Absent on the last page. */
  onMore?: () => void;
  loadingMore?: boolean;
  moreFailed?: boolean;
}) {
  const list = useRef<HTMLOListElement>(null);
  const moreBar = useRef<HTMLDivElement>(null);
  /** The number of rows when the older page was asked for. Null at rest. */
  const asked = useRef<number | null>(null);
  const count = rows?.length ?? 0;

  // "Show more" is disabled while it loads, and it goes with the last page. A
  // browser then drops the focus to the body, and a keyboard loses its place.
  // So the focus goes to the first older row, or back to the button when no
  // row came. A focus that the reader moved stays.
  useEffect(() => {
    if (loadingMore) {
      asked.current ??= count;
      return;
    }
    const from = asked.current;
    asked.current = null;
    const active = document.activeElement;
    if (from === null || (active && active !== document.body && !moreBar.current?.contains(active))) return;
    const target =
      count > from
        ? list.current?.querySelectorAll<HTMLElement>("li")[from]
        : moreBar.current?.querySelector<HTMLElement>("button");
    if (target) focusLandmark(target);
  }, [loadingMore, count]);

  if (!rows && !error) return <SkeletonRows count={4} className="p-4" label="Loading the history" />;
  return (
    <div className="min-h-0 flex-1 overflow-y-auto">
      {error ? (
        <div role="alert" className="flex flex-wrap items-center gap-2 px-4 py-3 text-sm text-foreground">
          <span>{rows ? "This list may be old. The new one did not load." : HISTORY_FAILED}</span>
          <Button size="sm" variant="secondary" onClick={onRetry}>
            Try again
          </Button>
        </div>
      ) : null}
      {rows && rows.length === 0 ? (
        <p className="px-4 py-6 text-center text-sm text-muted-foreground">{HISTORY_EMPTY}</p>
      ) : null}
      {rows && rows.length > 0 ? (
        <ol ref={list} className="divide-y divide-border/60" aria-label="Changes, newest first">
          {rows.map((row) => (
            <HistoryItem key={row.id} row={row} />
          ))}
        </ol>
      ) : null}
      {onMore ? (
        <div ref={moreBar} className="flex flex-wrap items-center gap-2 border-t border-border/60 px-4 py-3">
          <Button size="sm" variant="secondary" loading={loadingMore} onClick={onMore}>
            {moreFailed ? "Try again" : "Show more"}
          </Button>
          {moreFailed ? (
            <span role="alert" className="text-xs text-destructive">
              The older changes did not load.
            </span>
          ) : null}
        </div>
      ) : null}
    </div>
  );
}

export function ProjectHistoryDialog({
  project,
  onClose,
}: {
  project: { id: string; name: string };
  onClose: () => void;
}) {
  const res = useHistory(project.id);
  const [more, setMore] = useState<MorePages | null>(null);
  const [loadingMore, setLoadingMore] = useState(false);
  const [moreFailed, setMoreFailed] = useState(false);
  const first = res.data;
  const shown = first ? shownPages(first, more) : null;

  const showMore = async () => {
    if (!first || !shown?.next || loadingMore) return;
    setLoadingMore(true);
    setMoreFailed(false);
    try {
      const page = await projectsApi.history(project.id, shown.next);
      setMore({
        after: first.next,
        rows: [...shown.rows.slice(first.rows.length), ...page.rows],
        next: page.next,
      });
    } catch {
      setMoreFailed(true);
    } finally {
      setLoadingMore(false);
    }
  };

  return (
    <Modal
      open
      onClose={onClose}
      title={`${HISTORY_LABEL} of ${project.name}`}
      closeLabel="Close the history"
      className="max-h-[80dvh]"
    >
      <HistoryView
        rows={shown?.rows}
        error={res.error}
        onRetry={res.refresh}
        onMore={shown?.next ? () => void showMore() : undefined}
        loadingMore={loadingMore}
        moreFailed={moreFailed}
      />
    </Modal>
  );
}
