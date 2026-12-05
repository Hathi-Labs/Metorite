"use client";

/**
 * The Activity tab of a Studio record (STU-C4b, STU-D22c-2, `ai_studio.md` §14): the changes of one
 * record and the workflow runs that it started, in time order. It draws what the model
 * (`lib/studio/historyFeed.ts`) gives, and it holds no rule of its own.
 *
 * ⚠️ THE READ. The page reads through the door only: `door.read` with `object:<name>.history`
 * (C4a-2) and `object:<name>.runs` (D22c-1). The door applies the checks of a get, the row rules of
 * the viewer and the hide of C8. This file never reads the record, the change table or the run
 * table. A line exists only for an item that the door sent.
 *
 * Each read is oldest first. `mergeFeed` shows each item up to the frontier, and "Load more" reads
 * the next page of the stream that sets it. An app may declare one of the two reads. Then the tab
 * shows that stream alone, and its empty words name that stream only. When one read fails, the tab
 * shows the other one and says which one is missing, with Retry.
 * Fence: `StudioActivity.test.ts`.
 */
import { useCallback, useEffect, useMemo, useState } from "react";

import FlowChip from "@/components/studio/FlowChip";
import StudioBlockState from "@/components/studio/StudioBlockState";
import Button from "@/components/ui/Button";
import { type StudioDataDoor, sourceKey } from "@/lib/studio/dataDoor";
import { fieldSpecs } from "@/lib/studio/packagePreview";
import {
  type FeedStream, type HistoryEntry, type HistoryPage, type RunEntry, type RunPage,
  historySource, joinPages, joinRunPages, mergeFeed, parseHistory, parseRuns, runsSource,
} from "@/lib/studio/historyFeed";
import type { ActivityReads } from "@/lib/studio/recordPageModel";
import type { ObjectRow } from "@/lib/studio/realDoor";
import { useCachedResource } from "@/lib/useCachedResource";

export interface StudioActivityProps {
  object: ObjectRow;
  recordId: string;
  door: StudioDataDoor;
  /** The reads that the app declares (`activityReads`). With neither, the tab is not drawn. */
  reads: ActivityReads;
}

const NOTE = "text-xs text-muted-foreground";
const ITEM = "rounded-lg border border-border bg-card px-3 py-2";

/**
 * The noun of the states: what the tab holds. `shown` is the reads that the tab can show now: the
 * declared reads, less a read that failed while the other one loaded. When every read failed,
 * `allFailed` makes the noun name each declared read.
 */
export function activityNoun(shown: { history: boolean; runs: boolean }, allFailed = false): string {
  if (shown.history && shown.runs) return allFailed ? "changes and runs" : "changes or runs";
  return shown.runs ? "runs" : "changes";
}

/** The words of a stream that did not load, while the other stream shows. */
export const PART_FAILED: Readonly<Record<FeedStream, string>> = {
  changes: "The changes of this record did not load, so the list shows only the workflow runs.",
  runs: "The workflow runs of this record did not load, so the list shows only the changes.",
};

/** The words when a later read of a stream fails and the cache still holds its rows. */
export const PART_STALE: Readonly<Record<FeedStream, string>> = {
  changes: "The newest changes did not load, so the list can be out of date.",
  runs: "The newest workflow runs did not load, so the list can be out of date.",
};

export const partFailedWords = (stream: FeedStream, hasRows: boolean): string =>
  (hasRows ? PART_STALE : PART_FAILED)[stream];

/** The words of a "Load more" that failed, by the stream that it read. */
export const MORE_FAILED: Readonly<Record<FeedStream, string>> = {
  changes: "The next changes did not load. Try again.",
  runs: "The next runs did not load. Try again.",
};

/** One change: who, what, when, and a line for each key. */
export function ActivityEntry({ entry }: { entry: HistoryEntry }) {
  return (
    <li data-change={entry.id} data-op={entry.op} className={ITEM}>
      <p className="flex flex-wrap items-baseline justify-between gap-x-3 gap-y-0.5 text-xs">
        <span className="min-w-0 break-words font-medium text-foreground">
          {entry.opWord} <span className="font-normal text-muted-foreground">by</span> {entry.who}
        </span>
        {entry.at ? (
          <time dateTime={entry.at} className="text-muted-foreground">{entry.atText}</time>
        ) : null}
      </p>
      {entry.lines.length ? (
        <dl className="mt-1.5 space-y-1 text-xs">
          {entry.lines.map((l) => (
            <div key={l.key} data-key={l.key} className="grid grid-cols-1 gap-x-3 sm:grid-cols-[max-content_1fr]">
              <dt className="font-medium text-muted-foreground">{l.label}</dt>
              <dd className="min-w-0 break-words text-foreground">
                {l.old !== null ? (
                  <>
                    <span className="text-muted-foreground">{l.old}</span>
                    <span aria-hidden="true"> → </span>
                    <span className="sr-only"> to </span>
                  </>
                ) : null}
                {l.next}
              </dd>
            </div>
          ))}
        </dl>
      ) : null}
    </li>
  );
}

/** One run: the sentence, the state chip and the start time. It has no link and no data of the run. */
export function RunLine({ run }: { run: RunEntry }) {
  return (
    <li data-run={run.id} data-trigger={run.trigger} className={ITEM}>
      <p className="flex flex-wrap items-center justify-between gap-x-3 gap-y-1 text-xs">
        <span className="min-w-0 break-words font-medium text-foreground">{run.sentence}</span>
        <span className="flex flex-wrap items-center gap-2">
          <FlowChip state={run.state} />
          {run.at ? <time dateTime={run.at} className="text-muted-foreground">{run.atText}</time> : null}
        </span>
      </p>
    </li>
  );
}

export default function StudioActivity({ object, recordId, door, reads }: StudioActivityProps) {
  const fields = useMemo(() => fieldSpecs(object), [object]);
  const firstChanges = useMemo(() => historySource(object.name, recordId, null), [object.name, recordId]);
  const firstRuns = useMemo(() => runsSource(object.name, recordId, null), [object.name, recordId]);
  const changesRead = useCachedResource<Record<string, unknown>[]>(
    reads.history ? sourceKey(door, firstChanges) : null, () => door.read(firstChanges));
  const runsRead = useCachedResource<Record<string, unknown>[]>(
    reads.runs ? sourceKey(door, firstRuns) : null, () => door.read(firstRuns));
  const [laterChanges, setLaterChanges] = useState<HistoryPage[]>([]);
  const [laterRuns, setLaterRuns] = useState<RunPage[]>([]);
  const [busy, setBusy] = useState(false);
  const [moreError, setMoreError] = useState<FeedStream | null>(null);

  // A new read of a first page (a write, a refresh) makes the later pages of that stream stale.
  useEffect(() => { setLaterChanges([]); setMoreError(null); }, [changesRead.data, recordId]);
  useEffect(() => { setLaterRuns([]); setMoreError(null); }, [runsRead.data, recordId]);

  const changesFirst = useMemo(
    () => (changesRead.data?.[0] ? parseHistory(changesRead.data[0], fields) : null), [changesRead.data, fields]);
  const runsFirst = useMemo(() => (runsRead.data?.[0] ? parseRuns(runsRead.data[0]) : null), [runsRead.data]);
  const changes = useMemo(() => (changesFirst ? joinPages(changesFirst, laterChanges) : null), [changesFirst, laterChanges]);
  const runs = useMemo(() => (runsFirst ? joinRunPages(runsFirst, laterRuns) : null), [runsFirst, laterRuns]);

  const changesFailed = reads.history && (changesRead.error !== null || (changesRead.data !== undefined && changesFirst === null));
  const runsFailed = reads.runs && (runsRead.error !== null || (runsRead.data !== undefined && runsFirst === null));
  const loading = (reads.history && !changes && !changesFailed) || (reads.runs && !runs && !runsFailed);
  const allFailed = (!reads.history || changesFailed) && (!reads.runs || runsFailed);
  const feed = useMemo(() => mergeFeed(changes, runs), [changes, runs]);

  const retry = useCallback(() => {
    if (changesFailed) changesRead.refresh();
    if (runsFailed) runsRead.refresh();
  }, [changesFailed, runsFailed, changesRead, runsRead]);

  const loadMore = useCallback(async () => {
    const stream = feed.more;
    if (stream === null || busy) return;
    setBusy(true);
    setMoreError(null);
    try {
      if (stream === "changes" && changes && changes.next !== null) {
        const rows = await door.read(historySource(object.name, recordId, changes.next));
        const more = rows[0] ? parseHistory(rows[0], fields) : null;
        if (more) setLaterChanges((p) => [...p, more]); else setMoreError(stream);
      } else if (stream === "runs" && runs && runs.next !== null) {
        const rows = await door.read(runsSource(object.name, recordId, runs.next));
        const more = rows[0] ? parseRuns(rows[0]) : null;
        if (more) setLaterRuns((p) => [...p, more]); else setMoreError(stream);
      }
    } catch {
      setMoreError(stream);
    } finally {
      setBusy(false);
    }
  }, [feed.more, busy, changes, runs, door, object.name, recordId, fields]);

  const label = object.label ?? object.name;
  if (!reads.history && !reads.runs) {
    return <p role="status" className={NOTE}>This app does not declare the history or the runs of {label}, so it cannot show the activity.</p>;
  }
  const partFailed: FeedStream | null = allFailed ? null : changesFailed ? "changes" : runsFailed ? "runs" : null;
  const shown = allFailed ? reads : { history: reads.history && !changesFailed, runs: reads.runs && !runsFailed };
  return (
    <section aria-label="Activity" className="min-w-0 space-y-2" data-activity={recordId}>
      <StudioBlockState
        loading={loading && !allFailed} error={allFailed ? changesRead.error ?? runsRead.error ?? "bad answer" : null}
        forbidden={false} rows={loading ? 0 : feed.items.length} filtersActive={false}
        noun={activityNoun(shown, allFailed)} onRetry={retry} />
      {partFailed && !loading ? (
        <div role="alert" className="flex flex-wrap items-center gap-2">
          <p className="text-xs text-destructive">{partFailedWords(partFailed, (partFailed === "changes" ? changes : runs) !== null)}</p>
          <Button variant="secondary" size="sm" onClick={retry}>Retry</Button>
        </div>
      ) : null}
      {!loading && feed.items.length ? (
        <>
          <p className={NOTE}>Oldest first</p>
          <ol aria-label="Activity of this record" className="space-y-2">
            {feed.items.map((it) => (it.kind === "change"
              ? <ActivityEntry key={it.key} entry={it.change} />
              : <RunLine key={it.key} run={it.run} />))}
          </ol>
        </>
      ) : null}
      {!loading && moreError ? <p role="alert" className="text-xs text-destructive">{MORE_FAILED[moreError]}</p> : null}
      {!loading && feed.more !== null ? (
        <Button variant="secondary" size="sm" loading={busy} onClick={loadMore}>Load more</Button>
      ) : null}
    </section>
  );
}
